#!/usr/bin/env python3
"""Read-only private operator snapshot. No daemon, remote calls, credentials or host writes."""
import argparse,json,os,pathlib,re,shutil,subprocess,time,urllib.request,urllib.error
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
def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(collect(),sort_keys=True,indent=2))
if __name__=="__main__":main()
