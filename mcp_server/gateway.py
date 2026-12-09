#!/usr/bin/env python3
"""Operator-supplied, bounded snapshots; no live collection or privileged access."""
import argparse
import datetime as dt
import json
import math
import os
import pathlib
import re
import stat
import sys

LIMIT=32768
TTL={"infrastructure":300,"backup":900}
VERSION=re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}\Z")
POLICY={"schedule":"03:30 Asia/Seoul","max_sets":5,"auto_delete":False,"scope":"offline_preview_local_only"}
INTEGRITY=("local_manifest_match","supplied_digest_match","failed")
STATES=("running","exited","created","restarting","paused","dead","removing","unknown")
HEALTH=("healthy","unhealthy","starting","none","unknown")
SCHEDULE=("running","verified","quota_blocked","failed")

def require(test):
    if not test:raise ValueError("Invalid snapshot")
def integer(x,lo,hi):
    require(type(x) is int and lo<=x<=hi);return x
def number(x,lo,hi):
    require(type(x) in (int,float) and lo<=x<=hi and math.isfinite(x));return x
def choice(x,values):
    require(isinstance(x,str) and x in values);return x
def nullable(x,fn):
    return None if x is None else fn(x)
def timestamp(x):
    require(isinstance(x,str) and len(x)==20)
    t=dt.datetime.strptime(x,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    require(t.strftime("%Y-%m-%dT%H:%M:%SZ")==x)
    return t
def boolean(x):
    require(type(x) is bool);return x
def version(x):
    require(isinstance(x,str) and VERSION.fullmatch(x));return x
def mapping(x):
    require(isinstance(x,dict));return x
def unique(pairs):
    out={}
    for k,v in pairs:
        require(k not in out);out[k]=v
    return out
def bad_constant(_):
    raise ValueError("Invalid JSON number")
def decode(raw):
    require(len(raw)<=LIMIT)
    return mapping(json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=bad_constant))
def project(kind,x):
    """Allowlist projection. Raw commit/IDs/paths/extra text never cross the boundary."""
    require(kind in TTL)
    x=mapping(x)
    source="local_operator_snapshot" if kind=="infrastructure" else "local_backup_summary"
    require(type(x.get("schema")) is int and x["schema"]==1 and x.get("source")==source)
    timestamp(x["captured_at"])
    y={"schema":1,"source":source,"captured_at":x["captured_at"]}
    if kind=="infrastructure":
        require(x.get("production_enabled") is False)
        h=mapping(x["host"])
        rt=integer(h["ram_total_mib"],1,10**9)
        disk=integer(h["disk_total_mib"],1,10**9)
        host={"cpu_count":integer(h["cpu_count"],1,1024),"load_1m":number(h["load_1m"],0,100000),
              "ram_total_mib":rt,"ram_available_mib":integer(h["ram_available_mib"],0,rt),
              "disk_total_mib":disk,"disk_free_mib":integer(h["disk_free_mib"],0,disk),
              "swap_used_mib":integer(h["swap_used_mib"],0,10**9)}
        services=x["services"]
        require(isinstance(services,list) and len(services)==2)
        rows=[]
        for v in services:
            v=mapping(v)
            rows.append({"service":choice(v["service"],("legacy","preview")),
                         "http":nullable(v["http"],lambda n:integer(n,100,599)),
                         "state":choice(v["state"],STATES),"health":choice(v["health"],HEALTH),
                         **{k:nullable(v[k],boolean) for k in ("read_only","privileged","loopback_only")},
                         "memory_limit_mib":nullable(v["memory_limit_mib"],lambda n:integer(n,1,10**9))})
        require({v["service"] for v in rows}=={"legacy","preview"})
        release=None
        if x["release"] is not None:
            v=mapping(x["release"])
            require(v.get("mode")=="offline-preview")
            release={"application_baseline":version(v["application_baseline"]),
                     "infrastructure_version":version(v["infrastructure_version"]),"mode":"offline-preview"}
        return {**y,"host":host,"services":sorted(rows,key=lambda v:v["service"]),"release":release,"production_enabled":False}
    require(x.get("production_db_included") is False and x.get("offsite_verified") is False)
    require(type(x.get("max_sets")) is int and x["max_sets"]==5 and x.get("max_bytes")==5*96*1024**2)
    require(x.get("schedule_enabled_verified") is False)
    state=choice(x["storage_state"],("observed","unavailable"))
    sets=x["sets"]
    require(isinstance(sets,list) and len(sets)<=5)
    rows=[]
    for v in sets:
        v=mapping(v)
        rows.append({"integrity":choice(v["integrity"],INTEGRITY),"bytes":nullable(v["bytes"],lambda n:integer(n,0,96*1024**2))})
    total=nullable(x["total_bytes"],lambda n:integer(n,0,5*96*1024**2))
    if state=="unavailable":require(not rows and total is None)
    elif all(v["bytes"] is not None for v in rows):require(total==sum(v["bytes"] for v in rows))
    else:require(total is None)
    schedule=None
    if x["schedule"] is not None:
        v=mapping(x["schedule"])
        timestamp(v["attempt_at"])
        schedule={"status":choice(v["status"],SCHEDULE),"attempt_at":v["attempt_at"]}
    return {**y,"storage_state":state,"max_sets":5,"max_bytes":5*96*1024**2,"sets":rows,"total_bytes":total,
            "schedule":schedule,"schedule_enabled_verified":False,"production_db_included":False,"offsite_verified":False}

