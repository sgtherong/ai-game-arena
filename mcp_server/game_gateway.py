#!/usr/bin/env python3
"""Local operator-projected catalog/review exports; no DB access or remote identity."""
import argparse
import datetime as dt
import json
import pathlib
import re
import sys
import unicodedata
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import gateway as g

GAME_ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\Z")
UUID=re.compile(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\Z")
TTL=300
MAX_ROWS=50
GENRES=("Arcade","Action","Puzzle")
KINDS=("zip","url","demo")
SQS=("waiting","running","passed","blocked","error","legacy")
CQS=("waiting","running","completed","error","legacy")
RUNTIME=("not_requested","queued","running","passed","failed","error","legacy")
RELEASE=("service","prototype","below_standard")
GRADES=("S","A","B","C","D")

def valid_id(x,pattern):
    return isinstance(x,str) and bool(pattern.fullmatch(x))
def ident(x,pattern):
    g.require(valid_id(x,pattern));return x
def label(x,n):
    g.require(isinstance(x,str) and 1<=len(x)<=n and x==x.strip() and
              not any(unicodedata.category(c).startswith("C") for c in x))
    return x
def score(x):
    return g.nullable(x,lambda v:g.integer(v,0,100))
def project(kind,raw,scope=None):
    """Only explicit bounded fields; no descriptions, reports, URLs, paths or owner output."""
    g.require(kind in ("catalog","reviews"))
    raw=g.mapping(raw)
    g.require(type(raw.get("schema")) is int and raw["schema"]==1 and raw.get("source")=="operator_game_export")
    g.require(raw.get("environment") in ("synthetic","operator-approved"))
    g.timestamp(raw["captured_at"])
    rows=raw["rows"]
    g.require(isinstance(rows,list) and len(rows)<=MAX_ROWS)
    result={"schema":1,"source":"operator_game_projection","environment":raw["environment"],
            "captured_at":raw["captured_at"],"kind":kind,"rows":[]}
    if kind=="reviews":
        ident(scope,UUID)
        result["scope"]=scope
    seen=set()
    for rawrow in rows:
        v=g.mapping(rawrow)
        if kind=="catalog":
            # Unknown visibility never qualifies as public. Caller must supply authoritative observations.
            if not (v.get("status")=="approved" and v.get("active") is True and v.get("paused") is False and v.get("owner_public_eligible") is True):
                continue
        else:
            # One owner scope, fixed outside protocol. Do not include or count other owners.
            if v.get("owner_id")!=scope:continue
        game=ident(v["game_id"],GAME_ID)
        ver=ident(v["version_id"],UUID)
        key=game if kind=="catalog" else (game,ver)
        g.require(key not in seen);seen.add(key)
        row={"game_id":game,"version_id":ver}
        if kind=="catalog":
            row.update(name=label(v["name"],100),version=label(v["version"],50),
                       genre=g.choice(v["genre"],GENRES),kind=g.choice(v["kind"],KINDS),
                       release_class=g.nullable(v["release_class"],lambda x:g.choice(x,RELEASE)))
        else:
            sqs=g.choice(v["ai_status"],SQS);cqs=g.choice(v["cqs_status"],CQS);runtime=g.choice(v["runtime_status"],RUNTIME)
            row.update(status=g.choice(v["status"],("pending","approved","rejected","superseded")),
                       SQS={"status":sqs,"score":score(v["ai_score"]) if sqs in ("passed","blocked") else None},
                       CQS={"status":cqs,"score":score(v["cqs_score"]) if cqs=="completed" else None,
                            "grade":g.nullable(v["cqs_grade"],lambda x:g.choice(x,GRADES)) if cqs=="completed" else None},
                       RQS={"runtime_status":runtime,"score":score(v["rqs_score"]) if runtime=="passed" and v.get("rqs_policy")=="rqs-observation-v1" else None},
                       release_class=g.nullable(v["release_class"],lambda x:g.choice(x,RELEASE)) if cqs=="completed" else None)
        result["rows"].append(row)
    result["rows"].sort(key=lambda v:(v["game_id"],v["version_id"]))
    # Keep output within the same bounded reader envelope.
    g.require(len(json.dumps(result,ensure_ascii=True).encode())<=g.LIMIT)
    return result

def validate(kind,x,scope):
    # Reconstruct only the projected representation to reject raw/mixed files.
    g.require(x.get("schema")==1 and type(x["schema"]) is int and x.get("source")=="operator_game_projection" and x.get("kind")==kind)
    if kind=="reviews":g.require(valid_id(scope,UUID) and x.get("scope")==scope)
    g.require(isinstance(x["rows"],list) and len(x["rows"])<=MAX_ROWS)
    rows=[]
    for v in x["rows"]:
        v=g.mapping(v)
        if kind=="catalog":
            rows.append({**v,"status":"approved","active":True,"paused":False,"owner_public_eligible":True})
        else:
            s,c,q=v["SQS"],v["CQS"],v["RQS"]
            rows.append({"game_id":v["game_id"],"version_id":v["version_id"],"owner_id":scope,
                         "status":v["status"],"ai_status":s["status"],"ai_score":s["score"],"cqs_status":c["status"],
                         "cqs_score":c["score"],"cqs_grade":c["grade"],"runtime_status":q["runtime_status"],"rqs_score":q["score"],
                         "rqs_policy":"rqs-observation-v1","release_class":v["release_class"]})
    y=project(kind,{"schema":1,"source":"operator_game_export","environment":x["environment"],
                   "captured_at":x["captured_at"],"rows":rows},scope)
    g.require(x==y)
    return y

def observe(kind,path,scope=None,now=None):
    if path is None:return None,"snapshot_not_connected"
    try:
        x=validate(kind,g.read_private(path),scope)
        age=((now or dt.datetime.now(dt.timezone.utc))-g.timestamp(x["captured_at"])).total_seconds()
        if age < -30:return None,"snapshot_from_future"
        if age > TTL:return None,"snapshot_stale"
        return x,None
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        return None,"snapshot_invalid_or_unreadable"
def meta(x):
    return {"source":"operator_game_projection","environment":x["environment"],"captured_at":x["captured_at"],"live":False}
def catalog(path,query=None,game_id=None):
    x,reason=observe("catalog",path)
    if x is None:return {"status":"unavailable","reason":reason,"live":False,**({"game":None} if game_id is not None else {"games":None})}
    if game_id is not None:
        row=next((v for v in x["rows"] if v["game_id"]==game_id),None)
        return {**meta(x),"status":"observed" if row else "not_found","game":row}
    q=(query or "").strip().casefold()
    return {**meta(x),"status":"observed","games":[v for v in x["rows"] if q in (" ".join((v["game_id"],v["name"],v["genre"]))).casefold()],"complete_catalog":False}
def reviews(path,scope,args):
    empty={"status":"unavailable","live":False,"SQS":None,"CQS":None,"RQS":None}
    if path is None or scope is None:return {**empty,"reason":"live_review_data_not_connected"}
    if "version_id" not in args:return {**empty,"reason":"version_required"}
    x,reason=observe("reviews",path,scope)
    if x is None:return {**empty,"reason":reason}
    row=next((v for v in x["rows"] if (v["game_id"],v["version_id"])==(args["game_id"],args["version_id"])),None)
    if row is None:return {**empty,"reason":"not_found_or_not_authorized"}
    return {**meta(x),"status":"observed","review":row,"SQS":row["SQS"],"CQS":row["CQS"],"RQS":row["RQS"]}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind",choices=("catalog","reviews"))
    p.add_argument("--scope")
    a=p.parse_args()
    try:
        g.require((a.kind=="reviews")==bool(a.scope))
        print(json.dumps(project(a.kind,g.decode(sys.stdin.buffer.read(g.LIMIT+1)),a.scope),sort_keys=True,allow_nan=False))
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        print("Game export rejected",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
