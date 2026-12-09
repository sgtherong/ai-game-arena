#!/usr/bin/env python3
import json,os,pathlib,subprocess,sys,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from mcp_game_gateway import OWNER,OTHER,V1,V2,row,raw,gg
from mcp_server import ROOT
class Diagnostic(unittest.TestCase):
    def run_report(self,args=()):
        p=subprocess.run([sys.executable,"-I","-B",str(ROOT/"mcp_server/diagnostic.py"),*args],capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)
        for secret in (OWNER,OTHER,V1,V2,"never-export-this","/private/evidence"):
            self.assertNotIn(secret,p.stdout+p.stderr)
        return json.loads(p.stdout)
    def test_disconnected(self):
        x=self.run_report()
        self.assertEqual(len(x["tools"]),6);self.assertEqual(len(x["audit"]),6)
        self.assertEqual([v["data"] for v in x["tools"]],["local","demo","demo","unavailable","unavailable","unavailable"])
        self.assertTrue(all(v["probe"]=="passed" for v in x["tools"]))
        self.assertFalse(x["production_access"])
    def test_synthetic_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);rows=[row("own",V1),row("other",V2,OTHER,status="pending")]
            for kind,scope in (("catalog",None),("reviews",OWNER)):
                f=p/kind;f.write_text(json.dumps(gg.project(kind,raw(rows),scope)));f.chmod(0o600)
            x=self.run_report(("--catalog-snapshot",str(p/"catalog"),"--review-snapshot",str(p/"reviews"),"--review-scope",OWNER))
            self.assertEqual([v["data"] for v in x["tools"]][1:4],["synthetic"]*3)
            self.assertNotIn("own",json.dumps(x).replace("unknown",""))
            x=self.run_report(("--catalog-snapshot",str(p/"catalog"),"--review-snapshot",str(p/"reviews"),"--review-scope",OTHER))
            self.assertEqual(x["tools"][3]["data"],"unavailable")
if __name__=="__main__":unittest.main(verbosity=2)
