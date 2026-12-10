#!/usr/bin/env python3
"""Root-only prepare/publish stages. systemd launches the separate worker directly."""
import datetime as dt, json, os, pathlib, pwd, shutil, stat, sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import dashboard_bridge as b
RUNTIME=b.RUNTIME
WORKER=pathlib.Path(__file__).with_name("dashboard_worker.py")

def require(v): b.require(v)
def now():return dt.datetime.now(dt.timezone.utc)
def account():
    p=pwd.getpwnam("agn-report")
    require(p.pw_uid not in (0,101) and p.pw_gid not in (0,101) and p.pw_shell in ("/usr/sbin/nologin","/sbin/nologin"))
    return p
def own(p,uid,gid,mode):
    os.chown(p,uid,gid);p.chmod(mode)
def regular(p,uid,gid,mode,limit):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==uid and s.st_gid==gid and stat.S_IMODE(s.st_mode)==mode and 0<s.st_size<=limit)
        raw=f.read(limit+1);require(len(raw)<=limit)
        return raw
def clear(work):
    if work.exists() or work.is_symlink():
        b.check_dir(work,0o711)
        require(shutil.rmtree.avoids_symlink_attacks)
        shutil.rmtree(work)
def prepare():
    require(os.geteuid()==0)
    b.check_dir(RUNTIME,0o711)
    p=account();work=RUNTIME/"work"
    clear(work)
    work.mkdir(mode=0o711);work.chmod(0o711)
    try:
        for source in (WORKER,b.COLLECTOR,*[b.SOURCE/n for n in b.MODULES]):b.trusted(source)
        code=work/"code";code.mkdir(mode=0o700)
        for source in (WORKER,*[b.SOURCE/n for n in b.MODULES]):
            data=source.read_bytes();require(0<len(data)<=262144)
            out=code/source.name;out.write_bytes(data);out.chmod(0o444)
        code.chmod(0o555)
        inputs=work/"inputs";inputs.mkdir(mode=0o700)
        for kind in b.KINDS:
            data=b.collect(kind)
            if data is None:continue
            f=inputs/(kind+".json");f.write_bytes(data);own(f,p.pw_uid,p.pw_gid,0o400)
        own(inputs,p.pw_uid,p.pw_gid,0o500)
        result=work/"result";result.mkdir(mode=0o700);own(result,p.pw_uid,p.pw_gid,0o700)
        marker=work/"prepared.json";marker.write_text(json.dumps({"prepared_at":b.stamp()}));marker.chmod(0o600)
        print("PREPARE: PASS",flush=True)
    except Exception:
        clear(work)
        b.publish(b.FEED,b.unavailable())
        raise
def publish():
    require(os.geteuid()==0)
    b.check_dir(RUNTIME,0o711)
    p=account();work=RUNTIME/"work"
    b.check_dir(work,0o711)
    try:
        marker=json.loads(regular(work/"prepared.json",0,0,0o600,1024))
        require(set(marker)=={"prepared_at"})
        started=dt.datetime.strptime(marker["prepared_at"],"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        require(0<=(now()-started).total_seconds()<=90)
        d=work/"result";s=d.lstat()
        require(stat.S_ISDIR(s.st_mode) and s.st_uid==p.pw_uid and s.st_gid==p.pw_gid and stat.S_IMODE(s.st_mode)==0o700)
        x=b.valid_shape(json.loads(regular(d/"report.json",p.pw_uid,p.pw_gid,0o600,b.LIMIT)))
        captured=dt.datetime.strptime(x["captured_at"],"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        require(started<=captured<=now() and (now()-captured).total_seconds()<=90)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        x=b.unavailable()
    try:
        print(json.dumps(b.publish(b.FEED,x),sort_keys=True),flush=True)
    finally:clear(work)
def main():
    os.umask(0o077)
    require(len(sys.argv)==2 and sys.argv[1] in ("prepare","publish"))
    {"prepare":prepare,"publish":publish}[sys.argv[1]]()
if __name__=="__main__":main()
