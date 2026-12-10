#!/usr/bin/env python3
import datetime as dt,json,os,pathlib,pwd,sys,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"security/admin-access"),str(ROOT/"tests")]
from mcp_gateway import infra,backup,gateway
import importlib.util
spec=importlib.util.spec_from_file_location("agn_dashboard_bridge",ROOT/"security/admin-access/dashboard_bridge.py")
b=importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
class Bridge(unittest.TestCase):
    def setUp(self):
        self.assertEqual(os.geteuid(),0)
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);self.root.chmod(0o711)
        self.runtime=self.root/"runtime";self.runtime.mkdir(mode=0o711);self.runtime.chmod(0o711)
        self.feed=self.root/"feed";self.feed.mkdir(mode=0o750);self.feed.chmod(0o750)
        self.user=pwd.getpwnam("nobody")
        self.t=dt.datetime.now(dt.timezone.utc)
        self.source=ROOT/"mcp_server"
    def tearDown(self):self.tmp.cleanup()
    def read(self,k):
        return json.dumps(gateway.project(k,(infra if k=="infrastructure" else backup)(self.t))).encode()
    def run_cycle(self,reader):
        return b.cycle(self.runtime,self.source,self.feed,self.user.pw_uid,self.user.pw_gid,reader,0)
    def report(self):return json.loads((self.feed/"report.json").read_text())
    def test_real_unprivileged_worker_and_atomic_publication(self):
        status=self.run_cycle(self.read);x=self.report()
        self.assertEqual(status["sources"],dict.fromkeys(("infrastructure","backup","mcp"),"observed"))
        self.assertEqual(x["backup"]["count"],1)
        self.assertEqual(x["mcp"]["passed"],6)
        self.assertEqual(x["infrastructure"]["health"],"healthy")
        self.assertEqual((self.feed/"report.json").stat().st_mode&0o777,0o640)
        self.assertEqual({p.name for p in self.feed.iterdir()},{"report.json"})
        self.assertEqual({p.name for p in self.runtime.iterdir()},{".lock"})
        for secret in ("private-id","raw-secret","raw-path","a"*40):self.assertNotIn(secret,json.dumps(x))
    def test_missing_source_clears_prior(self):
        self.run_cycle(self.read)
        self.run_cycle(lambda k:None)
        x=self.report()
        self.assertIsNone(x["infrastructure"]);self.assertIsNone(x["backup"])
    def test_invalid_input_and_worker_error(self):
        self.run_cycle(lambda k:b"not-json")
        self.assertIsNone(self.report()["infrastructure"])
        from unittest.mock import patch
        with patch.object(b,"build",side_effect=ValueError("private secret")):
            self.run_cycle(self.read)
        self.assertEqual([self.report()[k] for k in ("infrastructure","backup","mcp")],[None,None,None])
    def test_symlink_blocked(self):
        (self.feed/"report.json").symlink_to("/etc/passwd")
        with self.assertRaises(ValueError):self.run_cycle(self.read)
    def test_reader_permissions(self):
        import subprocess
        self.run_cycle(self.read)
        p=subprocess.run(["cat",str(self.feed/"report.json")],user=self.user.pw_uid,group=self.user.pw_gid,extra_groups=[],capture_output=True)
        self.assertNotEqual(p.returncode,0)
    def test_nginx_reader_group(self):
        import subprocess
        os.chown(self.feed,0,101)
        b.cycle(self.runtime,self.source,self.feed,self.user.pw_uid,self.user.pw_gid,self.read,101)
        p=subprocess.run(["cat",str(self.feed/"report.json")],user=101,group=101,extra_groups=[],capture_output=True)
        self.assertEqual(p.returncode,0)
        self.assertEqual(json.loads(p.stdout)["backup"]["count"],1)
        p=subprocess.run(["touch",str(self.feed/"blocked")],user=101,group=101,extra_groups=[],capture_output=True)
        self.assertNotEqual(p.returncode,0)
    def test_unapproved_shape(self):
        with self.assertRaises(ValueError):b.publish(self.feed,{**b.unavailable(),"secret":"bad"},0)

    def test_rotation_snapshot_private_projection_and_expiry(self):
        observed = b.stamp()
        x = {"captured_at": observed, "archive_count": 2, "archive_bytes": 100,
             "daily": 5, "weekly": 2, "monthly": 1, "next_backup_ready": False,
             "independent_verified_at": observed, "physical_offsite_verified": False}
        path = self.feed / ".backup-rotation.json"
        path.write_text(json.dumps(x)); path.chmod(0o600)
        self.run_cycle(self.read)
        self.assertEqual(self.report()["rotation"], x)
        for limit in (5,10):
            extended={**x,"archive_count":10,"archive_max":limit,"archive_bytes":960*1024**2}
            path.write_text(json.dumps(extended))
            b.publish(self.feed,b.unavailable(),0)
            self.assertEqual(self.report()["rotation"],extended)
        for invalid in ({**x, "secret": "private"}, {**x, "archive_count": True},
                        {**x, "physical_offsite_verified": True}, {**x, "captured_at": "2020-01-01T00:00:00Z"},
                        {**x,"archive_count":6},{**x,"archive_max":10,"archive_count":11},
                        {**x,"archive_max":10,"archive_count":10,"archive_bytes":960*1024**2+1}):
            path.write_text(json.dumps(invalid))
            b.publish(self.feed, b.unavailable(), 0)
            self.assertNotIn("rotation", self.report())
        path.write_text(json.dumps(x)); path.chmod(0o644)
        b.publish(self.feed, b.unavailable(), 0)
        self.assertNotIn("rotation", self.report())
if __name__=="__main__":
    os.umask(0o077);unittest.main(verbosity=2)
