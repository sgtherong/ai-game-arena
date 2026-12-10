#!/usr/bin/env python3
"""Disposable TLS origin, verified chain/hostname and browser access. CI only."""
import base64,contextlib,http.client,importlib.util,json,os,pathlib,secrets,socket,ssl,subprocess,sys,tempfile,time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
ROOT=pathlib.Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location("auth_lab",pathlib.Path(__file__).with_name("run-lab.py"))
auth=importlib.util.module_from_spec(spec);spec.loader.exec_module(auth)
IMAGE=auth.IMAGE

def quiet(*args,**kw):
    return subprocess.run(args,check=True,capture_output=True,**kw)
def certs(d):
    quiet("openssl","req","-x509","-newkey","rsa:2048","-nodes","-sha256","-days","2",
          "-subj","/CN=AGN disposable test CA","-addext","basicConstraints=critical,CA:TRUE",
          "-addext","keyUsage=critical,keyCertSign,cRLSign","-keyout",str(d/"ca.key"),"-out",str(d/"ca.crt"))
    quiet("openssl","req","-new","-newkey","rsa:2048","-nodes","-subj","/CN=127.0.0.1",
          "-keyout",str(d/"server.key"),"-out",str(d/"server.csr"))
    ext=d/"server.ext";ext.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=IP:127.0.0.1\n")
    quiet("openssl","x509","-req","-in",str(d/"server.csr"),"-CA",str(d/"ca.crt"),"-CAkey",str(d/"ca.key"),
          "-CAcreateserial","-days","1","-sha256","-extfile",str(ext),"-out",str(d/"server.crt"))
    # Disposable files are inside private parent, only leaf key/cert mounted.
    # Do not use these permissions or credentials as a production key installation guide.
    for f in ("server.crt","server.key"):
        (d/f).chmod(0o444)

def get(port,ctx,path,credential=None,method="GET"):
    headers={} if credential is None else {"Authorization":"Basic "+base64.b64encode(credential.encode()).decode()}
    with contextlib.closing(http.client.HTTPSConnection("127.0.0.1",port,context=ctx,timeout=4)) as c:
        c.request(method,path,headers=headers)
        r=c.getresponse()
        return r.status,{k.lower():v for k,v in r.getheaders()},r.read(2*1024*1024)
def rejected(fn):
    try:fn()
    except ssl.SSLCertVerificationError:return
    raise AssertionError("Untrusted certificate or incorrect hostname accepted")

def validate(port,ca,credential):
    ctx=ssl.create_default_context(cafile=str(ca))
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    assert ctx.check_hostname and ctx.verify_mode==ssl.CERT_REQUIRED
    assert get(port,ctx,"/healthz")[0]==200
    rejected(lambda:get(port,ssl.create_default_context(),"/healthz"))
    def wrong_name():
        with socket.create_connection(("127.0.0.1",port),timeout=4) as s:
            with ctx.wrap_socket(s,server_hostname="wrong.invalid"):pass
    rejected(wrong_name)
    for version in (ssl.TLSVersion.TLSv1_2,ssl.TLSVersion.TLSv1_3):
        v=ssl.create_default_context(cafile=str(ca));v.minimum_version=v.maximum_version=version
        with socket.create_connection(("127.0.0.1",port),timeout=4) as s:
            with v.wrap_socket(s,server_hostname="127.0.0.1") as tls:
                assert tls.version()==("TLSv1.2" if version==ssl.TLSVersion.TLSv1_2 else "TLSv1.3")
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1",port,timeout=4)) as c:
        c.request("GET","/infra/operations.html")
        response=c.getresponse()
        assert response.status==400
        assert b"AI GAMENOVENT" not in response.read(65536)
    for path in auth.PATHS:
        code,headers,_=get(port,ctx,path)
        assert code==401 and headers.get("cache-control")=="no-store",path
        assert get(port,ctx,path,"fixture:wrong-password")[0]==401,path
        assert get(port,ctx,path,credential)[0]==200,path
    for path in ("/.git/config","/run/agn-tls/server.key","/run/agn-auth/users","/mcp_server/server.py","/operations-report.json"):
        assert get(port,ctx,path,credential)[0]==404,path
    assert get(port,ctx,"/infra/operations.html",credential,"POST")[0] in (403,405)
    assert b"window.ARENA_CONFIG = {};" in get(port,ctx,"/config.js",credential)[2]
    print("PASS: trusted TLS chain and hostname; TLS 1.2/1.3; untrusted CA, wrong name and plaintext rejected",flush=True)
    print("PASS: TLS origin authorization, assets, private files and read-only routes",flush=True)

