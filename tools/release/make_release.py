#!/usr/bin/env python3
"""Maintainer side of package verification: the release manifest, the signing key, the signature.

    python tools/release/make_release.py manifest DIST_DIR [--out FILE]
    python tools/release/make_release.py keygen   PRIVATE_KEY_FILE PUBLIC_KEY_FILE
    python tools/release/make_release.py sign     MANIFEST PRIVATE_KEY_FILE

`manifest` needs the standard library only. `keygen` and `sign` need the `cryptography` package
(`pip install "vrsi[crypto]"`) and ask for the passphrase of the private key; set
VRSI_RELEASE_PASSPHRASE to run them without a prompt. The private key never belongs in the
repository or on a build server: sign on the maintainer's own machine.

`sign` refuses a manifest whose change audit has problems (see tools/change_audit), and checks its
own signature with the customers' checker (tools/verify/vrsi_verify.py) before writing it.
"""
import argparse
import base64
import datetime
import getpass
import hashlib
import importlib.util
import json
import os
import re
import sys
import zipfile

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(_HERE))
KINDS = ((".whl", "wheel"), (".tar.gz", "sdist"), (".tgz", "npm"), (".cdx.json", "sbom"))


def _tool(folder, name):
    """Load a sibling single-file tool as a module (tools/ is not a package)."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, "..", folder, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verifier = _tool("verify", "vrsi_verify")
change_audit = _tool("change_audit", "change_audit")


class ReleaseError(Exception):
    """The step cannot be done; the message says why."""


def _version(root):
    with open(os.path.join(root, "src", "vrsi", "_version.py"), encoding="utf-8") as f:
        return re.search(r'"(.+)"', f.read()).group(1)


def _wheel_files(path):
    """path, size and SHA-256 of every file inside a wheel: what `vrsi_verify.py installed` compares."""
    out = []
    with zipfile.ZipFile(path) as z:
        for info in sorted(z.infolist(), key=lambda i: i.filename):
            if not info.is_dir():
                out.append({"path": info.filename, "size": info.file_size,
                            "sha256": hashlib.sha256(z.read(info)).hexdigest()})
    return out


def build_manifest(dist_dir, root=ROOT, now=None):
    """The manifest of the package files in *dist_dir*, with the change-audit state of the source tree."""
    artifacts = []
    for name in sorted(os.listdir(dist_dir)):
        kind = next((k for suffix, k in KINDS if name.endswith(suffix)), None)
        if kind is None:
            continue
        path = os.path.join(dist_dir, name)
        entry = {"file": name, "kind": kind, "size": os.path.getsize(path), "sha256": verifier.sha256_file(path)}
        if kind == "wheel":
            entry["files"] = _wheel_files(path)
        artifacts.append(entry)
    if not artifacts:
        raise ReleaseError("no package files in %s" % dist_dir)
    created = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "format": verifier.MANIFEST_FORMAT, "name": "vrsi", "version": _version(root), "created": created,
        "change_audit": change_audit.summary(root), "artifacts": artifacts,
    }


def _passphrase(confirm):
    value = os.environ.get("VRSI_RELEASE_PASSPHRASE")
    if value is None:
        value = getpass.getpass("Passphrase of the release key: ")
        if confirm and getpass.getpass("Again: ") != value:
            raise ReleaseError("the passphrases differ")
    if len(value) < 12:
        raise ReleaseError("the passphrase needs at least 12 characters")
    return value.encode("utf-8")


def _crypto():
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519
    except ImportError:
        raise ReleaseError('this step needs the cryptography package: pip install "vrsi[crypto]"')
    return serialization, ed25519


def keygen(private_path, public_path):
    """Create an Ed25519 release key: the private part encrypted in a file only its owner can read."""
    serialization, ed25519 = _crypto()
    key = ed25519.Ed25519PrivateKey.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.BestAvailableEncryption(_passphrase(confirm=True)))
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    try:
        fd = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # never overwrite a key
    except FileExistsError:
        raise ReleaseError("%s exists; a key is never overwritten" % private_path)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    with open(public_path, "w", encoding="ascii", newline="\n") as f:
        f.write("%s %s\n" % (verifier.KEY_PREFIX, base64.b64encode(public).decode("ascii")))
    return verifier.fingerprint(public)


def sign(manifest_path, private_path):
    """Write MANIFEST.sig; returns the fingerprint of the signing key."""
    serialization, ed25519 = _crypto()
    try:
        raw, doc = verifier.load_manifest(manifest_path)
    except verifier.Unusable as e:
        raise ReleaseError("%s: %s" % (e.key, e.fields))
    audit = doc.get("change_audit") or {}
    if audit.get("problems") != 0:
        raise ReleaseError("not signed: the change audit of this build has %s problems "
                           "(run tools/change_audit/change_audit.py check --release)" % audit.get("problems", "unknown"))
    with open(private_path, "rb") as f:
        pem = f.read()
    try:
        key = serialization.load_pem_private_key(pem, _passphrase(confirm=False))
    except (ValueError, TypeError):
        raise ReleaseError("cannot open the private key: wrong passphrase or not a key file")
    if not isinstance(key, ed25519.Ed25519PrivateKey):
        raise ReleaseError("the release key must be an Ed25519 key")
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    signature = key.sign(raw)
    if not verifier.ed25519_verify(public, raw, signature):
        raise ReleaseError("the customers' checker rejects the new signature; nothing written")
    with open(manifest_path + ".sig", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"format": verifier.SIGNATURE_FORMAT, "algorithm": "ed25519",
                   "key_sha256": verifier.fingerprint(public),
                   "signature": base64.b64encode(signature).decode("ascii")}, f, indent=2, sort_keys=True)
        f.write("\n")
    return verifier.fingerprint(public)


def _parser():
    p = argparse.ArgumentParser(prog="make_release.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("manifest", help="write the manifest of the package files in a directory")
    s.add_argument("dist")
    s.add_argument("--out", help="default: DIST/vrsi-<version>.manifest.json")
    s = sub.add_parser("keygen", help="create a release key")
    s.add_argument("private")
    s.add_argument("public")
    s = sub.add_parser("sign", help="sign a manifest")
    s.add_argument("manifest")
    s.add_argument("private")
    return p


def main(argv=None, out=None):
    out = out or sys.stdout
    args = _parser().parse_args(argv)
    try:
        if args.command == "manifest":
            doc = build_manifest(args.dist)
            path = args.out or os.path.join(args.dist, "vrsi-%s.manifest.json" % doc["version"])
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                json.dump(doc, f, ensure_ascii=False, indent=2, sort_keys=True)
                f.write("\n")
            out.write("%s: %d package files, change audit problems: %d\n"
                      % (path, len(doc["artifacts"]), doc["change_audit"]["problems"]))
        elif args.command == "keygen":
            out.write("key created; fingerprint to publish: %s\n" % keygen(args.private, args.public))
        else:
            out.write("signed with key %s\n" % sign(args.manifest, args.private))
    except (ReleaseError, change_audit.AuditError, OSError) as e:
        out.write("error: %s\n" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
