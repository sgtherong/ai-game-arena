#!/usr/bin/env python3
"""Bounded privileged snapshot collector. No request inputs, MCP execution, or backup writes."""
import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import pathlib
import stat
import subprocess
import sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import gateway as g

BASE=pathlib.Path("/var/lib/ai-gamenovent")
STORE=BASE/"operations-collector"
STABLE=BASE/"source-v124-00fff4f6b1d5/infrastructure"
KINDS=("infrastructure","backup")
FILES={"infrastructure":"snapshot.py","backup":"backup_summary.py"}
LIMIT=32768
BACKUP_INTERVAL=600

def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")
def now():
    return dt.datetime.now(dt.timezone.utc)
def require(x):
    if not x:raise ValueError("Unsafe collector state")
def private_dir(root):
    require(root.is_absolute() and ".." not in root.parts)
    uid=os.geteuid()
    for p in [root,*root.parents]:
        s=p.lstat()
        require(stat.S_ISDIR(s.st_mode) and s.st_uid in (0,uid) and not s.st_mode&0o022)
    s=root.lstat()
    require(s.st_uid==uid and not s.st_mode&0o077)
    require(set(p.name for p in root.iterdir()) <= {".lock","latest.json",".next.json"})
def private_file(p):
    s=p.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and s.st_nlink==1 and not s.st_mode&0o077)
    require(s.st_size<=LIMIT)
    return s
@contextlib.contextmanager
def lock(root):
    private_dir(root)
    fd=os.open(root/".lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,"rb+") as f:
        s=os.fstat(f.fileno());p=private_file(root/".lock")
        require((s.st_dev,s.st_ino)==(p.st_dev,p.st_ino))
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
def read_state(root):
    p=root/"latest.json"
    if not p.exists() and not p.is_symlink():return None
    private_file(p)
    x=g.read_private(p)
    require(set(x)=={"schema","source","captured_at","sources"} and type(x["schema"]) is int and x["schema"]==1 and x["source"]=="local_automated_snapshot")
    end=g.timestamp(x["captured_at"])
    require(isinstance(x["sources"],dict) and set(x["sources"])==set(KINDS))
    for kind,v in x["sources"].items():
        require(isinstance(v,dict) and set(v)=={"attempt_at","last_success_at","outcome","snapshot"})
        attempt=g.timestamp(v["attempt_at"])
        require(attempt<=end+dt.timedelta(seconds=30))
        require(v["outcome"] in ("observed","failed"))
        success=g.timestamp(v["last_success_at"]) if v["last_success_at"] is not None else None
        require(success is None or success<=attempt)
        if v["outcome"]=="observed":
            y=g.project(kind,v["snapshot"])
            require(y==v["snapshot"] and success==attempt)
            require(kind!="backup" or y["storage_state"]=="observed")
            require(g.timestamp(y["captured_at"])<=end+dt.timedelta(seconds=30))
        else:require(v["snapshot"] is None)
    return x
def write_state(root,x):
    raw=(json.dumps(x,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n").encode()
    require(len(raw)<=LIMIT)
    tmp=root/".next.json"
    if tmp.exists() or tmp.is_symlink():
        private_file(tmp);tmp.unlink()
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    os.replace(tmp,root/"latest.json")
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
def collect(kind):
    path=STABLE/FILES[kind]
    # Only the previously reviewed root-owned collector tree, never user paths.
    for p in [path,*path.parents]:
        s=p.lstat()
        require(s.st_uid==0 and not s.st_mode&0o022 and (stat.S_ISREG(s.st_mode) if p==path else stat.S_ISDIR(s.st_mode)))
    env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","HOME":"/root","DOCKER_CONFIG":"/run/agn-operations-docker-config","LANG":"C.UTF-8"}
    p=subprocess.run([sys.executable,"-I","-B",str(path)],capture_output=True,timeout=40,check=True,env=env)
    return g.project(kind,g.decode(p.stdout))
def run(root,reader=collect,clock=now):
    with lock(root):
        old=read_state(root)
        started=clock()
        if old:require(g.timestamp(old["captured_at"])<=started+dt.timedelta(seconds=30))
        rows={}
        for kind in KINDS:
            prev=old["sources"][kind] if old else None
            t=clock()
            if prev:require(g.timestamp(prev["attempt_at"])<=t)
            if kind=="backup" and prev and (t-g.timestamp(prev["attempt_at"])).total_seconds()<BACKUP_INTERVAL:
                rows[kind]=prev
                continue
            attempt=stamp(t)
            try:
                x=reader(kind)
                require(g.project(kind,x)==x)
                age=(clock()-g.timestamp(x["captured_at"])).total_seconds()
                require(-30<=age<=g.TTL[kind])
                require(kind!="backup" or x["storage_state"]=="observed")
                rows[kind]={"attempt_at":attempt,"last_success_at":attempt,"outcome":"observed","snapshot":x}
            except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError,subprocess.SubprocessError):
                rows[kind]={"attempt_at":attempt,"last_success_at":prev["last_success_at"] if prev else None,"outcome":"failed","snapshot":None}
        state={"schema":1,"source":"local_automated_snapshot","captured_at":stamp(clock()),"sources":rows}
        write_state(root,state)
        return state
def status(state,t):
    result={}
    for kind in KINDS:
        v=state["sources"][kind] if state else None
        if v is None:result[kind]={"outcome":"missing","attempt_at":None,"last_success_at":None};continue
        outcome=v["outcome"]
        if outcome=="observed":
            age=(t-g.timestamp(v["snapshot"]["captured_at"])).total_seconds()
            if not -30<=age<=g.TTL[kind]:outcome="expired"
        result[kind]={"outcome":outcome,"attempt_at":v["attempt_at"],"last_success_at":v["last_success_at"]}
    return {"source":"local_automated_snapshot_status","sources":result,"live":False,"timer_verified":False}
def export(state,kind,t):
    require(state is not None and status(state,t)["sources"][kind]["outcome"]=="observed")
    return state["sources"][kind]["snapshot"]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("run","status","export-infrastructure","export-backup"))
    a=p.parse_args()
    if os.geteuid()!=0:p.error("Run collector as authorized root operator")
    os.umask(0o077)
    try:
        if a.command=="run":
            x=run(STORE);s=status(x,now())
            print(json.dumps(s,sort_keys=True))
            return 0 if all(v["outcome"]=="observed" for v in s["sources"].values()) else 2
        with lock(STORE):
            x=read_state(STORE)
            data=status(x,now()) if a.command=="status" else export(x,a.command.removeprefix("export-"),now())
            print(json.dumps(data,sort_keys=True,allow_nan=False));return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError,subprocess.SubprocessError):
        print("Operations collection blocked; inspect private state",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
