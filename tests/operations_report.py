#!/usr/bin/env python3
import datetime as dt
import json,pathlib,sys,tempfile,unittest,subprocess
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from mcp_gateway import infra,backup,gateway,ROOT
sys.path.insert(0,str(ROOT/"mcp_server"))
import operations_report as report
from unittest.mock import patch
class Operations(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.tmp.name)
        self.now=dt.datetime.now(dt.timezone.utc)
    def tearDown(self):self.tmp.cleanup()
    def write(self,kind,x):
        p=self.root/kind;p.write_text(json.dumps(gateway.project(kind,x)));p.chmod(0o600);return p
    def test_observed(self):
        i=self.write("infrastructure",infra(self.now));b=self.write("backup",backup(self.now))
        x=report.build(i,b)
        self.assertEqual(x["infrastructure"]["health"],"healthy")
        self.assertEqual(x["backup"]["count"],1);self.assertEqual(x["backup"]["failed"],0)
        self.assertIsNone(x["backup"]["timer_active"]);self.assertEqual(x["mcp"]["passed"],6)
        self.assertFalse(x["production_access"]);self.assertFalse(x["live"])
        for secret in ("private-id","raw-secret","raw-path","a"*40):
            self.assertNotIn(secret,json.dumps(x))
    def test_unknown_and_stale(self):
        i=self.write("infrastructure",infra(self.now-dt.timedelta(seconds=301)))
        x=report.build(i,None)
        self.assertIsNone(x["infrastructure"]);self.assertIsNone(x["backup"])
        with patch.object(report.diagnostic,"diagnostic",side_effect=ValueError("secret")):
            x=report.build(None,None);self.assertIsNone(x["mcp"]);self.assertNotIn("secret",json.dumps(x))
    def test_failed_and_full(self):
        raw=backup(self.now)
        raw["sets"]=[{"id":"private-"+str(n),"bytes":100,"integrity":"failed" if n==0 else "local_manifest_match"} for n in range(5)]
        raw["total_bytes"]=500
        b=self.write("backup",raw)
        x=report.build(None,b)
        self.assertEqual(x["backup"]["count"],5);self.assertEqual(x["backup"]["failed"],1)
        self.assertEqual(x["backup"]["total_bytes"],500)
    def test_cli(self):
        p=subprocess.run([sys.executable,"-I","-B",str(ROOT/"mcp_server/operations_report.py")],capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)
        x=json.loads(p.stdout);self.assertEqual(x["source"],"local_operations_report")
        self.assertIsNone(x["infrastructure"]);self.assertIsNone(x["backup"])
if __name__=="__main__":unittest.main(verbosity=2)
