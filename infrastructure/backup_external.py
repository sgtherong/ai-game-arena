#!/usr/bin/env python3
"""Explicit offline backup transfer to a separate mounted filesystem.
No network, deletion of retained sets, production database or service activation.
"""
import argparse,contextlib,json,os,pathlib,shutil,sys,tempfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import backup_recovery as b
import backup_archive as a

MAX_EXPORTS=5
RESERVE=2*1024**3
def require(ok):
    if not ok:raise ValueError("Independent backup safety gate blocked")
def separate(root,destination):
    b.directory(root,True);b.directory(destination,True)
    require(root!=destination and root not in destination.parents and destination not in root.parents)
    # A private directory directly beneath an explicitly mounted filesystem.
    # Different device/mount is not proof of independent physical hardware or offsite retention.
    require(os.path.ismount(destination.parent))
    require(destination.stat().st_dev==destination.parent.stat().st_dev)
    require(destination.stat().st_dev!=root.stat().st_dev)
def inventory(destination):
    return a.enumerate_sets(destination,MAX_EXPORTS)
def sync_tree(path):
    for p in sorted((p for p in path.rglob("*") if p.is_dir()),key=lambda p:len(p.parts),reverse=True):
        b.sync_dir(p)
    b.sync_dir(path)
def copy_verified(source,destination,name,expected):
    """Internal primitive. CLI independently requires separate mounted filesystem."""
    require(b.NAME.fullmatch(name) is not None and b.HEX.fullmatch(expected) is not None)
    b.directory(source,True);b.directory(destination,True)
    require(source.name==name and source!=destination and source not in destination.parents and destination not in source.parents)
    original=b.verify_set(source,expected)
    with b.locked(destination/".lock",True,True):
        rows=inventory(destination)
        require(len(rows)<MAX_EXPORTS)
        require(sum(v["bytes"] for v in rows)+original["bytes"]<=MAX_EXPORTS*b.MAX_SET)
        require(shutil.disk_usage(destination).free>=RESERVE+b.MAX_SET)
        final=destination/name
        require(not final.exists() and not final.is_symlink())
        with tempfile.TemporaryDirectory(prefix=".transfer-",dir=destination) as t:
            work=pathlib.Path(t)
            copied=work/name;copied.mkdir(mode=0o700)
            b.clone_tree(source,copied)
            verified=b.verify_set(copied,expected)
            require(verified==original)
            sync_tree(copied)
            # Destination is private and locked; never overwrite an existing set.
            require(not final.exists() and not final.is_symlink())
            copied.rename(final)
            b.sync_dir(destination)
            require(b.verify_set(final,expected)==original)
        return {"copied":True,"source_preserved":True,"bytes":original["bytes"],
                "manifest_digest_match":True,"production_db_included":False,
                "service_activation":False,"offsite_verified":False}
@contextlib.contextmanager
def verified_source(root,name,expected,source_kind):
    require(source_kind in ("active","archive"))
    with a.inventory(root) as (active,vault,receipt,rows,archives):
        candidates=rows if source_kind=="active" else archives
        row=next((v for v in candidates if v["id"]==name),None)
        require(row is not None and row["sha256"]==expected)
        yield (active if source_kind=="active" else vault)/name

def transfer(root,destination,name,expected,source_kind):
    separate(root,destination)
    with verified_source(root,name,expected,source_kind) as source:
        return copy_verified(source,destination,name,expected)
def verify_external(destination,name,expected,drill=False):
    require(b.NAME.fullmatch(name) is not None and b.HEX.fullmatch(expected) is not None)
    b.directory(destination,True)
    with b.locked(destination/".lock",True if drill else False):
        src=destination/name
        result=b.verify_set(src,expected)
        if drill:
            require(shutil.disk_usage(destination).free>=RESERVE+b.MAX_SET)
            with tempfile.TemporaryDirectory(prefix=".restore-drill-",dir=destination) as t:
                copy=pathlib.Path(t)/name;copy.mkdir(mode=0o700)
                b.clone_tree(src,copy)
                require(b.verify_set(copy,expected)==result)
        return {"verified":True,"isolated_copy_drill":drill,"source_host_required":False,
                "bytes":result["bytes"],"resource_samples":result["resource_samples"],
                "manifest_digest_match":True,"production_db_included":False,
                "service_activation":False,"offsite_verified":False}
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for cmd in ("export","verify","drill"):
        q=sub.add_parser(cmd)
        q.add_argument("--destination",type=pathlib.Path,required=True)
        q.add_argument("--backup",required=True)
        q.add_argument("--manifest-sha256",required=True)
        if cmd=="export":
            q.add_argument("--source",choices=("active","archive"),required=True)
            q.add_argument("--confirm-copy",action="store_true",required=True)
    args=p.parse_args()
    if os.geteuid()!=0:p.error("Authorized root operator required")
    try:
        if args.command=="export":
            x=transfer(b.ROOT,args.destination,args.backup,args.manifest_sha256,args.source)
        else:
            # Verification can run on another trusted host with no source store.
            x=verify_external(args.destination,args.backup,args.manifest_sha256,args.command=="drill")
        print(json.dumps(x,sort_keys=True,indent=2));return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,b.sqlite3.Error):
        print("Independent backup operation blocked or incomplete; inspect both stores before retry",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
