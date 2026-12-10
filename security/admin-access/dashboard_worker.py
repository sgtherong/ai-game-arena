#!/usr/bin/env python3
"""Direct systemd nonroot worker; no setuid/setgid calls or network."""
import json,os,pathlib,pwd,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import operations_report
def main():
    p=pwd.getpwnam("agn-report")
    assert os.getuid()==os.geteuid()==p.pw_uid and os.getgid()==os.getegid()==p.pw_gid
    assert p.pw_uid!=0 and set(os.getgroups())<={p.pw_gid}
    status=pathlib.Path("/proc/self/status").read_text()
    assert int(next(l.split()[1] for l in status.splitlines() if l.startswith("CapEff:")),16)==0
    assert next(l.split()[1] for l in status.splitlines() if l.startswith("NoNewPrivs:"))=="1"
    work=pathlib.Path(__file__).resolve().parent.parent
    paths=[work/"inputs"/(k+".json") for k in ("infrastructure","backup")]
    x=operations_report.build(*[p if p.exists() else None for p in paths])
    raw=(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    assert 0<len(raw)<=16384
    fd=os.open(work/"result/report.json",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
    print("WORKER: PASS (nonroot, zero effective capabilities)",flush=True)
if __name__=="__main__":
    os.umask(0o077);main()
