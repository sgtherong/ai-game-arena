#!/usr/bin/env python3
"""Local signed handoff candidate, never an authorization to publish or run code."""
import hashlib,json,os,pathlib,re,secrets,sqlite3,subprocess,tempfile,time,uuid
from malware_gate import evaluate,IMAGE
from zip_gate import MAX
from quarantine_store import tx
MAX_PAYLOAD=64*1024*1024
MAX_REQUESTS=1000
REQUEST_TTL=600
RECEIPT_TTL=86400
HEX=re.compile(r"[a-f0-9]{64}\Z")
NONCE=re.compile(r"[a-f0-9]{32}\Z")
OUTCOMES={"no_detection","detected","structure_rejected","scan_error"}
FIELDS={"version_id","object_id","source_path","sha256","size","generation","nonce","requested_at","scanner_key","image"}
SCHEMA="""
create table if not exists handoff_packages(
 sha text primary key, payload blob not null, size integer not null
);
create trigger if not exists handoff_package_no_update before update on handoff_packages
begin select raise(abort,'Package update prohibited');end;
create trigger if not exists handoff_package_no_delete before delete on handoff_packages
begin select raise(abort,'Package delete prohibited');end;
create table if not exists handoff_requests(
 nonce text primary key, version_id text not null, generation integer not null,
 request text not null, state text not null, receipt text, signature text,
 accepted_at integer, unique(version_id,generation)
);
"""
def init(db):
    db.executescript(SCHEMA)
