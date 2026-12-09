#!/usr/bin/env python3
"""Bounded private local resource samples. Manual record/export; no scheduler installation."""
import argparse,contextlib,datetime,math,os,pathlib,sqlite3,stat,sys,time,json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import snapshot
ROOT=pathlib.Path("/var/lib/ai-gamenovent/resource-history")
INTERVAL=300
RETENTION=30*86400
MAX_SAMPLES=RETENTION//INTERVAL
MAX_DB=16*1024*1024
DDL="""create table if not exists samples(
 slot integer primary key,captured integer not null,load_core real not null,
 ram_pct real not null,disk_pct real not null,swap_mib integer not null,
 legacy integer not null check(legacy in (-1,0,1)),
 preview integer not null check(preview in (-1,0,1))
);"""
def safe_root(root):
    if not root.is_absolute() or ".." in root.parts:raise ValueError("Absolute private root required")
    uid=os.geteuid()
    for p in [root,*root.parents]:
        s=p.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid not in (0,uid) or s.st_mode&0o022:raise ValueError("Untrusted directory")
    s=root.lstat()
    if s.st_uid!=uid or s.st_mode&0o077:raise ValueError("Private owner directory required")
    for p in root.iterdir():
        if p.name not in ("resource.sqlite3","resource.sqlite3-journal"):raise ValueError("Dedicated storage directory required")
        s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=uid or s.st_mode&0o077 or s.st_nlink!=1 or s.st_size>MAX_DB:raise ValueError("Unsafe database entry")
def connect(root,write):
    safe_root(root);path=root/"resource.sqlite3"
    if write:
        try:
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_WRONLY,0o600);os.close(fd)
        except FileExistsError:pass
        db=sqlite3.connect(path,isolation_level=None,timeout=5)
    else:
        if not path.is_file():raise ValueError("History not initialized")
        db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,isolation_level=None,timeout=5)
    try:
        db.execute("pragma trusted_schema=off")
        if write:
            db.execute("pragma page_size=4096")
            db.execute("pragma journal_mode=DELETE")
            db.execute("pragma synchronous=FULL")
            db.execute("pragma max_page_count="+str(MAX_DB//db.execute("pragma page_size").fetchone()[0]))
            db.executescript(DDL)
        else:db.execute("pragma query_only=on")
        return db
    except BaseException:db.close();raise
def epoch(s):
    if not isinstance(s,str):raise ValueError("Invalid time")
    return int(datetime.datetime.strptime(s,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp())
def utc(t):return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def int_range(v,lo,hi):return type(v) is int and lo<=v<=hi
def sample(x,now):
    if x.get("source")!="local_operator_snapshot" or x.get("production_enabled") is not False:raise ValueError("Expected offline operator snapshot")
    t=epoch(x["captured_at"])
    if not 0<=t<=4102444800 or not 0<=now-t<=120:raise ValueError("Sample clock mismatch")
    h=x["host"];cpu=h["cpu_count"];load=h["load_1m"]
    if not int_range(cpu,1,1024) or type(load) not in (int,float) or not math.isfinite(load) or not 0<=load<=100000:raise ValueError("Invalid CPU metrics")
    rt,ra,dt,df,sw=(h[k] for k in ("ram_total_mib","ram_available_mib","disk_total_mib","disk_free_mib","swap_used_mib"))
    if not int_range(rt,1,10**9) or not int_range(dt,1,10**9) or not int_range(ra,0,rt) or not int_range(df,0,dt) or not int_range(sw,0,10**9):raise ValueError("Invalid resource metrics")
    rows=x["services"]
    if len(rows)!=2 or {s["service"] for s in rows}!={"legacy","preview"}:raise ValueError("Invalid service list")
    def observed(s):
        http,state,health=(s[k] for k in ("http","state","health"))
        if http is not None and not int_range(http,100,599):raise ValueError("Invalid HTTP")
        if state not in ("running","exited","created","restarting","paused","dead","removing","unknown") or health not in ("healthy","unhealthy","starting","none","unknown"):raise ValueError("Invalid status")
        if (http is not None and http!=200) or state not in ("running","unknown") or health=="unhealthy":return 0
        if http==200 and state=="running" and health=="healthy":return 1
        return -1
    v={s["service"]:observed(s) for s in rows}
    return (t//INTERVAL*INTERVAL,t,load/cpu,100*ra/rt,100*df/dt,sw,v["legacy"],v["preview"])
def record(db,x,now=None):
    now=int(time.time()) if now is None else now
    row=sample(x,now)
    db.execute("begin immediate")
    try:
        last=db.execute("select max(slot) from samples").fetchone()[0]
        if last is not None and row[0]<last:raise ValueError("Clock regression")
        db.execute("delete from samples where slot<=?",(row[0]-RETENTION,))
        changed=db.execute("insert into samples values(?,?,?,?,?,?,?,?) on conflict(slot) do nothing",row).rowcount
        count=db.execute("select count(*) from samples").fetchone()[0]
        if count>MAX_SAMPLES:raise ValueError("Sample limit")
        db.execute("commit")
        return {"recorded":bool(changed),"retained_samples":count,"slot":utc(row[0])}
    except BaseException:db.execute("rollback");raise
def export(db,now=None):
    now=int(time.time()) if now is None else now
    if not int_range(now,0,4102444800):raise ValueError("Invalid export time")
    end=now//INTERVAL*INTERVAL
    start=end-RETENTION+INTERVAL
    db.execute("begin")
    try:
        if db.execute("select count(*) from samples").fetchone()[0]>MAX_SAMPLES:raise ValueError("Sample limit")
        if db.execute("select exists(select 1 from samples where slot>?)",(end,)).fetchone()[0]:raise ValueError("History clock mismatch")
        result=[]
        for x in db.execute("""select slot/3600*3600,count(*),avg(load_core),min(ram_pct),min(disk_pct),max(swap_mib),
           sum(legacy=1),sum(legacy>=0),sum(preview=1),sum(preview>=0)
           from samples where slot between ? and ? group by slot/3600 order by slot/3600""",(start,end)):
            at,c,load,ram,disk,swap,lg,lk,pg,pk=x
            if not int_range(c,1,12) or not all(isinstance(v,(int,float)) and math.isfinite(v) and 0<=v<=hi for v,hi in ((load,100000),(ram,100),(disk,100))) or not int_range(swap,0,10**9) or not 0<=lg<=lk<=c or not 0<=pg<=pk<=c:raise ValueError("Invalid stored metrics")
            result.append({"hour":utc(at),"samples":c,"load_per_core_avg":round(load,4),"ram_available_pct_min":round(ram,2),"disk_free_pct_min":round(disk,2),"swap_used_mib_max":swap,"legacy_healthy":lg,"legacy_known":lk,"preview_healthy":pg,"preview_known":pk})
        if len(result)>721:raise ValueError("History limit")
        db.execute("rollback")
        return {"schema":1,"source":"local_resource_history","captured_at":utc(now),"start":utc(start),"end":utc(end),"interval_seconds":INTERVAL,"retention_days":30,"samples":sum(x["samples"] for x in result),"buckets":result,"continuous_uptime_verified":False}
    except BaseException:db.execute("rollback");raise
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=["record","export"])
    a=p.parse_args()
    try:
        with contextlib.closing(connect(ROOT,a.command=="record")) as db:
            out=record(db,snapshot.collect()) if a.command=="record" else export(db)
        print(json.dumps(out,sort_keys=True,indent=2));return 0
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):
        print("Resource history unavailable or invalid; no service changes",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
