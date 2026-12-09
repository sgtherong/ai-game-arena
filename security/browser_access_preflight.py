#!/usr/bin/env python3
"""Strict read-only classifier for selected Docker port binding metadata.
Input is only HostConfig.PortBindings for the known preview; no credentials.
"""
import json,sys
def classify(raw):
    if not isinstance(raw,dict) or set(raw)!={"8080/tcp"}:return "unknown"
    rows=raw["8080/tcp"]
    if not isinstance(rows,list) or not rows:return "unknown"
    if any(not isinstance(v,dict) or set(v)!={"HostIp","HostPort"} or not isinstance(v["HostIp"],str) or not isinstance(v["HostPort"],str) for v in rows):return "unknown"
    if any(v["HostIp"] not in ("127.0.0.1","::1") for v in rows):return "non_loopback_binding_observed"
    if rows!=[{"HostIp":"127.0.0.1","HostPort":"18082"}]:return "loopback_unexpected_mapping"
    return "expected_loopback_binding"
def main():
    try:
        raw=sys.stdin.buffer.read(4097)
        if len(raw)>4096:raise ValueError("Input limit")
        state=classify(json.loads(raw))
    except (ValueError,TypeError,UnicodeError):state="unknown"
    print(json.dumps({"schema":1,"binding_observation":state,"transport_verified":False,"pc_browser_verified":False,"production_ready":False,"write_access":False}))
    return 0 if state=="expected_loopback_binding" else 2
if __name__=="__main__":sys.exit(main())
