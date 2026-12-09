#!/usr/bin/env python3
"""One-shot private report publisher. Operator-selected directory; never root or HTTP."""
import argparse,fcntl,json,os,pathlib,stat,sys,tempfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import operations_report as report
import gateway as g
LIMIT=16384

def require(ok):
    if not ok:raise ValueError("Unsafe report publication")
def directory(p):
    require(p.is_absolute() and ".." not in p.parts)
    s=p.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and s.st_mode&0o777==0o700)
def regular(p):
    s=p.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and s.st_nlink==1 and s.st_mode&0o777==0o600 and s.st_size<=LIMIT)
def publish(root,infra=None,backup=None):
    require(os.geteuid()!=0)
    directory(root)
    fd=os.open(root/".lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,"rb+") as lock:
        regular(root/".lock")
        s=os.fstat(lock.fileno());t=(root/".lock").lstat()
        require((s.st_dev,s.st_ino)==(t.st_dev,t.st_ino))
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        target=root/"report.json"
        if target.exists() or target.is_symlink():regular(target)
        # Replace previous data with an explicit unavailable report on input failure.
        # build() projects only known fields; no raw paths or backup identifiers.
        try:
            x=report.build(infra,backup)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
            x={"schema":1,"source":"local_operations_report","captured_at":report.stamp(),"live":False,
               "production_access":False,"infrastructure":None,"backup":None,"mcp":None}
        raw=(json.dumps(x,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n").encode()
        require(len(raw)<=LIMIT)
        tmp=root/".next.json"
        if tmp.exists() or tmp.is_symlink():
            regular(tmp);tmp.unlink()
        fd=os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,target)
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
        return {"source":"local_report_publication","captured_at":x["captured_at"],
                "sources":{k:"observed" if x[k] is not None else "unavailable" for k in ("infrastructure","backup","mcp")},
                "bytes":len(raw),"live":False,"production_access":False}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output-dir",required=True,type=pathlib.Path)
    p.add_argument("--infra-snapshot",type=pathlib.Path)
    p.add_argument("--backup-snapshot",type=pathlib.Path)
    a=p.parse_args();os.umask(0o077)
    try:
        print(json.dumps(publish(a.output_dir,a.infra_snapshot,a.backup_snapshot),sort_keys=True))
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        print("Private report publication blocked",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
