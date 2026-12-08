#!/usr/bin/env python3
"""Run one explicitly trusted QA job on a dedicated disposable test VM.
Do not run arbitrary public submissions: Docker alone is not a security boundary.
No worker token is passed to the browser container."""
import argparse, hashlib, json, pathlib, subprocess, tempfile, uuid, zipfile
import sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent / "security"))
from zip_gate import inspect, MAX

p=argparse.ArgumentParser()
p.add_argument("--trusted-pilot",action="store_true",required=True)
p.add_argument("--image",default="arena-runtime-pilot:0.98")
p.add_argument("--fixture",type=pathlib.Path,required=True,help="Exact built-in smoke fixture only; remote queue disabled.")
args=p.parse_args()
def execute(data,plan=None):
    with tempfile.TemporaryDirectory(prefix="arena-qa-") as tmp:
        path=pathlib.Path(tmp)/"game.zip";path.write_bytes(data);path.chmod(0o444)
        name="arena-qa-"+uuid.uuid4().hex
        cmd=["docker","run","--rm","--name",name,"--network","none","--read-only","--cap-drop","ALL","--security-opt","no-new-privileges","--pids-limit","192","--memory","1g","--cpus","1","--shm-size","128m","--tmpfs","/tmp:rw,nosuid,nodev,size=384m","--env","HOME=/tmp","--env","ARENA_QA_PLAN="+json.dumps(plan or {},separators=(",",":")),"--mount","type=bind,src="+str(path)+",dst=/input/game.zip,readonly",args.image]
        try:
            out=subprocess.run(cmd,capture_output=True,text=True,timeout=65,check=False)
            lines=out.stdout.strip().splitlines()
            result=json.loads(lines[-1]) if lines else {}
            if result.get("sha")!=hashlib.sha256(data).hexdigest() or not isinstance(result.get("report"),dict):
                return {"outcome":"error","reason":"Pilot process failed or hash mismatch"}
            return result["report"]
        except Exception:
            return {"outcome":"error","reason":"Pilot process timeout or infrastructure failure"}
        finally:
            try:subprocess.run(["docker","rm","-f",name],capture_output=True,timeout=10,check=False)
            except Exception:pass
# The only eligible input is an exact built-in fixture payload; ZIP timestamp differences are harmless.
with args.fixture.open("rb") as stream: data=stream.read(MAX+1)
gate=inspect(data)
if gate["status"]!="structure_pass": raise SystemExit("Fixture structure rejected")
with tempfile.TemporaryDirectory(prefix="arena-fixture-reference-") as tmp:
    from io import BytesIO
    with zipfile.ZipFile(BytesIO(data)) as actual:
        if actual.namelist()!=["index.html"]: raise SystemExit("Built-in fixture required")
        payload=actual.read("index.html")
    allowed=False
    for kind in ("arcade","puzzle"):
        expected=pathlib.Path(tmp)/"expected.zip"
        subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name("make_fixture.py")),str(expected),kind],stdout=subprocess.DEVNULL,check=True)
        with zipfile.ZipFile(expected) as reference:
            allowed=allowed or payload==reference.read("index.html")
    if not allowed: raise SystemExit("Non-first-party payload prohibited")
print(json.dumps(execute(data),ensure_ascii=False))
