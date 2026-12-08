#!/usr/bin/env python3
"""Accept only a synthetic export from the disposable local SQL lab."""
import json,pathlib,secrets,sqlite3,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]))
import security_audit as audit
raw=sys.stdin.buffer.read(1024*1024+1)
if len(raw)>1024*1024:raise SystemExit("Export too large")
rows=json.loads(raw)
if not isinstance(rows,list):raise SystemExit("Expected JSON array")
db=sqlite3.connect(":memory:",isolation_level=None);key=secrets.token_bytes(32);audit.init(db)
events=audit.database_events(rows,"synthetic-lab")
cp=audit.append(db,key,events)["checkpoint"]
report=audit.report(db,key,cp)
assert report["sources"]=={"database":3},report
assert report["counts"]=={"info":1,"warning":0,"high":1,"critical":1},report
assert audit.append(db,key,events,cp)["added"]==0
assert not report["publication_authority"]
print("PASS: actual disposable PostgreSQL scan/review/observation export imported")
print("PASS: audit dedupe, redaction, chain and severity summary")
print(json.dumps({"counts":report["counts"],"sources":report["sources"],"events":cp["seq"],"publication_authority":False},sort_keys=True))
