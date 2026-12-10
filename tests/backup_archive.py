#!/usr/bin/env python3
import contextlib,datetime as dt,json,os,pathlib,sys,tempfile,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"infrastructure"))
import backup_archive as a
import backup_recovery as b
import backup_schedule as s
import deploy,resource_history as h
class Archive(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="agn-archive-test-",dir=pathlib.Path.home().resolve())
        self.root=pathlib.Path(self.tmp.name)
        for d in ("backups","backup-control","infra-preview","resource-history"):
            (self.root/d).mkdir(mode=0o700)
        live=self.root/"infra-preview";(live/"releases").mkdir()
        for d in ("backups","backup-control","infra-preview"):
            (self.root/d/".lock").touch(mode=0o600)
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
        (live/"history.jsonl").touch(mode=0o600)
        with contextlib.closing(h.connect(self.root/"resource-history",True)):pass
        self.rows=[]
        # Deterministic distinct dates, using real backup engine and verified files.
        for day in range(1,5):
            t=dt.datetime(2026,12,day,0,0,tzinfo=dt.timezone.utc)
            class Clock(dt.datetime):
                @classmethod
                def now(cls,tz=None):return t
            with patch.object(b.datetime,"datetime",Clock):x=b.create(self.root)
            self.rows.append(x)
        a.initialize(self.root)
    def tearDown(self):self.tmp.cleanup()
    def test_plan_private_and_move(self):
        x=a.plan(self.root)
        self.assertEqual(x["active_count"],4);self.assertEqual(x["eligible_count"],2)
        self.assertNotIn("backup-",json.dumps(x));self.assertNotIn("sha256",json.dumps(x))
        row=self.rows[0];before=(self.root/"infra-preview/state.json").read_bytes()
        y=a.archive(self.root,row["backup"],row["manifest_sha256"])
        self.assertEqual(y["active_count"],3);self.assertEqual(y["archive_count"],1)
        self.assertTrue(b.verify_set(self.root/"backup-archive"/row["backup"],row["manifest_sha256"])["verified"])
        self.assertFalse((self.root/"backups"/row["backup"]).exists())
        self.assertEqual(before,(self.root/"infra-preview/state.json").read_bytes())
        self.assertFalse(y["offsite_verified"])
        self.assertEqual(a.plan(self.root)["remaining_slots"],2)
    def test_protected_and_digest(self):
        for row,sha in [(self.rows[-1],self.rows[-1]["manifest_sha256"]),(self.rows[0],"0"*64)]:
            with self.assertRaises(ValueError):a.archive(self.root,row["backup"],sha)
        self.assertEqual(a.plan(self.root)["active_count"],4)
    def test_receipt_protection(self):
        row=self.rows[0];t=s.now_utc();ref={"id":row["backup"],"sha256":row["manifest_sha256"]}
        s.save(self.root/"backup-control",{"schema":1,"attempt_day":s.day(t),"attempt_at":s.stamp(t),"status":"verified","backup":ref,"last_success":ref})
        self.assertEqual(a.plan(self.root)["eligible_count"],1)
        with self.assertRaises(ValueError):a.archive(self.root,row["backup"],row["manifest_sha256"])
    def test_one_slot_recovered_with_existing_archive_and_receipt(self):
        old=self.rows[0]
        a.archive(self.root,old["backup"],old["manifest_sha256"])
        for _ in range(2):
            b.create(self.root)
        control=self.root/"backup-control"
        protected=self.rows[1]
        now=s.now_utc()
        ref={"id":protected["backup"],"sha256":protected["manifest_sha256"]}
        receipt={"schema":1,"attempt_day":s.day(now),"attempt_at":s.stamp(now),
                 "status":"verified","backup":ref,"last_success":ref}
        s.save(control,receipt)

        vault=self.root/"backup-archive"
        lock=(vault/".lock").stat()
        plan=a.plan(self.root,private=True)
        self.assertEqual((plan["active_count"],plan["archive_count"],plan["remaining_slots"]),(5,1,0))
        self.assertNotIn(ref["id"],{row["id"] for row in plan["candidates"]})
        candidate=plan["candidates"][0]
        result=a.archive(self.root,candidate["id"],candidate["sha256"])
        self.assertEqual((result["active_count"],result["archive_count"]),(4,2))
        self.assertTrue(b.verify_set(vault/old["backup"],old["manifest_sha256"])["verified"])
        self.assertEqual((vault/".lock").stat().st_ino,lock.st_ino)

        new=b.create(self.root)
        drill=b.drill(self.root,new["backup"],new["manifest_sha256"])
        self.assertTrue(drill["verified"])
        self.assertTrue(drill["temporary_copy_removed"])
        self.assertFalse(drill["service_activation"])
        self.assertEqual(s.read_state(control),receipt)
        final=a.plan(self.root)
        self.assertEqual((final["active_count"],final["archive_count"]),(5,2))
    def test_running_lock_and_capacity(self):
        row=self.rows[0];t=s.now_utc()
        s.save(self.root/"backup-control",{"schema":1,"attempt_day":s.day(t),"attempt_at":s.stamp(t),"status":"running","backup":None,"last_success":None})
        self.assertEqual(a.plan(self.root)["eligible_count"],0)
        with self.assertRaises(ValueError):a.archive(self.root,row["backup"],row["manifest_sha256"])
        with b.locked(self.root/"backups/.lock",True):
            with self.assertRaises(OSError):a.plan(self.root)
    def test_tamper_and_collision(self):
        row=self.rows[0];p=self.root/"backups"/row["backup"]/"resource.sqlite3"
        p.write_bytes(b"tamper")
        with self.assertRaises(ValueError):a.plan(self.root)
        self.assertTrue(p.exists())
    def test_archive_quota(self):
        with patch.object(a,"MAX_ARCHIVES",0):
            self.assertEqual(a.plan(self.root)["eligible_count"],0)
            with self.assertRaises(ValueError):a.archive(self.root,self.rows[0]["backup"],self.rows[0]["manifest_sha256"])
    def test_archive_absent_plan(self):
        vault=self.root/"backup-archive";(vault/".lock").unlink();vault.rmdir()
        self.assertFalse(a.plan(self.root)["archive_initialized"])
        self.assertFalse(vault.exists())
if __name__=="__main__":
    os.umask(0o077);unittest.main(verbosity=2)
