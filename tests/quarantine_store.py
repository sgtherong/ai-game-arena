#!/usr/bin/env python3
import hashlib,io,pathlib,sys,tempfile,unittest,zipfile,sqlite3,os
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"security"))
import quarantine_store as q
IMAGE="clamav/clamav@sha256:"+"a"*64
def data():
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:z.writestr("index.html","<html>fixture</html>")
    return b.getvalue()
def scan(payload,image,status="no_detection"):
    return {"sha256":hashlib.sha256(payload).hexdigest(),"publish_allowed":False,"status":status,"structure":"structure_pass","scanner":{"image":image,"status":status,"exit_code":0 if status=="no_detection" else 1,"engine":"fixture"}}
class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=pathlib.Path.cwd());self.root=pathlib.Path(self.tmp.name)
        self.db=q.open_store(self.root)
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def submit(self,**kw):return q.submit(self.db,data(),IMAGE,"intake",now=100,scanner=scan,**kw)
    def test_approval_is_not_publication(self):
        a=self.submit();self.assertEqual(a["state"],"awaiting_security_review");self.assertFalse(a["publish_allowed"])
        with self.assertRaisesRegex(ValueError,"differ"):q.review(self.db,a["id"],"intake","accept","ok",now=101)
        b=q.review(self.db,a["id"],"reviewer","accept","synthetic review",now=101)
        self.assertEqual(b["state"],"review_recorded");self.assertFalse(b["publish_allowed"])
        with self.assertRaises(ValueError):q.review(self.db,a["id"],"third","accept","again",now=102)
        self.assertEqual(self.db.execute("select count(*) from events").fetchone()[0],3)
    def test_detected_error_reject(self):
        for status in ("detected","scan_error","structure_rejected"):
            a=q.submit(self.db,data(),IMAGE,"intake",now=100,scanner=lambda d,i:scan(d,i,status))
            with self.assertRaisesRegex(ValueError,"Fresh"):q.review(self.db,a["id"],"reviewer","accept","bad",now=101)
            self.assertEqual(q.review(self.db,a["id"],"reviewer","reject","blocked",now=101)["state"],"review_rejected")
    def test_invalid_report_and_interrupt(self):
        a=q.submit(self.db,data(),IMAGE,"intake",now=100,scanner=lambda d,i:{"status":"no_detection"})
        self.assertEqual(a["status"],"scan_error")
        def stop(*a):raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):q.submit(self.db,data(),IMAGE,"intake",now=100,scanner=stop)
        cid=self.db.execute("select id from cases where status='pending'").fetchone()[0]
        with self.assertRaises(ValueError):q.review(self.db,cid,"reviewer","accept","pending",now=101)
    def test_limits_and_purge(self):
        a=self.submit(max_bytes=len(data()),max_cases=2)
        with self.assertRaisesRegex(ValueError,"quota"):self.submit(max_bytes=len(data()))
        self.assertEqual(q.purge(self.db,"ops",now=100+q.TTL-1)["expired_payloads"],0)
        self.assertEqual(q.purge(self.db,"ops",now=100+q.TTL)["expired_payloads"],1)
        self.assertEqual(q.summary(self.db)["payload_bytes"],0)
        self.assertEqual(q.public(q.row(self.db,a["id"]))["state"],"expired")
        with self.assertRaises(ValueError):q.review(self.db,a["id"],"reviewer","accept","expired",now=100+q.TTL)
        self.submit(max_bytes=len(data()),max_cases=2)
        with self.assertRaisesRegex(ValueError,"quota"):self.submit(max_cases=2)
    def test_stale_or_tamper(self):
        a=self.submit()
        with self.assertRaisesRegex(ValueError,"Fresh"):q.review(self.db,a["id"],"reviewer","accept","stale",now=100+q.REVIEW_WINDOW+1)
        self.db.execute("update cases set payload=? where id=?",(b"changed",a["id"]))
        with self.assertRaisesRegex(ValueError,"hash"):q.review(self.db,a["id"],"reviewer","accept","tamper",now=101)
    def test_private_path(self):
        self.root.chmod(0o755)
        with self.assertRaisesRegex(ValueError,"Owner-only"):q.open_store(self.root)
        self.root.chmod(0o700)
        self.assertEqual((self.root/"quarantine.sqlite3").stat().st_mode&0o777,0o600)
if __name__=="__main__":
    os.umask(0o077)
    unittest.main(verbosity=2)
