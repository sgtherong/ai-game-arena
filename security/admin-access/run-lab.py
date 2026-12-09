#!/usr/bin/env python3
"""CI-only, disposable authenticated static origin. No host auth changes."""
import base64,contextlib,hashlib,http.client,json,os,pathlib,secrets,subprocess,sys,tempfile,time
ROOT=pathlib.Path(__file__).resolve().parents[2]
IMAGE="nginx@sha256:a8b39bd9cf0f83869a2162827a0caf6137ddf759d50a171451b335cecc87d236"
PATHS=("/", "/index.html", "/infra/center.html", "/infra/mcp.html", "/infra/operations.html",
       "/infra/operations.js", "/infra/operations-assistant.js", "/assets/language.js",
       "/release.json", "/config.js", "/infra%2foperations.html", "/infra/operations.html?public=1")
def cmd(*args,**kw):
    return subprocess.run(args,check=True,**kw)
def docker(*args,**kw):
    return cmd("docker","--context","default",*args,**kw)
def get(port,path,auth=None,method="GET"):
    headers={} if auth is None else {"Authorization":"Basic "+base64.b64encode(auth.encode()).decode()}
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1",port,timeout=4)) as conn:
        conn.request(method,path,headers=headers)
        r=conn.getresponse()
        return r.status,dict((k.lower(),v) for k,v in r.getheaders()),r.read(2*1024*1024)
def check(port,credential):
    assert get(port,"/healthz")[0]==200
    for path in PATHS:
        code,headers,body=get(port,path)
        assert code==401,path
        assert headers.get("www-authenticate","").startswith("Basic "),path
        assert headers.get("cache-control")=="no-store",path
        assert b"AI GAMENOVENT" not in body,path
        assert get(port,path,"fixture:wrong-password")[0]==401,path
        assert get(port,path,credential)[0]==200,path
    assert get(port,"/infra/operations.html",method="HEAD")[0]==401
    assert get(port,"/infra/operations.html",credential,method="HEAD")[0]==200
    assert get(port,"/infra/operations.html",credential,method="POST")[0] in (403,405)
    assert get(port,"/infra/operations.html",method="POST")[0] in (401,403,405)
    for path in ("/.git/config","/run/agn-auth/users","/mcp_server/server.py","/infrastructure/backup_archive.py",
                 "/security/admin-access/nginx.conf","/operations-report.json"):
        assert get(port,path,credential)[0]==404,path
    code,headers,body=get(port,"/config.js",credential)
    assert body==b"window.ARENA_CONFIG = {}; // Infrastructure preview: no Supabase connection.\n"
    assert "connect-src 'none'" in headers["content-security-policy"]
    print("PASS: denied unauthenticated and incorrect credentials across direct routes/assets; correct credential reads only")
    print("PASS: HEAD, encoded route, query, POST denial, private source and offline config")
def main():
    assert os.environ.get("GITHUB_ACTIONS")=="true","Disposable CI runner only"
    assert os.geteuid()!=0
    assert docker("context","inspect","default","--format","{{.Endpoints.docker.Host}}",capture_output=True,text=True).stdout.strip()=="unix:///var/run/docker.sock"
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="agn-auth-lab-",dir=ROOT) as tmp:
        d=pathlib.Path(tmp)
        sha=cmd("git","-C",str(ROOT),"rev-parse","HEAD",capture_output=True,text=True).stdout.strip()
        state=d/"infra-preview";state.mkdir()
        p=cmd(sys.executable,"-I","-B",str(ROOT/"infrastructure/deploy.py"),"--root",str(state),"--repo",str(ROOT),"prepare","--commit",sha,"--image",IMAGE,capture_output=True,text=True)
        web=pathlib.Path(json.loads(p.stdout)["release"])/"web"
        password=secrets.token_urlsafe(32)
        digest=cmd("openssl","passwd","-6","-stdin",input=password+"\n",capture_output=True,text=True).stdout.strip()
        assert digest.startswith("$6$")
        # CI fixture only: parent is private; mounted hash readable by UID 101.
        # Real credentials must be installed separately by an authorized operator.
        users=d/"users";users.write_text("fixture:"+digest+"\n");users.chmod(0o444)
        name="agn-auth-lab-"+secrets.token_hex(6)
        try:
            docker("run","-d","--name",name,"--label","agn.disposable.auth.lab=true",
                   "--pull","never","--user","101:101","--read-only","--cap-drop","ALL","--security-opt","no-new-privileges:true",
                   "--memory","128m","--cpus","0.5","--pids-limit","64",
                   "--tmpfs","/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777",
                   "-p","127.0.0.1::8080",
                   "--mount",f"type=bind,source={web},target=/usr/share/nginx/html,readonly",
                   "--mount",f"type=bind,source={ROOT/'security/admin-access/nginx.conf'},target=/etc/nginx/nginx.conf,readonly",
                   "--mount",f"type=bind,source={users},target=/run/agn-auth/users,readonly",
                   "--entrypoint","nginx",IMAGE,"-g","daemon off;",stdout=subprocess.DEVNULL)
            out=docker("port",name,"8080/tcp",capture_output=True,text=True).stdout.strip()
            assert out.startswith("127.0.0.1:")
            port=int(out.split(":")[-1])
            for _ in range(30):
                try:
                    if get(port,"/healthz")[0]==200:break
                except OSError:pass
                time.sleep(1)
            else:raise RuntimeError("Isolated auth lab not ready")
            check(port,"fixture:"+password)
            print("PASS: isolated administrator access candidate; no active deployment")
        finally:
            subprocess.run(["docker","--context","default","rm","-f",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
if __name__=="__main__":main()
