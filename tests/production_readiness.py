import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"security"))
import production_readiness as p
class Readiness(unittest.TestCase):
    def report(self,n=4,**kw):
        backup=dict(active_count=n,active_max=5,remaining_slots=5-n,disk_reserve_ok=True,automatic_deletion=False,production_db_included=False,local_consistency_only=True,protected_active=2,eligible_count=n-2)
        args=dict(release=dict(infrastructure_version="1.1.8",application_baseline="1.2.5",commit=p.STABLE,mode="offline-preview"),services=[200,200],timers=dict.fromkeys(p.TIMERS,True),backup=backup,access="unauthenticated_access_observed")
        args.update(kw)
        x=p.assess(**args)
        self.assertEqual(x["production_decision"],"NO_GO")
        self.assertFalse(x["offline_activation_authorized"] or x["production_access"] or x["write_access"] or x["ci_verified_by_this_tool"])
        return x
    def test_capacity(self):
        x=self.report();self.assertEqual(x["offline_preconditions"],"blocked");self.assertEqual(x["backup_capacity"]["additional_slots_needed"],1)
        self.assertEqual(self.report(5)["backup_capacity"]["additional_slots_needed"],2)
    def test_capacity_ready_not_launch(self):
        x=self.report(3);self.assertEqual(x["offline_preconditions"],"observed_pass");self.assertTrue(x["production_unverified"])
    def test_unknown_backup(self):
        for v in (None,{},{"remaining_slots":5,"production_ready":True}):
            self.assertEqual(self.report(backup=v)["local_checks"]["backup_capacity"],"unknown")
    def test_bad_release_or_service(self):
        self.assertEqual(self.report(3,release={"mode":"production"})["offline_preconditions"],"blocked")
        self.assertEqual(self.report(3,services=[200,503])["offline_preconditions"],"blocked")
    def test_timer_and_challenge(self):
        self.assertEqual(self.report(3,timers={})["offline_preconditions"],"blocked")
        x=self.report(3,access="challenge_observed_unverified");self.assertIn("actual_admin_identity_and_secure_pc_access",x["production_unverified"])
    def test_invalid_capacity(self):
        self.assertEqual(p.backup_status({"active_count":True})[0],"unknown")
    def test_isolated_cli(self):
        import subprocess,json
        script=pathlib.Path(__file__).resolve().parents[1]/"security/production_readiness.py"
        x=subprocess.run([sys.executable,"-I","-B",str(script)],input="{}",text=True,capture_output=True,timeout=45)
        self.assertEqual(x.returncode,0,x.stderr)
        self.assertEqual(json.loads(x.stdout)["production_decision"],"NO_GO")
if __name__=="__main__":unittest.main(verbosity=2)
