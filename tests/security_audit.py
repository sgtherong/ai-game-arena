#!/usr/bin/env python3
import hashlib,io,json,os,pathlib,sqlite3,subprocess,sys,tempfile,unittest,zipfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"security"))
import security_audit as a
import quarantine_store as q
import signed_handoff as h
KEY=b"k"*32
IMAGE="clamav/clamav@sha256:"+"a"*64
def sample(kind="scan_detected",sid="one"):
    return a.event("quarantine",sid,kind,100,"operator-private","case-private","a"*64)
def fixture():
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:z.writestr("index.html","<html>fixture</html>")
    return b.getvalue()
def scan(data,image,status="no_detection"):
    return {"sha256":hashlib.sha256(data).hexdigest(),"publish_allowed":False,"status":status,"structure":"structure_pass","scanner":{"image":image,"status":status,"exit_code":0 if status=="no_detection" else 1,"engine":"fixture"}}
class Tests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:",isolation_level=None);a.init(self.db)
    def tearDown(self):self.db.close()
    def test_redaction_and_alert(self):
        cp=a.append(self.db,KEY,[sample()])["checkpoint"]
        raw=self.db.execute("select body from security_audit121").fetchone()[0]
        for value in ("operator-private","case-private","a"*64):self.assertNotIn(value,raw)
        self.assertEqual(a.report(self.db,KEY,cp)["counts"]["critical"],1)
        self.assertFalse(a.report(self.db,KEY)["publication_authority"])
    def test_idempotent_conflict_atomicity(self):
        cp=a.append(self.db,KEY,[sample()])["checkpoint"]
        self.assertEqual(a.append(self.db,KEY,[sample()],cp)["added"],0)
        with self.assertRaisesRegex(ValueError,"Conflicting"):
            a.append(self.db,KEY,[sample(sid="two"),sample("scan_error")],cp)
        self.assertEqual(a.verify(self.db,KEY),cp)
    def test_tamper_and_wrong_key(self):
        cp=a.append(self.db,KEY,[sample()])["checkpoint"]
        with self.assertRaises(ValueError):a.verify(self.db,b"x"*32)
        with self.assertRaises(sqlite3.IntegrityError):self.db.execute("update security_audit121 set body='{}'")
        self.db.execute("drop trigger audit_no_update121")
        self.db.execute("update security_audit121 set body='{}'")
        with self.assertRaisesRegex(ValueError,"chain"):a.verify(self.db,KEY,cp)
    def test_truncation_requires_checkpoint(self):
        a.append(self.db,KEY,[sample()])
        cp=a.append(self.db,KEY,[sample(sid="two")])["checkpoint"]
        with self.assertRaises(sqlite3.IntegrityError):self.db.execute("delete from security_audit121 where seq=2")
        self.db.execute("drop trigger audit_no_delete121")
        self.db.execute("delete from security_audit121 where seq=2")
        self.assertEqual(a.verify(self.db,KEY)["seq"],1)
        with self.assertRaisesRegex(ValueError,"checkpoint"):a.verify(self.db,KEY,cp)
    def test_schema_and_quota(self):
        bad=sample();bad["secret"]="not allowed"
        with self.assertRaises(ValueError):a.append(self.db,KEY,[bad])
        with self.assertRaises(ValueError):a.append(self.db,KEY,[sample("unknown")])
        with self.assertRaisesRegex(ValueError,"capacity"):a.append(self.db,KEY,[sample(),sample(sid="two")],limit=1)
        self.assertEqual(a.verify(self.db,KEY)["seq"],0)
    def test_real_local_sources(self):
        with tempfile.TemporaryDirectory(dir=pathlib.Path.cwd()) as tmp:
            root=pathlib.Path(tmp);store=root/"store";store.mkdir(mode=0o700)
            db=q.open_store(store)
            try:
                result=q.submit(db,fixture(),IMAGE,"intake",now=100,scanner=scan)
                q.review(db,result["id"],"reviewer","accept","private note",now=101)
                h.init(db);priv=root/"key";pub=root/"pub"
                subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(priv)],check=True,capture_output=True)
                subprocess.run(["openssl","pkey","-in",str(priv),"-pubout","-out",str(pub)],check=True,capture_output=True)
                v="00000000-0000-4000-8000-000000000001";o="00000000-0000-4000-8000-000000000002"
                data=fixture();req=h.request(db,v,o,"fixture/game.zip",data,pub,IMAGE,now=100)
                body,sig=h.scanner_receipt(req,data,priv,pub,IMAGE,scan=scan,now=101)
                h.accept(db,body,sig,pub,IMAGE,now=102)
                rows=a.quarantine_events(db,"fixture")+a.handoff_events(db,"fixture")
                self.assertEqual(a.append(self.db,KEY,rows)["added"],5)
                self.assertEqual(a.append(self.db,KEY,rows)["added"],0)
                self.assertEqual(a.report(self.db,KEY)["sources"],{"quarantine":3,"handoff":2})
                raw="".join(x[0] for x in self.db.execute("select body from security_audit121"))
                for value in ("private note","fixture/game.zip",v,"intake","reviewer"):self.assertNotIn(value,raw)
            finally:db.close()
    def test_checkpoint_prefix_accepts_append(self):
        cp=a.append(self.db,KEY,[sample()])["checkpoint"]
        a.append(self.db,KEY,[sample(sid="two")],cp)
        self.assertEqual(a.verify(self.db,KEY,cp)["seq"],2)
if __name__=="__main__":
    os.umask(0o077)
    unittest.main(verbosity=2)
