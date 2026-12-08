#!/usr/bin/env python3
"""Only synthetic benign HTML and the industry-standard harmless antivirus test marker."""
import io,json,pathlib,sys,zipfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]/"security"))
from malware_gate import evaluate
def archive(payload):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("index.html","<html><body>First party test</body></html>")
        z.writestr("test.txt",payload)
    return b.getvalue()
# EICAR standard harmless antivirus test string. Not executable by the lab.
marker=bytes.fromhex("58354f2150254041505b345c505a58353428505e2937434329377d2445494341522d5354414e444152442d414e544956495255532d544553542d46494c452124482b482a")
image=sys.argv[1]
for payload,want in [(b"first party harmless text","no_detection"),(marker,"detected")]:
    r=evaluate(archive(payload),image)
    print(json.dumps(r,sort_keys=True))
    assert r["status"]==want,r
    assert not r["publish_allowed"]
    print("PASS:",want)