def read_private(path):
    """Startup path is operator-selected, never supplied by MCP requests."""
    p=pathlib.Path(path)
    require(p.is_absolute() and ".." not in p.parts)
    parent=p.parent.lstat()
    require(stat.S_ISDIR(parent.st_mode) and parent.st_uid in (0,os.geteuid()) and not parent.st_mode&0o077)
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_uid in (0,os.geteuid()) and s.st_nlink==1 and not s.st_mode&0o077 and s.st_size<=LIMIT)
        return decode(f.read(LIMIT+1))

def unavailable(kind,reason):
    common={"status":"unavailable","reason":reason,"live":False}
    if kind=="infrastructure":return {**common,"service_health":None}
    return {**common,"policy":POLICY,"timer_active":None,"backup_count":None}
def observe(kind,path,now=None):
    if path is None:return unavailable(kind,"operator_snapshot_not_connected")
    try:
        raw=read_private(path)
        x=project(kind,raw)
        require(raw==x) # accept only sanitized files, not raw operator exports
        now=now or dt.datetime.now(dt.timezone.utc)
        age=(now-timestamp(x["captured_at"])).total_seconds()
        if age < -30:return unavailable(kind,"snapshot_from_future")
        if age > TTL[kind]:return unavailable(kind,"snapshot_stale")
        common={"status":"observed","source":"operator_supplied_snapshot","captured_at":x["captured_at"],
                "age_seconds":max(0,int(age)),"live":False}
        if kind=="infrastructure":
            rows=x["services"]
            degraded=any((v["http"] is not None and v["http"]!=200) or v["state"] not in ("running","unknown") or v["health"]=="unhealthy" or v["privileged"] is True or v["read_only"] is False or v["loopback_only"] is False for v in rows)
            good=all(v["http"]==200 and v["state"]=="running" and v["health"]=="healthy" and v["privileged"] is False and v["read_only"] is True and v["loopback_only"] is True for v in rows)
            return {**common,"service_health":"degraded" if degraded else "healthy" if good else "unknown",
                    "host":x["host"],"services":rows,"release":x["release"],"production_enabled":False}
        if x["storage_state"]!="observed":return unavailable(kind,"backup_inventory_unavailable")
        schedule=x["schedule"]
        if schedule is not None and timestamp(schedule["attempt_at"])>now+dt.timedelta(seconds=30):
            return unavailable(kind,"schedule_receipt_from_future")
        return {**common,"policy":POLICY,"backup_count":len(x["sets"]),"total_bytes":x["total_bytes"],
                "integrity_counts":{v:sum(s["integrity"]==v for s in x["sets"]) for v in INTEGRITY},
                "quota_full":len(x["sets"])>=5,"schedule_receipt":schedule,"timer_active":None,
                "production_db_included":False,"offsite_verified":False}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        return unavailable(kind,"snapshot_invalid_or_unreadable")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind",choices=tuple(TTL));a=p.parse_args()
    try:
        print(json.dumps(project(a.kind,decode(sys.stdin.buffer.read(LIMIT+1))),sort_keys=True,allow_nan=False))
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        print("Snapshot export rejected",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
