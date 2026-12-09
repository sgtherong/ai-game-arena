#!/usr/bin/env python3
"""Subprocess wire tests; no production secrets or data."""
import json,pathlib,subprocess,sys,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
SERVER=ROOT/"mcp_server"/"server.py"
def request(i,m,p=None):
    x={"jsonrpc":"2.0","id":i,"method":m}
    if p is not None:x["params"]=p
    return x
INIT=request(1,"initialize",{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"test","version":"1"}})
READY={"jsonrpc":"2.0","method":"notifications/initialized"}
def run(items,extra=b"",args=()):
    raw=b"".join(json.dumps(x).encode()+b"\n" for x in items)+extra
    p=subprocess.run([sys.executable,"-I","-B",str(SERVER),"--profile","diagnostic",*args],input=raw,capture_output=True,timeout=5)
    return p,[json.loads(x) for x in p.stdout.splitlines()]
def payload(r):
    return json.loads(r["result"]["content"][0]["text"])
class Wire(unittest.TestCase):
    def test_lifecycle(self):
        p,r=run([request(0,"tools/list"),INIT,request(2,"tools/list"),READY,request(3,"tools/list"),request(4,"ping")])
        self.assertEqual(p.returncode,0)
        self.assertEqual(r[0]["error"]["code"],-32000)
        self.assertEqual(r[1]["result"]["protocolVersion"],"2025-11-25")
        self.assertEqual(r[2]["error"]["code"],-32000)
        self.assertEqual(len(r[3]["result"]["tools"]),6)
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in r[3]["result"]["tools"]))
        self.assertEqual(r[4]["result"],{})
    def test_tools(self):
        calls=[("game_catalog",{"query":"arcade"}),("game_detail",{"game_id":"orbit"}),("review_status",{"game_id":"tiles"}),("infrastructure_status",{}),("backup_status",{}),("platform_info",{})]
        p,r=run([INIT,READY]+[request(i+2,"tools/call",{"name":n,"arguments":a}) for i,(n,a) in enumerate(calls)])
        self.assertEqual(p.returncode,0)
        self.assertEqual([g["id"] for g in payload(r[1])["games"]],["neon"])
        self.assertEqual(payload(r[2])["game"]["id"],"orbit")
        self.assertIsNone(payload(r[3])["CQS"])
        self.assertIsNone(payload(r[4])["service_health"])
        self.assertIsNone(payload(r[5])["backup_count"])
        self.assertFalse(payload(r[6])["write_access"])
        self.assertEqual(len(p.stderr.splitlines()),6)
    def test_reject_and_redact(self):
        calls=[("delete_backup",{}),("game_catalog",{"query":"x"*81}),("game_detail",{"game_id":"../../secret"}),("backup_status",{"path":"/private/secret"}),("game_catalog",{"query":{"secret":"do-not-log"}})]
        p,r=run([INIT,READY]+[request(i+2,"tools/call",{"name":n,"arguments":a}) for i,(n,a) in enumerate(calls)]+[request(9,"resources/read",{"uri":"file:///etc/passwd"})])
        self.assertTrue(all(x["result"]["isError"] for x in r[1:-1]))
        self.assertEqual(r[-1]["error"]["code"],-32601)
        for value in (b"secret",b"do-not-log",b"/etc/passwd"):
            self.assertNotIn(value,p.stderr+p.stdout)
    def test_invalid_wire(self):
        p,r=run([],b'{broken\n{"jsonrpc":"2.0","id":1,"id":2,"method":"ping"}\n[]\n')
        self.assertEqual([x["error"]["code"] for x in r],[-32700,-32700,-32600])
        p,r=run([],b"x"*16385+b"\n")
        self.assertEqual(p.returncode,2)
        self.assertEqual(r[0]["error"]["code"],-32600)
if __name__=="__main__":unittest.main(verbosity=2)
