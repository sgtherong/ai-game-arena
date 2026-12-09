#!/usr/bin/env python3
import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"security"))
from browser_access_preflight import classify
class Bindings(unittest.TestCase):
    def test_expected(self):
        self.assertEqual(classify({"8080/tcp":[{"HostIp":"127.0.0.1","HostPort":"18082"}]}),"expected_loopback_binding")
    def test_exposed(self):
        for ip in ("0.0.0.0","::",""):
            self.assertEqual(classify({"8080/tcp":[{"HostIp":ip,"HostPort":"18082"}]}),"non_loopback_binding_observed")
    def test_unknown(self):
        for x in (None,{},{"8080/tcp":[]},{"8080/tcp":[{"HostIp":"127.0.0.1"}]},{"8080/tcp":[{"HostIp":None,"HostPort":"18082"}]}):
            self.assertEqual(classify(x),"unknown")
    def test_unexpected(self):
        self.assertEqual(classify({"8080/tcp":[{"HostIp":"127.0.0.1","HostPort":"18083"}]}),"loopback_unexpected_mapping")
if __name__=="__main__":unittest.main(verbosity=2)
