#!/usr/bin/env python3
import datetime as dt
import json,os,pathlib,sys,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from mcp_gateway import infra,backup,gateway,ROOT
sys.path.insert(0,str(ROOT/"mcp_server"))
import operations_collect as c
class Collector(unittest.TestCase):
    def setUp(self):
        # Production deliberately rejects writable ancestors such as /tmp.
        # A checkout may live under /tmp on an operator host; keep test
        # storage under the current user's trusted home, not the checkout.
        self.tmp=tempfile.TemporaryDirectory(prefix="agn-collector-test-",dir=pathlib.Path.home().resolve())
        self.root=pathlib.Path(self.tmp.name)
        self.t=dt.datetime(2026,12,9,4,0,tzinfo=dt.timezone.utc)
        self.calls=[]
        self.fail=set()
    def tearDown(self):self.tmp.cleanup()
    def clock(self):return self.t
    def reader(self,kind):
        self.calls.append(kind)
        if kind in self.fail:raise ValueError("PRIVATE FAILURE")
        return gateway.project(kind,(infra if kind=="infrastructure" else backup)(self.t))
    def run_once(self):return c.run(self.root,self.reader,self.clock)
    def test_intervals_and_storage(self):
        x=self.run_once();self.assertEqual(self.calls,["infrastructure","backup"])
        self.t+=dt.timedelta(seconds=300);y=self.run_once()
        self.assertEqual(self.calls,["infrastructure","backup","infrastructure"])
        self.assertEqual(x["sources"]["backup"],y["sources"]["backup"])
        self.t+=dt.timedelta(seconds=300);self.run_once()
        self.assertEqual(self.calls[-2:],["infrastructure","backup"])
        self.assertEqual({p.name for p in self.root.iterdir()},{".lock","latest.json"})
        self.assertEqual((self.root/"latest.json").stat().st_mode&0o777,0o600)
        self.assertLessEqual((self.root/"latest.json").stat().st_size,c.LIMIT)
        self.assertNotIn("private-id",(self.root/"latest.json").read_text())
        self.assertNotIn("raw-secret",(self.root/"latest.json").read_text())
    def test_failure_does_not_reuse(self):
        a=self.run_once()
        self.t+=dt.timedelta(seconds=600);self.fail={"backup"}
        b=self.run_once()
        self.assertEqual(b["sources"]["backup"]["outcome"],"failed")
        self.assertIsNone(b["sources"]["backup"]["snapshot"])
        self.assertEqual(b["sources"]["backup"]["last_success_at"],a["sources"]["backup"]["last_success_at"])
        self.assertEqual(c.status(b,self.t)["sources"]["infrastructure"]["outcome"],"observed")
        with self.assertRaises(ValueError):c.export(b,"backup",self.t)
        self.assertNotIn("PRIVATE FAILURE",json.dumps(b))
        self.t+=dt.timedelta(seconds=300);self.fail.clear();x=self.run_once()
        self.assertEqual(x["sources"]["backup"]["outcome"],"failed")
        self.t+=dt.timedelta(seconds=300);x=self.run_once()
        self.assertEqual(x["sources"]["backup"]["outcome"],"observed")
    def test_expiry(self):
        x=self.run_once();self.t+=dt.timedelta(seconds=301)
        s=c.status(x,self.t)
        self.assertEqual(s["sources"]["infrastructure"]["outcome"],"expired")
        self.assertEqual(s["sources"]["backup"]["outcome"],"observed")
        self.assertFalse(s["timer_verified"])
        self.assertEqual(c.export(x,"backup",self.t)["storage_state"],"observed")
        with self.assertRaises(ValueError):c.export(x,"infrastructure",self.t)
    def test_lock_and_unsafe_store(self):
        with c.lock(self.root):
            with self.assertRaises(OSError):self.run_once()
        (self.root/"unexpected").touch()
        with self.assertRaises(ValueError):self.run_once()
    def test_writable_ancestor_rejected(self):
        with tempfile.TemporaryDirectory(prefix="agn-collector-unsafe-",dir=pathlib.Path.home().resolve()) as tmp:
            parent=pathlib.Path(tmp)
            child=parent/"store"
            child.mkdir(mode=0o700)
            parent.chmod(0o777)
            try:
                with self.assertRaises(ValueError):c.private_dir(child)
                with self.assertRaises(ValueError):c.run(child,self.reader,self.clock)
                self.assertEqual(self.calls,[])
            finally:
                parent.chmod(0o700)
    def test_tamper_and_clock(self):
        self.run_once()
        self.t-=dt.timedelta(seconds=60)
        with self.assertRaises(ValueError):self.run_once()
        p=self.root/"latest.json";p.unlink();p.symlink_to("/etc/passwd")
        with self.assertRaises(ValueError):self.run_once()
    def test_unavailable_backup(self):
        def reader(kind):
            x=self.reader(kind)
            if kind=="backup":x.update(storage_state="unavailable",sets=[],total_bytes=None)
            return x
        x=c.run(self.root,reader,self.clock)
        self.assertEqual(x["sources"]["backup"]["outcome"],"failed")
        self.assertEqual(x["sources"]["infrastructure"]["outcome"],"observed")
if __name__=="__main__":unittest.main(verbosity=2)
