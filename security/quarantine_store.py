#!/usr/bin/env python3
"""Bounded local quarantine ledger, not an authenticated service or publication gate."""
import argparse, contextlib, hashlib, json, os, pathlib, re, sqlite3, stat, sys, time, uuid
from malware_gate import evaluate, IMAGE
from zip_gate import MAX
MAX_BYTES=64*1024*1024
MAX_CASES=1000
TTL=7*86400
REVIEW_WINDOW=24*3600
LABEL=re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")
ID=re.compile(r"[a-f0-9]{32}\Z")
SCHEMA="""
create table if not exists cases(
 id text primary key, sha text not null, bytes integer not null, payload blob,
 operator text not null, created integer not null, expires integer not null,
 image text not null, status text not null, state text not null,
 scanned integer, report text, reviewer text, reviewed integer, reason text
);
create table if not exists events(
 seq integer primary key, case_id text not null references cases(id),
 at integer not null, actor text not null, event text not null
);
"""
def open_store(root):
    root=pathlib.Path(root)
    if not root.is_absolute() or ".." in root.parts:raise ValueError("Absolute private directory required")
    for p in [root,*root.parents]:
        s=p.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid not in (0,os.geteuid()) or s.st_mode&0o022:
            raise ValueError("Unsafe quarantine path")
    s=root.lstat()
    if s.st_uid!=os.geteuid() or s.st_mode&0o077:raise ValueError("Owner-only directory required")
    path=root/"quarantine.sqlite3"
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);os.close(fd)
    except FileExistsError:pass
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077 or s.st_nlink!=1:raise ValueError("Unsafe database file")
    # Reject unexpected files rather than opening a planted SQLite sidecar.
    for p in root.iterdir():
        if p.name not in ("quarantine.sqlite3","quarantine.sqlite3-journal"):raise ValueError("Dedicated store directory required")
        s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077 or s.st_nlink!=1:raise ValueError("Unsafe store entry")
    db=sqlite3.connect(path,timeout=15,isolation_level=None)
    db.row_factory=sqlite3.Row
    db.execute("pragma foreign_keys=on")
    db.execute("pragma journal_mode=DELETE")
    db.execute("pragma synchronous=FULL")
    db.execute("pragma secure_delete=on")
    db.executescript(SCHEMA)
    return db
@contextlib.contextmanager
def tx(db):
    db.execute("begin immediate")
    try:
        yield
        db.execute("commit")
    except BaseException:
        db.execute("rollback")
        raise
def actor(value):
    if not LABEL.fullmatch(value):raise ValueError("Invalid operator label")
    return value
def audit(db,cid,who,event,now):
    db.execute("insert into events(case_id,at,actor,event) values(?,?,?,?)",(cid,now,who,event))
def row(db,cid):
    if not ID.fullmatch(cid):raise ValueError("Invalid case id")
    r=db.execute("select * from cases where id=?",(cid,)).fetchone()
    if r is None:raise ValueError("Case not found")
    return r
def public(r):
    return {k:r[k] for k in ("id","sha","bytes","operator","created","expires","image","status","state","scanned","reviewer","reviewed","reason")}|{"payload_retained":r["payload"] is not None,"publish_allowed":False}
def submit(db,data,image,operator,now=None,max_bytes=MAX_BYTES,max_cases=MAX_CASES,scanner=evaluate):
    real_clock=now is None
    now=int(time.time()) if real_clock else now
    actor(operator)
    if not IMAGE.fullmatch(image):raise ValueError("Digest-pinned official ClamAV required")
    if not 1<=len(data)<=MAX:raise ValueError("Invalid package size")
    cid=uuid.uuid4().hex;sha=hashlib.sha256(data).hexdigest()
    with tx(db):
        count,total=db.execute("select count(*),coalesce(sum(length(payload)),0) from cases").fetchone()
        if count>=max_cases or total+len(data)>max_bytes:raise ValueError("Quarantine quota exceeded")
        db.execute("insert into cases(id,sha,bytes,payload,operator,created,expires,image,status,state) values(?,?,?,?,?,?,?,?,?,?)",(cid,sha,len(data),data,operator,now,now+TTL,image,"pending","quarantined"))
        audit(db,cid,operator,"submitted",now)
    # Pending receipt survives interruption; no approval path from pending.
    try:
        result=scanner(data,image)
        status=result.get("status")
        scan=result.get("scanner") or {}
        valid=(result.get("sha256")==sha and result.get("publish_allowed") is False and status in ("no_detection","detected","structure_rejected","scan_error"))
        if status=="no_detection":
            valid=valid and result.get("structure")=="structure_pass" and scan.get("image")==image and scan.get("status")=="no_detection" and scan.get("exit_code")==0 and isinstance(scan.get("engine"),str) and bool(scan["engine"])
        if not valid:status="scan_error";result={}
    except Exception:
        status="scan_error";result={}
    # Store bounded, whitelisted metadata rather than free-form scanner output.
    scan=result.get("scanner") or {}
    report=json.dumps({"sha256":sha,"status":status,"image":image,"engine":str(scan.get("engine") or "")[:80],"exit_code":scan.get("exit_code") if type(scan.get("exit_code")) is int else None})
    finished=int(time.time()) if real_clock else now
    # Caller-supplied timestamps are only for deterministic unit tests; CLI never supplies them.
    with tx(db):
        r=row(db,cid)
        if r["status"]=="pending" and r["payload"] is not None:
            db.execute("update cases set status=?,state=?,scanned=?,report=? where id=?",(status,"awaiting_security_review" if status=="no_detection" else "quarantined",finished,report,cid))
            audit(db,cid,operator,"scan_"+status,finished)
        return public(row(db,cid))
