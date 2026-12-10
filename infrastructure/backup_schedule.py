#!/usr/bin/env python3
"""Daily private backup candidate. No timer installation, automatic deletion or network."""
import argparse,datetime,os,pathlib,sys,tempfile,json,stat
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import backup_recovery as b
from zoneinfo import ZoneInfo
ROOT=b.ROOT
KST=ZoneInfo("Asia/Seoul")
def now_utc():return datetime.datetime.now(datetime.timezone.utc)
def stamp(t):return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def day(t):return t.astimezone(KST).date().isoformat()
def read_state(control):
    p=control/"state.json"
    if not p.exists() and not p.is_symlink():return None
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_mode&0o077:raise ValueError("Unsafe state")
    x=json.loads(b.read(p,16384))
    if not isinstance(x,dict) or set(x)!={"schema","attempt_day","attempt_at","status","backup","last_success"} or x["schema"]!=1 or x["status"] not in ("running","verified","quota_blocked","failed"):raise ValueError("Invalid schedule state")
    d=datetime.date.fromisoformat(x["attempt_day"])
    if d.isoformat()!=x["attempt_day"]:raise ValueError("Invalid attempt day")
    t=datetime.datetime.strptime(x["attempt_at"],"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    if day(t)!=x["attempt_day"]:raise ValueError("Invalid attempt timestamp")
    def valid_ref(v):
        return isinstance(v,dict) and set(v)=={"id","sha256"} and isinstance(v["id"],str) and b.NAME.fullmatch(v["id"]) and isinstance(v["sha256"],str) and b.HEX.fullmatch(v["sha256"])
    if x["backup"] is not None and not valid_ref(x["backup"]):raise ValueError("Invalid backup reference")
    if x["last_success"] is not None and not valid_ref(x["last_success"]):raise ValueError("Invalid successful reference")
    if x["status"]=="verified" and (x["backup"] is None or x["backup"]!=x["last_success"]):raise ValueError("Invalid verification state")
    return x
def save(control,state):
    fd,name=tempfile.mkstemp(prefix=".state-",dir=control)
    p=pathlib.Path(name)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(b.canonical(state));f.flush();os.fsync(f.fileno())
        p.replace(control/"state.json");b.sync_dir(control)
    finally:
        if p.exists():p.unlink()
def run(root,now=None,slot_evidence=None,slot_archive_limit=None):
    t=now_utc() if now is None else now
    if t.tzinfo is None:raise ValueError("Timezone required")
    d=day(t);control=root/"backup-control"
    if slot_evidence is None and slot_archive_limit is not None:
        raise ValueError("Scheduled archival requires explicit protection evidence")
    b.directory(root,True);b.directory(control,True)
    with b.locked(control/".lock",True,True):
        old=read_state(control)
        if old and old["attempt_day"]>d:raise ValueError("Schedule clock regression")
        if old and old["attempt_day"]==d:
            # Preserve failed/running state; do not burn quota on an automatic retry.
            return {"outcome":"already_attempted","state":old}
        state={"schema":1,"attempt_day":d,"attempt_at":stamp(t),"status":"running","backup":None,"last_success":old["last_success"] if old else None}
        save(control,state)
        try:
            if slot_evidence is None:
                x=b.create(root)
            else:
                # Deferred import keeps the ordinary scheduler independent of the archive tool.
                import backup_archive as archive
                limit = archive.DEFAULT_ARCHIVES if slot_archive_limit is None else slot_archive_limit
                archive.check_archive_limit(limit)
                x=b.create(root,prepare_slot=lambda:archive.reserve_scheduled_slot(root,old,t,slot_evidence,limit))
            if x.get("verified") is not True or x.get("production_db_included") is not False:raise ValueError("Unexpected backup result")
            ref={"id":x["backup"],"sha256":x["manifest_sha256"]}
            if not b.NAME.fullmatch(ref["id"]) or not b.HEX.fullmatch(ref["sha256"]):raise ValueError("Invalid created reference")
            state["backup"]=ref
            # Save receipt before drill so failed drill does not hide a created backup.
            save(control,state)
            dresult=b.drill(root,ref["id"],ref["sha256"])
            if dresult.get("verified") is not True or dresult.get("temporary_copy_removed") is not True or dresult.get("service_activation") is not False:raise ValueError("Recovery drill failed")
            state.update(status="verified",last_success=ref)
        except b.BackupQuotaError:
            state["status"]="quota_blocked"
        except (OSError,ValueError,TypeError,KeyError,AttributeError,b.sqlite3.Error):
            state["status"]="failed"
        save(control,state)
        return {"outcome":state["status"],"state":state}
def status(root):
    b.directory(root,True);control=root/"backup-control";b.directory(control,True)
    return {"state":read_state(control),"external_anchor_verified":False,"production_db_included":False,"schedule_enabled_verified":False}
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=["run","status"])
    p.add_argument("--slot-evidence",type=pathlib.Path,help="Opt in to moving at most one unprotected set when full")
    p.add_argument("--slot-archive-limit",type=int,help="Approved archive write limit for opted-in runs")
    a=p.parse_args()
    if a.command!="run" and (a.slot_evidence is not None or a.slot_archive_limit is not None):
        p.error("Scheduled slot options apply only to run")
    try:
        x=run(ROOT,slot_evidence=a.slot_evidence,slot_archive_limit=a.slot_archive_limit) if a.command=="run" else status(ROOT)
        # No raw errors, paths, payloads or digest in the journal. Status command
        # is private operator output and may show local receipt identifiers.
        if a.command=="run":
            s=x["state"];print(json.dumps({"outcome":x["outcome"],"attempt_day":s["attempt_day"],"status":s["status"]}))
            return 0 if s["status"]=="verified" else 2
        print(json.dumps(x,sort_keys=True,indent=2));return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        print("Backup schedule blocked; inspect private state",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
