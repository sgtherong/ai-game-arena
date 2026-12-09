#!/usr/bin/env python3
"""Local profile enforcement and bounded session tests."""
import contextlib,io,json,pathlib,subprocess,sys,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from mcp_server import INIT,READY,request,run,payload,ROOT,SERVER
from mcp_game_gateway import OWNER,V1,row,raw,gg
sys.path.insert(0,str(ROOT/"mcp_server"))
import server
def invoke(name,args=None):
    return request(3,"tools/call",{"name":name,"arguments":args or {}})
class Profiles(unittest.TestCase):
    def test_default_public(self):
        msgs=[INIT,READY,request(2,"tools/list"),invoke("backup_status"),invoke("platform_info")]
        p=subprocess.run([sys.executable,"-I","-B",str(SERVER)],input="".join(json.dumps(x)+"\n" for x in msgs),text=True,capture_output=True,timeout=5)
        self.assertEqual(p.returncode,0,p.stderr)
        r=[json.loads(l) for l in p.stdout.splitlines()]
        self.assertEqual({v["name"] for v in r[1]["result"]["tools"]},server.PUBLIC)
        self.assertTrue(r[2]["result"]["isError"])
        self.assertEqual(payload(r[3])["profile"],"public")
    def test_profile_registry_and_direct_denial(self):
        for profile,allowed in server.PROFILES.items():
            calls=[invoke(n,{"game_id":"neon"} if n in ("game_detail","review_status") else {}) for n in server.SCHEMAS]
            p,r=run([INIT,READY,request(2,"tools/list"),*calls],args=("--profile",profile))
            self.assertEqual(p.returncode,0)
            self.assertEqual({v["name"] for v in r[1]["result"]["tools"]},allowed)
            self.assertEqual([n for n,v in zip(server.SCHEMAS,r[2:]) if not v["result"]["isError"]],list(n for n in server.SCHEMAS if n in allowed))
        spoof=json.loads(json.dumps(INIT));spoof["params"]["clientInfo"]["name"]="admin"
        p,r=run([spoof,READY,request(2,"tools/call",{"name":"backup_status","arguments":{},"_meta":{"role":"admin","profile":"operator"}})],args=("--profile","public"))
        self.assertEqual(payload(r[1]),{"error":"tool_not_available"})
        self.assertNotIn(b"admin",p.stderr)
    def test_startup_scope(self):
        for args in [("--profile","public","--backup-snapshot","/tmp/backup.json"),("--profile","operator","--review-snapshot","/tmp/review.json","--review-scope",OWNER),("--profile","creator","--infra-snapshot","/tmp/infra.json")]:
            p,r=run([INIT],args=args)
            self.assertEqual(p.returncode,2);self.assertEqual(r,[])
    def test_review_real_data_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)/"reviews.json"
            x=raw([row("own",V1)])
            x["environment"]="operator-approved"
            p.write_text(json.dumps(gg.project("reviews",x,OWNER)));p.chmod(0o600)
            proc,r=run([INIT,READY,invoke("review_status",{"game_id":"own","version_id":V1})],args=("--profile","creator","--review-snapshot",str(p),"--review-scope",OWNER))
            self.assertEqual(proc.returncode,0)
            self.assertEqual(payload(r[1])["reason"],"review_source_not_authorized")
            self.assertIsNone(payload(r[1])["CQS"])
    def test_rate_window_and_session_cap(self):
        now=[0.0]
        session=server.Session(profile="public",clock=lambda:now[0])
        with contextlib.redirect_stderr(io.StringIO()):
            session.handle(INIT);session.handle(READY)
            for _ in range(4):
                for _ in range(server.CALLS_PER_MINUTE):
                    self.assertFalse(session.handle(invoke("platform_info"))["result"]["isError"])
                self.assertEqual(payload(session.handle(invoke("platform_info"))),{"error":"call_limit_reached"})
                now[0]+=60
            self.assertEqual(payload(session.handle(invoke("platform_info"))),{"error":"call_limit_reached"})
        p,r=run([INIT,READY,*[invoke("backup_status") for _ in range(31)]],args=("--profile","public"))
        self.assertEqual(payload(r[-1]),{"error":"call_limit_reached"})
    def test_message_limit_and_new_session(self):
        p,r=run([{"jsonrpc":"2.0","method":"notifications/initialized"}]*512,args=("--profile","public"))
        self.assertEqual(p.returncode,2);self.assertEqual(r,[])
        self.assertIn(b"session_limit",p.stderr)
        p,r=run([INIT,READY,invoke("platform_info")],args=("--profile","public"))
        self.assertEqual(p.returncode,0);self.assertFalse(r[1]["result"]["isError"])
if __name__=="__main__":unittest.main(verbosity=2)