def browser(d,port,password,dashboard=False):
    # Chromium Linux uses its own NSS trust store. Import only the disposable CA.
    home=d/"browser-home";db=home/".pki/nssdb";db.mkdir(parents=True,mode=0o700)
    quiet("certutil","-N","--empty-password","-d","sql:"+str(db))
    quiet("certutil","-A","-d","sql:"+str(db),"-n","AGN disposable test CA","-t","C,,","-i",str(d/"ca.crt"))
    # Preserve the already-installed browser cache while isolating the trust store.
    cache=pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home()/".cache")
    browser_path=os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or str(cache/"ms-playwright")
    env=dict(os.environ,HOME=str(home),XDG_CONFIG_HOME=str(home/".config"),
             XDG_DATA_HOME=str(home/".local/share"),PLAYWRIGHT_BROWSERS_PATH=browser_path,
             NODE_EXTRA_CA_CERTS=str(d/"ca.crt"))
    subprocess.run(["node",str(ROOT/("tests/secure-dashboard.mjs" if dashboard else "tests/secure-browser.mjs"))],
        input=json.dumps({"port":port,"password":password}),text=True,env=env,check=True,timeout=100)

def dashboard_handoff(name, port, ctx, credential, config, web, feed):
    baseline = config.read_bytes()
    ui = feed/"ui"
    ui.mkdir(mode=0o755)
    ui.chmod(0o755)
    assets = ("operations.js", "operations-assistant.js", "operations-incident.js", "operations-playbooks.js")
    shared = {asset: (web/"infra"/asset).read_bytes() for asset in assets}
    candidate = {asset: content + b"\n// disposable admin-only cutover\n" for asset, content in shared.items()}
    for asset, content in candidate.items():
        (ui/asset).write_bytes(content)
        (ui/asset).chmod(0o444)
    aliases = "".join(f"        location = /infra/{asset} {{\n"
                      f"            alias /run/agn-report/ui/{asset};\n"
                      "            limit_except GET HEAD { deny all; }\n        }\n" for asset in assets).encode()
    marker = b"        location / {"
    assert baseline.count(marker)==1
    updated = baseline.replace(marker, aliases+marker)

    def switch(content):
        # The mounted configuration retains its inode. Workers keep the parsed
        # configuration until the replacement validates and the master reloads.
        with config.open("r+b") as out:
            out.write(content);out.truncate();out.flush();os.fsync(out.fileno())
        auth.docker("exec",name,"nginx","-t",capture_output=True)
        auth.docker("exec",name,"nginx","-s","reload",capture_output=True)

    def wait_for(content):
        for _ in range(40):
            if get(port,ctx,"/infra/operations.js",credential)[2]==content:return
            time.sleep(.1)
        raise AssertionError("Admin-only switch did not take effect")

    def identity():
        return auth.docker("inspect","--format","{{.Id}} {{.State.Pid}} {{.RestartCount}}",name,
                           capture_output=True,text=True).stdout

    stopped = Event()
    started = Event()
    def observe():
        count = 0
        while not stopped.is_set():
            assert get(port,ctx,"/healthz")[0]==200
            assert get(port,ctx,"/private/operations-report.json",credential)[0]==200
            assert get(port,ctx,"/infra/operations-auto.html")[0]==401
            count+=1
            started.set()
            stopped.wait(.05)
        return count

    original=identity()
    with ThreadPoolExecutor(max_workers=1) as worker:
        probes=worker.submit(observe)
        try:
            assert started.wait(10)
            try:
                switch(updated)
                wait_for(candidate["operations.js"])
                assert identity()==original
                for asset in assets:
                    route="/infra/"+asset
                    assert get(port,ctx,route,credential)[2]==candidate[asset]
                    assert get(port,ctx,route)[0]==401
                    assert get(port,ctx,route,credential,"POST")[0] in (403,405)
                    assert get(port,ctx,"/private/ui/"+asset,credential)[0]==404
                    assert (web/"infra"/asset).read_bytes()==shared[asset]
            finally:
                switch(baseline)
            wait_for(shared["operations.js"])
            assert identity()==original and config.read_bytes()==baseline
        finally:
            stopped.set()
        assert probes.result()>=2
    print("PASS: admin-only asset handoff and rollback with same master PID and continuous HTTPS",flush=True)

