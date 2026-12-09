#!/usr/bin/env python3
"""Read-only operational questions over already sanitized local snapshots.
No model calls, diagnostic recursion, command execution or filesystem writes.
"""
import gateway as g

TOPICS=("overview","services","resources","backup","priority")
LIMITS={"engine":"deterministic_rules","live":False,"root_cause_confirmed":False,
        "write_access":False,"production_access":False,"paid_api_used":False,
        "timer_verified":False,"offsite_verified":False}
def answer(topic,paths):
    g.require(topic in TOPICS)
    i=g.observe("infrastructure",paths.get("infrastructure")) if topic!="backup" else None
    b=g.observe("backup",paths.get("backup")) if topic not in ("services","resources") else None
    facts={};coverage={};findings=[]
    def add(id,severity,source,at=None,value=None):
        findings.append({"id":id,"severity":severity,"source":source,"captured_at":at,"value":value})
    if i is not None:
        coverage["infrastructure"]=i["status"]
        if i["status"]!="observed":
            add("infrastructure_unavailable","unknown","infrastructure")
        else:
            at=i["captured_at"];h=i["host"]
            facts["infrastructure"]={"captured_at":at,"health":i["service_health"],
                "application":i["release"]["application_baseline"] if i["release"] else None,
                "cpu_count":h["cpu_count"],"load_1m":h["load_1m"],
                "ram_available_mib":h["ram_available_mib"],"ram_total_mib":h["ram_total_mib"],
                "disk_free_mib":h["disk_free_mib"],"disk_total_mib":h["disk_total_mib"]}
            for v in i["services"]:
                src=v["service"]
                if topic!="resources":
                    if v["http"] is None:add("http_unknown","unknown",src,at)
                    elif v["http"]!=200:add("http_failure","critical" if v["http"]>=500 else "high",src,at,v["http"])
                    if v["state"]=="unknown":add("container_unknown","unknown",src,at)
                    elif v["state"]!="running":add("container_stopped","critical",src,at,v["state"])
                    if v["health"]=="unhealthy":add("health_failure","high",src,at)
                    elif v["health"]!="healthy":add("health_unknown","unknown",src,at,v["health"])
                    for k,want in (("read_only",True),("privileged",False),("loopback_only",True)):
                        if v[k] is None:add("isolation_unknown","unknown",src,at,k)
                        elif v[k]!=want:add("isolation_failure","high",src,at,k)
            if topic!="resources":
                facts["infrastructure"]["services"]=i["services"]
                if i["release"] is None:add("release_unknown","unknown","infrastructure",at)
            if topic!="services":
                for key,pct in (("ram_low",100*h["ram_available_mib"]/h["ram_total_mib"]),("disk_low",100*h["disk_free_mib"]/h["disk_total_mib"])):
                    if pct<=20:add(key,"high" if pct<=10 else "warning","infrastructure",at,round(pct,2))
                load=h["load_1m"]/h["cpu_count"]
                if load>=1:add("load_high","high" if load>=2 else "warning","infrastructure",at,round(load,2))
    if b is not None:
        coverage["backup"]=b["status"]
        if b["status"]!="observed":add("backup_unavailable","unknown","backup")
        else:
            at=b["captured_at"];count=b["backup_count"];failed=b["integrity_counts"]["failed"]
            facts["backup"]={"captured_at":at,"count":count,"max_sets":5,"remaining_slots":5-count,
                "total_bytes":b["total_bytes"],"failed":failed,"schedule_receipt":b["schedule_receipt"],
                "timer_active":None,"automatic_deletion":False}
            if count==5:add("backup_full","critical","backup",at,count)
            elif count==4:add("backup_near_full","warning","backup",at,count)
            if failed:add("backup_integrity","critical","backup",at,failed)
            if count==0:add("backup_empty","warning","backup",at,0)
            if b["total_bytes"] is None:add("backup_size_unknown","unknown","backup",at)
            s=b["schedule_receipt"]
            if s is None:add("schedule_unknown","unknown","backup",at)
            else:
                if s["status"] in ("failed","quota_blocked"):add("schedule_failure","warning","backup",s["attempt_at"],s["status"])
                elif s["status"]=="running":add("schedule_running","unknown","backup",s["attempt_at"])
                if (g.dt.datetime.now(g.dt.timezone.utc)-g.timestamp(s["attempt_at"])).total_seconds()>36*3600:
                    add("schedule_old","warning","backup",s["attempt_at"])
    order={"critical":0,"high":1,"warning":2,"unknown":3}
    findings.sort(key=lambda v:(order[v["severity"]],v["source"],v["id"],str(v["value"])))
    observed=sum(v=="observed" for v in coverage.values())
    return {**LIMITS,"topic":topic,"status":"observed" if observed==len(coverage) else "partial" if observed else "unavailable",
            "coverage":coverage,"facts":facts,"findings":findings,
            "mcp_diagnostic_included":False,"recommendation":"inspect_evidence_only"}
