#!/usr/bin/env python3
import contextlib,json,os,pathlib,sys,tempfile,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"infrastructure"))
import backup_external as e
import backup_recovery as b
import deploy,resource_history as h
class External(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="agn-external-test-",dir=pathlib.Path.home().resolve())
        self.root=pathlib.Path(self.tmp.name)/"source";self.root.mkdir(mode=0o700)
        self.dest=pathlib.Path(self.tmp.name)/"destination";self.dest.mkdir(mode=0o700)
        for d in ("backups","infra-preview","resource-history"):
            (self.root/d).mkdir(mode=0o700)
        live=self.root/"infra-preview";(live/"releases").mkdir()
        (live/".lock").touch(mode=0o600);(live/"history.jsonl").touch(mode=0o600)
        refs={}
        for k,c in (("current","a"),("previous","b")):
            p=live/"releases"/(c*40+"-"+"d"*64);(p/"web").mkdir(parents=True)
            (p/"web/config.js").write_bytes(deploy.OFFLINE)
            (p/"web/index.html").write_text("fixture")
            (p/"compose.yaml").write_bytes(deploy.TRUSTED_COMPOSE)
            (p/"deployment.json").write_text(json.dumps({"commit":c*40,"image":"nginx@sha256:"+"d"*64,"mode":"offline-preview","production_enabled":False}))
            (p/"manifest.json").write_text(json.dumps(deploy.manifest(p)))
            refs[k]=str(p)
        (live/"state.json").write_text(json.dumps(refs))
        with contextlib.closing(h.connect(self.root/"resource-history",True)):pass
        x=b.create(self.root);self.name=x["backup"];self.sha=x["manifest_sha256"];self.src=self.root/"backups"/self.name
    def tearDown(self):self.tmp.cleanup()
    def copy(self):return e.copy_verified(self.src,self.dest,self.name,self.sha)
    def test_independent_drill(self):
        before=(self.root/"infra-preview/state.json").read_bytes()
        r=self.copy()
        self.assertTrue(r["copied"] and r["source_preserved"])
        self.assertFalse(r["offsite_verified"])
        self.assertEqual(before,(self.root/"infra-preview/state.json").read_bytes())
        self.assertTrue(b.verify_set(self.src,self.sha)["verified"])
        # Simulate loss of source in synthetic fixture only, without deleting it.
        self.root.rename(self.root.with_name("source-offline"))
        v=e.verify_external(self.dest,self.name,self.sha,True)
        self.assertTrue(v["verified"] and v["isolated_copy_drill"])
        self.assertFalse(v["source_host_required"] or v["service_activation"] or v["production_db_included"])
        self.assertEqual({p.name for p in self.dest.iterdir()},{".lock",self.name})
    def test_same_filesystem_blocked(self):
        with self.assertRaises(ValueError):e.separate(self.root,self.dest)
        self.assertEqual(list(self.dest.iterdir()),[])
    def test_bad_digest_and_tamper(self):
        with self.assertRaises(ValueError):e.copy_verified(self.src,self.dest,self.name,"0"*64)
        self.copy()
        (self.dest/self.name/"resource.sqlite3").write_bytes(b"tamper")
        with self.assertRaises(ValueError):e.verify_external(self.dest,self.name,self.sha,True)
        self.assertTrue(self.src.exists())
    def test_no_overwrite(self):
        self.copy()
        before=b.inventory(self.dest/self.name)
        with self.assertRaises(ValueError):self.copy()
        self.assertEqual(before,b.inventory(self.dest/self.name))
    def test_symlink_and_quota(self):
        (self.dest/self.name).symlink_to(self.src,target_is_directory=True)
        with self.assertRaises(ValueError):self.copy()
        (self.dest/self.name).unlink()
        with patch.object(e,"MAX_EXPORTS",0):
            with self.assertRaises(ValueError):self.copy()
        self.assertTrue(self.src.exists())
    def test_lock(self):
        with b.locked(self.dest/".lock",True,True):
            with self.assertRaises(OSError):self.copy()
    def test_bad_reserve(self):
        with patch.object(e.shutil,"disk_usage",return_value=shutil_usage(0)):
            with self.assertRaises(ValueError):self.copy()
        self.assertTrue(self.src.exists())
def shutil_usage(free):
    from types import SimpleNamespace
    return SimpleNamespace(free=free)
if __name__=="__main__":
    os.umask(0o077);unittest.main(verbosity=2)