def main():
    assert os.environ.get("GITHUB_ACTIONS")=="true","Disposable CI runner only"
    dashboard=sys.argv[1:]==["--dashboard"]
    assert not sys.argv[1:] or dashboard
    assert os.geteuid()!=0
    assert auth.docker("context","inspect","default","--format","{{.Endpoints.docker.Host}}",capture_output=True,text=True).stdout.strip()=="unix:///var/run/docker.sock"
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="agn-tls-lab-",dir=ROOT) as tmp:
        d=pathlib.Path(tmp);certs(d)
        sha=quiet("git","-C",str(ROOT),"rev-parse","HEAD",text=True).stdout.strip()
        state=d/"infra-preview";state.mkdir()
        p=quiet(sys.executable,"-I","-B",str(ROOT/"infrastructure/deploy.py"),"--root",str(state),"--repo",str(ROOT),"prepare","--commit",sha,"--image",IMAGE,text=True)
        web=pathlib.Path(json.loads(p.stdout)["release"])/"web"
        password=secrets.token_urlsafe(32)
        digest=quiet("openssl","passwd","-6","-stdin",input=password+"\n",text=True).stdout.strip()
        users=d/"users";users.write_text("fixture:"+digest+"\n");users.chmod(0o444)
        feed=d/"feed"
        if dashboard:
            feed.mkdir(mode=0o700)
            # Synthetic fixture only, never actual host snapshots.
            sys.path.insert(0,str(ROOT/"tests"))
            from mcp_gateway import infra,backup,gateway
            import datetime as dt
            sys.path.insert(0,str(ROOT/"mcp_server"))
            import operations_publish
            t=dt.datetime.now(dt.timezone.utc)
            for kind,factory in (("infrastructure",infra),("backup",backup)):
                f=d/kind;f.write_text(json.dumps(gateway.project(kind,factory(t))));f.chmod(0o600)
            operations_publish.publish(feed,d/"infrastructure",d/"backup")
            # CI-only mount projection: real publication/reader ACLs are not installed.
            (feed/"report.json").chmod(0o444);feed.chmod(0o755)
        source = ROOT/("security/admin-access/nginx-dashboard.conf" if dashboard else "security/admin-access/nginx-tls.conf")
        config = d/"nginx.conf"
        config.write_bytes(source.read_bytes());config.chmod(0o644)
        name="agn-tls-lab-"+secrets.token_hex(6)
        try:
            args=["run","-d","--name",name,"--label","agn.disposable.tls.lab=true","--pull","never",
                  "--user","101:101","--read-only","--cap-drop","ALL","--security-opt","no-new-privileges:true",
                  "--memory","128m","--cpus","0.5","--pids-limit","64","--tmpfs","/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777","-p","127.0.0.1::8443"]
            for src,dest in ((web,"/usr/share/nginx/html"),(config,"/etc/nginx/nginx.conf"),
                             (users,"/run/agn-auth/users"),(d/"server.crt","/run/agn-tls/server.crt"),(d/"server.key","/run/agn-tls/server.key")):
                args.extend(["--mount",f"type=bind,source={src},target={dest},readonly"])
            if dashboard:
                for src,dest in ((feed,"/run/agn-report"),(ROOT/"infra/operations-auto.html","/run/agn-dashboard/operations-auto.html")):
                    args.extend(["--mount",f"type=bind,source={src},target={dest},readonly"])
            auth.docker(*args,"--entrypoint","nginx",IMAGE,"-g","daemon off;",stdout=subprocess.DEVNULL)
            out=auth.docker("port",name,"8443/tcp",capture_output=True,text=True).stdout.strip()
            assert out.startswith("127.0.0.1:");port=int(out.rsplit(":",1)[1])
            ctx=ssl.create_default_context(cafile=str(d/"ca.crt"))
            for _ in range(30):
                try:
                    if get(port,ctx,"/healthz")[0]==200:break
                except OSError:pass
                time.sleep(1)
            else:raise RuntimeError("TLS lab not ready")
            validate(port,d/"ca.crt","fixture:"+password)
            if dashboard:
                assert get(port,ctx,"/private/operations-report.json")[0]==401
                assert get(port,ctx,"/infra/operations-auto.html")[0]==401
                assert get(port,ctx,"/private/operations-report.json","fixture:wrong")[0]==401
                code,headers,raw=get(port,ctx,"/private/operations-report.json","fixture:"+password)
                assert code==200 and headers["cache-control"]=="no-store"
                assert json.loads(raw)["production_access"] is False
                assert get(port,ctx,"/private/.lock","fixture:"+password)[0]==404
                assert get(port,ctx,"/private/operations-report.json","fixture:"+password,"POST")[0] in (403,405)
                assert get(port,ctx,"/infra/operations-auto.html","fixture:"+password)[0]==200
                print("PASS: exact authenticated report route, no-store, no writes or adjacent files",flush=True)
                dashboard_handoff(name,port,ctx,"fixture:"+password,config,web,feed)
            browser(d,port,password,dashboard)
            print("PASS: isolated TLS administrator browser candidate, no active deployment",flush=True)
        finally:
            subprocess.run(["docker","--context","default","rm","-f",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
if __name__=="__main__":main()
