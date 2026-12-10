#!/usr/bin/env python3
"""Private local backup and non-activating restore drill for the offline preview.
No production DB, credentials, Docker commands, source changes or network calls."""
import argparse,contextlib,datetime,fcntl,hashlib,json,os,pathlib,re,shutil,sqlite3,stat,sys,tempfile,time,uuid
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import deploy, snapshot, resource_history as rh
ROOT=pathlib.Path("/var/lib/ai-gamenovent")
MAX_SET=96*1024*1024
MAX_FILES=270
MAX_SETS=5
MAX_TOTAL=MAX_SET*MAX_SETS
NAME=re.compile(r"backup-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}\Z")
HEX=re.compile(r"[a-f0-9]{64}\Z")
REL=snapshot.RELEASE_NAME
def digest(b):return hashlib.sha256(b).hexdigest()
def canonical(x):return (json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=True)+"\n").encode()
def directory(p,private=False):
    if not p.is_absolute() or ".." in p.parts:raise ValueError("Trusted absolute path required")
    uid=os.geteuid()
    for q in [p,*p.parents]:
        s=q.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid not in (0,uid) or s.st_mode&0o022:raise ValueError("Unsafe directory")
    s=p.lstat()
    if s.st_uid!=uid or (private and s.st_mode&0o077):raise ValueError("Private owner directory required")
def read(p,limit=MAX_SET):
    return snapshot.secure_read(p,os.geteuid(),limit)
def write(p,data):
    p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with p.open("xb") as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    p.chmod(0o600)
def sync_dir(p):
    fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
@contextlib.contextmanager
def locked(path,exclusive,create=False):
    if create:
        try:fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);os.close(fd)
        except FileExistsError:pass
    s=snapshot.secure_stat(path,os.geteuid())
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        t=os.fstat(f.fileno())
        if (s.st_dev,s.st_ino)!=(t.st_dev,t.st_ino):raise ValueError("Lock changed")
        fcntl.flock(f,(fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)|fcntl.LOCK_NB)
        yield
def inventory(root,exclude=None):
    out={};total=0;count=0;stack=[root]
    while stack:
        p=stack.pop()
        with os.scandir(p) as entries:
            for e in entries:
                count+=1
                if count>MAX_FILES*2:raise ValueError("Inventory limit")
                q=pathlib.Path(e.path)
                if e.is_dir(follow_symlinks=False):
                    snapshot.secure_stat(q,os.geteuid(),True);stack.append(q);continue
                s=snapshot.secure_stat(q,os.geteuid())
                total+=s.st_size
                if total>MAX_SET:raise ValueError("Backup size limit")
                name=q.relative_to(root).as_posix()
                if name!=exclude:
                    if len(out)>=MAX_FILES:raise ValueError("File limit")
                    out[name]={"bytes":s.st_size,"sha256":digest(read(q))}
    return out,total
def clone_tree(src,dst):
    directory(src)
    inv,_=inventory(src)
    for name,meta in inv.items():
        data=read(src/name)
        if len(data)!=meta["bytes"] or digest(data)!=meta["sha256"]:raise ValueError("Source changed")
        write(dst/name,data)
    return inv
def release_identity(p):
    m=REL.fullmatch(p.name)
    if not m:raise ValueError("Invalid release name")
    # Bounded regular-file traversal before using existing deploy verifier.
    inventory(p)
    meta=deploy.verify(p)
    if meta["commit"]!=m[1] or meta["image"].split(":")[-1]!=m[2]:raise ValueError("Release identity mismatch")
    return {"name":p.name,"commit":m[1]}
