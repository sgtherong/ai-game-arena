#!/usr/bin/env python3
"""Read-only owner/mode/symlink audit. No chmod, Docker, network or credential reads."""
import argparse,json,os,pathlib,stat,sys
def check(path):
    findings=[]
    for p in [path,*path.parents]:
        try:s=p.lstat()
        except OSError:findings.append({"path":str(p),"reason":"unavailable"});continue
        if stat.S_ISLNK(s.st_mode):findings.append({"path":str(p),"reason":"symlink"})
        if s.st_uid!=0:findings.append({"path":str(p),"reason":"not_root_owned"})
        if s.st_mode&0o022:findings.append({"path":str(p),"reason":"group_or_world_writable"})
    return findings
def main():
    p=argparse.ArgumentParser();p.add_argument("paths",nargs="+",type=pathlib.Path);a=p.parse_args()
    findings=[]
    for path in a.paths:
        if not path.is_absolute() or ".." in path.parts:raise SystemExit("Absolute paths without traversal required")
        findings.extend(check(path))
        if path.is_dir() and not path.is_symlink():
            for root,dirs,files in os.walk(path,followlinks=False):
                for name in dirs+files:
                    x=pathlib.Path(root)/name;s=x.lstat()
                    if stat.S_ISLNK(s.st_mode) or s.st_uid!=0 or s.st_mode&0o022 or not (stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode)) or (stat.S_ISREG(s.st_mode) and s.st_nlink!=1):
                        findings.append({"path":str(x),"reason":"unsafe_tree_entry"})
    print(json.dumps({"status":"pass" if not findings else "blocked","finding_count":len(findings),"findings":findings[:100]},indent=2))
    return bool(findings)
if __name__=="__main__":sys.exit(main())
