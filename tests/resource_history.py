import pathlib,sys,sqlite3,unittest,tempfile,os,contextlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"infrastructure"))
import resource_history as h
T=1796774400
def fixture(t,code=200,state="running",health="healthy"):
    def s(name):return dict(service=name,http=code,state=state,health=health)
    return dict(source="local_operator_snapshot",production_enabled=False,captured_at=h.utc(t),host=dict(cpu_count=2,load_1m=.4,ram_total_mib=4000,ram_available_mib=3200,disk_total_mib=30000,disk_free_mib=21000,swap_used_mib=0),services=[s("legacy"),s("preview")])
class Tests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:",isolation_level=None);self.db.executescript(h.DDL)
    def tearDown(self):self.db.close()
    def test_slot_dedup(self):
        self.assertTrue(h.record(self.db,fixture(T),T)["recorded"])
        self.assertFalse(h.record(self.db,fixture(T+10),T+10)["recorded"])
        self.assertEqual(h.export(self.db,T+10)["samples"],1)
    def test_aggregation_and_unknown(self):
        h.record(self.db,fixture(T),T)
        h.record(self.db,fixture(T+300,None,"unknown","unknown"),T+300)
        x=fixture(T+600,503);x["host"]["ram_available_mib"]=1000;h.record(self.db,x,T+600)
        s=h.export(self.db,T+600);self.assertEqual(s["samples"],3)
        b=s["buckets"][0];self.assertEqual((b["legacy_healthy"],b["legacy_known"]),(1,2))
        self.assertEqual(b["ram_available_pct_min"],25);self.assertFalse(s["continuous_uptime_verified"])
    def test_retention(self):
        h.record(self.db,fixture(T),T)
        h.record(self.db,fixture(T+h.RETENTION),T+h.RETENTION)
        self.assertEqual(self.db.execute("select count(*) from samples").fetchone()[0],1)
    def test_missing_hours_not_filled(self):
        h.record(self.db,fixture(T),T);h.record(self.db,fixture(T+7200),T+7200)
        self.assertEqual(len(h.export(self.db,T+7200)["buckets"]),2)
    def test_clock_and_invalid(self):
        h.record(self.db,fixture(T),T)
        for x,now in [(fixture(T-300),T-300),(fixture(T+1),T),(fixture(T),T+121)]:
            with self.assertRaises(ValueError):h.record(self.db,x,now)
        with self.assertRaises(ValueError):h.export(self.db,T-300)
        x=fixture(T);x["host"]["ram_available_mib"]=5000
        with self.assertRaises(ValueError):h.record(self.db,x,T)
    def test_empty(self):
        self.assertEqual(h.export(self.db,T)["buckets"],[])
    def test_private_file_and_readonly(self):
        with tempfile.TemporaryDirectory(dir=pathlib.Path.cwd()) as tmp:
            root=pathlib.Path(tmp)
            with contextlib.closing(h.connect(root,True)) as db:h.record(db,fixture(T),T)
            p=root/"resource.sqlite3";before=p.read_bytes()
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            with contextlib.closing(h.connect(root,False)) as db:self.assertEqual(h.export(db,T)["samples"],1)
            self.assertEqual(before,p.read_bytes())
            p.chmod(0o644)
            with self.assertRaises(ValueError):h.connect(root,False)
    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory(dir=pathlib.Path.cwd()) as tmp:
            root=pathlib.Path(tmp);(root/"resource.sqlite3").symlink_to("/etc/passwd")
            with self.assertRaises(ValueError):h.connect(root,True)
if __name__=="__main__":
    os.umask(0o077);unittest.main(verbosity=2)
