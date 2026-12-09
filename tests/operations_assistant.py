#!/usr/bin/env python3
import datetime as dt,json,pathlib,sys,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from mcp_gateway import infra,backup,gateway,ROOT,INIT,READY,request,run,payload
class Assistant(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name)
        self.now=dt.datetime.now(dt.timezone.utc)
    def tearDown(self):self.tmp.cleanup()
    def put(self,kind,x):
        p=self.root/kind;p.write_text(json.dumps(gateway.project(kind,x)));p.chmod(0o600);return str(p)
    def invoke(self,topic="overview",args=(),profile="operations",extra=None):
        d={"topic":topic}
        if extra:d.update(extra)
        p,r=run([INIT,READY,request(2,"tools/list"),request(3,"tools/call",{"name":"operations_assess","arguments":d})],args=("--profile",profile,*args))
        self.assertEqual(p.returncode,0,p.stderr)
        return p,r[1]["result"]["tools"],r[2]
    def test_access_and_registry(self):
        for profile in ("public","creator","operator","diagnostic"):
            p,tools,r=self.invoke(profile=profile)
            self.assertNotIn("operations_assess",[t["name"] for t in tools])
            self.assertTrue(r["result"]["isError"])
        p,tools,r=self.invoke()
        self.assertEqual(len(tools),6);self.assertIn("operations_assess",[t["name"] for t in tools])
        self.assertNotIn("review_status",[t["name"] for t in tools])
        self.assertEqual(payload(r)["status"],"unavailable")
    def test_observed_and_priorities(self):
        x=infra(self.now);x["services"][0]["http"]=503
        b=backup(self.now);b["sets"]=[{"id":"private-id","bytes":100,"integrity":"failed" if j==0 else "local_manifest_match"} for j in range(5)];b["total_bytes"]=500
        args=("--infra-snapshot",self.put("infrastructure",x),"--backup-snapshot",self.put("backup",b))
        p,_,r=self.invoke("priority",args)
        y=payload(r);self.assertEqual(y["status"],"observed")
        self.assertEqual(y["facts"]["backup"]["remaining_slots"],0)
        self.assertEqual({v["id"] for v in y["findings"] if v["severity"]=="critical"},{"http_failure","backup_full","backup_integrity"})
        self.assertFalse(y["write_access"]);self.assertFalse(y["root_cause_confirmed"]);self.assertFalse(y["mcp_diagnostic_included"])
        self.assertIsNone(y["facts"]["backup"]["timer_active"])
        for value in (b"private-id",b"raw-path",b"raw-secret",b"a"*40):self.assertNotIn(value,p.stdout+p.stderr)
    def test_stale_partial_and_scope(self):
        args=("--infra-snapshot",self.put("infrastructure",infra(self.now-dt.timedelta(seconds=301))),"--backup-snapshot",self.put("backup",backup(self.now)))
        _,_,r=self.invoke("overview",args);y=payload(r)
        self.assertEqual(y["status"],"partial");self.assertNotIn("infrastructure",y["facts"])
        _,_,r=self.invoke("backup",args);self.assertEqual(payload(r)["coverage"],{"backup":"observed"})
    def test_invalid_args(self):
        for topic,extra in (("restart",None),("backup",{"path":"/private/secret"}),("backup",{"role":"admin"})):
            p,_,r=self.invoke(topic,extra=extra)
            self.assertTrue(r["result"]["isError"]);self.assertNotIn(b"/private/secret",p.stdout+p.stderr)
if __name__=="__main__":unittest.main(verbosity=2)
