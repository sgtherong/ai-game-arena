import os,pathlib,runpy,unittest
from unittest.mock import patch
Fixture=runpy.run_path(str(pathlib.Path(__file__).with_name("backup_recovery.py")))["Tests"]
import backup_retention as r
import backup_recovery as b
import backup_schedule as s

class Retention(Fixture):
    def populate(self):
        control=self.root/"backup-control";control.mkdir()
        with b.locked(control/".lock",True,True):pass
        for _ in range(5):self.create()
        return control
    def test_archive_and_resume(self):
        self.populate()
        p=r.run(self.root)
        self.assertEqual(p["active_after"],3)
        self.assertEqual(len(p["move"]),2)
        self.assertFalse((self.root/"backup-archive").exists())
        x=r.run(self.root,p["approval_sha256"])
        self.assertEqual(x["outcome"],"archived")
        self.assertEqual(len(x["active"]),3)
        self.assertEqual(len(x["archive"]),2)
        self.assertEqual({v["id"] for v in p["active"]},{v["id"] for v in x["active"]+x["archive"]})
        self.assertEqual(x["archive"],p["move"])
        self.assertTrue(self.create()["verified"])
    def test_bad_approval_and_tamper(self):
        self.populate()
        p=r.run(self.root)
        with self.assertRaises(ValueError):r.run(self.root,"0"*64)
        (self.root/"backups"/p["move"][0]["id"]/"resource.sqlite3").write_bytes(b"tamper")
        with self.assertRaises(ValueError):r.run(self.root,p["approval_sha256"])
        self.assertFalse((self.root/"backup-archive").exists())
    def test_protect_receipt(self):
        control=self.populate()
        p=r.run(self.root);old=p["move"][0]
        ref={"id":old["id"],"sha256":old["sha256"]}
        now=s.now_utc()
        s.save(control,{"schema":1,"attempt_day":s.day(now),"attempt_at":s.stamp(now),"status":"verified","backup":ref,"last_success":ref})
        q=r.run(self.root)
        self.assertIn(old["id"],q["protected"])
        self.assertEqual(q["active_after"],4)
        with self.assertRaises(ValueError):r.run(self.root,p["approval_sha256"])
    def test_archive_limit_and_lock(self):
        control=self.populate()
        with patch.object(r,"DEFAULT_ARCHIVE_LIMIT",1), patch.object(r,"ARCHIVE_MAX_SETS",1):
            with self.assertRaises(ValueError):r.run(self.root,archive_limit=1)
        with b.locked(control/".lock",True):
            with self.assertRaises(OSError):r.run(self.root)
        self.assertFalse((self.root/"backup-archive").exists())

    def test_approval_binds_archive_limit(self):
        self.populate()
        default=r.run(self.root)
        expanded=r.run(self.root,archive_limit=10)
        self.assertEqual(default["move"],expanded["move"])
        self.assertNotEqual(default["approval_sha256"],expanded["approval_sha256"])
        with self.assertRaises(ValueError):
            r.run(self.root,expanded["approval_sha256"])
        self.assertFalse((self.root/"backup-archive").exists())
    def test_existing_archive_lock_and_backup(self):
        import backup_archive as a
        self.populate()
        a.initialize(self.root)
        old=r.run(self.root)["move"][0]
        a.archive(self.root,old["id"],old["sha256"])
        vault=self.root/"backup-archive"
        p=r.run(self.root)
        self.assertEqual(len(p["archive"]),1)
        self.assertEqual(len(p["move"]),1)
        with b.locked(vault/".lock",True):
            with self.assertRaises(OSError):r.run(self.root)
        x=r.run(self.root,p["approval_sha256"])
        self.assertEqual(len(x["active"]),3)
        self.assertEqual(len(x["archive"]),2)
        self.assertTrue((vault/".lock").is_file())
        self.assertTrue(b.verify_set(vault/old["id"],old["sha256"])["verified"])
    def test_archive_lock_unsafe(self):
        import backup_archive as a
        self.populate();a.initialize(self.root)
        lock=self.root/"backup-archive/.lock"
        lock.write_text("unexpected")
        with self.assertRaises(ValueError):r.run(self.root)
    def test_low_space(self):
        self.populate()
        with patch.object(r.shutil,"disk_usage",return_value=type("Space",(),{"free":0})()):
            with self.assertRaises(ValueError):r.run(self.root)

if __name__=="__main__":
    os.umask(0o077);unittest.main(verbosity=2)
