#!/usr/bin/env python3
"""Private, one-shot aggregate of already sanitized operator snapshots and MCP probes."""
import argparse
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
from types import SimpleNamespace
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import gateway as g
import diagnostic

def stamp():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def build(infra_path=None,backup_path=None):
    if os.geteuid()==0:
        raise ValueError("Unprivileged execution required")
    i=g.observe("infrastructure",infra_path)
    b=g.observe("backup",backup_path)
    infra=None
    backup=None
    if i["status"]=="observed":
        h=i["host"]
        infra={"captured_at":i["captured_at"],"health":i["service_health"],
               "application":i["release"]["application_baseline"] if i["release"] else None,
               "cpu_count":h["cpu_count"],"load_1m":h["load_1m"],
               "ram_total_mib":h["ram_total_mib"],"ram_available_mib":h["ram_available_mib"],
               "disk_total_mib":h["disk_total_mib"],"disk_free_mib":h["disk_free_mib"],
               "services":i["services"]}
    if b["status"]=="observed":
        backup={"captured_at":b["captured_at"],"count":b["backup_count"],"max_sets":5,
                "total_bytes":b["total_bytes"],"max_bytes":5*96*1024**2,
                "failed":b["integrity_counts"]["failed"],
                "schedule_receipt":b["schedule_receipt"],"timer_active":None,
                "offsite_verified":False,"production_db_included":False}
    mcp=None
    try:
        d=diagnostic.diagnostic(SimpleNamespace(infra_snapshot=infra_path,backup_snapshot=backup_path,
                                     catalog_snapshot=None,review_snapshot=None,review_scope=None))
        mcp={"captured_at":d["captured_at"],"registered":len(d["tools"]),
             "passed":sum(v["probe"]=="passed" for v in d["tools"]),
             "remote_enabled":False,"paid_api_used":False}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError,subprocess.SubprocessError):
        # Unknown diagnostics are not a successful zero; other observations survive.
        pass
    return {"schema":1,"source":"local_operations_report","captured_at":stamp(),
            "live":False,"production_access":False,"infrastructure":infra,"backup":backup,"mcp":mcp}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--infra-snapshot",type=pathlib.Path)
    p.add_argument("--backup-snapshot",type=pathlib.Path)
    a=p.parse_args()
    try:
        print(json.dumps(build(a.infra_snapshot,a.backup_snapshot),sort_keys=True,allow_nan=False))
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        print("Operations report rejected",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