def check_db(path):
    data=read(path,rh.MAX_DB)
    if not data.startswith(b"SQLite format 3\0") or data[18:20]!=b"\x01\x01":raise ValueError("Standalone SQLite expected")
    with contextlib.closing(sqlite3.connect(":memory:",isolation_level=None)) as db:
        db.deserialize(data);db.execute("pragma trusted_schema=off");db.execute("pragma query_only=on")
        if db.execute("pragma quick_check").fetchall()!=[("ok",)]:raise ValueError("SQLite integrity failed")
        if db.execute("select type,name from sqlite_schema where name not like 'sqlite_%'").fetchall()!=[("table","samples")]:raise ValueError("Unexpected SQLite schema")
        count=db.execute("select count(*) from samples").fetchone()[0]
        if not 0<=count<=rh.MAX_SAMPLES:raise ValueError("SQLite row limit")
        # Existing exporter checks bounded metrics and clock; use latest stored time for the drill.
        last=db.execute("select max(captured) from samples").fetchone()[0]
        rh.export(db,last if last is not None else int(time.time()))
        return count
def copy_db(src,dst):
    # SQLite backup API takes a consistent snapshot rather than copying a live DB file.
    directory(src,True)
    dst.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    deadline=time.monotonic()+15
    def progress(status,remaining,total):
        if time.monotonic()>deadline or total*4096>rh.MAX_DB:raise ValueError("SQLite backup limit")
    with contextlib.closing(rh.connect(src,False)) as old,contextlib.closing(sqlite3.connect(dst)) as new:
        old.backup(new,pages=64,progress=progress,sleep=.05)
        new.execute("pragma journal_mode=DELETE")
    dst.chmod(0o600)
    with dst.open("rb") as f:os.fsync(f.fileno())
    return check_db(dst)
class BackupQuotaError(ValueError):pass
def capacity(root):
    directory(root,True)
    count=0;total=0
    for p in root.iterdir():
        if p.name==".lock":
            snapshot.secure_stat(p,os.geteuid());continue
        if not NAME.fullmatch(p.name):raise ValueError("Unexpected backup store entry")
        directory(p,True)
        _,size=inventory(p)
        count+=1;total+=size
    if count>=MAX_SETS or total+MAX_SET>MAX_TOTAL:raise BackupQuotaError("Backup quota reached; manual archival required")
    if shutil.disk_usage(root).free<2*1024**3+MAX_SET:raise ValueError("Insufficient disk reserve")
def create(root, prepare_slot=None):
    directory(root,True)
    store=root/"backups";live=root/"infra-preview";resource=root/"resource-history"
    directory(store,True);directory(live,True);directory(live/"releases")
    with locked(store/".lock",True,True):
        try:
            capacity(store)
        except BackupQuotaError:
            if prepare_slot is None:
                raise
            prepare_slot()
            capacity(store)
        temp=pathlib.Path(tempfile.mkdtemp(prefix=".pending-",dir=store))
        try:
            # Deployment state and release copy protected by shared deploy lock.
            with locked(live/".lock",False):
                state=json.loads(read(live/"state.json",16384))
                refs={}
                for k in ("current","previous"):
                    value=state.get(k)
                    if not value:raise ValueError("Both release references required")
                    p=pathlib.Path(value)
                    if p.parent!=live/"releases":raise ValueError("Release path escape")
                    directory(p);refs[k]=release_identity(p)
                    clone_tree(p,temp/"releases"/p.name)
                    release_identity(temp/"releases"/p.name)
                if refs["current"]==refs["previous"]:raise ValueError("Distinct previous release required")
                # Only sanitized history; not full raw log with error details.
                hist=snapshot.history(live,os.geteuid())
                write(temp/"deployment-history.json",canonical(hist))
            samples=copy_db(resource,temp/"resource.sqlite3")
            created=datetime.datetime.now(datetime.timezone.utc)
            name="backup-"+created.strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:12]
            inv,_=inventory(temp)
            manifest={"schema":1,"scope":"offline_preview_local_only","backup":name,"created_at":created.strftime("%Y-%m-%dT%H:%M:%SZ"),"releases":refs,"resource_samples":samples,"files":inv,"production_db_included":False}
            raw=canonical(manifest);write(temp/"backup-manifest.json",raw)
            # Verify from the copy before making visible.
            verify_set(temp,digest(raw),name)
            for q in sorted((p for p in temp.rglob("*") if p.is_dir()),key=lambda p:len(p.parts),reverse=True):sync_dir(q)
            sync_dir(temp);final=store/name;temp.rename(final);sync_dir(store)
            return {"backup":name,"manifest_sha256":digest(raw),"files":len(inv),"resource_samples":samples,"production_db_included":False,"verified":True}
        finally:
            if temp.exists():shutil.rmtree(temp)
