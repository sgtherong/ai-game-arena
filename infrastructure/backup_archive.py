#!/usr/bin/env python3
"""Local retention vault for manual archival and explicitly enabled scheduled slot preparation."""
import argparse,contextlib,datetime as dt,itertools,json,os,pathlib,shutil,stat,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import backup_recovery as b
import backup_schedule as schedule

DEFAULT_ARCHIVES=5
MAX_ARCHIVES=10
MAX_ARCHIVE_BYTES=MAX_ARCHIVES*b.MAX_SET
MIN_ACTIVE=2
DAILY, WEEKLY, MONTHLY = 7, 4, 3
RESERVE = 2 * 1024**3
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
def check_archive_limit(limit):
    require(type(limit) is int and limit in (DEFAULT_ARCHIVES,MAX_ARCHIVES))

def capacity(rows,archives,receipt,free,archive_limit=DEFAULT_ARCHIVES):
    check_archive_limit(archive_limit)
    keep=protected(rows,receipt)
    used=sum(v["bytes"] for v in archives)
    max_bytes=archive_limit*b.MAX_SET
    eligible=[v for v in rows if v["id"] not in keep and len(archives)<archive_limit and used+v["bytes"]<=max_bytes]
    if receipt and receipt["status"]=="running":eligible=[]
    return {"active_count":len(rows),"active_max":b.MAX_SETS,"remaining_slots":b.MAX_SETS-len(rows),
            "archive_count":len(archives),"archive_max":archive_limit,"archive_bytes":used,
            "archive_max_bytes":max_bytes,"protected_active":sum(v["id"] in keep for v in rows),
            "eligible_count":len(eligible),"disk_reserve_ok":free>=2*1024**3+b.MAX_SET,
            "archive_initialized":False,"offsite_verified":False,"automatic_deletion":False,
            "production_db_included":False,"local_consistency_only":True},eligible
def plan(root,private=False,archive_limit=DEFAULT_ARCHIVES):
    with inventory(root) as (active,vault,receipt,rows,archives):
        result,eligible=capacity(rows,archives,receipt,shutil.disk_usage(root).free,archive_limit)
        result["archive_initialized"]=vault.is_dir()
        if private:result["candidates"]=eligible
        return result

def timestamp(value):
    parsed = dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    require(schedule.stamp(parsed) == value)
    return parsed

