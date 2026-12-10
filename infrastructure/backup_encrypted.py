#!/usr/bin/env python3
"""Export a verified backup as OpenPGP armor and drill recovery offline."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_external as external
import backup_recovery as backup

GPG = "/usr/bin/gpg"
MANIFEST = "backup-manifest.json"
ARMOR_BEGIN = b"-----BEGIN PGP MESSAGE-----\n"
ARMOR_END = b"-----END PGP MESSAGE-----\n"
MAX_TRANSFER_LINE = 1024
MAX_TAR = backup.MAX_SET + (backup.MAX_FILES + 2) * 1024 + tarfile.RECORDSIZE
MAX_PACKAGE = MAX_TAR * 3 // 2 + 65536
ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, tarfile.TarError,
          subprocess.SubprocessError, backup.sqlite3.Error)


def gpg_command(home):
    return [GPG, "--no-options", "--homedir", str(home), "--batch", "--no-tty",
            "--no-auto-key-retrieve", "--no-auto-key-locate"]


def write_tar(source, expected, stream):
    inventory, _ = backup.inventory(source, MANIFEST)
    manifest = backup.read(source / MANIFEST, 65536)
    external.require(backup.digest(manifest) == expected)
    inventory[MANIFEST] = {"bytes": len(manifest), "sha256": expected}
    with tarfile.open(fileobj=stream, mode="w|", format=tarfile.USTAR_FORMAT) as archive:
        for name, metadata in sorted(inventory.items()):
            data = backup.read(source / name)
            external.require(len(data) == metadata["bytes"] and backup.digest(data) == metadata["sha256"])
            member = tarfile.TarInfo(name)
            member.size = len(data)
            member.mode = 0o600
            archive.addfile(member, io.BytesIO(data))


def encrypt(root, name, expected, source_kind, recipient, recipient_sha256, output):
    backup.directory(recipient.parent)
    key = backup.read(recipient, 65536)
    external.require(backup.digest(key) == recipient_sha256 and
                     key.splitlines()[0:1] == [b"-----BEGIN PGP PUBLIC KEY BLOCK-----"] and
                     key.splitlines()[-1:] == [b"-----END PGP PUBLIC KEY BLOCK-----"])
    with tempfile.TemporaryDirectory(prefix="agn-encrypt-") as work:
        scratch = Path(work)
        external.require(shutil.disk_usage(scratch).free >= external.RESERVE + MAX_PACKAGE)
        key_path = scratch / "recipient.asc"
        backup.write(key_path, key)
        package = scratch / "backup.asc"
        args = gpg_command(scratch) + ["--rfc4880", "--compress-algo", "none", "--armor",
                                       "--no-emit-version", "--recipient-file", str(key_path),
                                       "--output", str(package), "--encrypt"]
        with external.verified_source(root, name, expected, source_kind) as source:
            with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL) as process:
                try:
                    with process.stdin as stream:
                        write_tar(source, expected, stream)
                    if process.wait(timeout=120) != 0:
                        raise ValueError("OpenPGP encryption failed")
                except BaseException:
                    process.kill()
                    raise
        size = package.stat().st_size
        external.require(0 < size <= MAX_PACKAGE)
        with package.open("rb") as encrypted:
            digest = hashlib.file_digest(encrypted, "sha256").hexdigest()
        with package.open("rb") as encrypted:
            shutil.copyfileobj(encrypted, output, length=1024 * 1024)
        output.flush()
        return {"package_bytes": size, "package_sha256": digest}


def transfer_line(source):
    line = source.readline(MAX_TRANSFER_LINE + 1)
    external.require(0 < len(line) <= MAX_TRANSFER_LINE and line.endswith(b"\n"))
    return line[:-2] + b"\n" if line.endswith(b"\r\n") else line


def receive(source, destination):
    """Publish a completed armor stream and its final receipt in a private directory."""
    backup.directory(destination.parent, True)
    external.require(not destination.exists() and not destination.is_symlink())
    external.require(shutil.disk_usage(destination.parent).free >= external.RESERVE + MAX_PACKAGE)
    digest = hashlib.sha256()
    size = 0
    with tempfile.TemporaryDirectory(prefix=".encrypted-receive-", dir=destination.parent) as work:
        staged = Path(work) / "package.asc"
        with staged.open("xb") as target:
            line = transfer_line(source)
            external.require(line == ARMOR_BEGIN)
            while True:
                size += len(line)
                external.require(size <= MAX_PACKAGE)
                digest.update(line)
                target.write(line)
                if line == ARMOR_END:
                    break
                line = transfer_line(source)
                external.require(line != ARMOR_BEGIN and b"\r" not in line)
            receipt = json.loads(transfer_line(source))
            expected = {"package_bytes": size, "package_sha256": digest.hexdigest()}
            external.require(isinstance(receipt, dict) and type(receipt.get("package_bytes")) is int and
                             receipt == expected and not source.read(1))
            target.flush()
            os.fsync(target.fileno())
        # Link publication fails atomically if a concurrent receiver owns this name.
        os.link(staged, destination)
        backup.sync_dir(destination.parent)
    return expected


def stage_package(package, staged, expected):
    digest = hashlib.sha256()
    size = 0
    # The encrypted media may use a different filesystem. The pinned digest
    # authenticates the private copy passed to GnuPG even if the media changes.
    fd = os.open(package, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source, staged.open("xb") as target:
        info = os.fstat(source.fileno())
        external.require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= MAX_PACKAGE)
        while chunk := source.read(1024 * 1024):
            size += len(chunk)
            external.require(size <= MAX_PACKAGE)
            digest.update(chunk)
            target.write(chunk)
    external.require(size == info.st_size and digest.hexdigest() == expected)


def extract_tar(plaintext, restored):
    seen = set()
    total = 0
    with tarfile.open(plaintext, "r:") as archive:
        for member in archive:
            path = PurePosixPath(member.name)
            total += member.size
            external.require(member.type == tarfile.REGTYPE and not member.sparse and
                             path.parts and not path.is_absolute() and ".." not in path.parts and
                             path.as_posix() == member.name and member.name not in seen and
                             "\\" not in member.name and member.size >= 0 and total <= backup.MAX_SET and
                             len(seen) < backup.MAX_FILES + 1)
            seen.add(member.name)
            with archive.extractfile(member) as stream:
                data = stream.read(member.size + 1)
            external.require(len(data) == member.size)
            backup.write(restored.joinpath(*path.parts), data)


def drill(package, package_sha256, name, expected, keyring, work_root):
    external.require(backup.NAME.fullmatch(name) and backup.HEX.fullmatch(expected) and
                     backup.HEX.fullmatch(package_sha256))
    backup.directory(keyring, True)
    backup.directory(work_root, True)
    external.require(shutil.disk_usage(work_root).free >= external.RESERVE + MAX_PACKAGE + MAX_TAR + backup.MAX_SET)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix=".encrypted-drill-", dir=work_root) as work:
        scratch = Path(work)
        staged, plaintext = scratch / "backup.asc", scratch / "backup.tar"
        stage_package(package, staged, package_sha256)
        result = subprocess.run(gpg_command(keyring) + ["--status-fd", "1", "--max-output", str(MAX_TAR),
                                "--output", str(plaintext), "--decrypt", str(staged)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=120)
        statuses = result.stdout.splitlines()
        external.require(result.returncode == 0 and b"[GNUPG:] DECRYPTION_OKAY" in statuses and
                         b"[GNUPG:] GOODMDC" in statuses)
        restored = scratch / name
        restored.mkdir(mode=0o700)
        extract_tar(plaintext, restored)
        verified = backup.verify_set(restored, expected)
    return {"verified": True, "encrypted_package_sha256_match": True, "manifest_digest_match": True,
            "isolated_copy_drill": True, "source_host_required": False, "temporary_copy_removed": True,
            "offsite_verified": False, "production_db_included": False, "service_activation": False,
            "bytes": verified["bytes"], "resource_samples": verified["resource_samples"],
            "elapsed_seconds": round(time.monotonic() - started, 3)}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("encrypt", help="Write only encrypted armor to stdout")
    ingest = commands.add_parser("receive", help="Verify and save a completed armor stream and receipt")
    ingest.add_argument("--destination", type=Path, required=True)
    restore = commands.add_parser("drill", help="Decrypt and verify on an independent host")
    for command in (export, restore):
        command.add_argument("--backup", required=True)
        command.add_argument("--manifest-sha256", required=True)
    export.add_argument("--source", choices=["active", "archive"], required=True)
    export.add_argument("--recipient", type=Path, required=True)
    export.add_argument("--recipient-sha256", required=True)
    export.add_argument("--confirm-export", action="store_true", required=True)
    restore.add_argument("--package", type=Path, required=True)
    restore.add_argument("--package-sha256", required=True)
    restore.add_argument("--keyring", type=Path, required=True)
    restore.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "encrypt":
            if os.geteuid() != 0:
                parser.error("Authorized root operator required for export")
            receipt = encrypt(backup.ROOT, args.backup, args.manifest_sha256, args.source,
                              args.recipient, args.recipient_sha256, sys.stdout.buffer)
            print(json.dumps(receipt, sort_keys=True), file=sys.stderr)
        else:
            if args.command == "receive":
                result = receive(sys.stdin.buffer, args.destination)
            else:
                result = drill(args.package, args.package_sha256, args.backup, args.manifest_sha256,
                               args.keyring, args.work_dir)
            print(json.dumps(result, sort_keys=True, indent=2))
        return 0
    except ERRORS:
        print("Encrypted backup operation blocked or incomplete; verify private evidence before retry",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
