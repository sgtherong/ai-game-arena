#!/usr/bin/env python3
"""Only synthetic benign HTML and the industry-standard harmless antivirus test marker."""
import io,json,pathlib,sys,zipfile,tempfile,os,contextlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]/"security"))
from quarantine_store import open_store,submit,review
os.umask(0o077)
def archive(payload):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("index.html","<html><body>First party test</body></html>")
        z.writestr("test.txt",payload)
    return b.getvalue()
# EICAR standard harmless antivirus test string. Not executable by the lab.
marker=bytes.fromhex("58354f2150254041505b345c505a58353428505e2937434329377d2445494341522d5354414e444152442d414e544956495255532d544553542d46494c452124482b482a")
image=sys.argv[1]
with tempfile.TemporaryDirectory(dir=pathlib.Path.cwd()) as tmp, contextlib.closing(open_store(pathlib.Path(tmp))) as db:
    for payload,want in [(b"first party harmless text","no_detection"),(marker,"detected")]:
        r=submit(db,archive(payload),image,"fixture-intake")
        print(json.dumps(r,sort_keys=True))
        assert r["status"]==want,r
        assert not r["publish_allowed"]
        print("PASS:",want)
        if want=="no_detection":
            reviewed=review(db,r["id"],"fixture-reviewer","accept","Synthetic fixture review only")
            assert reviewed["state"]=="review_recorded" and not reviewed["publish_allowed"]
        else:
            try:review(db,r["id"],"fixture-reviewer","accept","Must be denied")
            except ValueError:pass
            else:raise AssertionError("Detected file accepted")
    print("PASS: real scan receipts bound to private ledger; no publication")
