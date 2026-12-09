#!/usr/bin/env python3
"""Read-only private operator snapshot. No daemon, remote calls, credentials or host writes."""
import argparse,json,os,pathlib,re,shutil,subprocess,time,urllib.request,urllib.error,stat,hashlib,fcntl
from datetime import datetime,timezone
SERVICES=(("legacy", "agn-preview-web",18081),("preview","agn-infra-preview-web-1",18082))
SHA=re.compile(r"[0-9a-f]{40}\Z")
VERSION=re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):raise ValueError("Unexpected redirect")
def http(port,path):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(f"http://127.0.0.1:{port}/{path}",timeout=3) as f:
        data=f.read(16385)
        if len(data)>16384 and path=="release.json":raise ValueError("Metadata size")
        return f.status,data
def docker(*args):
    return subprocess.run(["docker","--context","default",*args],capture_output=True,text=True,timeout=8,check=True,env={k:v for k,v in os.environ.items() if k not in ("DOCKER_HOST","DOCKER_CONTEXT")}).stdout.strip()
def safe_status(port):
    try:
        status,_=http(port,"")
        return status
    except urllib.error.HTTPError as e:return e.code
    except (OSError,ValueError):return None
def release():
    try:
        status,data=http(18082,"release.json");m=json.loads(data)
        if status!=200 or m.get("mode")!="offline-preview" or not SHA.fullmatch(m.get("commit","")) or not all(VERSION.fullmatch(m.get(k,"")) for k in ("application_baseline","infrastructure_version")):return None
        return {k:m[k] for k in ("application_baseline","infrastructure_version","commit","mode")}
    except (OSError,ValueError,TypeError,AttributeError):return None
def containers():
    local=False
    try:local=docker("context","inspect","default","--format","{{.Endpoints.docker.Host}}")=="unix:///var/run/docker.sock"
    except (OSError,subprocess.SubprocessError):pass
    out=[]
    for label,name,port in SERVICES:
        row={"service":label,"http":safe_status(port),"state":"unknown","health":"unknown","read_only":None,"privileged":None,"loopback_only":None,"memory_limit_mib":None}
        if local:
            try:
                # Selected fields only, never container environment or mount source paths.
                fmt='{"state":{{json .State.Status}},"health":{{if .State.Health}}{{json .State.Health.Status}}{{else}}"none"{{end}},"read_only":{{json .HostConfig.ReadonlyRootfs}},"privileged":{{json .HostConfig.Privileged}},"ports":{{json .HostConfig.PortBindings}},"memory":{{json .HostConfig.Memory}}}'
                m=json.loads(docker("inspect","--type","container","--format",fmt,name))
                bindings=[p for xs in (m["ports"] or {}).values() for p in (xs or [])]
                row.update(state=m["state"] if m["state"] in ("running","exited","created","restarting","paused","dead","removing") else "unknown",health=m["health"] if m["health"] in ("healthy","unhealthy","starting","none") else "unknown",read_only=m["read_only"] is True,privileged=m["privileged"] is True,loopback_only=bool(bindings) and all(p["HostIp"] in ("127.0.0.1","::1") for p in bindings),memory_limit_mib=round(m["memory"]/1048576) if m["memory"]>0 else None)
            except (OSError,subprocess.SubprocessError,ValueError,TypeError,KeyError,AttributeError):pass
        out.append(row)
    return out
def collect():
    mem={}
    for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
        key,_,rest=line.partition(":")
        if key in ("MemTotal","MemAvailable","SwapTotal","SwapFree"):mem[key]=int(rest.split()[0])*1024
    disk=shutil.disk_usage("/")
    def mib(n):return round(n/1048576)
    return {"schema":1,"source":"local_operator_snapshot","captured_at":datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),"host":{"cpu_count":os.cpu_count(),"load_1m":round(os.getloadavg()[0],2),"ram_total_mib":mib(mem["MemTotal"]),"ram_available_mib":mib(mem["MemAvailable"]),"swap_used_mib":mib(mem["SwapTotal"]-mem["SwapFree"]),"disk_total_mib":mib(disk.total),"disk_free_mib":mib(disk.free)},"services":containers(),"release":release(),"production_enabled":False}

# The manifest is an internal consistency check, not signed provenance.
RELEASE_NAME=re.compile(r"([a-f0-9]{40})-([a-f0-9]{64})\Z")
EVENTS={"attempt","activated","failed","auto_rollback_verified","pre_health_failed","stopped"}
MAX_HISTORY=128*1024
MAX_RELEASE_BYTES=32*1024*1024
def secure_stat(path,uid,directory=False):
    st=path.lstat()
    if st.st_uid!=uid or st.st_mode&0o022 or (not stat.S_ISDIR(st.st_mode) if directory else not stat.S_ISREG(st.st_mode) or st.st_nlink!=1):
        raise ValueError("Untrusted deployment entry")
    return st
def secure_read(path,uid,limit):
    st=secure_stat(path,uid)
    if st.st_size>limit:raise ValueError("Read limit")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        actual=os.fstat(f.fileno())
        if (actual.st_dev,actual.st_ino)!=(st.st_dev,st.st_ino) or not stat.S_ISREG(actual.st_mode):raise ValueError("File changed")
        b=f.read(limit+1)
    if len(b)>limit:raise ValueError("Read limit")
    return b
