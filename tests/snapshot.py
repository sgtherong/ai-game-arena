import pathlib,sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"infrastructure"))
import snapshot as s
class Tests(unittest.TestCase):
    def test_release_allowlist(self):
        with patch.object(s,"http",return_value=(200,b'{"application_baseline":"1.2.1","infrastructure_version":"1.1.8","commit":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","mode":"offline-preview","secret":"never export"}')):
            self.assertNotIn("secret",s.release())
        with patch.object(s,"http",return_value=(200,b'{"mode":"production"}')):self.assertIsNone(s.release())
    def test_unavailable_docker(self):
        with patch.object(s,"docker",side_effect=OSError),patch.object(s,"safe_status",return_value=None):
            out=s.containers();self.assertEqual(len(out),2);self.assertTrue(all(x["state"]=="unknown" and x["privileged"] is None for x in out))
    def test_docker_allowlist(self):
        raw='{"state":"running","health":"healthy","read_only":true,"privileged":false,"ports":{"8080/tcp":[{"HostIp":"127.0.0.1","HostPort":"18082"}]},"memory":134217728,"secret":"never"}'
        with patch.object(s,"docker",side_effect=["unix:///var/run/docker.sock",raw,raw]),patch.object(s,"safe_status",return_value=200):
            out=s.containers()
            self.assertTrue(all(x["loopback_only"] and x["memory_limit_mib"]==128 and "secret" not in x for x in out))
    def test_nonlocal_context(self):
        with patch.object(s,"docker",return_value="tcp://remote") as d,patch.object(s,"safe_status",return_value=200):
            self.assertTrue(all(x["state"]=="unknown" for x in s.containers()));self.assertEqual(d.call_count,1)
if __name__=="__main__":unittest.main(verbosity=2)
