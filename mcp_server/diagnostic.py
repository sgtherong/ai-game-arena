#!/usr/bin/env python3
"""One-shot local MCP diagnostic. Emits only fixed labels, timestamps and counts."""
import argparse
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import server
import game_gateway as gg
import gateway as g

NAMES=tuple(t["name"] for t in server.tool_list("diagnostic"))
REASONS=("operator_snapshot_not_connected","snapshot_not_connected","snapshot_from_future","snapshot_stale",
         "snapshot_invalid_or_unreadable","backup_inventory_unavailable","schedule_receipt_from_future",
         "live_review_data_not_connected","version_required","not_found_or_not_authorized","no_rows","probe_failed","review_source_not_authorized","none")
def req(i,method,params):
    return {"jsonrpc":"2.0","id":i,"method":method,"params":params}
def diagnostic(args):
    if os.geteuid()==0:raise ValueError("Run as an unprivileged operator")
    scope=args.review_scope
    if bool(args.review_snapshot)!=bool(scope) or (scope and not gg.valid_id(scope,gg.UUID)):
        raise ValueError("Invalid scope")
    cmd=[sys.executable,"-I","-B",str(pathlib.Path(__file__).resolve().with_name("server.py")),"--profile","diagnostic"]
    for flag in ("infra_snapshot","backup_snapshot","catalog_snapshot","review_snapshot","review_scope"):
        val=getattr(args,flag)
        if val is not None:cmd.extend(["--"+flag.replace("_","-"),str(val)])
    catalog,_=gg.observe("catalog",args.catalog_snapshot)
    review,_=gg.observe("reviews",args.review_snapshot,scope)
    public_rows=catalog["rows"] if catalog else []
    review_rows=review["rows"] if review else []
    detail={"game_id":public_rows[0]["game_id"] if public_rows else "neon"}
    review_arg={"game_id":review_rows[0]["game_id"],"version_id":review_rows[0]["version_id"]} if review_rows else {"game_id":"neon","version_id":"00000000-0000-0000-0000-000000000000"}
    inputs=[{}, {}, detail,review_arg,{},{}]
    messages=[req(1,"initialize",{"protocolVersion":server.PROTOCOL,"capabilities":{},"clientInfo":{"name":"local-diagnostic","version":"1"}}),
              {"jsonrpc":"2.0","method":"notifications/initialized"},req(2,"tools/list",{})]
    messages += [req(i+3,"tools/call",{"name":n,"arguments":v}) for i,(n,v) in enumerate(zip(NAMES,inputs))]
    p=subprocess.run(cmd,input="".join(json.dumps(m)+"\n" for m in messages),text=True,capture_output=True,timeout=15,check=True)
    replies=[json.loads(l) for l in p.stdout.splitlines()]
    g.require(len(replies)==8 and [x["id"] for x in replies]==list(range(1,9)))
    init=replies[0]["result"];registry=replies[1]["result"]["tools"]
    g.require(init["protocolVersion"]==server.PROTOCOL and init["serverInfo"]["version"]==server.VERSION)
    g.require(registry==server.tool_list())
    events=[json.loads(l) for l in p.stderr.splitlines()]
    g.require(len(events)==6)
    rows=[]
    for n,reply,event in zip(NAMES,replies[2:],events):
        g.require(event=={"event":n,"outcome":"ok"} or event=={"event":n,"outcome":"rejected"})
        res=reply["result"];g.require(type(res["isError"]) is bool and len(res["content"])==1)
        d=json.loads(res["content"][0]["text"]);g.require(isinstance(d,dict))
        row={"name":n,"probe":"passed","data":"unavailable","reason":"none","captured_at":None,"signal":"none"}
        if res["isError"]:
            row.update(probe="failed",reason="probe_failed")
        elif n=="platform_info":
            g.require(d["write_access"] is False and d["production_access"] is False)
            row["data"]="local"
        elif d.get("status")=="observed":
            g.timestamp(d["captured_at"])
            row.update(data="synthetic" if d.get("environment")=="synthetic" else "snapshot",captured_at=d["captured_at"])
            if n=="game_catalog" and not d["games"]:row["data"]="empty";row["reason"]="no_rows"
            if n=="infrastructure_status":row["signal"]=g.choice(d["service_health"],("healthy","degraded","unknown"))
            if n=="backup_status":
                count=d["backup_count"];failed=d["integrity_counts"]["failed"]
                row["signal"]="attention" if failed or d["quota_full"] else "empty" if count==0 else "consistent"
        elif d.get("source")=="built_in_demo_catalog":
            row["data"]="demo"
        elif d.get("status")=="not_found" and catalog and not public_rows:
            row.update(data="empty",reason="no_rows",captured_at=catalog["captured_at"])
        elif n=="review_status" and review and not review_rows and d.get("reason")=="not_found_or_not_authorized":
            row.update(data="empty",reason="no_rows",captured_at=review["captured_at"])
        else:
            g.require(d.get("status")=="unavailable" or d.get("status")=="not_found")
            row["reason"]=g.choice(d.get("reason","no_rows"),REASONS)
        rows.append(row)
    report={"schema":1,"source":"local_mcp_diagnostic","captured_at":dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "server_version":server.VERSION,"protocol":server.PROTOCOL,"transport":"stdio","read_only":True,
            "remote_enabled":False,"production_access":False,"paid_api_used":False,"tools":rows,"audit":events}
    return report
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for flag in ("infra_snapshot","backup_snapshot","catalog_snapshot","review_snapshot"):
        p.add_argument("--"+flag.replace("_","-"),type=pathlib.Path)
    p.add_argument("--review-scope")
    a=p.parse_args()
    try:
        print(json.dumps(diagnostic(a),sort_keys=True,allow_nan=False))
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError,subprocess.SubprocessError):
        print("MCP diagnostic failed",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
