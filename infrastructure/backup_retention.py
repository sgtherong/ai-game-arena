#!/usr/bin/env python3
"""Operator-approved local archival, not deletion or independent backup."""
import argparse, contextlib, json, os, pathlib, shutil, sys
HERE=pathlib.Path(__file__).resolve().parent
INSTALLED=pathlib.Path("/var/lib/ai-gamenovent/source-v123-scheduler/infrastructure")
sys.path.insert(0,str(HERE if (HERE/"backup_recovery.py").is_file() else INSTALLED))
import backup_recovery as b
import backup_schedule as s
import backup_archive as a

KEEP=3
ARCHIVE_MAX_SETS=a.MAX_ARCHIVES
DEFAULT_ARCHIVE_LIMIT=getattr(a,"DEFAULT_ARCHIVES",ARCHIVE_MAX_SETS)
ERRORS=(OSError,ValueError,TypeError,KeyError,AttributeError,b.sqlite3.Error)

def rows(path,active=False):
    b.directory(path,True)
    out=[]
    for p in sorted(path.iterdir()):
        if p.name==".lock":
            st=b.snapshot.secure_stat(p,os.geteuid())
            if st.st_mode & 0o077 or st.st_size!=0:
                raise ValueError("Unsafe backup lock")
            continue
        if not b.NAME.fullmatch(p.name):
            raise ValueError("Unexpected backup entry")
        if len(out)>=(b.MAX_SETS if active else ARCHIVE_MAX_SETS):
            raise ValueError("Inventory limit")
        b.directory(p,True)
        sha=b.digest(b.read(p/"backup-manifest.json",65536))
        r=b.verify_set(p,sha)
        out.append({"id":p.name,"sha256":sha,"bytes":r["bytes"]})
    return out

def plan_locked(root,archive_limit=DEFAULT_ARCHIVE_LIMIT):
    if type(archive_limit) is not int or archive_limit not in (DEFAULT_ARCHIVE_LIMIT,ARCHIVE_MAX_SETS):
        raise ValueError("Unsupported archive limit")
    store=root/"backups";archive=root/"backup-archive";control=root/"backup-control"
    active=rows(store,True)
    saved=rows(archive) if archive.exists() or archive.is_symlink() else []
    if {r["id"] for r in active}&{r["id"] for r in saved}:
        raise ValueError("Duplicate backup ID")
    if archive.exists() and archive.stat().st_dev!=store.stat().st_dev:
        raise ValueError("Same filesystem required")
    state=s.read_state(control)
    if state and state["status"]=="running":
        raise ValueError("Unresolved running backup")
    refs=[state[k] for k in ("backup","last_success") if state and state[k]]
    by_id={r["id"]:r for r in active}
    for ref in refs:
        if ref["id"] not in by_id or by_id[ref["id"]]["sha256"]!=ref["sha256"]:
            raise ValueError("Protected receipt missing or mismatched")
    protected={r["id"] for r in active[-KEEP:]}|{r["id"] for r in refs}
    moves=[r for r in active if r["id"] not in protected]
    if len(saved)+len(moves)>archive_limit or sum(r["bytes"] for r in saved+moves)>archive_limit*b.MAX_SET:
        raise ValueError("Archive capacity reached; independent backup required")
    free=shutil.disk_usage(store).free
    if free<2*1024**3+2*b.MAX_SET:
        raise ValueError("Insufficient backup and drill reserve")
    payload={"active":active,"archive":saved,"protected":sorted(protected),"move":moves,
             "active_after":len(active)-len(moves),"archive_after":len(saved)+len(moves),"archive_limit":archive_limit,
             "external_anchor_verified":False,"production_db_included":False}
    payload["approval_sha256"]=b.digest(b.canonical(payload))
    return payload

def run(root,approval=None,archive_limit=DEFAULT_ARCHIVE_LIMIT):
    b.directory(root,True)
    store=root/"backups";archive=root/"backup-archive";control=root/"backup-control"
    b.directory(store,True);b.directory(control,True)
    # Same lock order as scheduled creation. No scheduler or service changes.
    with b.locked(control/".lock",True),b.locked(store/".lock",True),contextlib.ExitStack() as locks:
        if archive.exists() or archive.is_symlink():
            b.directory(archive,True)
            locks.enter_context(b.locked(archive/".lock",True))
        p=plan_locked(root,archive_limit)
        if approval is None:
            return {"outcome":"plan",**p}
        if not b.HEX.fullmatch(approval) or approval!=p["approval_sha256"]:
            raise ValueError("Plan changed or approval invalid")
        if not p["move"]:
            return {"outcome":"no_change",**p}
        if not archive.exists():
            archive.mkdir(mode=0o700);b.sync_dir(root)
            locks.enter_context(b.locked(archive/".lock",True,True))
            b.sync_dir(archive)
        b.directory(archive,True)
        if archive.stat().st_dev!=store.stat().st_dev:
            raise ValueError("Same filesystem required")
        moved=[]
        for r in p["move"]:
            src=store/r["id"];dst=archive/r["id"]
            if dst.exists() or dst.is_symlink():
                raise ValueError("Archive collision")
            b.verify_set(src,r["sha256"])
            src.rename(dst)
            b.sync_dir(archive);b.sync_dir(store)
            b.verify_set(dst,r["sha256"])
            moved.append(r["id"])
        return {"outcome":"archived","moved":moved,**plan_locked(root,archive_limit)}

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",metavar="APPROVAL_SHA256")
    p.add_argument("--archive-limit",type=int,choices=sorted({DEFAULT_ARCHIVE_LIMIT,ARCHIVE_MAX_SETS}),default=DEFAULT_ARCHIVE_LIMIT)
    a=p.parse_args()
    try:
        print(json.dumps(run(b.ROOT,a.apply,a.archive_limit),indent=2,sort_keys=True))
        return 0
    except ERRORS:
        print("Retention blocked; inspect private inventory; no backup deletion performed",file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())
