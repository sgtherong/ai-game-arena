#!/usr/bin/env python3
"""Local-only immutable static release manager. No live database, SSH or firewall operations."""
import argparse, hashlib, json, os, pathlib, re, shutil, subprocess, tempfile, time, urllib.request, urllib.error, fcntl, socket, stat
from datetime import datetime, timezone
P = pathlib.Path
FILES = (
    "index.html", "config.js", "arena-sdk.js", "sitemap.xml",
    "assets/gamenovent-logo.svg", "assets/gamenovent-mark.svg", "assets/language.js", "assets/game-landing-language.js",
    "games/neon/index.html", "games/orbit/index.html", "games/tiles/index.html",
    "games/skyline-courier/index.html", "policies/privacy.html", "policies/submissions.html",
    "policies/terms.html", "policies/center.html", "policies/catalog.js",
    "policies/center.css", "policies/center.js",
    "infra/center.html", "infra/center.css", "infra/center.js", "infra/incident.js",
    "infra/mcp.html", "infra/mcp.css", "infra/mcp.js",
    "infra/operations.html", "infra/operations.css", "infra/operations.js",
    "infra/operations-incident.js", "infra/operations-playbooks.js", "infra/operations-assistant.js",
    "help/center.html", "help/catalog.js", "help/center.css", "help/center.js", "practice/index.html", "practice/lab.css", "practice/lab.js",
)
OFFLINE = b"window.ARENA_CONFIG = {}; // Infrastructure preview: no Supabase connection.\n"
PROJECT = "agn-infra-preview"
PORT = 18082
DIGEST = re.compile(r"(?:docker\.io/library/)?nginx(?:\:[\w.-]+)?@sha256:[a-f0-9]{64}\Z")
SHA = re.compile(r"[a-f0-9]{40}\Z")
# Reviewed offline Compose template. Changes require a new security review.
TRUSTED_COMPOSE = "services:\n  web:\n    image: ${AGN_IMAGE:?digest required}\n    entrypoint: [\"nginx\", \"-g\", \"daemon off;\"]\n    user: \"101:101\"\n    read_only: true\n    cap_drop: [ALL]\n    security_opt: [\"no-new-privileges:true\"]\n    restart: unless-stopped\n    cpus: 0.5\n    mem_limit: 128m\n    pids_limit: 64\n    ports: [\"127.0.0.1:${AGN_PORT:-18082}:8080\"]\n    volumes:\n      - ./web:/usr/share/nginx/html:ro\n      - ./nginx.conf:/etc/nginx/nginx.conf:ro\n    tmpfs:\n      - /tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777\n    logging:\n      driver: json-file\n      options:\n        max-size: \"10m\"\n        max-file: \"3\"\n    healthcheck:\n      test: [\"CMD\", \"wget\", \"-q\", \"-O\", \"/dev/null\", \"http://127.0.0.1:8080/healthz\"]\n      interval: 10s\n      timeout: 3s\n      retries: 3\n      start_period: 5s\n".encode("utf-8")
def run(*args, env=None, capture=False):
    return subprocess.run(args, check=True, env=env, stdout=subprocess.PIPE if capture else None).stdout
def git(repo, *args):
    return run("git", "-C", str(repo), *args, capture=True)
def blob(repo, commit, name):
    entry = git(repo, "ls-tree", commit, "--", name).decode().strip()
    if not entry.startswith(("100644 blob ", "100755 blob ")) or entry.split("\t")[-1] != name:
        raise ValueError("Not a regular tracked file: " + name)
    return git(repo, "show", commit + ":" + name)
