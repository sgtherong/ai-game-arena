import pathlib,sys,unittest,tempfile,datetime,os,fcntl
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"infrastructure"))
import backup_schedule as s
import backup_recovery as b
NOW=datetime.datetime(2026,12,9,18,30,tzinfo=datetime.timezone.utc)
REF={"backup":"backup-20261209T183000Z-"+"a"*12,"manifest_sha256":"b"*64,"verified":True,"production_db_included":False}
DRILL={"verified":True,"temporary_copy_removed":True,"service_activation":False}
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=pathlib.Path.cwd())
        self.root=pathlib.Path(self.tmp.name);self.control=self.root/"backup-control";self.control.mkdir(mode=0o700)
    def tearDown(self):self.tmp.cleanup()
    def run_ok(self,t=NOW):
        with patch.object(b,"create",return_value=REF),patch.object(b,"drill",return_value=DRILL):return s.run(self.root,t)
    def test_success_and_private_state(self):
        x=self.run_ok();self.assertEqual(x["outcome"],"verified");self.assertEqual(x["state"]["attempt_day"],"2026-12-10")
        self.assertEqual((self.control/"state.json").stat().st_mode&0o777,0o600)
        self.assertEqual(s.status(self.root)["state"]["last_success"]["sha256"],REF["manifest_sha256"])
        self.assertFalse(s.status(self.root)["external_anchor_verified"])
    def test_same_day(self):
        self.run_ok()
        with patch.object(b,"create") as f:
            self.assertEqual(s.run(self.root,NOW+datetime.timedelta(hours=1))["outcome"],"already_attempted");f.assert_not_called()
    def test_next_day(self):
        self.run_ok();self.assertEqual(self.run_ok(NOW+datetime.timedelta(days=1))["state"]["attempt_day"],"2026-12-11")
    def test_quota_preserves_success(self):
        old=self.run_ok()["state"]["last_success"]
        with patch.object(b,"create",side_effect=b.BackupQuotaError("quota")):
            x=s.run(self.root,NOW+datetime.timedelta(days=1))
        self.assertEqual(x["outcome"],"quota_blocked");self.assertEqual(x["state"]["last_success"],old)
    def test_failed_drill_keeps_reference(self):
        with patch.object(b,"create",return_value=REF),patch.object(b,"drill",side_effect=ValueError("failed")):
            x=s.run(self.root,NOW)
        self.assertEqual(x["state"]["status"],"failed");self.assertIsNotNone(x["state"]["backup"]);self.assertIsNone(x["state"]["last_success"])
    def test_clock_regression(self):
        self.run_ok()
        with self.assertRaises(ValueError):s.run(self.root,NOW-datetime.timedelta(days=1))
    def test_concurrent_run(self):
        with b.locked(self.control/".lock",True,True):
            with self.assertRaises(OSError):s.run(self.root,NOW)
    def test_invalid_state_fails_closed(self):
        (self.control/"state.json").write_text("{}")
        with patch.object(b,"create") as f:
            with self.assertRaises(ValueError):s.run(self.root,NOW)
            f.assert_not_called()
    def test_interrupted_run_not_retried(self):
        state=self.run_ok()["state"];state["status"]="running";s.save(self.control,state)
        with patch.object(b,"create") as f:
            self.assertEqual(s.run(self.root,NOW)["outcome"],"already_attempted");f.assert_not_called()
if __name__=="__main__":
    os.umask(0o077);unittest.main(verbosity=2)
