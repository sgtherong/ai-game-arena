#!/usr/bin/env python3
"""CI only: actual systemd units with isolated fixture collector and paths."""
import datetime as dt,json,os,pathlib,shutil,subprocess,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
from mcp_gateway import infra,backup,gateway
def cmd(*args):return subprocess.run(args,check=True,capture_output=True,text=True,timeout=90).stdout
def main():
    assert os.environ.get("GITHUB_ACTIONS")=="true" or os.environ.get("SUDO_USER")=="runner"
    assert os.geteuid()==0
    os.umask(0o077)
    prefix="agn-dashboard-ci-"+str(os.getpid())
    d=pathlib.Path(tempfile.mkdtemp(prefix=prefix+"-",dir="/run"))
    runtime=pathlib.Path("/run")/prefix
    install=d/"install";install.mkdir()
    feed=install/"feed";feed.mkdir(mode=0o750);os.chown(feed,0,101);feed.chmod(0o750)
    fixtures=d/"fixtures";fixtures.mkdir()
    source=d/"source";source.mkdir()
    for p in (ROOT/"mcp_server").glob("*.py"):shutil.copyfile(p,source/p.name)
    stamp=dt.datetime.now(dt.timezone.utc)
    for k,f in (("infrastructure",infra),("backup",backup)):
        (fixtures/(k+".json")).write_text(json.dumps(gateway.project(k,f(stamp))))
    collector=d/"collector.py"
    collector.write_text("import pathlib,sys\nprint((pathlib.Path("+repr(str(fixtures))+")/(sys.argv[1].removeprefix('export-')+'.json')).read_text())\n")
    (d/"collector.lock").touch(mode=0o600)
    code=ROOT/"security/admin-access"
    bridge=(code/"dashboard_bridge.py").read_text().replace('SOURCE=BASE/"source-v126-812c3a373eaf"/"mcp_server"',"SOURCE=pathlib.Path("+repr(str(source))+")").replace('COLLECTOR=BASE/"source-v125-collector"/"operations_collect.py"',"COLLECTOR=pathlib.Path("+repr(str(collector))+")").replace('FEED=BASE/"dashboard-activation"/"feed"',"FEED=pathlib.Path("+repr(str(feed))+")").replace('RUNTIME=pathlib.Path("/run/agn-dashboard-publisher")',"RUNTIME=pathlib.Path("+repr(str(runtime))+")")
    (install/"dashboard_bridge.py").write_text(bridge)
    for name in ("dashboard_pipeline.py","dashboard_worker.py"):shutil.copyfile(code/name,install/name)
    units=[]
    created=False
    try:
        if subprocess.run(["getent","passwd","agn-report"],stdout=subprocess.DEVNULL).returncode!=0:
            cmd("useradd","--system","--user-group","--no-create-home","--home-dir","/nonexistent","--shell","/usr/sbin/nologin","agn-report");created=True
        for k in ("prepare","worker","publisher"):
            s=(code/"systemd"/("agn-dashboard-"+k+".service")).read_text()
            s=s.replace("agn-dashboard-prepare.service",prefix+"-prepare.service").replace("agn-dashboard-worker.service",prefix+"-worker.service").replace("After=agn-operations-collector.service","")
            s=s.replace("/var/lib/ai-gamenovent/dashboard-activation",str(install)).replace("/var/lib/ai-gamenovent/operations-collector/.lock",str(d/"collector.lock")).replace("/run/agn-dashboard-publisher",str(runtime)).replace("RuntimeDirectory=agn-dashboard-publisher","RuntimeDirectory="+prefix)
            p=pathlib.Path("/run/systemd/system")/(prefix+"-"+k+".service")
            assert not p.exists();p.write_text(s);p.chmod(0o644);units.append(p)
        cmd("systemctl","daemon-reload")
        cmd("systemd-analyze","verify",*[str(p) for p in units])
        for cycle in range(2):
            cmd("systemctl","start",prefix+"-publisher.service")
            x=json.loads((feed/"report.json").read_text())
            assert all(x[k] is not None for k in ("infrastructure","backup","mcp")),x
            assert x["backup"]["count"]==1 and x["mcp"]["passed"]==6
            assert not (runtime/"work").exists()
            assert (feed/"report.json").stat().st_mode&0o777==0o640
            for k in ("prepare","worker","publisher"):assert cmd("systemctl","show",prefix+"-"+k+".service","-p","Result","--value").strip()=="success"
            print("PASS: actual systemd prepare/nonroot worker/publish",cycle+1,flush=True)
        (fixtures/"infrastructure.json").unlink()
        cmd("systemctl","start",prefix+"-publisher.service")
        x=json.loads((feed/"report.json").read_text())
        assert x["infrastructure"] is None and x["backup"] is not None
        print("PASS: failed source removed in actual systemd pipeline",flush=True)
    except Exception:
        for k in ("prepare","worker","publisher"):
            subprocess.run(["journalctl","-u",prefix+"-"+k+".service","-n","20","--no-pager"])
        raise
    finally:
        for p in reversed(units):
            subprocess.run(["systemctl","stop",p.name],check=False);p.unlink(missing_ok=True)
        subprocess.run(["systemctl","daemon-reload"],check=False)
        shutil.rmtree(d)
        if runtime.exists():shutil.rmtree(runtime)
        if created:cmd("userdel","agn-report")
if __name__=="__main__":main()
