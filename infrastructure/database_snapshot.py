#!/usr/bin/env python3
"""Validate and label a metadata-only query result. No DB connection or network.
Environment and migration count are operator assertions, not independently authenticated."""
import argparse,datetime,json,re,sys
MAX=16384
FIELDS={"schema","source","environment","captured_at","migration_count","schemas","auth_storage_verified","backup_restore_verified","publication_authority"}
METRICS={"tables","rls_tables","views","functions","security_definer","ordinary_role_writable_tables"}
def count(x):return type(x) is int and 0<=x<=100000
def validate(x):
    if not isinstance(x,dict) or set(x)!=FIELDS or type(x["schema"]) is not int or x["schema"]!=1 or x["source"]!="postgres_catalog_query" or x["environment"] not in ("unclassified","hosted_catalog","disposable_replay"):raise ValueError("Invalid envelope")
    if not isinstance(x["captured_at"],str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",x["captured_at"]):raise ValueError("Invalid timestamp")
    datetime.datetime.strptime(x["captured_at"],"%Y-%m-%dT%H:%M:%SZ")
    if x["migration_count"] is not None and not count(x["migration_count"]):raise ValueError("Invalid migration count")
    if any(x[k] is not False for k in ("auth_storage_verified","backup_restore_verified","publication_authority")):raise ValueError("Unproven assurance")
    rows=x["schemas"]
    if not isinstance(rows,list) or len(rows)!=2 or not all(isinstance(r,dict) and set(r)==METRICS|{"schema_name"} for r in rows):raise ValueError("Invalid schema rows")
    if {r["schema_name"] for r in rows}!={"public","arena_internal"}:raise ValueError("Missing or duplicate schema")
    for r in rows:
        if not all(count(r[k]) for k in METRICS) or r["rls_tables"]>r["tables"] or r["security_definer"]>r["functions"] or r["ordinary_role_writable_tables"]>r["tables"]:raise ValueError("Inconsistent metrics")
    return x
def label(x,environment,migration_count):
    validate(x)
    if x["environment"]!="unclassified" or x["migration_count"] is not None:raise ValueError("Expected raw query output")
    result=dict(x,environment=environment,migration_count=migration_count)
    return validate(result)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--environment",choices=["hosted_catalog","disposable_replay"],required=True)
    p.add_argument("--migration-count",type=int)
    a=p.parse_args()
    try:
        raw=sys.stdin.buffer.read(MAX+1)
        if len(raw)>MAX:raise ValueError("Input too large")
        print(json.dumps(label(json.loads(raw),a.environment,a.migration_count),sort_keys=True,indent=2))
    except (ValueError,TypeError,KeyError):
        print("Invalid catalog snapshot",file=sys.stderr);return 2
    return 0
if __name__=="__main__":sys.exit(main())
