#!/usr/bin/env python3
"""Actual scanner, ephemeral Ed25519 keys, synthetic ZIPs only."""
import io,os,pathlib,sys,tempfile,zipfile,subprocess,contextlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]/"security"))
import signed_handoff as h
from quarantine_store import open_store
os.umask(0o077)
image=sys.argv[1]
v="00000000-0000-4000-8000-000000000001"
o="00000000-0000-4000-8000-000000000002"
def archive(payload):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("index.html","<html>First party fixture</html>")
        z.writestr("test.txt",payload)
    return b.getvalue()
marker=bytes.fromhex("58354f2150254041505b345c505a58353428505e2937434329377d2445494341522d5354414e444152442d414e544956495255532d544553542d46494c452124482b482a")
with tempfile.TemporaryDirectory(dir=pathlib.Path.cwd()) as tmp:
    root=pathlib.Path(tmp);priv=root/"scanner.key";pub=root/"scanner.pub"
    subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(priv)],check=True)
    subprocess.run(["openssl","pkey","-in",str(priv),"-pubout","-out",str(pub)],check=True)
    store=root/"store";store.mkdir(mode=0o700)
    with contextlib.closing(open_store(store)) as db:
        h.init(db)
        for payload,want in [(b"harmless fixture","no_detection"),(marker,"detected")]:
            data=archive(payload);req=h.request(db,v,o,"fixture/game.zip",data,pub,image)
            body,sig=h.scanner_receipt(req,data,priv,pub,image)
            r=h.accept(db,body,sig,pub,image)
            assert r["status"]==want and not r["publish_allowed"],r
            if want=="no_detection":
                assert h.verified_handoff(db,v,o,"fixture/game.zip",req["sha256"],pub,image)==data
            else:
                try:h.verified_handoff(db,v,o,"fixture/game.zip",req["sha256"],pub,image)
                except ValueError:pass
                else:raise AssertionError("Detected package reached handoff")
            print("PASS: signed real scanner receipt",want)
        print("PASS: actual scan to signed internal handoff; no publication")
