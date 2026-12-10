#!/usr/bin/env python3
import contextlib,io,json,os,pathlib,subprocess,sys,tarfile,tempfile,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"infrastructure"))
import backup_external as e
import backup_encrypted as encrypted
import backup_recovery as b
import deploy,resource_history as h
class External(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="agn-external-test-",dir=pathlib.Path.home().resolve())
        self.addCleanup(self.tmp.cleanup)
        self.root=pathlib.Path(self.tmp.name)/"source";self.root.mkdir(mode=0o700)
        self.dest=pathlib.Path(self.tmp.name)/"destination";self.dest.mkdir(mode=0o700)
        for d in ("backups","infra-preview","resource-history"):
            (self.root/d).mkdir(mode=0o700)
        live=self.root/"infra-preview";(live/"releases").mkdir()
        (live/".lock").touch(mode=0o600);(live/"history.jsonl").touch(mode=0o600)
        refs={}
        for k,c in (("current","a"),("previous","b")):
            p=live/"releases"/(c*40+"-"+"d"*64);(p/"web").mkdir(parents=True)
            (p/"web/config.js").write_bytes(deploy.OFFLINE)
            (p/"web/index.html").write_text("fixture")
            (p/"compose.yaml").write_bytes(deploy.TRUSTED_COMPOSE)
            (p/"deployment.json").write_text(json.dumps({"commit":c*40,"image":"nginx@sha256:"+"d"*64,"mode":"offline-preview","production_enabled":False}))
            (p/"manifest.json").write_text(json.dumps(deploy.manifest(p)))
            refs[k]=str(p)
        (live/"state.json").write_text(json.dumps(refs))
        with contextlib.closing(h.connect(self.root/"resource-history",True)):pass
        x=b.create(self.root);self.name=x["backup"];self.sha=x["manifest_sha256"];self.src=self.root/"backups"/self.name
    def copy(self):return e.copy_verified(self.src,self.dest,self.name,self.sha)
    def test_independent_drill(self):
        before=(self.root/"infra-preview/state.json").read_bytes()
        r=self.copy()
        self.assertTrue(r["copied"] and r["source_preserved"])
        self.assertFalse(r["offsite_verified"])
        self.assertEqual(before,(self.root/"infra-preview/state.json").read_bytes())
        self.assertTrue(b.verify_set(self.src,self.sha)["verified"])
        # Simulate loss of source in synthetic fixture only, without deleting it.
        self.root.rename(self.root.with_name("source-offline"))
        v=e.verify_external(self.dest,self.name,self.sha,True)
        self.assertTrue(v["verified"] and v["isolated_copy_drill"])
        self.assertFalse(v["source_host_required"] or v["service_activation"] or v["production_db_included"])
        self.assertEqual({p.name for p in self.dest.iterdir()},{".lock",self.name})
    def test_same_filesystem_blocked(self):
        with self.assertRaises(ValueError):e.separate(self.root,self.dest)
        self.assertEqual(list(self.dest.iterdir()),[])
    def test_bad_digest_and_tamper(self):
        with self.assertRaises(ValueError):e.copy_verified(self.src,self.dest,self.name,"0"*64)
        self.copy()
        (self.dest/self.name/"resource.sqlite3").write_bytes(b"tamper")
        with self.assertRaises(ValueError):e.verify_external(self.dest,self.name,self.sha,True)
        self.assertTrue(self.src.exists())
    def test_no_overwrite(self):
        self.copy()
        before=b.inventory(self.dest/self.name)
        with self.assertRaises(ValueError):self.copy()
        self.assertEqual(before,b.inventory(self.dest/self.name))
    def test_symlink_and_quota(self):
        (self.dest/self.name).symlink_to(self.src,target_is_directory=True)
        with self.assertRaises(ValueError):self.copy()
        (self.dest/self.name).unlink()
        with patch.object(e,"MAX_EXPORTS",0):
            with self.assertRaises(ValueError):self.copy()
        self.assertTrue(self.src.exists())
    def test_lock(self):
        with b.locked(self.dest/".lock",True,True):
            with self.assertRaises(OSError):self.copy()
    def test_bad_reserve(self):
        with patch.object(e.shutil,"disk_usage",return_value=shutil_usage(0)):
            with self.assertRaises(ValueError):self.copy()
        self.assertTrue(self.src.exists())

    def test_encrypted_round_trip_without_source(self):
        control=self.root/"backup-control";control.mkdir(mode=0o700)
        (control/".lock").touch(mode=0o600)
        keyring=self.dest/"keys";keyring.mkdir(mode=0o700)
        self.addCleanup(subprocess.run, ["/usr/bin/gpgconf","--homedir",str(keyring),"--kill","gpg-agent"],
                        capture_output=True)
        args=encrypted.gpg_command(keyring)
        label="Backup recovery fixture"
        subprocess.run(args+["--pinentry-mode","loopback","--passphrase","","--quick-generate-key",
                             label,"rsa2048","encr","1d"],capture_output=True,check=True,timeout=30)
        public=subprocess.run(args+["--armor","--export",label],capture_output=True,check=True).stdout
        recipient=self.root/"public.asc";backup_key_digest=b.digest(public)
        b.write(recipient,public)
        message=io.BytesIO()
        with self.assertRaises(ValueError):
            encrypted.encrypt(self.root,self.name,self.sha,"active",recipient,"0"*64,message)
        self.assertEqual(message.getvalue(),b"")
        receipt=encrypted.encrypt(self.root,self.name,self.sha,"active",recipient,backup_key_digest,message)
        armor=message.getvalue()
        self.assertTrue(armor.startswith(b"-----BEGIN PGP MESSAGE-----"))
        self.assertEqual(receipt,{"package_bytes":len(armor),"package_sha256":b.digest(armor)})
        self.assertTrue(b.verify_set(self.src,self.sha)["verified"])

        self.root.rename(self.root.with_name("source-offline"))
        package_sha=b.digest(armor)
        framed=armor+json.dumps(receipt).encode()+b"\n"
        package=self.dest/"offsite.asc"
        self.assertEqual(encrypted.receive(io.BytesIO(framed.replace(b"\n",b"\r\n")),package),receipt)
        self.assertEqual(package.read_bytes(),armor)
        with self.assertRaises(ValueError):
            encrypted.receive(io.BytesIO(framed),package)
        self.assertEqual(package.read_bytes(),armor)
        rejected=self.dest/"rejected.asc"
        bad_receipt={"package_bytes":len(armor),"package_sha256":"0"*64}
        for failed in (armor, armor+json.dumps(bad_receipt).encode()+b"\n", framed+b"unexpected\n"):
            with self.assertRaises(ValueError):
                encrypted.receive(io.BytesIO(failed),rejected)
            self.assertFalse(rejected.exists())
            self.assertFalse(any(p.name.startswith(".encrypted-receive-") for p in self.dest.iterdir()))
        result=encrypted.drill(package,package_sha,self.name,self.sha,keyring,self.dest)
        self.assertTrue(result["verified"] and result["temporary_copy_removed"])
        self.assertFalse(result["source_host_required"] or result["service_activation"] or result["offsite_verified"])
        self.assertEqual({p.name for p in self.dest.iterdir()},{"keys","offsite.asc"})
        with self.assertRaises(ValueError):
            encrypted.drill(package,package_sha,self.name,"0"*64,keyring,self.dest)
        empty=self.dest/"empty-keyring";empty.mkdir(mode=0o700)
        self.addCleanup(subprocess.run, ["/usr/bin/gpgconf","--homedir",str(empty),"--kill","gpg-agent"],
                        capture_output=True)
        with self.assertRaises(ValueError):
            encrypted.drill(package,package_sha,self.name,self.sha,empty,self.dest)
        broken=armor[:len(armor)//2]+b"\n-----END PGP MESSAGE-----\n"
        damaged=self.dest/"damaged.asc";b.write(damaged,broken)
        for digest in (package_sha,b.digest(broken)):
            with self.assertRaises(ValueError):
                encrypted.drill(damaged,digest,self.name,self.sha,keyring,self.dest)
        self.assertFalse(any(p.name.startswith(".encrypted-drill-") for p in self.dest.iterdir()))

    def test_encrypted_restore_rejects_nonregular_tar_entry(self):
        archive=self.dest/"fixture.tar"
        restored=self.dest/"restored";restored.mkdir(mode=0o700)
        with tarfile.open(archive,"w",format=tarfile.USTAR_FORMAT) as stream:
            member=tarfile.TarInfo("link")
            member.type=tarfile.SYMTYPE
            member.linkname="fixture"
            stream.addfile(member)
        with self.assertRaises(ValueError):encrypted.extract_tar(archive,restored)
        self.assertEqual(list(restored.iterdir()),[])
def shutil_usage(free):
    from types import SimpleNamespace
    return SimpleNamespace(free=free)
if __name__=="__main__":
    os.umask(0o077);unittest.main(verbosity=2)
