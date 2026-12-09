import pathlib,sys,unittest,copy
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"infrastructure"))
import database_snapshot as d
def fixture():
    def row(name):
        return dict(schema_name=name,tables=2,rls_tables=1,views=1,functions=3,security_definer=2,ordinary_role_writable_tables=1)
    return dict(schema=1,source="postgres_catalog_query",environment="unclassified",captured_at="2026-01-01T00:00:00Z",migration_count=None,schemas=[row("public"),row("arena_internal")],auth_storage_verified=False,backup_restore_verified=False,publication_authority=False)
class Tests(unittest.TestCase):
    def test_label(self):
        raw=fixture();x=d.label(raw,"disposable_replay",24)
        self.assertEqual(x["migration_count"],24);self.assertEqual(raw["environment"],"unclassified")
    def test_unknown_count(self):
        self.assertIsNone(d.label(fixture(),"hosted_catalog",None)["migration_count"])
    def test_extra_field(self):
        x=fixture();x["dsn"]="private"
        with self.assertRaises(ValueError):d.validate(x)
    def test_missing_schema(self):
        x=fixture();x["schemas"][1]["schema_name"]="public"
        with self.assertRaises(ValueError):d.validate(x)
    def test_inconsistent_counts(self):
        x=fixture();x["schemas"][0]["rls_tables"]=3
        with self.assertRaises(ValueError):d.validate(x)
    def test_unproven_assurance(self):
        x=fixture();x["backup_restore_verified"]=True
        with self.assertRaises(ValueError):d.validate(x)
    def test_bad_time_and_relabel(self):
        x=fixture();x["captured_at"]="2026-02-30T00:00:00Z"
        with self.assertRaises(ValueError):d.validate(x)
        x=d.label(fixture(),"hosted_catalog",24)
        with self.assertRaises(ValueError):d.label(x,"disposable_replay",24)
if __name__=="__main__":unittest.main(verbosity=2)
