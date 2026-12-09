#!/usr/bin/env python3
"""Read-only readiness assessment. Cannot authorize production or activate a release."""
import contextlib,datetime as dt,http.client,json,os,subprocess,sys
import pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import admin_access_preflight as admin
STABLE="b0586d73b8052da2fe9ff296410770474bde0818"
CANDIDATE="1.2.6"
TIMERS=("agn-local-backup.timer","agn-operations-collector.timer")
def get(port,path):
    try:
        with contextlib.closing(http.client.HTTPConnection("127.0.0.1",port,timeout=4)) as c:
            c.request("GET",path);r=c.getresponse()
            return r.status,r.read(8193)
    except (OSError,http.client.HTTPException):return None,b""
def timer(unit):
    try:
        return all(subprocess.run(["systemctl",cmd,"--quiet",unit],timeout=5,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0 for cmd in ("is-enabled","is-active"))
    except (OSError,subprocess.SubprocessError):return False
def count(x,lo,hi):return type(x) is int and lo<=x<=hi
def backup_status(x):
    if not isinstance(x,dict):return "unknown",None
    n=x.get("active_count");slots=x.get("remaining_slots")
    if not (count(n,0,5) and x.get("active_max")==5 and count(slots,0,5) and slots==5-n
        and type(x.get("disk_reserve_ok")) is bool and x.get("automatic_deletion") is False
        and x.get("production_db_included") is False and x.get("local_consistency_only") is True
        and count(x.get("protected_active"),0,n) and count(x.get("eligible_count"),0,n-x["protected_active"])):
        return "unknown",None
    return ("pass" if slots>=2 and x["disk_reserve_ok"] else "blocked"),{
        "active":n,"remaining":slots,"required_free":2,
        "additional_slots_needed":max(0,2-slots),"eligible":x["eligible_count"],
        "disk_reserve_ok":x["disk_reserve_ok"]}
def assess(release,services,timers,backup,access):
    release_ok=isinstance(release,dict) and release=={"infrastructure_version":"1.1.8","application_baseline":"1.2.5","commit":STABLE,"mode":"offline-preview"}
    service_ok=services==[200,200]
    timer_ok=isinstance(timers,dict) and set(timers)==set(TIMERS) and all(v is True for v in timers.values())
    bs,capacity=backup_status(backup)
    rows={"stable_release":"pass" if release_ok else "unknown","local_http":"pass" if service_ok else "blocked",
          "automation_timers":"pass" if timer_ok else "blocked","backup_capacity":bs}
    # A local 401 is not sufficient identity or secure-transport evidence.
    blockers=["actual_admin_identity_and_secure_pc_access","automatic_private_publication",
              "hosted_auth_rls_rpc_storage_and_edge_functions","independent_external_restore",
              "public_ingress_tls_and_runtime_isolation","legal_privacy_support_and_cost_approval","human_launch_approval"]
    return {"schema":1,"source":"local_readiness_observation","captured_at":dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "candidate":CANDIDATE,"active_release":"1.2.5" if release_ok else None,
            "local_checks":rows,"backup_capacity":capacity,
            "admin_access_observation":access if access in ("unauthenticated_access_observed","challenge_observed_unverified","unknown") else "unknown",
            "offline_preconditions":"observed_pass" if all(v=="pass" for v in rows.values()) else "blocked",
            "offline_activation_authorized":False,"production_decision":"NO_GO",
            "production_unverified":blockers,"production_access":False,"write_access":False,
            "ci_verified_by_this_tool":False,"backup_plan_provenance":"operator_supplied_local_plan"}
def main():
    if os.geteuid()==0:raise SystemExit("Run as unprivileged observer")
    raw=sys.stdin.buffer.read(8193)
    try:backup=json.loads(raw) if len(raw)<=8192 else None
    except (ValueError,UnicodeError):backup=None
    status,data=get(18082,"/release.json")
    try:release=json.loads(data) if status==200 and len(data)<=8192 else None
    except (ValueError,UnicodeError):release=None
    x=assess(release,[get(p,"/")[0] for p in (18081,18082)],{u:timer(u) for u in TIMERS},backup,admin.observe()["access_observation"])
    print(json.dumps(x,sort_keys=True,indent=2))
if __name__=="__main__":main()
