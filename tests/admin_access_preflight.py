#!/usr/bin/env python3
import http.server,pathlib,sys,threading,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"security"))
import admin_access_preflight as a
class Handler(http.server.BaseHTTPRequestHandler):
    status=200
    def do_GET(self):
        self.send_response(self.status)
        if self.status==401:self.send_header("WWW-Authenticate",'Basic realm="fixture"')
        self.end_headers()
    def log_message(self,*args):pass
class Preflight(unittest.TestCase):
    def setUp(self):
        self.server=http.server.HTTPServer(("127.0.0.1",0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.thread.join();self.server.server_close()
    def observe(self,status):
        Handler.status=status
        x=a.observe(self.server.server_port)
        self.assertFalse(x["admin_identity_verified"])
        self.assertFalse(x["production_ready"])
        self.assertFalse(x["production_access"])
        self.assertFalse(x["write_access"])
        return x
    def test_open_preview(self):
        self.assertEqual(self.observe(200)["access_observation"],"unauthenticated_access_observed")
    def test_challenge_not_proof(self):
        self.assertEqual(self.observe(401)["access_observation"],"challenge_observed_unverified")
    def test_unknown(self):
        self.assertEqual(self.observe(503)["access_observation"],"unknown")
if __name__=="__main__":unittest.main(verbosity=2)
