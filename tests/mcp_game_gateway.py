#!/usr/bin/env python3
import datetime as dt
import json,pathlib,sys,tempfile,unittest,subprocess
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from mcp_server import INIT,READY,request,run,payload,ROOT
sys.path.insert(0,str(ROOT/"mcp_server"))
import game_gateway as gg
OWNER="11111111-1111-4111-8111-111111111111"
OTHER="22222222-2222-4222-8222-222222222222"
V1="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
V2="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
def row(game,version,owner=OWNER,**kw):
    return {**{"game_id":game,"version_id":version,"owner_id":owner,"name":"Demo "+game,"version":"1.0","genre":"Action","kind":"zip","status":"approved","active":True,"paused":False,"owner_public_eligible":True,"ai_status":"passed","ai_score":88,"cqs_status":"completed","cqs_score":75,"cqs_grade":"B","runtime_status":"passed","rqs_score":80,"rqs_policy":"rqs-observation-v1","release_class":"service","report":"never-export-this","path":"/private/evidence"},**kw}
def raw(rows,age=0):
    return {"schema":1,"source":"operator_game_export","environment":"synthetic","captured_at":(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=age)).strftime("%Y-%m-%dT%H:%M:%SZ"),"rows":rows}
class GameGateway(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def put(self,kind,rows,scope=None,age=0):
        p=self.root/kind;p.write_text(json.dumps(gg.project(kind,raw(rows,age),scope)));p.chmod(0o600);return p
    def wire(self,args,calls):
        p,r=run([INIT,READY]+[request(i+2,"tools/call",{"name":n,"arguments":v}) for i,(n,v) in enumerate(calls)],args=args)
        self.assertEqual(p.returncode,0)
        self.assertNotIn(b"never-export-this",p.stdout+p.stderr)
        self.assertNotIn(b"/private/evidence",p.stdout+p.stderr)
        self.assertNotIn(OWNER.encode(),p.stdout+p.stderr)
        self.assertNotIn(OTHER.encode(),p.stdout+p.stderr)
        return r[1:]
    def test_public_catalog(self):
        rows=[row("public",V1),row("pending",V2,status="pending"),row("paused",V2,paused=True),row("inactive",V2,active=False),row("suspended",V2,owner_public_eligible=False)]
        p=self.put("catalog",rows)
        r=self.wire(("--catalog-snapshot",str(p)),[("game_catalog",{}),("game_detail",{"game_id":"public"}),("game_detail",{"game_id":"pending"}),("review_status",{"game_id":"public","version_id":V1})])
        self.assertEqual([v["game_id"] for v in payload(r[0])["games"]],["public"])
        self.assertEqual(payload(r[1])["game"]["version_id"],V1)
        self.assertIsNone(payload(r[2])["game"])
        self.assertEqual(payload(r[3])["status"],"unavailable")
    def test_scoped_exact_version(self):
        p=self.put("reviews",[row("own",V1),row("own",V2,OTHER),row("other",V2,OTHER)],OWNER)
        calls=[("review_status",{"game_id":"own","version_id":V1}),("review_status",{"game_id":"own","version_id":V2}),("review_status",{"game_id":"other","version_id":V2}),("review_status",{"game_id":"own"}),("review_status",{"game_id":"own","version_id":V2,"role":"admin"})]
        r=self.wire(("--review-snapshot",str(p),"--review-scope",OWNER),calls)
        self.assertEqual(payload(r[0])["CQS"]["score"],75)
        self.assertEqual(payload(r[0])["RQS"]["score"],80)
        self.assertEqual(payload(r[1]),payload(r[2]))
        self.assertEqual(payload(r[1])["reason"],"not_found_or_not_authorized")
        self.assertEqual(payload(r[3])["reason"],"version_required")
        self.assertTrue(r[4]["result"]["isError"])
        self.assertEqual(gg.observe("reviews",p,OTHER)[1],"snapshot_invalid_or_unreadable")
    def test_stale_and_scores(self):
        p=self.put("catalog",[row("public",V1)],age=301)
        self.assertIsNone(gg.catalog(p)["games"])
        self.assertEqual(gg.catalog(p)["reason"],"snapshot_stale")
        p=self.put("reviews",[row("own",V1,ai_status="waiting",cqs_status="running",rqs_policy="other")],OWNER)
        x=gg.reviews(p,OWNER,{"game_id":"own","version_id":V1})
        self.assertTrue(all(x[k]["score"] is None for k in ("SQS","CQS","RQS")))
        self.assertIsNone(x["CQS"]["grade"])
    def test_reject_raw_duplicate_and_scope(self):
        p=self.root/"raw";p.write_text(json.dumps(raw([row("own",V1)])));p.chmod(0o600)
        self.assertEqual(gg.observe("catalog",p)[1],"snapshot_invalid_or_unreadable")
        with self.assertRaises(ValueError):gg.project("catalog",raw([row("same",V1),row("same",V2)]))
        with self.assertRaises(ValueError):gg.project("reviews",raw([row("own",V1)]),"bad")
        with self.assertRaises(ValueError):gg.project("reviews",raw([row("own",V1,cqs_score=101)]),OWNER)
        proc=subprocess.run([sys.executable,"-I","-B",str(ROOT/"mcp_server/game_gateway.py"),"reviews","--scope",OWNER],input=json.dumps(raw([row("own",V1),row("other",V2,OTHER)])),text=True,capture_output=True,timeout=5)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(len(json.loads(proc.stdout)["rows"]),1)
        self.assertNotIn(OTHER,proc.stdout);self.assertNotIn("never-export-this",proc.stdout)
if __name__=="__main__":unittest.main(verbosity=2)
