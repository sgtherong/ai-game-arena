import pathlib,sys,unittest,tempfile,json,hashlib,os,fcntl
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"infrastructure"))
import snapshot as s
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.tmp.name)/"infra-preview";self.root.mkdir()
        (self.root/"releases").mkdir();(self.root/".lock").touch()
        self.uid=os.geteuid()
        self.cur=self.make("a","1.2.2");self.prev=self.make("b","1.2.1")
        (self.root/"state.json").write_text(json.dumps({"current":str(self.cur),"previous":str(self.prev)}))
        (self.root/"history.jsonl").write_text(json.dumps({"event":"failed","timestamp":"2026-12-09T00:00:00+00:00","target":self.cur.name,"error":"PRIVATE secret /path"})+"\n"+json.dumps({"event":"activated","timestamp":"2026-12-09T00:01:00+00:00","target":self.prev.name})+"\n")
    def tearDown(self):self.tmp.cleanup()
    def make(self,letter,version):
        p=self.root/"releases"/(letter*40+"-"+"c"*64);(p/"web").mkdir(parents=True)
        (p/"deployment.json").write_text(json.dumps({"commit":letter*40,"image":"nginx@sha256:"+"c"*64,"mode":"offline-preview","production_enabled":False,"application_baseline":version}))
        (p/"web/config.js").write_bytes(b"window.ARENA_CONFIG = {}; // Infrastructure preview: no Supabase connection.\n")
        (p/"manifest.json").write_text(json.dumps({f.relative_to(p).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in p.rglob("*") if f.is_file()}))
        return p
    def read(self):
        # Only fixture ancestor checks are mocked: real root and all children still checked.
        orig=s.secure_stat
        def local(p,uid,directory=False):
            if p in self.root.parents:return p.stat()
            return orig(p,uid,directory)
        with patch.object(s,"secure_stat",side_effect=local):return s.deployment(self.root,self.uid)
    def test_consistency_and_redaction(self):
        d=self.read();self.assertEqual(d["state"],"observed");self.assertEqual(d["current"]["integrity"],"manifest_match");self.assertEqual(d["previous"]["integrity"],"manifest_match")
        self.assertEqual(len(d["events"]),2);self.assertNotIn("PRIVATE",json.dumps(d));self.assertNotIn(str(self.root),json.dumps(d))
    def test_tamper(self):
        (self.prev/"web/config.js").write_text("changed")
        self.assertEqual(self.read()["previous"]["integrity"],"failed")
    def test_symlink(self):
        (self.cur/"extra").symlink_to("/etc/passwd")
        self.assertEqual(self.read()["current"]["integrity"],"failed")
    def test_path_escape(self):
        (self.root/"state.json").write_text(json.dumps({"current":"/tmp/"+self.cur.name}))
        self.assertEqual(self.read()["state"],"unavailable")
    def test_lock_busy(self):
        with (self.root/".lock").open("rb") as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(self.read()["state"],"unavailable")
    def test_history_tail(self):
        with (self.root/"history.jsonl").open("a") as f:
            for _ in range(55):f.write(json.dumps({"event":"attempt","timestamp":"2026-12-09T00:01:00+00:00","target":self.cur.name})+"\n")
            f.write("bad line\n")
        d=self.read();self.assertEqual(len(d["events"]),50);self.assertTrue(d["history_partial"]);self.assertEqual(d["skipped"],1)
    def test_untrusted_root(self):
        self.root.chmod(0o777)
        self.assertEqual(self.read()["state"],"unavailable")
if __name__=="__main__":unittest.main(verbosity=2)
