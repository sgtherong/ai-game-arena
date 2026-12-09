#!/usr/bin/env python3
"""Export a private, offline audit summary from an operator-created SQLite backup.
No collection daemon, network, publication authority or changes to source files."""
import argparse,contextlib,datetime,json,os,pathlib,sqlite3,stat,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from security_audit import TYPES,MAX_EVENTS,SHA,verify
MAX_DB=32*1024*1024
LEVELS=("info","warning","high","critical")
def private_bytes(path,limit):
    path=pathlib.Path(path)
    if not path.is_absolute() or ".." in path.parts:raise ValueError("Absolute trusted path required")
    for p in path.parents:
        s=p.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid not in (0,os.geteuid()) or s.st_mode&0o022:raise ValueError("Untrusted parent")
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077 or s.st_nlink!=1 or s.st_size>limit:raise ValueError("Private regular file required")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        t=os.fstat(f.fileno())
        if (t.st_dev,t.st_ino)!=(s.st_dev,s.st_ino) or not stat.S_ISREG(t.st_mode):raise ValueError("File changed")
        b=f.read(limit+1)
    if len(b)>limit:raise ValueError("Input limit exceeded")
    return b
def summary(db,key,anchor=None,now=None):
    if type(key) is not bytes or len(key)!=32:raise ValueError("32-byte audit key required")
    now=int(datetime.datetime.now(datetime.timezone.utc).timestamp()) if now is None else now
    if type(now) is not int or not 0<=now<=4102444800:raise ValueError("Invalid export time")
    if anchor is not None and (not isinstance(anchor,dict) or type(anchor.get("seq")) is not int or anchor["seq"]<1):raise ValueError("Nonempty external checkpoint required")
    # Consistent read transaction; strict bounded ledger and body shape before HMAC verification.
    db.execute("begin")
    try:
        count,maxbody=db.execute("select count(*),coalesce(max(length(body)),0) from security_audit121").fetchone()
        if count>MAX_EVENTS or maxbody>2048:raise ValueError("Ledger exceeds limits")
        cp=verify(db,key,anchor)
        counts=dict.fromkeys(LEVELS,0);sources={};alerts=[]
        for (raw,) in db.execute("select body from security_audit121 order by seq"):
            x=json.loads(raw)
            if set(x)!={"id","source","event","at","actor_ref","subject_ref","package_ref","severity"}:raise ValueError("Unexpected ledger fields")
            if x["source"] not in TYPES or x["event"] not in TYPES[x["source"]] or x["severity"]!=TYPES[x["source"]][x["event"]] or type(x["at"]) is not int or not 0<=x["at"]<=4102444800:raise ValueError("Invalid ledger event")
            for k in ("id","subject_ref","actor_ref","package_ref"):
                v=x[k]
                if v is None and k in ("actor_ref","package_ref"):continue
                if not isinstance(v,str) or not SHA.fullmatch(v):raise ValueError("Invalid reference")
            counts[x["severity"]]+=1;sources[x["source"]]=sources.get(x["source"],0)+1
            if x["severity"] in ("high","critical"):
                alerts.append({k:x[k] for k in ("source","event","severity","at","subject_ref","package_ref")})
        result={"schema":1,"source":"offline_audit_summary","captured_at":datetime.datetime.fromtimestamp(now,datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),"verification":"external_checkpoint_prefix_match" if anchor else "local_chain_only","checkpoint_seq":anchor["seq"] if anchor else None,"event_count":cp["seq"],"counts":counts,"sources":sources,"recent_alerts":alerts[-20:],"source_completeness":False,"publication_authority":False}
        db.execute("rollback");return result
    except BaseException:
        db.execute("rollback");raise
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backup",required=True,type=pathlib.Path,help="Private, closed standalone SQLite backup (not live DB)")
    p.add_argument("--key-file",required=True,type=pathlib.Path,help="Private raw 32-byte key")
    p.add_argument("--checkpoint",type=pathlib.Path,help="Independently retained trusted JSON checkpoint")
    a=p.parse_args()
    try:
        if any(pathlib.Path(str(a.backup)+suffix).exists() or pathlib.Path(str(a.backup)+suffix).is_symlink() for suffix in ("-wal","-shm","-journal")):raise ValueError("Standalone backup required")
        data=private_bytes(a.backup,MAX_DB);key=private_bytes(a.key_file,32)
        if not data.startswith(b"SQLite format 3\0") or data[18:20]!=b"\x01\x01":raise ValueError("Rollback-mode SQLite backup required")
        anchor=json.loads(private_bytes(a.checkpoint,1024)) if a.checkpoint else None
        with contextlib.closing(sqlite3.connect(":memory:",isolation_level=None)) as db:
            db.deserialize(data);db.execute("pragma trusted_schema=off");db.execute("pragma query_only=on")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,1024*1024)
            if db.execute("select type from sqlite_schema where name='security_audit121'").fetchone()!=("table",):raise ValueError("Audit table missing")
            result=summary(db,key,anchor)
        print(json.dumps(result,sort_keys=True,indent=2));return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):
        print("Audit summary unavailable: invalid, unreadable or unverified evidence",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