def review(db,cid,reviewer,choice,reason,now=None):
    now=int(time.time()) if now is None else now
    actor(reviewer)
    if choice not in ("accept","reject") or not 1<=len(reason.strip())<=240:raise ValueError("Decision and reason required")
    with tx(db):
        r=row(db,cid)
        if r["operator"]==reviewer:raise ValueError("Reviewer label must differ")
        if r["reviewer"] is not None or r["state"] not in ("quarantined","awaiting_security_review") or r["payload"] is None or now>=r["expires"]:raise ValueError("Case not reviewable")
        if choice=="accept":
            if r["status"]!="no_detection" or r["state"]!="awaiting_security_review" or r["scanned"] is None or not 0<=now-r["scanned"]<=REVIEW_WINDOW:raise ValueError("Fresh no-detection receipt required")
            if hashlib.sha256(r["payload"]).hexdigest()!=r["sha"]:raise ValueError("Package hash mismatch")
            report=json.loads(r["report"])
            if report["sha256"]!=r["sha"] or report["image"]!=r["image"] or report["status"]!="no_detection" or report["exit_code"]!=0 or not report["engine"]:raise ValueError("Invalid receipt")
        state="review_recorded" if choice=="accept" else "review_rejected"
        db.execute("update cases set state=?,reviewer=?,reviewed=?,reason=? where id=?",(state,reviewer,now,reason.strip(),cid))
        audit(db,cid,reviewer,state,now)
        return public(row(db,cid))
def purge(db,operator,now=None):
    now=int(time.time()) if now is None else now
    actor(operator)
    with tx(db):
        ids=[x[0] for x in db.execute("select id from cases where payload is not null and expires<=?",(now,))]
        for cid in ids:
            db.execute("update cases set payload=null,state='expired' where id=?",(cid,))
            audit(db,cid,operator,"payload_expired",now)
    return {"expired_payloads":len(ids),"publish_allowed":False}
def summary(db):
    count,total=db.execute("select count(*),coalesce(sum(length(payload)),0) from cases").fetchone()
    return {"cases":count,"payload_bytes":total,"case_limit":MAX_CASES,"payload_limit":MAX_BYTES,"publish_allowed":False}
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument("--store",required=True,type=pathlib.Path)
    s=p.add_subparsers(dest="command",required=True)
    a=s.add_parser("submit");a.add_argument("package",type=pathlib.Path);a.add_argument("--image",required=True);a.add_argument("--operator",required=True)
    a=s.add_parser("review");a.add_argument("case");a.add_argument("--reviewer",required=True);a.add_argument("--decision",choices=["accept","reject"],required=True);a.add_argument("--reason",required=True)
    a=s.add_parser("purge");a.add_argument("--operator",required=True)
    a=s.add_parser("show");a.add_argument("case")
    s.add_parser("status")
    a=p.parse_args()
    try:
        with contextlib.closing(open_store(a.store)) as db:
            if a.command=="submit":
                with a.package.open("rb") as f:data=f.read(MAX+1)
                result=submit(db,data,a.image,a.operator)
            elif a.command=="review":result=review(db,a.case,a.reviewer,a.decision,a.reason)
            elif a.command=="purge":result=purge(db,a.operator)
            elif a.command=="show":
                result=public(row(db,a.case))
                result["events"]=[dict(x) for x in db.execute("select at,actor,event from events where case_id=? order by seq",(a.case,))]
            else:result=summary(db)
        print(json.dumps(result,sort_keys=True))
        return 0 if a.command!="submit" or result["status"]=="no_detection" else 1
    except (OSError,ValueError,sqlite3.Error) as e:
        print(json.dumps({"status":"blocked","reason":str(e)[:160],"publish_allowed":False}),file=sys.stderr)
        return 2
if __name__=="__main__":sys.exit(main())
