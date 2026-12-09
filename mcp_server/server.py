#!/usr/bin/env python3
"""Read-only local MCP pilot. No network, DB, shell, or request-selected file access."""
import argparse
from collections import deque
import json
import os
import time
import pathlib
import sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import gateway
import game_gateway as gg
import operations_assistant as oa

PROTOCOL = "2025-11-25"
VERSION = "1.2.4-client-pilot"
MAX_LINE = 16384
MAX_MESSAGES = 512
CALLS_PER_MINUTE = 30
MAX_CALLS = 120
GAMES = (
    {"id":"neon","name":"Neon Drift","genre":"Arcade","kind":"built-in demo"},
    {"id":"orbit","name":"Orbit Defender","genre":"Action","kind":"built-in demo"},
    {"id":"tiles","name":"Memory Bloom","genre":"Puzzle","kind":"built-in demo"},
)
EMPTY = {"type":"object","properties":{},"additionalProperties":False}
QUERY = {"type":"object","properties":{"query":{"type":"string","maxLength":80}},"additionalProperties":False}
GAME_ID={"type":"string","pattern":gg.GAME_ID.pattern.replace("\\Z","$"),"maxLength":80}
GAME={"type":"object","properties":{"game_id":GAME_ID},"required":["game_id"],"additionalProperties":False}
REVIEW={"type":"object","properties":{"game_id":GAME_ID,"version_id":{"type":"string","pattern":gg.UUID.pattern.replace("\\Z","$")}},"required":["game_id"],"additionalProperties":False}
TOOLS = [
    ("platform_info","Local MCP capabilities; not a live release observation.",EMPTY),
    ("game_catalog","Search approved active games in a supplied public snapshot, or built-in demos if disconnected.",QUERY),
    ("game_detail","Read public game detail in a supplied snapshot, or built-in demo.",GAME),
    ("review_status","Read exact-version review summary from a local operator-selected owner scope; not live.",REVIEW),
    ("infrastructure_status","Read a fresh, operator-supplied infrastructure snapshot; not live.",EMPTY),
    ("backup_status","Read a fresh, operator-supplied backup summary; timer activation not verified.",EMPTY),
]
BASE_TOOLS = frozenset(n for n,_,_ in TOOLS)
TOOLS.append(("operations_assess","Read-only rule-based operational assessment of local infrastructure and backup snapshots; no live timer or MCP diagnostic evidence.",
    {"type":"object","properties":{"topic":{"type":"string","enum":list(oa.TOPICS)}},"additionalProperties":False}))
SCHEMAS = {n:s for n,_,s in TOOLS}
PUBLIC = frozenset(("platform_info","game_catalog","game_detail"))
PROFILES = {
    "public": PUBLIC,
    "creator": PUBLIC | {"review_status"},
    "operator": PUBLIC | {"infrastructure_status","backup_status"},
    "diagnostic": BASE_TOOLS,
    "operations": PUBLIC | {"infrastructure_status","backup_status","operations_assess"},
}
def tool_list(profile="diagnostic"):
    return [{"name":n,"description":d,"inputSchema":s,"annotations":{"readOnlyHint":True,"destructiveHint":False,"idempotentHint":True,"openWorldHint":False}} for n,d,s in TOOLS if n in PROFILES[profile]]
def result(data, error=False):
    return {"content":[{"type":"text","text":json.dumps(data,ensure_ascii=True,sort_keys=True)}],"isError":error}
def valid_args(name, args):
    if not isinstance(args,dict):return False
    if name=="operations_assess":
        return not set(args)-{"topic"} and isinstance(args.get("topic","overview"),str) and args.get("topic","overview") in oa.TOPICS
    if name=="game_catalog":
        return not set(args)-{"query"} and isinstance(args.get("query",""),str) and len(args.get("query",""))<=80
    if name=="game_detail":
        return set(args)=={"game_id"} and gg.valid_id(args["game_id"],gg.GAME_ID)
    if name=="review_status":
        return "game_id" in args and not set(args)-{"game_id","version_id"} and gg.valid_id(args["game_id"],gg.GAME_ID) and ("version_id" not in args or gg.valid_id(args["version_id"],gg.UUID))
    return not args