def retention(rows, mandatory, now):
    local = now.astimezone(schedule.KST)
    day = local.date() - dt.timedelta(days=int(local.time() < dt.time(3, 30)))
    monday = day - dt.timedelta(days=day.weekday())
    month = day.year * 12 + day.month - 1
    dates = {r["id"]: timestamp(r["created_at"]).astimezone(schedule.KST).date() for r in rows}
    daily = [[name for name, date in dates.items() if date == day - dt.timedelta(days=i)]
             for i in range(DAILY)]
    weekly = [[name for name, date in dates.items() if (date - monday).days // 7 == -i]
              for i in range(WEEKLY)]
    monthly = [[name for name, date in dates.items() if date.year * 12 + date.month - 1 == month - i]
               for i in range(MONTHLY)]

    kept = set(mandatory)
    for bucket in daily:
        if bucket and kept.isdisjoint(bucket):
            kept.add(bucket[0])
    # At most four uncovered weeks. Choose weekly representatives
    # that also cover the most remaining months, with newest-first tie breaking.
    choices = itertools.product(*(bucket for bucket in weekly if bucket and kept.isdisjoint(bucket)))
    def months_covered(selected):
        covered = kept.union(selected)
        return sum(not covered.isdisjoint(bucket) for bucket in monthly)
    kept.update(max(choices, key=months_covered))
    for bucket in monthly:
        if bucket and kept.isdisjoint(bucket):
            kept.add(bucket[0])
    coverage = {label: sum(bool(bucket) for bucket in buckets)
                for label, buckets in (("daily", daily), ("weekly", weekly), ("monthly", monthly))}
    return kept, coverage

def rotation_evidence(path, rows, now):
    if path is None:
        return set(), {}
    b.directory(path.parent, True)
    file = path.lstat()
    require(stat.S_ISREG(file.st_mode) and not file.st_mode & 0o077)
    data = json.loads(b.read(path, 16384))
    require(set(data) == {"schema", "important", "independent_restores"} and type(data["schema"]) is int
            and data["schema"] == 1 and isinstance(data["important"], list)
            and isinstance(data["independent_restores"], list))
    important = set()
    restored = {}
    for entry in data["important"]:
        require(set(entry) == {"id", "sha256"} and entry["id"] not in important)
        require(entry["id"] in rows and entry["sha256"] == rows[entry["id"]]["sha256"])
        important.add(entry["id"])
    for entry in data["independent_restores"]:
        require(set(entry) == {"id", "sha256", "package_sha256", "verified_at", "independent_device_verified",
                               "restore"} and entry["id"] not in restored)
        row = rows.get(entry["id"])
        result = entry["restore"]
        require(row is not None and entry["sha256"] == row["sha256"] and b.HEX.fullmatch(entry["package_sha256"]))
        require(timestamp(row["created_at"]) <= timestamp(entry["verified_at"]) <= now)
        require(entry["independent_device_verified"] is True and result["source_host_required"] is False
                and all(result[k] is True for k in ("verified", "manifest_digest_match",
                         "encrypted_package_sha256_match", "isolated_copy_drill", "temporary_copy_removed")))
        restored[entry["id"]] = entry["verified_at"]
    return important, restored

def retention_context(rows, archives, receipt, now, evidence):
    require(now.utcoffset() is not None)
    ordered = sorted(rows + archives, key=lambda r: r["id"], reverse=True)
    by_id = {r["id"]: r for r in ordered}
    require(len(by_id) == len(ordered) and all(timestamp(r["created_at"]) <= now for r in ordered))
    active_by_id = {r["id"]: r for r in rows}
    if receipt:
        require(timestamp(receipt["attempt_at"]) <= now)
        for ref in (receipt["backup"], receipt["last_success"]):
            if ref:
                require(ref["id"] in active_by_id and active_by_id[ref["id"]]["sha256"] == ref["sha256"])
    important, restored = rotation_evidence(evidence, by_id, now)
    kept, coverage = retention(ordered, protected(rows, receipt) | important, now)
    return important, restored, kept, coverage

def rotation_plan(root, evidence=None, private=False, now=None, archive_limit=DEFAULT_ARCHIVES):
    with inventory(root) as (active, vault, receipt, rows, archives):
        now = schedule.now_utc() if now is None else now
        important, restored, kept, coverage = retention_context(rows, archives, receipt, now, evidence)
        space = shutil.disk_usage(active)
        state, eligible = capacity(rows, archives, receipt, space.free, archive_limit)
        active_bytes = sum(r["bytes"] for r in rows)
        require(active_bytes <= b.MAX_TOTAL and state["archive_bytes"] <= MAX_ARCHIVE_BYTES)
        initialized = vault.is_dir()
        require(not initialized or active.stat().st_dev == vault.stat().st_dev)
        running = bool(receipt and receipt["status"] == "running")
        next_ready = (state["disk_reserve_ok"] and not running and len(rows) < b.MAX_SETS
                      and active_bytes + b.MAX_SET <= b.MAX_TOTAL)
        move = next((r for r in eligible if r["id"] not in important), None)
        if next_ready or not initialized or not state["disk_reserve_ok"]:
            move = None
        review = [r for r in archives if not running and r["id"] not in kept and r["id"] in restored]
        dashboard = {"captured_at": schedule.stamp(now), "archive_count": len(archives), "archive_max": archive_limit,
                     "archive_bytes": state["archive_bytes"], **coverage, "next_backup_ready": next_ready,
                     "independent_verified_at": max(restored.values(), default=None), "physical_offsite_verified": False}
        result = {"dashboard": dashboard, "active_count": len(rows), "active_bytes": active_bytes,
                  "active_max": b.MAX_SETS, "archive_max": archive_limit,
                  "active_max_bytes": b.MAX_TOTAL, "archive_max_bytes": state["archive_max_bytes"],
                  "policy_base_peak_sets": DAILY + WEEKLY - 1 + MONTHLY - 1,
                  "usable_slots_before_backup": b.MAX_SETS + archive_limit - 1,
                  "kept_count": len(kept), "important_count": len(important),
                  "archive_move_available": move is not None, "delete_review_count": len(review),
                  "disk_free_bytes": space.free, "disk_reserve_ok": space.free >= RESERVE,
                  "disk_usage_level": "high" if (space.total - space.free) * 100 >= space.total * 85
                  else "warning" if (space.total - space.free) * 100 >= space.total * 70 else "normal",
                  "running": running, "automatic_deletion": False, "production_db_included": False}
        if private:
            result.update(keep=sorted(kept), archive_move=move, delete_review=review)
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

def move_set(active, vault, row):
    name, expected = row["id"], row["sha256"]
    src, dst = active/name, vault/name
    require(not dst.exists() and not dst.is_symlink())
    require(src.stat().st_dev == vault.stat().st_dev)
    b.verify_set(src, expected)
    # An interrupted move leaves the set at one location on the same filesystem.
    src.rename(dst)
    b.sync_dir(vault)
    b.sync_dir(active)
    b.verify_set(dst, expected)
    require(not src.exists() and not src.is_symlink())

def reserve_scheduled_slot(root, receipt, now, evidence, archive_limit=DEFAULT_ARCHIVES):
    """Called on quota failure with the scheduler's control and active locks already held."""
    active, vault = root/"backups", root/"backup-archive"
    if (not receipt or receipt["status"] == "running" or not vault.is_dir()
            or not evidence.is_file() or shutil.disk_usage(active).free < RESERVE + 2*b.MAX_SET):
        raise b.BackupQuotaError("No approved scheduled slot can be reserved")
    b.directory(vault, True)
    with b.locked(vault/".lock", True):
        rows = enumerate_sets(active, b.MAX_SETS)
        archives = enumerate_sets(vault, MAX_ARCHIVES)
        _, restored, kept, _ = retention_context(rows, archives, receipt, now, evidence)
        _, eligible = capacity(rows, archives, receipt, shutil.disk_usage(active).free, archive_limit)
        selected = next((row for row in eligible if row["id"] not in kept and row["id"] not in restored), None)
        if selected is None:
            raise b.BackupQuotaError("No unprotected archive candidate")
        move_set(active, vault, selected)

def archive(root,name,expected,archive_limit=DEFAULT_ARCHIVES):
    require(b.NAME.fullmatch(name) is not None and b.HEX.fullmatch(expected) is not None)
    with inventory(root,True) as (active,vault,receipt,rows,archives):
        state,eligible=capacity(rows,archives,receipt,shutil.disk_usage(root).free,archive_limit)
        require(state["disk_reserve_ok"])
        selected=next((v for v in eligible if v["id"]==name),None)
        require(selected is not None and selected["sha256"]==expected)
        move_set(active,vault,selected)
        return {"archived":True,"active_count":len(rows)-1,"archive_count":len(archives)+1,
                "manifest_digest_match":True,"automatic_deletion":False,"offsite_verified":False,
                "production_db_included":False,"service_activation":False}
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="command",required=True)
    summary=subs.add_parser("plan")
    candidates=subs.add_parser("private-candidates")
    subs.add_parser("initialize")
    rotation = subs.add_parser("rotation-plan", help="Read-only calendar retention and deletion review")
    rotation.add_argument("--evidence", type=pathlib.Path)
    view = rotation.add_mutually_exclusive_group()
    view.add_argument("--private", action="store_true")
    view.add_argument("--dashboard-summary", action="store_true")
    a=subs.add_parser("archive")
    a.add_argument("--backup",required=True);a.add_argument("--manifest-sha256",required=True)
    a.add_argument("--confirm-local-archive",action="store_true",required=True)
    for parser in (summary,candidates,rotation,a):
        parser.add_argument("--archive-limit",type=int,choices=(DEFAULT_ARCHIVES,MAX_ARCHIVES),default=DEFAULT_ARCHIVES)
    args=p.parse_args()
    if os.geteuid()!=0:p.error("Authorized root operator required")
    try:
        if args.command=="initialize":
            initialize(b.ROOT);x={"archive_initialized":True}
        elif args.command=="archive":
            x=archive(b.ROOT,args.backup,args.manifest_sha256,args.archive_limit)
        elif args.command == "rotation-plan":
            x = rotation_plan(b.ROOT, args.evidence, args.private, archive_limit=args.archive_limit)
            if args.dashboard_summary:
                x = x["dashboard"]
        else:x=plan(b.ROOT,args.command=="private-candidates",args.archive_limit)
        print(json.dumps(x,sort_keys=True,indent=2));return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,b.sqlite3.Error):
        print("Archive operation blocked or incomplete; inspect private inventory before retry",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
