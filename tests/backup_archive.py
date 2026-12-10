#!/usr/bin/env python3
import contextlib,datetime as dt,json,os,pathlib,sys,tempfile,unittest
from types import SimpleNamespace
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
            self.rows.append(self.create_at(12,day))
        a.initialize(self.root)
    def create_at(self,month,day):
        t=dt.datetime(2026,month,day,0,0,tzinfo=dt.timezone.utc)
        class Clock(dt.datetime):
            @classmethod
            def now(cls,tz=None):return t
        with patch.object(b.datetime,"datetime",Clock):
            return b.create(self.root)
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
        manifests=[]
        for day in range(1,11):
            candidate=self.create_at(11,day)
            name,sha=candidate["backup"],candidate["manifest_sha256"]
            if day == 6:
                self.assertEqual(a.plan(self.root)["eligible_count"],0)
                with self.assertRaises(ValueError):
                    a.archive(self.root,name,sha)
                self.assertEqual(a.rotation_plan(self.root,archive_limit=10)["usable_slots_before_backup"],14)
                self.assertEqual(a.rotation_plan(self.root,archive_limit=10)["archive_max_bytes"],960*1024**2)
            a.archive(self.root,name,sha,archive_limit=5 if day<=5 else 10)
            manifests.append((name,sha))
        new=self.create_at(11,11)
        with self.assertRaises(ValueError):
            a.archive(self.root,new["backup"],new["manifest_sha256"],archive_limit=10)
        rolled_back=a.plan(self.root)
        self.assertEqual((rolled_back["archive_count"],rolled_back["archive_max"],rolled_back["eligible_count"]),(10,5,0))
        self.assertEqual(rolled_back["active_max"],5)
        # Source readers remain usable when writers return to the five-slot policy.
        import backup_external as external
        for name,sha in manifests:
            with external.verified_source(self.root,name,sha,"archive") as source:
                self.assertTrue(b.verify_set(source,sha)["verified"])
    def test_archive_absent_plan(self):
        vault=self.root/"backup-archive";(vault/".lock").unlink();vault.rmdir()
        self.assertFalse(a.plan(self.root)["archive_initialized"])
        self.assertFalse(vault.exists())

    def test_rotation_calendar_overlap_and_worst_case(self):
        anchor = dt.datetime(2027, 1, 31, 4, tzinfo=dt.timezone.utc)
        dates = [anchor - dt.timedelta(days=i) for i in (0, 1, 2, 3, 4, 5, 6, 8, 15, 22, 32, 65)]
        rows = [{"id": str(i), "created_at": s.stamp(date)} for i, date in enumerate(dates)]
        keep, coverage = a.retention(rows, set(), anchor)
        self.assertEqual(coverage, {"daily": 7, "weekly": 4, "monthly": 3})
        self.assertEqual(len(keep), 12)

        anchor = dt.datetime(2027, 2, 15, 4, tzinfo=dt.timezone.utc)
        dates = ("2027-02-15", "2027-02-08", "2027-02-01", "2027-01-31", "2026-12-31", "2027-01-30")
        rows = [{"id": day, "created_at": day + "T04:00:00Z"} for day in dates]
        keep, coverage = a.retention(rows, set(), anchor)
        self.assertEqual(coverage, {"daily": 1, "weekly": 4, "monthly": 3})
        self.assertEqual(keep, set(dates[:-1]))

    def test_rotation_evidence_and_private_output(self):
        now = dt.datetime(2026, 12, 12, 4, tzinfo=dt.timezone.utc)
        oldest = self.rows[0]
        ref = {"id": oldest["backup"], "sha256": oldest["manifest_sha256"]}
        a.archive(self.root, ref["id"], ref["sha256"])
        before = (self.root / "backup-archive" / ref["id"] / "backup-manifest.json").read_bytes()
        p = self.root / "backup-control" / "rotation-evidence.json"
        restore = dict.fromkeys(("verified", "manifest_digest_match", "encrypted_package_sha256_match",
                                 "isolated_copy_drill", "temporary_copy_removed"), True)
        restore["source_host_required"] = False
        proof = {**ref, "package_sha256": "f" * 64, "verified_at": s.stamp(now),
                 "independent_device_verified": True, "restore": restore}
        evidence = {"schema": 1, "important": [], "independent_restores": [proof]}
        p.write_text(json.dumps(evidence)); p.chmod(0o600)

        plan = a.rotation_plan(self.root, now=now)
        self.assertEqual(plan["delete_review_count"], 0)
        self.assertIsNone(plan["dashboard"]["independent_verified_at"])
        plan = a.rotation_plan(self.root, p, now=now)
        self.assertEqual(plan["delete_review_count"], 1)
        self.assertEqual(plan["dashboard"]["independent_verified_at"], s.stamp(now))
        self.assertFalse(plan["dashboard"]["physical_offsite_verified"])
        self.assertNotIn(ref["id"], json.dumps(plan))
        self.assertNotIn(ref["sha256"], json.dumps(plan))
        self.assertEqual(a.rotation_plan(self.root, p, private=True, now=now)["delete_review"][0]["id"], ref["id"])

        evidence["important"] = [ref]
        p.write_text(json.dumps(evidence))
        self.assertEqual(a.rotation_plan(self.root, p, now=now)["delete_review_count"], 0)
        proof["sha256"] = "0" * 64
        p.write_text(json.dumps(evidence))
        with self.assertRaises(ValueError):
            a.rotation_plan(self.root, p, now=now)
        proof["sha256"] = ref["sha256"]
        p.write_text(json.dumps(evidence))
        self.assertEqual(a.rotation_plan(self.root, p, now=now)["delete_review_count"], 0)
        self.assertEqual(before, (self.root / "backup-archive" / ref["id"] / "backup-manifest.json").read_bytes())

    def test_rotation_capacity_lock_collision_and_retry(self):
        b.create(self.root)
        plan = a.rotation_plan(self.root, private=True)
        self.assertEqual(plan["usable_slots_before_backup"], 9)
        self.assertEqual(plan["policy_base_peak_sets"], 12)
        self.assertTrue(plan["archive_move_available"])
        self.assertFalse(plan["dashboard"]["next_backup_ready"])
        counts = tuple(len(list((self.root / name).iterdir())) for name in ("backups", "backup-archive"))
        for name in ("backup-control", "backups", "backup-archive"):
            with b.locked(self.root / name / ".lock", True):
                with self.assertRaises(BlockingIOError):
                    a.rotation_plan(self.root)
        space = SimpleNamespace(total=20 * 1024**3, free=2 * 1024**3)
        with patch.object(a.shutil, "disk_usage", return_value=space):
            low = a.rotation_plan(self.root)
            self.assertTrue(low["disk_reserve_ok"])
            self.assertEqual(low["disk_usage_level"], "high")
            self.assertFalse(low["archive_move_available"])
        self.assertTrue(a.rotation_plan(self.root)["archive_move_available"])
        self.assertEqual(counts, tuple(len(list((self.root / name).iterdir())) for name in ("backups", "backup-archive")))

    def scheduled_slot_fixture(self):
        newest=self.create_at(12,10)
        def ref(row):return {"id":row["backup"],"sha256":row["manifest_sha256"]}
        at=dt.datetime(2026,12,9,18,30,tzinfo=dt.timezone.utc)
        receipt=ref(self.rows[-1])
        control=self.root/"backup-control"
        s.save(control,{"schema":1,"attempt_day":s.day(at),"attempt_at":s.stamp(at),"status":"verified",
                        "backup":receipt,"last_success":receipt})
        restore=dict.fromkeys(("verified","manifest_digest_match","encrypted_package_sha256_match",
                               "isolated_copy_drill","temporary_copy_removed"),True)
        restore["source_host_required"]=False
        evidence={"schema":1,"important":[ref(self.rows[0])],"independent_restores":[
            {**ref(newest),"package_sha256":"f"*64,"verified_at":"2026-12-10T04:00:00Z",
             "independent_device_verified":True,"restore":restore}]}
        p=control/"rotation-evidence.json"
        p.write_text(json.dumps(evidence));p.chmod(0o600)
        return at+dt.timedelta(days=1),p

    def test_scheduled_slot_opt_in_and_keep_policy(self):
        at,evidence=self.scheduled_slot_fixture()
        self.assertEqual(s.run(self.root,at)["outcome"],"quota_blocked")
        self.assertEqual(a.plan(self.root)["archive_count"],0)
        result=s.run(self.root,at+dt.timedelta(days=1),slot_evidence=evidence)
        self.assertEqual(result["outcome"],"verified")
        with a.inventory(self.root) as (_,_,receipt,active,saved):
            self.assertEqual((len(active),len(saved)),(5,1))
            self.assertEqual(saved[0]["id"],self.rows[1]["backup"])
            self.assertIn(self.rows[0]["backup"],{r["id"] for r in active})
            self.assertIn(receipt["last_success"]["id"],{r["id"] for r in active})

    def test_scheduled_slot_failed_create_does_not_move_again(self):
        at,evidence=self.scheduled_slot_fixture()
        with patch.object(b,"copy_db",side_effect=ValueError("interrupted after move")):
            self.assertEqual(s.run(self.root,at,slot_evidence=evidence)["outcome"],"failed")
        self.assertEqual((a.plan(self.root)["active_count"],a.plan(self.root)["archive_count"]),(4,1))
        self.assertEqual(s.run(self.root,at,slot_evidence=evidence)["outcome"],"already_attempted")
        self.assertEqual(s.run(self.root,at+dt.timedelta(days=1),slot_evidence=evidence)["outcome"],"verified")
        self.assertEqual(a.plan(self.root)["archive_count"],1)

    def test_scheduled_slot_requires_evidence_and_lock(self):
        at,evidence=self.scheduled_slot_fixture()
        self.assertEqual(s.run(self.root,at,slot_evidence=evidence.with_name("missing.json"))["outcome"],"quota_blocked")
        with b.locked(self.root/"backup-archive"/".lock",True):
            self.assertEqual(s.run(self.root,at+dt.timedelta(days=1),slot_evidence=evidence)["outcome"],"failed")
        self.assertEqual((a.plan(self.root)["active_count"],a.plan(self.root)["archive_count"]),(5,0))
if __name__=="__main__":
    os.umask(0o077);unittest.main(verbosity=2)