def call(name,args,snapshots=None):
    if not isinstance(name,str) or name not in SCHEMAS:return result({"error":"unknown_tool"},True)
    if not valid_args(name,args):return result({"error":"invalid_arguments"},True)
    if name=="platform_info":
        data={"server_version":VERSION,"transport":"stdio","protocol":PROTOCOL,"mode":"offline-pilot","production_access":False,"write_access":False}
    elif name=="game_catalog" and (snapshots or {}).get("catalog") is not None:
        data=gg.catalog(snapshots["catalog"],query=args.get("query",""))
    elif name=="game_catalog":
        q=args.get("query","").casefold().strip()
        data={"source":"built_in_demo_catalog","live":False,"games":[g for g in GAMES if q in (g["id"]+" "+g["name"]+" "+g["genre"]).casefold()]}
    elif name=="game_detail":
        if (snapshots or {}).get("catalog") is not None:
            data=gg.catalog(snapshots["catalog"],game_id=args["game_id"])
        else:
            row=next((g for g in GAMES if g["id"]==args["game_id"]),None)
            data={"source":"built_in_demo_catalog","live":False,"game":row}
            if row is None:data["status"]="not_found"
    elif name=="review_status":
        data=gg.reviews((snapshots or {}).get("reviews"),(snapshots or {}).get("scope"),args)
        # Until upstream account authentication and RLS are proven, never release
        # real private review information to any AI process.
        if data.get("status")=="observed" and data.get("environment")!="synthetic":
            data={"status":"unavailable","reason":"review_source_not_authorized","live":False,"SQS":None,"CQS":None,"RQS":None}
    elif name=="operations_assess":
        data=oa.answer(args.get("topic","overview"),snapshots or {})
    elif name=="infrastructure_status":
        data=gateway.observe("infrastructure",(snapshots or {}).get("infrastructure"))
    else:
        data=gateway.observe("backup",(snapshots or {}).get("backup"))
    return result(data)

def err(i,c,m):
    return {"jsonrpc":"2.0","id":i,"error":{"code":c,"message":m}}
def ok(i,v):
    return {"jsonrpc":"2.0","id":i,"result":v}
def audit(event,outcome):
    # Fixed labels only. Never log raw client messages, IDs, arguments or results.
    print(json.dumps({"event":event,"outcome":outcome},sort_keys=True),file=sys.stderr,flush=True)
def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError("duplicate key")
        d[k]=v
    return d
def reject_constant(_):
    raise ValueError("nonstandard JSON")
