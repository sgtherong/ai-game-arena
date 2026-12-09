#!/usr/bin/env python3
"""Fixed local collector-to-dashboard bridge. Root orchestrates; report code runs as dedicated nonroot user.
No network, DB, Docker calls, web listener, credentials or release changes.
"""
import contextlib,datetime as dt,fcntl,json,os,pathlib,pwd,stat,subprocess,sys,tempfile,time
BASE=pathlib.Path("/var/lib/ai-gamenovent")
SOURCE=BASE/"source-v126-812c3a373eaf"/"mcp_server"
COLLECTOR=BASE/"source-v125-collector"/"operations_collect.py"
FEED=BASE/"dashboard-activation"/"feed"
RUNTIME=pathlib.Path("/run/agn-dashboard-publisher")
MODULES=("gateway.py","game_gateway.py","server.py","operations_assistant.py","diagnostic.py","operations_report.py")
KINDS=("infrastructure","backup")
LIMIT=16384
ENV={"PATH":"/usr/bin:/bin","HOME":"/nonexistent","LANG":"C.UTF-8"}
def require(ok):
    if not ok:raise ValueError("Dashboard publication safety gate blocked")
def trusted(p):
    for q in (p,*p.parents):
        s=q.lstat()
        require(s.st_uid==0 and not s.st_mode&0o022 and not stat.S_ISLNK(s.st_mode))
        require(stat.S_ISREG(s.st_mode) if q==p else stat.S_ISDIR(s.st_mode))
def check_dir(p,mode,gid=0):
    s=p.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and s.st_gid==gid and stat.S_IMODE(s.st_mode)==mode)
def stamp():return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def unavailable():
    return {"schema":1,"source":"local_operations_report","captured_at":stamp(),"live":False,
            "production_access":False,"infrastructure":None,"backup":None,"mcp":None}
def collect(kind):
    require(kind in KINDS)
    for attempt in range(3):
        try:
            p=subprocess.run([sys.executable,"-I","-B",str(COLLECTOR),"export-"+kind],
                capture_output=True,check=True,timeout=4,env=ENV,cwd="/")
            require(len(p.stdout)<=32768)
            return p.stdout
        except (OSError,subprocess.SubprocessError,ValueError):
            if attempt<2:time.sleep(.5)
    return None
def keys(x,k):return isinstance(x,dict) and set(x)==set(k.split())
def valid_shape(x):
    require(keys(x,"schema source captured_at live production_access infrastructure backup mcp"))
    require(type(x["schema"]) is int and x["schema"]==1 and x["source"]=="local_operations_report" and x["live"] is False and x["production_access"] is False)
    i,b,m=(x[k] for k in ("infrastructure","backup","mcp"))
    require(i is None or (keys(i,"captured_at health application cpu_count load_1m ram_total_mib ram_available_mib disk_total_mib disk_free_mib services") and isinstance(i["services"],list) and len(i["services"])==2 and all(keys(v,"service http state health read_only privileged loopback_only memory_limit_mib") for v in i["services"])))
    require(b is None or (keys(b,"captured_at count max_sets total_bytes max_bytes failed schedule_receipt timer_active offsite_verified production_db_included") and b["offsite_verified"] is False and b["production_db_included"] is False and b["timer_active"] is None and (b["schedule_receipt"] is None or keys(b["schedule_receipt"],"status attempt_at"))))
    require(m is None or (keys(m,"captured_at registered passed remote_enabled paid_api_used") and m["remote_enabled"] is False and m["paid_api_used"] is False and m["registered"]==6 and type(m["passed"]) is int and 0<=m["passed"]<=6))
    return x
def build(runtime,source,uid,gid,reader=collect):
    require(os.geteuid()==0 and uid>0 and gid>0)
    check_dir(runtime,0o711)
    with tempfile.TemporaryDirectory(prefix="work-",dir=runtime) as tmp:
        d=pathlib.Path(tmp);d.chmod(0o711)
        code=d/"code";code.mkdir(mode=0o755)
        for name in MODULES:
            p=source/name
            raw=p.read_bytes();require(0<len(raw)<=262144)
            dest=code/name;dest.write_bytes(raw);dest.chmod(0o444)
        code.chmod(0o555)
        # Root-owned private directory, worker group cannot modify files.
        # The worker is the sole owner of its snapshot directory.
        inputs=d/"inputs";inputs.mkdir(mode=0o700)
        args=[]
        for kind in KINDS:
            data=reader(kind)
            if data is None:continue
            require(isinstance(data,bytes) and len(data)<=32768)
            f=inputs/(kind+".json");f.write_bytes(data)
            os.chown(f,uid,gid);f.chmod(0o400)
            args.extend(["--"+("infra" if kind=="infrastructure" else "backup")+"-snapshot",str(f)])
        os.chown(inputs,uid,gid);inputs.chmod(0o500)
        p=subprocess.run([sys.executable,"-I","-B",str(code/"operations_report.py"),*args],
            capture_output=True,check=True,timeout=20,env=ENV,cwd="/",user=uid,group=gid,extra_groups=[])
        require(0<len(p.stdout)<=LIMIT)
        return valid_shape(json.loads(p.stdout))
def publish(feed,x,reader_gid=101):
    check_dir(feed,0o750,reader_gid)
    x=valid_shape(x)
    raw=(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    require(len(raw)<=LIMIT)
    path=feed/"report.json"
    if path.exists() or path.is_symlink():
        s=path.lstat()
        require(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_gid==reader_gid and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o640)
    fd,tmp=tempfile.mkstemp(prefix=".next-",dir=feed)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(raw);f.flush()
            os.fchown(f.fileno(),0,reader_gid);os.fchmod(f.fileno(),0o640);os.fsync(f.fileno())
        os.replace(tmp,path)
        fd=os.open(feed,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return {"published":True,"sources":{k:"observed" if x[k] is not None else "unavailable" for k in ("infrastructure","backup","mcp")},"bytes":len(raw),"captured_at":x["captured_at"],"production_access":False}
def cycle(runtime,source,feed,uid,gid,reader=collect,reader_gid=101):
    check_dir(runtime,0o711)
    fd=os.open(runtime/".lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,"rb+") as lock:
        s=os.fstat(lock.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600)
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:x=build(runtime,source,uid,gid,reader)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,subprocess.SubprocessError):x=unavailable()
        return publish(feed,x,reader_gid)
def main():
    require(os.geteuid()==0 and len(sys.argv)==1)
    os.umask(0o077)
    for p in (*[SOURCE/n for n in MODULES],COLLECTOR):trusted(p)
    user=pwd.getpwnam("agn-report")
    require(user.pw_uid>0 and user.pw_gid>0 and user.pw_shell in ("/usr/sbin/nologin","/sbin/nologin"))
    print(json.dumps(cycle(RUNTIME,SOURCE,FEED,user.pw_uid,user.pw_gid),sort_keys=True))
if __name__=="__main__":
    try:main()
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError):
        print("Dashboard publication blocked; previous report expires normally",file=sys.stderr);sys.exit(2)
