#!/usr/bin/env python3
"""Read-only private backup inventory; no timer installation, restore or service changes."""
import argparse,datetime,json,os,pathlib,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import backup_recovery as b
import backup_schedule as s
ERRORS=(OSError,ValueError,TypeError,KeyError,AttributeError,b.sqlite3.Error)
def summary(root,anchor=None):
    if anchor is not None and (not b.NAME.fullmatch(anchor[0]) or not b.HEX.fullmatch(anchor[1])):raise ValueError("Invalid supplied reference")
    result={"schema":1,"source":"local_backup_summary","captured_at":s.stamp(s.now_utc()),"storage_state":"unavailable","max_sets":b.MAX_SETS,"max_bytes":b.MAX_TOTAL,"sets":[],"total_bytes":None,"schedule":None,"schedule_enabled_verified":False,"production_db_included":False,"offsite_verified":False}
    try:
        b.directory(root,True);store=root/"backups";b.directory(store,True)
        with b.locked(store/".lock",False):
            names=[]
            for p in store.iterdir():
                if p.name==".lock":continue
                if not b.NAME.fullmatch(p.name) or len(names)>=b.MAX_SETS:raise ValueError("Unexpected inventory")
                names.append(p)
            rows=[]
            for p in sorted(names,reverse=True):
                row={"id":p.name,"bytes":None,"integrity":"failed","resource_samples":None}
                try:
                    b.directory(p,True)
                    _,size=b.inventory(p);row["bytes"]=size
                    raw=b.read(p/"backup-manifest.json",65536)
                    # A local manifest is not an independent authenticity anchor.
                    anchored=anchor is not None and p.name==anchor[0]
                    verified=b.verify_set(p,anchor[1] if anchored else b.digest(raw))
                    row.update(integrity="supplied_digest_match" if anchored else "local_manifest_match",resource_samples=verified["resource_samples"])
                except ERRORS:pass
                rows.append(row)
            result.update(storage_state="observed",sets=rows,total_bytes=sum(x["bytes"] for x in rows) if all(x["bytes"] is not None for x in rows) else None)
    except ERRORS:pass
    # Read schedule separately, so the two observations are not atomic.
    try:
        b.directory(root,True);control=root/"backup-control";b.directory(control,True)
        with b.locked(control/".lock",False):
            x=s.read_state(control)
            if x:
                result["schedule"]={"attempt_at":x["attempt_at"],"status":x["status"],"last_success_id":x["last_success"]["id"] if x["last_success"] else None}
    except ERRORS:pass
    return result
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backup");p.add_argument("--manifest-sha256");a=p.parse_args()
    if bool(a.backup)!=bool(a.manifest_sha256):p.error("Supply both backup ID and independently retained digest")
    try:
        print(json.dumps(summary(b.ROOT,(a.backup,a.manifest_sha256) if a.backup else None),sort_keys=True,indent=2));return 0
    except ERRORS:
        print("Backup summary unavailable",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
