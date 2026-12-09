#!/usr/bin/env python3
import datetime as dt,json,os,pathlib,sys,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from mcp_gateway import infra,backup,gateway,ROOT
sys.path.insert(0,str(ROOT/"mcp_server"))
import operations_publish as p
from unittest.mock import patch
class Publish(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name)
        self.store=self.root/"output";self.store.mkdir(mode=0o700)
        self.now=dt.datetime.now(dt.timezone.utc)
    def tearDown(self):self.tmp.cleanup()
    def put(self,kind,x):
        f=self.root/kind;f.write_text(json.dumps(gateway.project(kind,x)));f.chmod(0o600);return f
    def read(self):return json.loads((self.store/"report.json").read_text())
    def test_real_publication(self):
        i=self.put("infrastructure",infra(self.now));b=self.put("backup",backup(self.now))
        s=p.publish(self.store,i,b);x=self.read()
        self.assertEqual(s["sources"],{"infrastructure":"observed","backup":"observed","mcp":"observed"})
        self.assertEqual(x["backup"]["count"],1);self.assertEqual(x["mcp"]["passed"],6)
        self.assertFalse(x["live"]);self.assertFalse(x["production_access"])
        self.assertEqual((self.store/"report.json").stat().st_mode&0o777,0o600)
        for secret in ("private-id","raw-path","raw-secret","a"*40):self.assertNotIn(secret,json.dumps(x))
    def test_replace_and_stale(self):
        i=self.put("infrastructure",infra(self.now));p.publish(self.store,i,None)
        self.assertIsNotNone(self.read()["infrastructure"])
        p.publish(self.store,self.put("infrastructure",infra(self.now-dt.timedelta(seconds=301))),None)
        self.assertIsNone(self.read()["infrastructure"])
        self.assertEqual({f.name for f in self.store.iterdir()},{".lock","report.json"})
    def test_unexpected_build_failure(self):
        p.publish(self.store)
        with patch.object(p.report,"build",side_effect=ValueError("SECRET")):
            s=p.publish(self.store)
        self.assertEqual(s["sources"],dict.fromkeys(("infrastructure","backup","mcp"),"unavailable"))
        self.assertNotIn("SECRET",json.dumps(self.read()))
    def test_symlink_and_permissions(self):
        (self.store/"report.json").symlink_to("/etc/passwd")
        with self.assertRaises(ValueError):p.publish(self.store)
        (self.store/"report.json").unlink()
        self.store.chmod(0o755)
        with self.assertRaises(ValueError):p.publish(self.store)
    def test_lock(self):
        p.publish(self.store)
        import fcntl
        with (self.store/".lock").open("rb") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(OSError):p.publish(self.store)
if __name__=="__main__":unittest.main(verbosity=2)
