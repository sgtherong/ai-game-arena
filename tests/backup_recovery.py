import pathlib,sys,unittest,tempfile,os,json,sqlite3,contextlib
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"infrastructure"))
import backup_recovery as b
import resource_history as h
import deploy
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=pathlib.Path.cwd())
        self.root=pathlib.Path(self.tmp.name);self.live=self.root/"infra-preview"
        self.live.mkdir();(self.live/"releases").mkdir();(self.live/".lock").touch()
        (self.root/"backups").mkdir();(self.root/"resource-history").mkdir()
        self.current=self.release("a");self.previous=self.release("b")
        (self.live/"state.json").write_text(json.dumps({"current":str(self.current),"previous":str(self.previous)}))
        (self.live/"history.jsonl").write_text(json.dumps({"event":"failed","timestamp":"2026-12-09T00:00:00+00:00","target":self.current.name,"error":"PRIVATE ERROR"})+"\n")
        with contextlib.closing(h.connect(self.root/"resource-history",True)) as db:
            db.execute("insert into samples values(?,?,?,?,?,?,?,?)",(1796774400,1796774400,.1,85,69,0,1,1))
    def tearDown(self):self.tmp.cleanup()
    def release(self,c):
        p=self.live/"releases"/(c*40+"-"+"d"*64);(p/"web").mkdir(parents=True)
        (p/"web/config.js").write_bytes(deploy.OFFLINE)
        (p/"web/index.html").write_text("synthetic fixture")
        (p/"compose.yaml").write_bytes(deploy.TRUSTED_COMPOSE)
        (p/"deployment.json").write_text(json.dumps({"commit":c*40,"image":"nginx@sha256:"+"d"*64,"mode":"offline-preview","production_enabled":False}))
        (p/"manifest.json").write_text(json.dumps(deploy.manifest(p)))
        return p
    def create(self):return b.create(self.root)
    def path(self,x):return self.root/"backups"/x["backup"]
    def test_create_verify_drill(self):
        before=(self.live/"state.json").read_bytes()
        x=self.create();p=self.path(x)
        self.assertEqual(x["resource_samples"],1)
        self.assertNotIn("PRIVATE", (p/"deployment-history.json").read_text())
        self.assertTrue(b.verify_set(p,x["manifest_sha256"])["verified"])
        d=b.drill(self.root,x["backup"],x["manifest_sha256"])
        self.assertTrue(d["temporary_copy_removed"]);self.assertFalse(d["service_activation"])
        self.assertEqual(before,(self.live/"state.json").read_bytes())
        self.assertEqual((p/"resource.sqlite3").stat().st_mode&0o777,0o600)
    def test_tamper(self):
        x=self.create();p=self.path(x);(p/"resource.sqlite3").write_bytes(b"tamper")
        with self.assertRaises(ValueError):b.verify_set(p,x["manifest_sha256"])
    def test_digest(self):
        x=self.create()
        with self.assertRaises(ValueError):b.verify_set(self.path(x),"0"*64)
    def test_extra_file(self):
        x=self.create();p=self.path(x);(p/"extra").touch()
        with self.assertRaises(ValueError):b.verify_set(p,x["manifest_sha256"])
    def test_source_tamper(self):
        (self.current/"web/config.js").write_text("live")
        with self.assertRaises(ValueError):self.create()
        self.assertFalse(any(p.name.startswith(".pending") for p in (self.root/"backups").iterdir()))
    def test_symlink(self):
        (self.current/"extra").symlink_to("/etc/passwd")
        with self.assertRaises(ValueError):self.create()
    def test_quota(self):
        self.create()
        with patch.object(b,"MAX_SETS",1):
            with self.assertRaisesRegex(ValueError,"quota"):self.create()
    def test_invalid_state_path(self):
        (self.live/"state.json").write_text(json.dumps({"current":"/tmp/"+self.current.name,"previous":str(self.previous)}))
        with self.assertRaises(ValueError):self.create()
if __name__=="__main__":
    os.umask(0o077);unittest.main(verbosity=2)