class Session:
    def __init__(self,snapshots=None,profile="public",clock=time.monotonic):
        self.state="new"
        self.snapshots=snapshots or {}
        self.profile=profile
        self.allowed=PROFILES[profile]
        self.clock=clock
        self.window=deque()
        self.calls=0
    def charge(self):
        now=self.clock()
        while self.window and now-self.window[0]>=60:
            self.window.popleft()
        if self.calls>=MAX_CALLS or len(self.window)>=CALLS_PER_MINUTE:
            return False
        self.calls+=1
        self.window.append(now)
        return True
    def handle(self,x):
        if not isinstance(x,dict) or x.get("jsonrpc")!="2.0" or not isinstance(x.get("method"),str):
            return err(None,-32600,"Invalid request")
        i=x.get("id")
        has_id="id" in x
        if has_id and (type(i) not in (str,int) or (isinstance(i,str) and len(i)>128)):
            return err(None,-32600,"Invalid request ID")
        method=x["method"]
        p=x.get("params",{})
        if not isinstance(p,dict):
            return err(i,-32602,"Invalid params") if has_id else None
        if not has_id:
            if method=="notifications/initialized" and self.state=="negotiated":self.state="ready"
            return None
        if method=="ping":return ok(i,{})
        if method=="initialize":
            if self.state!="new":return err(i,-32600,"Already initialized")
            ci=p.get("clientInfo")
            if not isinstance(p.get("protocolVersion"),str) or not isinstance(p.get("capabilities"),dict) or not isinstance(ci,dict) or not all(isinstance(ci.get(k),str) for k in ("name","version")):
                return err(i,-32602,"Invalid initialization")
            self.state="negotiated"
            return ok(i,{"protocolVersion":PROTOCOL,"capabilities":{"tools":{"listChanged":False}},"serverInfo":{"name":"ai-gamenovent","version":VERSION},"instructions":"Local read-only pilot. Unavailable data is not evidence of health, approval or backup success."})
        if self.state!="ready":return err(i,-32000,"Initialization required")
        if method=="tools/list":
            if set(p)-{"_meta"}:return err(i,-32602,"Invalid list params")
            return ok(i,{"tools":tool_list(self.profile)})
        if method=="tools/call":
            if not self.charge():
                audit("rate_limit","rejected")
                return ok(i,result({"error":"call_limit_reached"},True))
            if set(p)-{"name","arguments","_meta"}:
                audit("invalid_call","rejected")
                return err(i,-32602,"Invalid call params")
            name=p.get("name")
            if not isinstance(name,str) or name not in self.allowed:
                audit("tool_denied","rejected")
                return ok(i,result({"error":"tool_not_available"},True))
            res=call(name,p.get("arguments",{}),self.snapshots)
            if name=="platform_info" and not res["isError"]:
                data=json.loads(res["content"][0]["text"])
                data.update(profile=self.profile,calls_per_minute=CALLS_PER_MINUTE,max_session_calls=MAX_CALLS)
                res=result(data)
            audit(name,"rejected" if res["isError"] else "ok")
            return ok(i,res)
        return err(i,-32601,"Method not found")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile",choices=tuple(PROFILES),default="public")
    p.add_argument("--infra-snapshot",type=pathlib.Path)
    p.add_argument("--backup-snapshot",type=pathlib.Path)
    p.add_argument("--catalog-snapshot",type=pathlib.Path)
    p.add_argument("--review-snapshot",type=pathlib.Path)
    p.add_argument("--review-scope")
    a=p.parse_args()
    if bool(a.review_snapshot)!=bool(a.review_scope) or (a.review_scope and not gg.valid_id(a.review_scope,gg.UUID)):
        p.error("A valid operator-selected review scope is required with a review snapshot")
    if hasattr(os,"geteuid") and os.geteuid()==0:
        p.error("Run as an unprivileged local user")
    if a.profile not in ("operator","diagnostic","operations") and (a.infra_snapshot or a.backup_snapshot):
        p.error("Infrastructure snapshots require operator profile")
    if a.profile not in ("creator","diagnostic") and (a.review_snapshot or a.review_scope):
        p.error("Review snapshots require creator profile")
    session=Session({"infrastructure":a.infra_snapshot,"backup":a.backup_snapshot,"catalog":a.catalog_snapshot,"reviews":a.review_snapshot,"scope":a.review_scope},a.profile)
    # Count all messages, including malformed JSON and notifications. No daemon
    # or durable session: a client launches and owns one bounded subprocess.
    for _ in range(MAX_MESSAGES):
        line=sys.stdin.buffer.readline(MAX_LINE+1)
        if not line:return 0
        if len(line)>MAX_LINE:
            # Close rather than buffering an unbounded message.
            print(json.dumps(err(None,-32600,"Message too large")),flush=True)
            audit("message","oversize")
            return 2
        try:
            x=json.loads(line.decode("utf-8"),object_pairs_hook=unique,parse_constant=reject_constant)
            reply=session.handle(x)
        except (UnicodeError,ValueError,RecursionError):
            reply=err(None,-32700,"Parse error")
        if reply is not None:print(json.dumps(reply,ensure_ascii=True,separators=(",",":")),flush=True)
    audit("session_limit","rejected")
    return 2
if __name__=="__main__":sys.exit(main())
