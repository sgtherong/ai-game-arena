import pathlib,sys,sqlite3,unittest,json,tempfile,os,subprocess
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"security"))
import security_audit as a
import export_audit_summary as e
K=b"k"*32
class Tests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:",isolation_level=None);a.init(self.db)
        self.cp=a.append(self.db,K,[a.event("quarantine","1","scan_detected",100,"operator","case","a"*64),a.event("database","2","review_reject",101,"reviewer","version","a"*64)])["checkpoint"]
    def tearDown(self):self.db.close()
    def test_summary(self):
        s=e.summary(self.db,K,self.cp,now=102)
        self.assertEqual(s["counts"],{"info":0,"warning":0,"high":1,"critical":1})
        self.assertEqual(s["verification"],"external_checkpoint_prefix_match")
        self.assertFalse(s["source_completeness"]);self.assertFalse(s["publication_authority"])
        raw=json.dumps(s)
        for v in ("operator","reviewer","a"*64,self.cp["head"]):self.assertNotIn(v,raw)
        self.assertEqual(s["recent_alerts"][0]["package_ref"],s["recent_alerts"][1]["package_ref"])
    def test_local_only(self):
        s=e.summary(self.db,K,now=102)
        self.assertEqual(s["verification"],"local_chain_only");self.assertIsNone(s["checkpoint_seq"])
    def test_wrong_key_and_checkpoint(self):
        for key,cp in [(b"x"*32,self.cp),(K,{"seq":2,"head":"0"*64}),(K,{"seq":3,"head":self.cp["head"]})]:
            with self.assertRaises(ValueError):e.summary(self.db,key,cp)
    def test_tampering(self):
        self.db.execute("drop trigger audit_no_update121")
        self.db.execute("update security_audit121 set body='{}' where seq=1")
        with self.assertRaises(ValueError):e.summary(self.db,K)
    def test_valid_empty_is_not_coverage(self):
        db=sqlite3.connect(":memory:",isolation_level=None);a.init(db)
        try:
            s=e.summary(db,K);self.assertEqual(s["event_count"],0);self.assertFalse(s["source_completeness"])
        finally:db.close()
    def test_cli_private_backup(self):
        with tempfile.TemporaryDirectory(dir=pathlib.Path.cwd()) as tmp:
            root=pathlib.Path(tmp);backup=root/"audit.db";key=root/"key";cp=root/"checkpoint"
            target=sqlite3.connect(backup);self.db.backup(target);target.close()
            key.write_bytes(K);cp.write_text(json.dumps(self.cp))
            for p in (backup,key,cp):p.chmod(0o600)
            before=backup.read_bytes()
            cmd=[sys.executable,"-I",str(pathlib.Path(__file__).resolve().parents[1]/"security/export_audit_summary.py"),"--backup",str(backup),"--key-file",str(key),"--checkpoint",str(cp)]
            out=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(out.returncode,0,out.stderr);self.assertEqual(json.loads(out.stdout)["event_count"],2)
            self.assertEqual(before,backup.read_bytes())
            key.chmod(0o644)
            bad=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(bad.returncode,2);self.assertEqual(bad.stdout,"")
if __name__=="__main__":unittest.main(verbosity=2)
