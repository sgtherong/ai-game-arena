#!/usr/bin/env python3
import datetime as dt
import json,os,pathlib,subprocess,sys,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from mcp_server import INIT,READY,request,run,payload,ROOT
sys.path.insert(0,str(ROOT/"mcp_server"))
import gateway

def stamp(t):return t.strftime("%Y-%m-%dT%H:%M:%SZ")
def infra(t):
    row=lambda service:{"service":service,"http":200,"state":"running","health":"healthy","read_only":True,"privileged":False,"loopback_only":True,"memory_limit_mib":128,"secret":"raw-path"}
    return {"schema":1,"source":"local_operator_snapshot","captured_at":stamp(t),"production_enabled":False,"host":{"cpu_count":2,"load_1m":0.1,"ram_total_mib":4096,"ram_available_mib":3000,"disk_total_mib":30000,"disk_free_mib":20000,"swap_used_mib":0},"services":[row("legacy"),row("preview")],"release":{"application_baseline":"1.2.3","infrastructure_version":"1.1.8","mode":"offline-preview","commit":"a"*40},"secret":"raw-secret"}
def backup(t):
    return {"schema":1,"source":"local_backup_summary","captured_at":stamp(t),"storage_state":"observed","max_sets":5,"max_bytes":5*96*1024**2,"sets":[{"id":"private-id","bytes":100,"integrity":"local_manifest_match","resource_samples":2}],"total_bytes":100,"schedule":{"status":"verified","attempt_at":stamp(t),"last_success_id":"private-id"},"schedule_enabled_verified":False,"production_db_included":False,"offsite_verified":False}
class Gateway(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.tmp.name)
        self.now=dt.datetime.now(dt.timezone.utc)
    def tearDown(self):self.tmp.cleanup()
    def put(self,name,data):
        p=self.root/name
        p.write_text(json.dumps(data));p.chmod(0o600)
        return p
    def export(self,kind,data):
        p=subprocess.run([sys.executable,"-I","-B",str(ROOT/"mcp_server/gateway.py"),kind],input=json.dumps(data),capture_output=True,text=True,timeout=5)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertNotIn("private-id",p.stdout);self.assertNotIn("raw-secret",p.stdout);self.assertNotIn("raw-path",p.stdout);self.assertNotIn("a"*40,p.stdout)
        return self.put(kind,json.loads(p.stdout))
    def test_wire_fresh(self):
        i=self.export("infrastructure",infra(self.now));b=self.export("backup",backup(self.now))
        p,r=run([INIT,READY,request(2,"tools/call",{"name":"infrastructure_status"}),request(3,"tools/call",{"name":"backup_status"})],args=("--infra-snapshot",str(i),"--backup-snapshot",str(b)))
        self.assertEqual(p.returncode,0)
        x,y=payload(r[1]),payload(r[2])
        self.assertEqual(x["service_health"],"healthy");self.assertEqual(x["release"]["application_baseline"],"1.2.3")
        self.assertEqual(y["backup_count"],1);self.assertEqual(y["integrity_counts"]["local_manifest_match"],1)
        self.assertIsNone(y["timer_active"]);self.assertFalse(y["live"]);self.assertFalse(y["production_db_included"])
        self.assertNotIn(b"private-id",p.stdout+p.stderr)
    def test_stale_future(self):
        for kind,fn,delta,reason in [("infrastructure",infra,-301,"snapshot_stale"),("backup",backup,-901,"snapshot_stale"),("infrastructure",infra,60,"snapshot_from_future")]:
            p=self.put(kind,gateway.project(kind,fn(self.now+dt.timedelta(seconds=delta))))
            self.assertEqual(gateway.observe(kind,p,self.now)["reason"],reason)
    def test_invalid_files(self):
        raw=self.put("raw",infra(self.now))
        self.assertEqual(gateway.observe("infrastructure",raw,self.now)["reason"],"snapshot_invalid_or_unreadable")
        safe=self.export("infrastructure",infra(self.now))
        link=self.root/"link";link.symlink_to(safe)
        self.assertEqual(gateway.observe("infrastructure",link,self.now)["status"],"unavailable")
        safe.chmod(0o644)
        self.assertEqual(gateway.observe("infrastructure",safe,self.now)["status"],"unavailable")
        p=self.root/"fifo";os.mkfifo(p,0o600)
        self.assertEqual(gateway.observe("infrastructure",p,self.now)["status"],"unavailable")
    def test_degraded_unknown_and_failed(self):
        x=infra(self.now);x["services"][0]["http"]=None
        p=self.export("infrastructure",x);self.assertEqual(gateway.observe("infrastructure",p,self.now)["service_health"],"unknown")
        x["services"][0]["http"]=503
        p=self.export("infrastructure",x);self.assertEqual(gateway.observe("infrastructure",p,self.now)["service_health"],"degraded")
        x=backup(self.now);x["sets"][0]["integrity"]="failed"
        p=self.export("backup",x);self.assertEqual(gateway.observe("backup",p,self.now)["integrity_counts"]["failed"],1)
        x.update(storage_state="unavailable",sets=[],total_bytes=None)
        p=self.export("backup",x);self.assertIsNone(gateway.observe("backup",p,self.now)["backup_count"])
    def test_reject_invalid_projection(self):
        x=infra(self.now);x["host"]["ram_available_mib"]=99999
        with self.assertRaises(ValueError):gateway.project("infrastructure",x)
        x=backup(self.now);x["total_bytes"]=0
        with self.assertRaises(ValueError):gateway.project("backup",x)
        x=backup(self.now);x["production_db_included"]=True
        with self.assertRaises(ValueError):gateway.project("backup",x)
        with self.assertRaises(ValueError):gateway.decode(b'{"a":1,"a":2}')
        with self.assertRaises(ValueError):gateway.decode(b' '*32769)
if __name__=="__main__":unittest.main(verbosity=2)
