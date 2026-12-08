#!/usr/bin/env python3
import hashlib,io,os,pathlib,sqlite3,subprocess,sys,tempfile,unittest,zipfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"security"))
import signed_handoff as h
from quarantine_store import open_store
IMAGE="clamav/clamav@sha256:"+"a"*64
V="00000000-0000-4000-8000-000000000001"
O="00000000-0000-4000-8000-000000000002"
PATH="fixture/game.zip"
def fixture():
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:z.writestr("index.html","<html>first party fixture</html>")
    return b.getvalue()
def mock(data,image,status="no_detection"):
    return {"sha256":hashlib.sha256(data).hexdigest(),"publish_allowed":False,"status":status,"structure":"structure_pass","scanner":{"image":image,"status":status,"exit_code":0 if status=="no_detection" else 1,"engine":"fixture"}}
def keys(root,name):
    priv=root/(name+".key");pub=root/(name+".pub")
    subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(priv)],check=True,capture_output=True)
    subprocess.run(["openssl","pkey","-in",str(priv),"-pubout","-out",str(pub)],check=True,capture_output=True)
    return priv,pub
class Handoff(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=pathlib.Path.cwd())
        root=pathlib.Path(self.tmp.name);self.priv,self.pub=keys(root,"scanner")
        self.store=root/"store";self.store.mkdir(mode=0o700)
        self.db=open_store(self.store);h.init(self.db);self.data=fixture()
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def request(self):return h.request(self.db,V,O,PATH,self.data,self.pub,IMAGE,now=100)
    def receipt(self,req,scanner=mock):return h.scanner_receipt(req,self.data,self.priv,self.pub,IMAGE,scan=scanner,now=101)
    def accept(self,b,s,now=102):return h.accept(self.db,b,s,self.pub,IMAGE,now=now)
    def read(self,sha,now=103,object_id=O):return h.verified_handoff(self.db,V,object_id,PATH,sha,self.pub,IMAGE,now=now)
    def test_signed_exact_bytes_and_replay(self):
        req=self.request();b,s=self.receipt(req)
        self.assertFalse(self.accept(b,s)["publish_allowed"])
        self.assertEqual(self.read(req["sha256"]),self.data)
        with self.assertRaisesRegex(ValueError,"replayed"):self.accept(b,s)
    def test_tamper_and_wrong_key(self):
        req=self.request();b,s=self.receipt(req)
        b["engine"]="changed"
        with self.assertRaisesRegex(ValueError,"signature"):self.accept(b,s)
        b,s=self.receipt(req)
        p,q=keys(pathlib.Path(self.tmp.name),"other")
        forged=h.sign(b,p)
        with self.assertRaisesRegex(ValueError,"signature"):self.accept(b,forged)
        with self.assertRaisesRegex(ValueError,"identity"):h.accept(self.db,b,s,q,IMAGE,now=102)
    def test_superseded_request(self):
        a=self.request();b,s=self.receipt(a);self.accept(b,s)
        new=self.request()
        with self.assertRaisesRegex(ValueError,"No current"):self.read(a["sha256"])
        with self.assertRaisesRegex(ValueError,"replayed"):self.accept(b,s)
        self.assertEqual(new["generation"],2)
        b,s=self.receipt(new,lambda d,i:mock(d,i,"detected"))
        self.assertEqual(self.accept(b,s)["status"],"detected")
        with self.assertRaises(ValueError):self.read(a["sha256"])
    def test_wrong_identity_and_expiry(self):
        req=self.request();b,s=self.receipt(req)
        with self.assertRaisesRegex(ValueError,"expired"):self.accept(b,s,now=701)
        self.accept(b,s)
        with self.assertRaisesRegex(ValueError,"identity"):self.read(req["sha256"],object_id=V)
        with self.assertRaises(ValueError):self.read(req["sha256"],now=103+h.RECEIPT_TTL)
        with self.assertRaisesRegex(ValueError,"identity"):self.read("f"*64)
    def test_input_and_image_mismatch(self):
        req=self.request()
        with self.assertRaisesRegex(ValueError,"input mismatch"):h.scanner_receipt(req,b"wrong",self.priv,self.pub,IMAGE,scan=mock,now=101)
        with self.assertRaisesRegex(ValueError,"identity"):h.scanner_receipt(req,self.data,self.priv,self.pub,"clamav/clamav@sha256:"+"b"*64,scan=mock,now=101)
    def test_immutable_and_readback_tamper(self):
        req=self.request();b,s=self.receipt(req);self.accept(b,s)
        with self.assertRaises(sqlite3.IntegrityError):self.db.execute("update handoff_packages set payload=?",(b"bad",))
        with self.assertRaises(sqlite3.IntegrityError):self.db.execute("delete from handoff_packages")
        # Simulate an owner-level bypass of local SQL protections.
        self.db.execute("drop trigger handoff_package_no_update")
        self.db.execute("update handoff_packages set payload=?",(b"x"*len(self.data),))
        with self.assertRaisesRegex(ValueError,"Stored package mismatch"):self.read(req["sha256"])
    def test_missing_clean_evidence(self):
        req=self.request();b,s=self.receipt(req,lambda d,i:{"status":"no_detection"})
        self.assertEqual(self.accept(b,s)["status"],"scan_error")
        with self.assertRaises(ValueError):self.read(req["sha256"])
    def test_content_address_dedup(self):
        self.request();self.request()
        self.assertEqual(self.db.execute("select count(*) from handoff_packages").fetchone()[0],1)
if __name__=="__main__":
    os.umask(0o077)
    unittest.main(verbosity=2)
