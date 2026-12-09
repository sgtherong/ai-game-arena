#!/usr/bin/env python3
"""Manual local retention vault. Never deletes, overwrites, restores or auto-archives a backup."""
import argparse,contextlib,datetime as dt,json,os,pathlib,shutil,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import backup_recovery as b
import backup_schedule as schedule

MAX_ARCHIVES=5
MAX_ARCHIVE_BYTES=MAX_ARCHIVES*b.MAX_SET
MIN_ACTIVE=2
def require(v):
    if not v:raise ValueError("Archive safety gate blocked")
def enumerate_sets(store,limit):
    b.directory(store,True)
    rows=[]
    for p in store.iterdir():
        if p.name==".lock":continue
        require(b.NAME.fullmatch(p.name) is not None and len(rows)<limit)
        b.directory(p,True)
        raw=b.read(p/"backup-manifest.json",65536)
        sha=b.digest(raw)
        b.verify_set(p,sha)
        m=json.loads(raw)
        at=dt.datetime.strptime(m["created_at"],"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        require(p.name.startswith("backup-"+at.strftime("%Y%m%dT%H%M%SZ")+"-"))
        _,size=b.inventory(p)
        rows.append({"id":p.name,"sha256":sha,"bytes":size,"created_at":m["created_at"]})
    return sorted(rows,key=lambda v:v["id"])
@contextlib.contextmanager
def inventory(root,exclusive=False):
    b.directory(root,True)
    active=root/"backups";control=root/"backup-control";vault=root/"backup-archive"
    b.directory(active,True);b.directory(control,True)
    # Match scheduler lock order: control then active, then the private archive.
    with b.locked(control/".lock",exclusive):
        receipt=schedule.read_state(control)
        with b.locked(active/".lock",exclusive):
            if vault.exists() or vault.is_symlink():
                b.directory(vault,True)
                with b.locked(vault/".lock",exclusive):
                    yield active,vault,receipt,enumerate_sets(active,b.MAX_SETS),enumerate_sets(vault,MAX_ARCHIVES)
            else:
                require(not exclusive)
                yield active,vault,receipt,enumerate_sets(active,b.MAX_SETS),[]
def protected(rows,receipt):
    ids={r["id"] for r in rows[-MIN_ACTIVE:]}
    if receipt:
        for k in ("backup","last_success"):
            if receipt[k]:ids.add(receipt[k]["id"])
    return ids
def capacity(rows,archives,receipt,free):
    keep=protected(rows,receipt)
    used=sum(v["bytes"] for v in archives)
    eligible=[v for v in rows if v["id"] not in keep and len(archives)<MAX_ARCHIVES and used+v["bytes"]<=MAX_ARCHIVE_BYTES]
    if receipt and receipt["status"]=="running":eligible=[]
    return {"active_count":len(rows),"active_max":b.MAX_SETS,"remaining_slots":b.MAX_SETS-len(rows),
            "archive_count":len(archives),"archive_max":MAX_ARCHIVES,"archive_bytes":used,
            "archive_max_bytes":MAX_ARCHIVE_BYTES,"protected_active":sum(v["id"] in keep for v in rows),
            "eligible_count":len(eligible),"disk_reserve_ok":free>=2*1024**3+b.MAX_SET,
            "archive_initialized":False,"offsite_verified":False,"automatic_deletion":False,
            "production_db_included":False,"local_consistency_only":True},eligible
def plan(root,private=False):
    with inventory(root) as (active,vault,receipt,rows,archives):
        result,eligible=capacity(rows,archives,receipt,shutil.disk_usage(root).free)
        result["archive_initialized"]=vault.is_dir()
        if private:result["candidates"]=eligible
        return result
def initialize(root):
    b.directory(root,True)
    vault=root/"backup-archive"
    if not vault.exists() and not vault.is_symlink():
        vault.mkdir(mode=0o700)
        b.sync_dir(root)
    b.directory(vault,True)
    with b.locked(vault/".lock",True,True):
        enumerate_sets(vault,MAX_ARCHIVES)
def archive(root,name,expected):
    require(b.NAME.fullmatch(name) is not None and b.HEX.fullmatch(expected) is not None)
    with inventory(root,True) as (active,vault,receipt,rows,archives):
        state,eligible=capacity(rows,archives,receipt,shutil.disk_usage(root).free)
        require(state["disk_reserve_ok"])
        selected=next((v for v in eligible if v["id"]==name),None)
        require(selected is not None and selected["sha256"]==expected)
        src=active/name;dst=vault/name
        require(not dst.exists() and not dst.is_symlink())
        require(src.stat().st_dev==vault.stat().st_dev)
        b.verify_set(src,expected)
        # Same filesystem atomic move preserves every byte; no copy/delete fallback.
        src.rename(dst)
        b.sync_dir(vault);b.sync_dir(active)
        # Failure after rename is reported, not hidden; data remains in vault.
        b.verify_set(dst,expected)
        require(not src.exists() and not src.is_symlink())
        return {"archived":True,"active_count":len(rows)-1,"archive_count":len(archives)+1,
                "manifest_digest_match":True,"automatic_deletion":False,"offsite_verified":False,
                "production_db_included":False,"service_activation":False}
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="command",required=True)
    subs.add_parser("plan")
    subs.add_parser("private-candidates")
    subs.add_parser("initialize")
    a=subs.add_parser("archive")
    a.add_argument("--backup",required=True);a.add_argument("--manifest-sha256",required=True)
    a.add_argument("--confirm-local-archive",action="store_true",required=True)
    args=p.parse_args()
    if os.geteuid()!=0:p.error("Authorized root operator required")
    try:
        if args.command=="initialize":
            initialize(b.ROOT);x={"archive_initialized":True}
        elif args.command=="archive":
            x=archive(b.ROOT,args.backup,args.manifest_sha256)
        else:x=plan(b.ROOT,args.command=="private-candidates")
        print(json.dumps(x,sort_keys=True,indent=2));return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,b.sqlite3.Error):
        print("Archive operation blocked or incomplete; inspect private inventory before retry",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