def verify_set(path,expected,name=None):
    if not HEX.fullmatch(expected):raise ValueError("Trusted manifest SHA-256 required")
    directory(path,True)
    raw=read(path/"backup-manifest.json",65536)
    if digest(raw)!=expected:raise ValueError("External manifest digest mismatch")
    m=json.loads(raw)
    if set(m)!={"schema","scope","backup","created_at","releases","resource_samples","files","production_db_included"} or m["schema"]!=1 or m["scope"]!="offline_preview_local_only" or m["backup"]!=(name or path.name) or not NAME.fullmatch(m["backup"]) or m["production_db_included"] is not False:raise ValueError("Invalid backup manifest")
    actual,total=inventory(path,"backup-manifest.json")
    if actual!=m["files"]:raise ValueError("Backup inventory mismatch")
    if set(m["releases"])!={"current","previous"}:raise ValueError("Invalid release references")
    names=set()
    for ref in m["releases"].values():
        if not isinstance(ref,dict) or set(ref)!={"name","commit"} or not REL.fullmatch(ref["name"]):raise ValueError("Invalid release reference")
        p=path/"releases"/ref["name"];directory(p)
        if release_identity(p)!=ref:raise ValueError("Backup release mismatch")
        names.add(ref["name"])
    if len(names)!=2 or any(f not in ("resource.sqlite3","deployment-history.json") and not any(f.startswith("releases/"+n+"/") for n in names) for f in actual):raise ValueError("Unexpected backup content")
    if check_db(path/"resource.sqlite3")!=m["resource_samples"]:raise ValueError("Backup DB sample mismatch")
    return {"backup":m["backup"],"verified":True,"bytes":total,"resource_samples":m["resource_samples"],"production_db_included":False}
def drill(root,name,expected):
    if not NAME.fullmatch(name):raise ValueError("Invalid backup ID")
    directory(root,True);store=root/"backups";directory(store,True)
    with locked(store/".lock",False):
        src=store/name
        verify_set(src,expected)
        if shutil.disk_usage(store).free<2*1024**3+MAX_SET:raise ValueError("Insufficient disk reserve")
        start=time.monotonic()
        # A temporary private copy, never activated, always removed.
        with tempfile.TemporaryDirectory(prefix=".drill-",dir=store) as t:
            dst=pathlib.Path(t);clone_tree(src,dst)
            result=verify_set(dst,expected,name)
        return {**result,"drill":"isolated_file_and_sqlite_copy","elapsed_seconds":round(time.monotonic()-start,3),"temporary_copy_removed":True,"service_activation":False}
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="command",required=True)
    s.add_parser("create")
    for cmd in ("verify","drill"):
        a=s.add_parser(cmd);a.add_argument("backup");a.add_argument("--manifest-sha256",required=True)
    a=p.parse_args()
    try:
        if a.command=="create":result=create(ROOT)
        elif a.command=="drill":result=drill(ROOT,a.backup,a.manifest_sha256)
        else:
            if not NAME.fullmatch(a.backup):raise ValueError("Invalid backup ID")
            directory(ROOT,True);store=ROOT/"backups";directory(store,True)
            with locked(store/".lock",False):result=verify_set(store/a.backup,a.manifest_sha256)
        print(json.dumps(result,sort_keys=True,indent=2));return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):
        print("Backup operation blocked; no live service changes",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
