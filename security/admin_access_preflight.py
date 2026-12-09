#!/usr/bin/env python3
"""Read-only observation of the existing local preview, not authentication proof."""
import argparse,http.client,json,sys,contextlib
PATHS=("/infra/center.html","/infra/mcp.html","/infra/operations.html")
def observe(port=18082):
    rows=[]
    for path in PATHS:
        try:
            with contextlib.closing(http.client.HTTPConnection("127.0.0.1",port,timeout=4)) as c:
                c.request("GET",path)
                r=c.getresponse()
                rows.append({"page":path.rsplit("/",1)[-1],"http":r.status,
                             "challenge":bool(r.getheader("WWW-Authenticate"))})
        except (OSError,http.client.HTTPException):
            rows.append({"page":path.rsplit("/",1)[-1],"http":None,"challenge":False})
    state="unauthenticated_access_observed" if any(r["http"]==200 for r in rows) else "challenge_observed_unverified" if all(r["http"]==401 and r["challenge"] for r in rows) else "unknown"
    return {"schema":1,"scope":"local_preview_only","pages":rows,"access_observation":state,
            "admin_identity_verified":False,"remote_ingress_verified":False,
            "production_ready":False,"production_access":False,"write_access":False}
if __name__=="__main__":
    print(json.dumps(observe(),sort_keys=True,indent=2))