def release_record(root,path,uid):
    if path is None:return None
    p=pathlib.Path(path)
    m=RELEASE_NAME.fullmatch(p.name)
    if p.parent!=root/"releases" or not m:raise ValueError("Invalid release reference")
    result={"commit":m[1],"application":None,"integrity":"failed"}
    try:
        secure_stat(p,uid,True)
        manifest=json.loads(secure_read(p/"manifest.json",uid,65536))
        if not isinstance(manifest,dict) or len(manifest)>128:raise ValueError("Inventory limit")
        observed={};total=0;count=0
        stack=[p]
        while stack:
            directory=stack.pop()
            with os.scandir(directory) as entries:
                for e in entries:
                    count+=1
                    if count>256:raise ValueError("Entry limit")
                    q=pathlib.Path(e.path)
                    if e.is_dir(follow_symlinks=False):secure_stat(q,uid,True);stack.append(q);continue
                    st=secure_stat(q,uid);total+=st.st_size
                    if total>MAX_RELEASE_BYTES:raise ValueError("Release size limit")
                    if q!=p/"manifest.json":
                        observed[q.relative_to(p).as_posix()]=hashlib.sha256(secure_read(q,uid,MAX_RELEASE_BYTES)).hexdigest()
        if observed!=manifest:raise ValueError("Manifest mismatch")
        meta=json.loads(secure_read(p/"deployment.json",uid,16384))
        if meta.get("commit")!=m[1] or not isinstance(meta.get("image"),str) or not re.fullmatch(r"(?:docker\.io/library/)?nginx(?::[\w.-]+)?@sha256:"+m[2],meta["image"]) or meta.get("mode")!="offline-preview" or meta.get("production_enabled") is not False or not VERSION.fullmatch(meta.get("application_baseline","")):raise ValueError("Metadata mismatch")
        if secure_read(p/"web/config.js",uid,1024)!=b"window.ARENA_CONFIG = {}; // Infrastructure preview: no Supabase connection.\n":raise ValueError("Live config")
        result.update(application=meta["application_baseline"],integrity="manifest_match")
    except (OSError,ValueError,TypeError,AttributeError):pass
    return result
def history(root,uid):
    path=root/"history.jsonl"
    st=secure_stat(path,uid)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        actual=os.fstat(f.fileno())
        if (actual.st_dev,actual.st_ino)!=(st.st_dev,st.st_ino):raise ValueError("History changed")
        start=max(0,actual.st_size-MAX_HISTORY)
        f.seek(start);raw=f.read(MAX_HISTORY)
    if start:
        raw=raw.split(b"\n",1)[1] if b"\n" in raw else b""
    rows=[];skipped=0
    for line in raw.splitlines():
        try:
            x=json.loads(line)
            if x["event"] not in EVENTS:raise ValueError("Unknown event")
            t=datetime.fromisoformat(x["timestamp"])
            if t.tzinfo is None:raise ValueError("No timezone")
            target=x.get("target");m=RELEASE_NAME.fullmatch(target) if isinstance(target,str) else None
            rows.append({"event":x["event"],"at":t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),"commit":m[1] if m else None})
        except (ValueError,TypeError,KeyError,AttributeError):skipped+=1
    return {"events":rows[-50:],"history_partial":bool(start or len(rows)>50 or skipped),"skipped":skipped}
def deployment(root=pathlib.Path("/var/lib/ai-gamenovent/infra-preview"),uid=0):
    unknown={"state":"unavailable","current":None,"previous":None,"events":[],"history_partial":True,"skipped":0}
    try:
        if not root.is_absolute() or ".." in root.parts:raise ValueError("Root path")
        for p in [root,*root.parents]:secure_stat(p,uid,True)
        secure_stat(root/"releases",uid,True)
        lock=root/".lock";st=secure_stat(lock,uid)
        # Shared non-blocking lock: don't race an activation and never create a lock.
        fd=os.open(lock,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            actual=os.fstat(f.fileno())
            if (actual.st_dev,actual.st_ino)!=(st.st_dev,st.st_ino):raise ValueError("Lock changed")
            fcntl.flock(f,fcntl.LOCK_SH|fcntl.LOCK_NB)
            state=json.loads(secure_read(root/"state.json",uid,16384))
            if not isinstance(state,dict) or not state.get("current"):raise ValueError("No current release")
            cur=release_record(root,state["current"],uid)
            prev=release_record(root,state.get("previous"),uid)
            if prev and prev["commit"]==cur["commit"]:raise ValueError("Identical rollback reference")
            try:hist=history(root,uid)
            except (OSError,ValueError,TypeError):hist={"events":[],"history_partial":True,"skipped":0}
            return {"state":"observed","current":cur,"previous":prev,**hist}
    except (OSError,ValueError,TypeError,AttributeError):return unknown

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--deployment",action="store_true",help="Include private deployment history and manifest checks")
    args=p.parse_args()
    result=collect()
    if args.deployment:
        result.update(schema=2,deployment=deployment())
    print(json.dumps(result,sort_keys=True,indent=2))
if __name__=="__main__":main()
