#!/usr/bin/env python3
"""Bounded, non-executing ZIP structural gate. NOT antivirus or security approval."""
import argparse, hashlib, io, json, pathlib, re, stat, sys, unicodedata, zipfile, zlib
MAX = 2 * 1024 * 1024
MAX_ENTRIES = 100
EXTENSIONS = {".html",".htm",".js",".css",".json",".txt",".png",".jpg",".jpeg",".webp",".gif",".mp3",".wav",".ogg",".mp4"}
def inspect(data):
    result = {"sha256":hashlib.sha256(data).hexdigest(),"status":"rejected","scope":"structural-only; not malware clearance","entries":0,"expanded_bytes":0}
    try:
        if not 22 <= len(data) <= MAX: raise ValueError("archive_size")
        if not data.startswith(b"PK\x03\x04"): raise ValueError("zip_header")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos=z.infolist()
            if not 1 <= len(infos) <= MAX_ENTRIES: raise ValueError("entry_count")
            seen=set(); files=set(); dirs=set(); total=0
            for entry in infos:
                name=entry.orig_filename
                clean=name.removesuffix("/")
                parts=clean.split("/")
                if not clean or len(name)>240 or "\\" in name or ":" in name or any(not p or p in (".","..") or p.endswith((" ",".")) for p in parts) or any(unicodedata.category(c).startswith("C") for c in name):
                    raise ValueError("unsafe_path")
                key=unicodedata.normalize("NFC",clean).casefold()
                if key in seen: raise ValueError("duplicate_path")
                seen.add(key)
                mode=(entry.external_attr >> 16) & 0o170000
                if mode not in (0,stat.S_IFREG,stat.S_IFDIR) or (mode==stat.S_IFDIR and not entry.is_dir()) or (mode==stat.S_IFREG and entry.is_dir()):
                    raise ValueError("special_file")
                if entry.flag_bits & 1 or entry.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED): raise ValueError("unsupported_zip")
                if entry.is_dir():
                    if entry.file_size: raise ValueError("directory_data")
                    dirs.add(key);continue
                files.add(key)
                if pathlib.PurePosixPath(clean).suffix.lower() not in EXTENSIONS: raise ValueError("file_type")
                total+=entry.file_size
                if total>MAX or entry.compress_size>MAX: raise ValueError("expanded_limit")
                with z.open(entry) as stream:
                    raw=stream.read(entry.file_size+1)
                    if len(raw)!=entry.file_size or stream.read(1): raise ValueError("size_mismatch")
                if raw.startswith((b"MZ",b"\x7fELF",b"PK\x03\x04")): raise ValueError("binary_or_nested_archive")
            for name in files|dirs:
                bits=name.split("/")
                if any("/".join(bits[:i]) in files for i in range(1,len(bits))): raise ValueError("path_collision")
            entries=[n for n in z.namelist() if n=="index.html" or n.endswith("/index.html")]
            if "index.html" not in entries and len(entries)!=1: raise ValueError("index_missing_or_ambiguous")
            result.update(status="structure_pass",entries=len(infos),expanded_bytes=total)
    except (ValueError,RuntimeError,NotImplementedError,zipfile.BadZipFile,OSError,EOFError,zlib.error) as e:
        result["reason"]=str(e)[:160]
    return result
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("zip",type=pathlib.Path)
    args=parser.parse_args()
    with args.zip.open("rb") as f: data=f.read(MAX+1)
    result=inspect(data)
    print(json.dumps(result,sort_keys=True))
    return 0 if result["status"]=="structure_pass" else 1
if __name__=="__main__": sys.exit(main())
