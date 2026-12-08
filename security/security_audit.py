#!/usr/bin/env python3
"""Offline audit candidate. No network, credentials, production publication or source writes."""
import hashlib,hmac,json,re,sqlite3,time
from quarantine_store import tx
MAX_EVENTS=10000
ZERO="0"*64
TOKEN=re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
SHA=re.compile(r"[a-f0-9]{64}\Z")
TYPES={
 "quarantine":{"submitted":"info","scan_no_detection":"info","scan_detected":"critical","scan_error":"high","scan_structure_rejected":"high","review_recorded":"info","review_rejected":"high","payload_expired":"info"},
 "handoff":{"request_pending":"info","receipt_no_detection":"info","receipt_detected":"critical","receipt_scan_error":"high","receipt_structure_rejected":"high"},
 "database":{"scan_no_detection":"info","scan_detected":"critical","scan_error":"high","scan_structure_rejected":"high","review_accept":"info","review_reject":"high","version_approved":"info","version_rejected":"high","portal_observation":"info"},
 "runtime":{"message_limit":"high","frame_navigation":"high","ready_timeout":"warning","session_timeout":"info"},
 "deployment":{"activated":"info","failed":"high","auto_rollback_verified":"warning"}
}
SCHEMA="""
create table if not exists security_audit121(
 seq integer primary key, event_id text not null unique, body text not null,
 previous text not null, tag text not null
);
create trigger if not exists audit_no_update121 before update on security_audit121
begin select raise(abort,'Audit append only');end;
create trigger if not exists audit_no_delete121 before delete on security_audit121
begin select raise(abort,'Audit append only');end;
"""
def init(db):
    db.executescript(SCHEMA)
def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")
def mac(key,domain,value):
    if type(key) is not bytes or len(key)<32:raise ValueError("Audit key must be at least 32 bytes")
    return hmac.new(key,domain.encode()+b"\0"+value,hashlib.sha256).hexdigest()
def token(s):
    if not isinstance(s,str) or not TOKEN.fullmatch(s):raise ValueError("Invalid bounded identifier")
    return s
def normalize(key,event):
    if set(event)!={"source","source_id","event","at","actor","subject","sha256"}:raise ValueError("Invalid event schema")
    source=token(event["source"]);kind=token(event["event"])
    if source not in TYPES or kind not in TYPES[source]:raise ValueError("Unknown event type")
    if type(event["at"]) is not int or not 0<=event["at"]<=4102444800:raise ValueError("Invalid timestamp")
    sha=event["sha256"]
    if sha is not None and (not isinstance(sha,str) or not SHA.fullmatch(sha)):raise ValueError("Invalid package hash")
    # Never retain raw names, UUIDs, paths, reason text, payloads, URLs, tokens or credentials.
    source_id=mac(key,"event-id",canonical([source,token(event["source_id"])]))
    actor=mac(key,"actor",canonical([source,token(event["actor"])])) if event["actor"] is not None else None
    subject=mac(key,"subject",canonical([source,token(event["subject"])]))
    return {"id":source_id,"source":source,"event":kind,"at":event["at"],"actor_ref":actor,"subject_ref":subject,"package_ref":mac(key,"package",sha.encode()) if sha else None,"severity":TYPES[source][kind]}
def verify(db,key,anchor=None):
    prev=ZERO;n=0;anchored=anchor is None
    if anchor is not None:
        if set(anchor)!={"seq","head"} or type(anchor["seq"]) is not int or anchor["seq"]<0 or not isinstance(anchor["head"],str) or not SHA.fullmatch(anchor["head"]):raise ValueError("Invalid checkpoint")
        if anchor["seq"]==0:anchored=anchor["head"]==ZERO
    for seq,eid,body,previous,tag in db.execute("select seq,event_id,body,previous,tag from security_audit121 order by seq"):
        n+=1
        try:obj=json.loads(body)
        except (ValueError,TypeError) as e:raise ValueError("Audit body invalid") from e
        if seq!=n or previous!=prev or obj.get("id")!=eid or canonical(obj).decode()!=body or not hmac.compare_digest(tag,mac(key,"chain",canonical([seq,previous,obj]))):raise ValueError("Audit chain invalid")
        prev=tag
        if anchor and seq==anchor["seq"]:anchored=hmac.compare_digest(prev,anchor["head"])
    if not anchored:raise ValueError("External checkpoint mismatch or truncation")
    return {"seq":n,"head":prev}
def append(db,key,events,anchor=None,limit=MAX_EVENTS):
    if len(events)>MAX_EVENTS:raise ValueError("Batch too large")
    with tx(db):
        cp=verify(db,key,anchor);n=cp["seq"];prev=cp["head"];added=0
        for event in events:
            body=normalize(key,event);encoded=canonical(body).decode()
            prior=db.execute("select body from security_audit121 where event_id=?",(body["id"],)).fetchone()
            if prior:
                if prior[0]!=encoded:raise ValueError("Conflicting source event")
                continue
            if n>=limit:raise ValueError("Audit capacity reached")
            n+=1;tag=mac(key,"chain",canonical([n,prev,body]))
            db.execute("insert into security_audit121 values(?,?,?,?,?)",(n,body["id"],encoded,prev,tag))
            prev=tag;added+=1
        return {"added":added,"checkpoint":{"seq":n,"head":prev}}
def report(db,key,anchor=None):
    cp=verify(db,key,anchor)
    counts={s:0 for s in ("info","warning","high","critical")};sources={};recent=[]
    for (body,) in db.execute("select body from security_audit121 order by seq"):
        e=json.loads(body);counts[e["severity"]]+=1;sources[e["source"]]=sources.get(e["source"],0)+1
        if e["severity"] in ("high","critical"):recent.append({k:e[k] for k in ("at","source","event","severity","subject_ref","package_ref")})
    return {"scope":"offline audit pilot; source completeness not certified","checkpoint":cp,"counts":counts,"sources":sources,"recent_alerts":recent[-20:],"publication_authority":False}
def event(source,source_id,kind,at,actor,subject,sha=None):
    return {"source":source,"source_id":str(source_id),"event":kind,"at":at,"actor":actor,"subject":subject,"sha256":sha}
def quarantine_events(db,instance):
    token(instance)
    return [event("quarantine",instance+":"+str(x[0]),x[4],x[2],x[3],x[1],x[5]) for x in db.execute("select e.seq,e.case_id,e.at,e.actor,e.event,c.sha from events e join cases c on c.id=e.case_id order by e.seq limit ?",(MAX_EVENTS+1,))]
def handoff_events(db,instance):
    token(instance);out=[]
    for x in db.execute("select nonce,version_id,request,state,accepted_at from handoff_requests order by version_id,generation limit ?",(MAX_EVENTS+1,)):
        req=json.loads(x[2]);out.append(event("handoff",instance+":"+x[0]+":request","request_pending",req["requested_at"],None,x[1],req["sha256"]))
        if x[3]!="pending":out.append(event("handoff",instance+":"+x[0]+":receipt","receipt_"+x[3],x[4],None,x[1],req["sha256"]))
    return out
def database_events(rows,instance):
    # Trusted local SQL exporter only, not a public ingestion endpoint.
    token(instance);out=[]
    if len(rows)>MAX_EVENTS:raise ValueError("Export too large")
    for x in rows:
        if set(x)!={"id","event","at","actor","subject","sha256"}:raise ValueError("Invalid database export")
        out.append(event("database",instance+":"+token(x["id"]),x["event"],x["at"],x["actor"],x["subject"],x["sha256"]))
    return out