def hashfile(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def dump(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2, sort_keys=True); f.write("\n"); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
def read(path):
    return json.loads(path.read_text())
def manifest(directory):
    result = {}
    for p in sorted(directory.rglob("*")):
        st = p.lstat()
        if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
            raise ValueError("Special file or symlink in release: " + str(p))
        if stat.S_ISREG(st.st_mode) and st.st_nlink != 1:
            raise ValueError("Hard-linked release file: " + str(p))
        if p.is_file() and p != directory / "manifest.json":
            result[p.relative_to(directory).as_posix()] = hashfile(p)
    return result
def verify(directory):
    if directory.is_symlink() or not directory.is_dir(): raise ValueError("Invalid release directory")
    if manifest(directory) != read(directory / "manifest.json"):
        raise ValueError("Release checksum or file inventory mismatch")
    if (directory / "compose.yaml").read_bytes() != TRUSTED_COMPOSE:
        raise ValueError("Unapproved Compose template")
    if (directory / "web/config.js").read_bytes() != OFFLINE:
        raise ValueError("Live config prohibited")
    meta = read(directory / "deployment.json")
    if not SHA.fullmatch(meta["commit"]) or not DIGEST.fullmatch(meta["image"]):
        raise ValueError("Invalid release metadata")
    if meta["mode"] != "offline-preview" or meta["production_enabled"] is not False: raise ValueError("Production disabled")
    return meta
def public_metadata(version, commit):
    return {"infrastructure_version":version["infrastructure_version"],"application_baseline":version["application_baseline"],"commit":commit,"mode":"offline-preview"}
def prepare(repo, root, commit, image):
    if not SHA.fullmatch(commit) or not DIGEST.fullmatch(image):
        raise ValueError("Full Git SHA and nginx digest required")
    if git(repo, "rev-parse", "--verify", commit+"^{commit}").decode().strip() != commit:
        raise ValueError("Commit mismatch")
    release = root / "releases" / (commit + "-" + image.split(":")[-1])
    if release.exists():
        verify(release)
        expected = set(FILES) | {"healthz", "release.json"}
        actual = {p.relative_to(release / "web").as_posix() for p in (release / "web").rglob("*") if p.is_file()}
        if actual != expected: raise ValueError("Unexpected web inventory")
        for name in FILES:
            data = OFFLINE if name == "config.js" else blob(repo, commit, name)
            if (release / "web" / name).read_bytes() != data: raise ValueError("Source mismatch: " + name)
        for name in ("compose.yaml", "nginx.conf", "release.json"):
            if (release / name).read_bytes() != blob(repo, commit, "infrastructure/" + name): raise ValueError("Source mismatch: " + name)
        version = read(release / "release.json")
        if read(release / "deployment.json") != dict(version, commit=commit, image=image): raise ValueError("Metadata mismatch")
        if read(release / "web/release.json") != public_metadata(version, commit) or (release / "web/healthz").read_bytes() != b"ok\n": raise ValueError("Generated metadata mismatch")
        return release
    if shutil.disk_usage(root).free < 2*1024**3:
        raise ValueError("Less than 2 GiB free; deployment refused")
    temp = P(tempfile.mkdtemp(prefix=".build-", dir=root / "releases"))
    try:
        for name in FILES:
            data = blob(repo, commit, name)
            path = temp / "web" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(OFFLINE if name == "config.js" else data)
        for name in ("compose.yaml", "nginx.conf", "release.json"):
            (temp / name).write_bytes(blob(repo, commit, "infrastructure/" + name))
        version = read(temp / "release.json")
        if version["mode"] != "offline-preview" or version["production_enabled"] is not False:
            raise ValueError("Only offline releases permitted")
        meta = dict(version, commit=commit, image=image)
        dump(temp / "deployment.json", meta)
        (temp / "web/healthz").write_bytes(b"ok\n")
        (temp / "web/release.json").write_text(json.dumps(public_metadata(version, commit))+"\n")
        dump(temp / "manifest.json", manifest(temp))
        for p in temp.rglob("*"):
            p.chmod(0o755 if p.is_dir() else 0o644)
        temp.chmod(0o755)
        verify(temp)
        temp.rename(release)
        return release
    finally:
        if temp.exists(): shutil.rmtree(temp)
def compose(directory, *args, capture=False):
    meta = verify(directory)
    env = dict(os.environ, AGN_IMAGE=meta["image"], AGN_PORT=str(PORT))
    # Do not inherit alternate Docker daemon or Compose settings from shell.
    for key in tuple(env):
        if key.startswith("COMPOSE_") or key in ("DOCKER_HOST","DOCKER_CONTEXT"): env.pop(key)
    return run("docker", "--context", "default", "compose", "--env-file", "/dev/null", "-p", PROJECT, "-f", str(directory / "compose.yaml"), *args, env=env, capture=capture)
def preflight(directory):
    meta = verify(directory)
    run("docker", "--context", "default", "image", "inspect", meta["image"], capture=True)
    compose(directory, "config", "--quiet")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("Unexpected HTTP redirect")
def get(path):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open("http://127.0.0.1:" + str(PORT) + "/" + path, timeout=3) as r:
        if r.status != 200: raise RuntimeError("Unexpected HTTP status")
        return r.read()
def health(directory):
    verify(directory)
    cid = compose(directory, "ps", "-q", "web", capture=True).decode().strip()
    if not cid: raise RuntimeError("Container not found")
    deadline = time.monotonic()+75
    while time.monotonic() < deadline:
        status = run("docker","--context","default","inspect","--format","{{.State.Health.Status}}",cid,capture=True).decode().strip()
        if status == "healthy": break
        time.sleep(2)
    else: raise RuntimeError("Container not healthy")
    if hashlib.sha256(get("")).hexdigest() != hashfile(directory / "web/index.html"):
        raise RuntimeError("Root HTTP checksum mismatch")
    for p in (directory / "web").rglob("*"):
        if p.is_file() and hashlib.sha256(get(p.relative_to(directory / "web").as_posix())).hexdigest() != hashfile(p):
            raise RuntimeError("HTTP checksum mismatch: " + str(p))
    for path in (".git/config","infrastructure/compose.yaml","supabase/schema/arena_v117_revenue_reconciliation.sql","manifest.json","tests/smoke.mjs","docs/README.md","infrastructure/snapshot.py","security/security_audit.py","security/export_audit_summary.py","infrastructure/database_catalog.sql","infrastructure/database_snapshot.py","infrastructure/resource_history.py","infrastructure/backup_recovery.py","infrastructure/backup_schedule.py","infrastructure/backup_summary.py","mcp_server/server.py","mcp_server/diagnostic.py","mcp_server/game_gateway.py","mcp_server/gateway.py","mcp_server/operations_report.py","mcp_server/operations_collect.py","infrastructure/backup_archive.py","mcp_server/operations_assistant.py","infrastructure/backup_external.py","security/staging/readiness/checks.sql","mcp_server/operations_publish.py","security/production_readiness.py","infra/operations-auto.html"):
        try: get(path)
        except urllib.error.HTTPError as e:
            if e.code not in (403,404): raise
        else: raise RuntimeError("Internal file exposed: "+path)
def log(root, event, **fields):
    with (root / "history.jsonl").open("a") as f:
        f.write(json.dumps(dict(event=event, timestamp=datetime.now(timezone.utc).isoformat(), **fields))+"\n")
def activate(root, target, state):
    preflight(target)
    old = P(state["current"]) if state.get("current") else None
    if not old:
        existing = run("docker","--context","default","ps","-aq","--filter","label=com.docker.compose.project="+PROJECT,capture=True).strip()
        if existing: raise RuntimeError("Candidate project already exists without local state")
        with socket.socket() as sock: sock.bind(("127.0.0.1",PORT))
    if old:
        try: health(old)
        except Exception as e: log(root,"pre_health_failed",error=str(e))
    log(root,"attempt",target=target.name)
    try:
        compose(target,"up","-d","--pull","never","--force-recreate")
        health(target)
        dump(root / "state.json", {"current":str(target),"previous":str(old) if old and old != target else state.get("previous")})
    except Exception as e:
        log(root,"failed",target=target.name,error=str(e))
        if old and old != target:
            preflight(old); compose(old,"up","-d","--pull","never","--force-recreate"); health(old)
            log(root,"auto_rollback_verified",target=old.name)
        elif not old:
            # No prior release: remove only our own Compose project.
            compose(target,"down")
        raise
    log(root,"activated",target=target.name)
def main():
    global PORT
    a=argparse.ArgumentParser()
    a.add_argument("--root",required=True,type=P)
    a.add_argument("--repo",type=P,default=P.cwd())
    a.add_argument("--port",type=int,default=18082,choices=[18082])
    a.add_argument("command",choices=["prepare","deploy","rollback","status","verify","stop"])
    a.add_argument("--commit"); a.add_argument("--image")
    args=a.parse_args()
    if args.root.is_symlink(): raise ValueError("Symlinked root prohibited")
    root=args.root.resolve(); PORT=args.port
    if root.name != "infra-preview": raise ValueError("Use dedicated infra-preview directory")
    root.mkdir(parents=True,exist_ok=True,mode=0o700); (root/"releases").mkdir(exist_ok=True)
    with (root/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        state=read(root/"state.json") if (root/"state.json").exists() else {}
        for key in ("current","previous"):
            if state.get(key) and P(state[key]).parent != root/"releases": raise ValueError("Invalid state path")
        if args.command in ("prepare","deploy"):
            if not args.commit or not args.image: a.error("--commit and --image required")
            target=prepare(args.repo,root,args.commit,args.image)
            if args.command=="deploy": activate(root,target,state)
            print(json.dumps({"release":str(target),"verified":True}))
        elif args.command=="rollback":
            if not state.get("previous"): raise ValueError("No previous release")
            activate(root,P(state["previous"]),state)
        elif args.command=="status":
            print(json.dumps(state,indent=2))
            if state.get("current"): compose(P(state["current"]),"ps")
        else:
            if not state.get("current"): raise ValueError("No active release")
            target=P(state["current"])
            if args.command=="verify": health(target); print("PASS: HTTP, health, isolation, SHA-256")
            else: compose(target,"down"); log(root,"stopped",target=target.name)
if __name__=="__main__": main()