def canonical(body):
    return json.dumps(body,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")
def run_crypto(args):
    return subprocess.run(["openssl",*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10,check=True).stdout
def public_fingerprint(public):
    der=run_crypto(["pkey","-pubin","-in",str(public),"-outform","DER"])
    # Exact Ed25519 SubjectPublicKeyInfo format, not an arbitrary algorithm.
    if len(der)!=44 or not der.startswith(bytes.fromhex("302a300506032b6570032100")):raise ValueError("Ed25519 public key required")
    return hashlib.sha256(der).hexdigest()
def sign(body,private):
    with tempfile.TemporaryDirectory() as tmp:
        msg=pathlib.Path(tmp)/"message"
        msg.write_bytes(canonical(body))
        sig=run_crypto(["pkeyutl","-sign","-rawin","-inkey",str(private),"-in",str(msg)])
        if len(sig)!=64:raise ValueError("Ed25519 signature required")
        return sig.hex()
def verify(body,signature,public):
    if not isinstance(signature,str) or not re.fullmatch(r"[a-f0-9]{128}",signature):raise ValueError("Invalid signature encoding")
    with tempfile.TemporaryDirectory() as tmp:
        msg=pathlib.Path(tmp)/"message";sig=pathlib.Path(tmp)/"sig"
        msg.write_bytes(canonical(body));sig.write_bytes(bytes.fromhex(signature))
        try:run_crypto(["pkeyutl","-verify","-rawin","-pubin","-inkey",str(public),"-in",str(msg),"-sigfile",str(sig)])
        except subprocess.CalledProcessError as e:raise ValueError("Receipt signature invalid") from e
def timestamp(now):
    return int(time.time()) if now is None else now
def uuid_value(v):
    if not isinstance(v,str) or str(uuid.UUID(v))!=v:raise ValueError("Canonical UUID required")
def check_request(req):
    if set(req)!=FIELDS:raise ValueError("Invalid request fields")
    uuid_value(req["version_id"]);uuid_value(req["object_id"])
    path=req["source_path"]
    if not isinstance(path,str) or not 1<=len(path)<=512 or any(ord(c)<32 for c in path) or any(x in ("",".","..") for x in path.split("/")) or "\\" in path:raise ValueError("Invalid source path")
    if not isinstance(req["sha256"],str) or not HEX.fullmatch(req["sha256"]) or not isinstance(req["scanner_key"],str) or not HEX.fullmatch(req["scanner_key"]) or not isinstance(req["nonce"],str) or not NONCE.fullmatch(req["nonce"]):raise ValueError("Invalid request identity")
    if type(req["size"]) is not int or not 1<=req["size"]<=MAX or type(req["generation"]) is not int or req["generation"]<1 or type(req["requested_at"]) is not int:raise ValueError("Invalid request limits")
    if not isinstance(req["image"],str) or not IMAGE.fullmatch(req["image"]):raise ValueError("Scanner digest required")
def bytes_for(db,sha,size):
    r=db.execute("select payload,size from handoff_packages where sha=?",(sha,)).fetchone()
    if not r or r["size"]!=size or len(r["payload"])!=size or hashlib.sha256(r["payload"]).hexdigest()!=sha:raise ValueError("Stored package mismatch")
    return r["payload"]
def request(db,version,object_id,path,data,public,image,now=None):
    now=timestamp(now)
    if not 1<=len(data)<=MAX:raise ValueError("Package size")
    sha=hashlib.sha256(data).hexdigest();key=public_fingerprint(public)
    with tx(db):
        count=db.execute("select count(*) from handoff_requests").fetchone()[0]
        if count>=MAX_REQUESTS:raise ValueError("Request quota reached")
        generation=db.execute("select coalesce(max(generation),0)+1 from handoff_requests where version_id=?",(version,)).fetchone()[0]
        req={"version_id":version,"object_id":object_id,"source_path":path,"sha256":sha,"size":len(data),"generation":generation,"nonce":secrets.token_hex(16),"requested_at":now,"scanner_key":key,"image":image}
        check_request(req)
        existing=db.execute("select 1 from handoff_packages where sha=?",(sha,)).fetchone()
        if existing:bytes_for(db,sha,len(data))
        else:
            used=db.execute("select coalesce(sum(size),0) from handoff_packages").fetchone()[0]
            if used+len(data)>MAX_PAYLOAD:raise ValueError("Package quota reached")
            db.execute("insert into handoff_packages values(?,?,?)",(sha,data,len(data)))
        db.execute("insert into handoff_requests(nonce,version_id,generation,request,state) values(?,?,?,?,?)",(req["nonce"],version,generation,canonical(req).decode(),"pending"))
    return req
def scanner_receipt(req,data,private,public,approved_image,scan=evaluate,now=None):
    real=now is None
    started=timestamp(now)
    check_request(req)
    if req["scanner_key"]!=public_fingerprint(public) or req["image"]!=approved_image:raise ValueError("Unexpected scanner identity")
    if not 0<=started-req["requested_at"]<=REQUEST_TTL:raise ValueError("Expired request")
    if len(data)!=req["size"] or hashlib.sha256(data).hexdigest()!=req["sha256"]:raise ValueError("Scanner input mismatch")
    try:
        result=scan(data,approved_image)
        status=result.get("status");s=result.get("scanner") or {}
        if result.get("sha256")!=req["sha256"] or result.get("publish_allowed") is not False or status not in OUTCOMES:status="scan_error"
        if status=="no_detection" and not (result.get("structure")=="structure_pass" and s.get("status")=="no_detection" and s.get("image")==approved_image and s.get("exit_code")==0 and isinstance(s.get("engine"),str) and 1<=len(s["engine"])<=80):
            status="scan_error"
        engine=s.get("engine") if isinstance(s.get("engine"),str) and len(s["engine"])<=80 else ""
    except Exception:
        status="scan_error";engine=""
    body={**req,"outcome":status,"engine":engine,"signed_at":timestamp(None if real else now)}
    signature=sign(body,private)
    verify(body,signature,public)
    return body,signature
def latest(db,version):
    return db.execute("select * from handoff_requests where version_id=? order by generation desc limit 1",(version,)).fetchone()
def validate_body(body,signature,public,image,now):
    if set(body)!=FIELDS|{"outcome","engine","signed_at"}:raise ValueError("Invalid receipt fields")
    req={k:body[k] for k in FIELDS};check_request(req)
    if body["scanner_key"]!=public_fingerprint(public) or body["image"]!=image:raise ValueError("Untrusted scanner identity")
    if not isinstance(body["outcome"],str) or body["outcome"] not in OUTCOMES or not isinstance(body["engine"],str) or len(body["engine"])>80 or (body["outcome"]=="no_detection" and not body["engine"]):raise ValueError("Invalid receipt outcome")
    if type(body["signed_at"]) is not int or not 0<=body["signed_at"]-req["requested_at"]<=REQUEST_TTL or not 0<=now-body["signed_at"]<=RECEIPT_TTL:raise ValueError("Invalid receipt time")
    verify(body,signature,public)
    return req
def accept(db,body,signature,public,image,now=None):
    now=timestamp(now)
    req=validate_body(body,signature,public,image,now)
    if not 0<=now-req["requested_at"]<=REQUEST_TTL:raise ValueError("Request expired")
    with tx(db):
        r=latest(db,req["version_id"])
        if not r or r["state"]!="pending" or r["nonce"]!=req["nonce"] or r["request"]!=canonical(req).decode():raise ValueError("Unknown, replayed or superseded request")
        bytes_for(db,req["sha256"],req["size"])
        db.execute("update handoff_requests set state=?,receipt=?,signature=?,accepted_at=? where nonce=?",(body["outcome"],canonical(body).decode(),signature,now,req["nonce"]))
    return {"status":body["outcome"],"sha256":req["sha256"],"version_id":req["version_id"],"publish_allowed":False}
def verified_handoff(db,version,object_id,path,expected_sha,public,image,now=None):
    # Internal bytes only. Caller must separately satisfy DB review and publication policy.
    now=timestamp(now)
    with tx(db):
        r=latest(db,version)
        if not r or r["state"]!="no_detection" or r["accepted_at"] is None or not 0<=now-r["accepted_at"]<=RECEIPT_TTL:raise ValueError("No current clean receipt")
        body=json.loads(r["receipt"])
        req=validate_body(body,r["signature"],public,image,now)
        if r["request"]!=canonical(req).decode() or req["nonce"]!=r["nonce"] or req["generation"]!=r["generation"] or body["outcome"]!="no_detection" or (req["version_id"],req["object_id"],req["source_path"],req["sha256"])!=(version,object_id,path,expected_sha):raise ValueError("Handoff identity mismatch")
        data=bytes_for(db,expected_sha,req["size"])
        return data
