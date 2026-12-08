#!/usr/bin/env python3
import hashlib,io,json,pathlib,stat,subprocess,sys,tempfile,unittest,zipfile,os
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"security"),str(ROOT/"infrastructure")]
import zip_gate,deploy,trust_audit
def archive(entries):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for name,body in entries:z.writestr(name,body)
    return buf.getvalue()
class SecurityTests(unittest.TestCase):
    def test_valid(self):
        data=archive([("index.html",b"<h1>fixture</h1>"),("assets/a.js",b"let n=1")])
        r=zip_gate.inspect(data);self.assertEqual(r["status"],"structure_pass");self.assertEqual(r["sha256"],hashlib.sha256(data).hexdigest())
    def test_rejected(self):
        symlink=zipfile.ZipInfo("assets/link.js");symlink.create_system=3;symlink.external_attr=(stat.S_IFLNK|0o777)<<16
        base=[("index.html",b"safe")]
        cases=[
            b"not zip",archive(base+[("../escape.js",b"x")]),archive(base+[("/absolute.js",b"x")]),
            archive(base+[("assets\\evil.js",b"x")]),archive(base+[("INDEX.HTML",b"x")]),
            archive(base+[("payload.exe",b"x")]),archive(base+[("bad.js",b"MZabc")]),
            archive(base+[("nested.txt",b"PK\x03\x04stuff")]),archive(base+[("huge.txt",b"x"*(zip_gate.MAX+1))]),
            archive(base+[(f"{i}.js",b"x") for i in range(100)]),archive(base+[(symlink,b"target")]),
            archive([("game.js",b"x")]),archive(base+[("a.js",b"x"),("a.js/child.js",b"x")]),
            archive([("one/index.html",b"x"),("two/index.html",b"x")])]
        for i,data in enumerate(cases):
            with self.subTest(case=i):self.assertEqual(zip_gate.inspect(data)["status"],"rejected")
    def test_worker_rejects_nonfixture_before_docker(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"candidate.zip";path.write_bytes(archive([("index.html",b"<h1>unapproved</h1>")]))
            p=subprocess.run([sys.executable,str(ROOT/"runtime-qa/worker.py"),"--trusted-pilot","--fixture",str(path)],capture_output=True,text=True,timeout=10)
            self.assertNotEqual(p.returncode,0);self.assertIn("Non-first-party payload prohibited",p.stderr)
            p=subprocess.run([sys.executable,str(ROOT/"runtime-qa/worker.py"),"--trusted-pilot"],capture_output=True,text=True,timeout=10)
            self.assertNotEqual(p.returncode,0);self.assertIn("--fixture",p.stderr)
    def test_compose_and_source_forgery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)/"infra-preview";root.mkdir();(root/"releases").mkdir()
            sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
            image="nginx@sha256:"+"a"*64
            release=deploy.prepare(ROOT,root,sha,image)
            compose=release/"compose.yaml";original=compose.read_bytes()
            compose.write_bytes(original+b"\n# forged template\n")
            deploy.dump(release/"manifest.json",deploy.manifest(release))
            with self.assertRaisesRegex(ValueError,"Unapproved Compose"):deploy.verify(release)
            compose.write_bytes(original)
            index=release/"web/index.html";index.write_bytes(index.read_bytes()+b"\n<!-- forged -->")
            deploy.dump(release/"manifest.json",deploy.manifest(release))
            with self.assertRaisesRegex(ValueError,"Source mismatch"):deploy.prepare(ROOT,root,sha,image)
            link=release/"web/linked.html";os.link(index,link)
            with self.assertRaisesRegex(ValueError,"Hard-linked"):deploy.manifest(release)
    def test_trust_audit_rejects_writable_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)/"file";p.write_text("fixture");p.chmod(0o666)
            self.assertTrue(any(x["reason"]=="group_or_world_writable" for x in trust_audit.check(p)))
if __name__=="__main__":unittest.main(verbosity=2)
