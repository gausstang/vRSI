"""The maintainers' release tool (tools/release/make_release.py) together with the customers' checker."""
import io
import json
import os
import zipfile

import pytest

from conftest import load_tool, needs_crypto

mr = load_tool("release", "make_release")
v = mr.verifier


@pytest.fixture
def dist(tmp_path):
    d = tmp_path / "dist"
    d.mkdir()
    with zipfile.ZipFile(d / "vrsi-0.1.0-py3-none-any.whl", "w") as z:
        z.writestr("vrsi/__init__.py", "x = 1\n")
        z.writestr("vrsi/core/", "")
        z.writestr("vrsi/core/store.py", "y = 2\n")
    (d / "vrsi-0.1.0.tar.gz").write_bytes(b"sdist")
    (d / "vrsi-0.1.0.tgz").write_bytes(b"npm")
    (d / "sbom.cdx.json").write_bytes(b"{}")
    (d / "notes.txt").write_bytes(b"not a package file")
    return d


def _manifest(dist, problems=0):
    doc = mr.build_manifest(str(dist), now="2026-12-08T00:00:00Z")
    doc["change_audit"]["problems"] = problems  # the repository's own audit state is not under test here
    path = dist / "vrsi.manifest.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path, doc


def test_manifest_lists_package_files_and_the_wheel_contents(dist):
    _path, doc = _manifest(dist)
    assert [(a["file"], a["kind"]) for a in doc["artifacts"]] == [
        ("sbom.cdx.json", "sbom"), ("vrsi-0.1.0-py3-none-any.whl", "wheel"),
        ("vrsi-0.1.0.tar.gz", "sdist"), ("vrsi-0.1.0.tgz", "npm")]
    wheel = doc["artifacts"][1]
    assert [f["path"] for f in wheel["files"]] == ["vrsi/__init__.py", "vrsi/core/store.py"]
    assert doc["format"] == v.MANIFEST_FORMAT and doc["change_audit"]["format"] == "vrsi-change-audit/1"
    with open(os.path.join(mr.ROOT, "src", "vrsi", "_version.py")) as f:
        assert '"%s"' % doc["version"] in f.read()


def test_command_line_writes_the_manifest_next_to_the_packages(dist):
    out = io.StringIO()
    assert mr.main(["manifest", str(dist)], out) == 0
    name = [n for n in os.listdir(dist) if n.endswith(".manifest.json")][0]
    _raw, doc = v.load_manifest(str(dist / name))
    assert name == "vrsi-%s.manifest.json" % doc["version"] and "4 package files" in out.getvalue()
    assert [a["file"] for a in mr.build_manifest(str(dist))["artifacts"]] == [a["file"] for a in doc["artifacts"]]


def test_empty_directory_is_an_error(tmp_path):
    out = io.StringIO()
    assert mr.main(["manifest", str(tmp_path)], out) == 1 and "no package files" in out.getvalue()


@needs_crypto
def test_keygen_sign_and_customer_verification(dist, tmp_path, monkeypatch):
    monkeypatch.setenv("VRSI_RELEASE_PASSPHRASE", "correct horse battery")
    private, public = tmp_path / "release.key", tmp_path / "release.pub"
    out = io.StringIO()
    assert mr.main(["keygen", str(private), str(public)], out) == 0
    fp = out.getvalue().split()[-1]
    assert b"ENCRYPTED" in private.read_bytes()
    if os.name == "posix":
        assert os.stat(private).st_mode & 0o777 == 0o600
    assert mr.main(["keygen", str(private), str(public)], out) == 1 and "never overwritten" in out.getvalue()

    manifest, _doc = _manifest(dist)
    assert mr.main(["sign", str(manifest), str(private)], out) == 0
    assert json.loads((dist / "vrsi.manifest.json.sig").read_text())["key_sha256"] == fp
    report = io.StringIO()
    status = v.run(["package", str(manifest), str(dist / "vrsi-0.1.0-py3-none-any.whl"), str(dist / "vrsi-0.1.0.tar.gz"),
                    str(dist / "vrsi-0.1.0.tgz"), "--key", str(public), "--fingerprint", fp, "--lang", "en"], report)
    assert status == v.OK, report.getvalue()

    monkeypatch.setenv("VRSI_RELEASE_PASSPHRASE", "a wrong passphrase")
    out = io.StringIO()
    assert mr.main(["sign", str(manifest), str(private)], out) == 1 and "wrong passphrase" in out.getvalue()
    monkeypatch.setenv("VRSI_RELEASE_PASSPHRASE", "short")
    out = io.StringIO()
    assert mr.main(["sign", str(manifest), str(private)], out) == 1 and "at least 12" in out.getvalue()


@needs_crypto
def test_sign_refuses_a_build_with_audit_problems_or_a_foreign_key(dist, tmp_path, monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    monkeypatch.setenv("VRSI_RELEASE_PASSPHRASE", "correct horse battery")
    private = tmp_path / "release.key"
    mr.keygen(str(private), str(tmp_path / "release.pub"))
    manifest, _doc = _manifest(dist, problems=2)
    with pytest.raises(mr.ReleaseError, match="change audit of this build has 2 problems"):
        mr.sign(str(manifest), str(private))
    assert not (dist / "vrsi.manifest.json.sig").exists()
    manifest, _doc = _manifest(dist)
    other = tmp_path / "ec.key"
    other.write_bytes(ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(b"correct horse battery")))
    with pytest.raises(mr.ReleaseError, match="must be an Ed25519 key"):
        mr.sign(str(manifest), str(other))
    manifest.write_text("{}")
    with pytest.raises(mr.ReleaseError, match="bad_manifest"):
        mr.sign(str(manifest), str(private))
