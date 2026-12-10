"""The customers' package checker (tools/verify/vrsi_verify.py): signature arithmetic, each verdict, each language."""
import base64
import hashlib
import io
import json
import os
import random
import subprocess
import sys

import pytest

from conftest import TOOLS, load_tool, needs_crypto

v = load_tool("verify", "vrsi_verify")

# RFC 8032, section 7.1: (public key, message, signature)
RFC_VECTORS = [
    ("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
     "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
     "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
     "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]


@pytest.mark.parametrize("key,msg,sig", RFC_VECTORS)
def test_rfc8032_vectors(key, msg, sig):
    key, msg, sig = bytes.fromhex(key), bytes.fromhex(msg), bytes.fromhex(sig)
    assert v.ed25519_verify(key, msg, sig)
    assert not v.ed25519_verify(key, msg + b"x", sig)
    for i in (0, 31, 32, 63):
        bad = bytearray(sig)
        bad[i] ^= 1
        assert not v.ed25519_verify(key, msg, bytes(bad))


def test_malformed_signature_inputs_are_rejected_not_raised():
    key, msg, sig = (bytes.fromhex(x) for x in RFC_VECTORS[0])
    order = 2**252 + 27742317777372353535851937790883648493
    s_plus_order = (int.from_bytes(sig[32:], "little") + order).to_bytes(32, "little")
    assert not v.ed25519_verify(key, msg, sig[:32] + s_plus_order)  # same point, non-canonical s
    assert not v.ed25519_verify(key[:31], msg, sig)
    assert not v.ed25519_verify(key, msg, sig[:63])
    assert not v.ed25519_verify(b"\xff" * 32, msg, sig)  # y >= p
    assert not v.ed25519_verify((2).to_bytes(32, "little"), msg, sig)  # y = 2 is not on the curve
    assert not v.ed25519_verify(key, msg, b"\xff" * 32 + sig[32:])


@needs_crypto
def test_agrees_with_cryptography_on_random_inputs():
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    rng = random.Random(8032)
    for _ in range(40):
        private = ed25519.Ed25519PrivateKey.from_private_bytes(rng.randbytes(32) if hasattr(rng, "randbytes")
                                                               else bytes(rng.getrandbits(8) for _ in range(32)))
        public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        msg = bytes(rng.getrandbits(8) for _ in range(rng.randrange(0, 200)))
        sig = bytearray(private.sign(msg))
        assert v.ed25519_verify(public, msg, bytes(sig))
        sig[rng.randrange(64)] ^= 1 << rng.randrange(8)
        try:
            private.public_key().verify(bytes(sig), msg)
            reference = True
        except InvalidSignature:
            reference = False
        assert v.ed25519_verify(public, msg, bytes(sig)) is reference


# A small release in a temporary directory: a manifest, its wheel, the "installed" package and,
# when *sign* is given, the public key and the signature file.
def _release(tmp_path, sign=None):
    wheel = tmp_path / "vrsi-9.9.9-py3-none-any.whl"
    wheel.write_bytes(b"wheel bytes")
    pkg = tmp_path / "site" / "vrsi"
    (pkg / "core").mkdir(parents=True)
    (pkg / "__init__.py").write_bytes(b"x = 1\n")
    (pkg / "core" / "store.py").write_bytes(b"y = 2\n")
    files = [{"path": "vrsi/__init__.py", "sha256": hashlib.sha256(b"x = 1\n").hexdigest()},
             {"path": "vrsi/core/store.py", "sha256": hashlib.sha256(b"y = 2\n").hexdigest()},
             {"path": "vrsi-9.9.9.dist-info/RECORD", "sha256": "00"}]
    doc = {"format": "vrsi-release/1", "name": "vrsi", "version": "9.9.9",
           "artifacts": [{"file": wheel.name, "kind": "wheel", "sha256": hashlib.sha256(b"wheel bytes").hexdigest(),
                          "files": files}]}
    manifest = tmp_path / "m.json"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    key = None
    if sign:
        key = tmp_path / "release.pub"
        public, signature = sign(manifest.read_bytes())
        key.write_text("vrsi-ed25519 %s\n" % base64.b64encode(public).decode(), encoding="ascii")
        (tmp_path / "m.json.sig").write_text(json.dumps({
            "format": "vrsi-signature/1", "algorithm": "ed25519",
            "signature": base64.b64encode(signature).decode()}), encoding="utf-8")
    return manifest, wheel, pkg, key


def _signer():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    private = ed25519.Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return lambda raw: (public, private.sign(raw))


def _run(*argv):
    out = io.StringIO()
    return v.run([str(a) for a in argv], out), out.getvalue()


def test_unsigned_package_is_integrity_only(tmp_path):
    manifest, wheel, _pkg, _key = _release(tmp_path)
    status, text = _run("package", manifest, wheel)
    assert status == v.UNSIGNED and "NOT CHECKED" in text and "INTEGRITY ONLY" in text


def test_changed_and_unknown_package_files_fail(tmp_path):
    manifest, wheel, _pkg, _key = _release(tmp_path)
    other = tmp_path / "other.whl"
    other.write_bytes(b"?")
    wheel.write_bytes(b"wheel bytez")
    status, text = _run("package", manifest, wheel, other)
    assert status == v.FAILED
    assert "content differs" in text and "other.whl: not in the manifest" in text and "do not use" in text


@needs_crypto
def test_signed_package_verifies_and_every_tampering_fails(tmp_path):
    manifest, wheel, _pkg, key = _release(tmp_path, _signer())
    fp = v.fingerprint(v.load_public_key(str(key)))
    status, text = _run("package", manifest, wheel, "--key", key)
    assert status == v.OK and fp in text and "Compare this fingerprint" in text
    status, text = _run("package", manifest, wheel, "--key", key, "--fingerprint", fp.upper())
    assert status == v.OK and "Compare this fingerprint" not in text and "VERIFIED" in text
    # the expected fingerprint is another key's
    assert _run("package", manifest, wheel, "--key", key, "--fingerprint", "ab" * 32)[0] == v.FAILED
    # an attacker's own key and signature: valid signature, wrong fingerprint
    evil = tmp_path / "evil"
    evil.mkdir()
    m2, w2, _p, k2 = _release(evil, _signer())
    assert _run("package", m2, w2, "--key", k2, "--fingerprint", fp)[0] == v.FAILED
    # one changed byte in the manifest breaks the signature
    manifest.write_bytes(manifest.read_bytes().replace(b"9.9.9", b"9.9.8", 1))
    status, text = _run("package", manifest, wheel, "--key", key, "--fingerprint", fp)
    assert status == v.FAILED and "signature does not fit" in text


def test_installed_files_match_and_each_kind_of_difference_is_named(tmp_path):
    manifest, _wheel, pkg, _key = _release(tmp_path)
    (pkg / "__pycache__").mkdir()
    (pkg / "__pycache__" / "x.pyc").write_bytes(b"made locally")
    status, text = _run("installed", manifest, "--path", pkg)
    assert status == v.UNSIGNED and "2 installed files" in text
    (pkg / "__init__.py").write_bytes(b"x = 1\nimport os\n")
    (pkg / "core" / "store.py").unlink()
    (pkg / "extra.py").write_bytes(b"")
    status, text = _run("installed", manifest, "--path", pkg)
    assert status == v.FAILED
    assert "vrsi/__init__.py: content differs" in text
    assert "vrsi/core/store.py: in the manifest but not found" in text
    assert "vrsi/extra.py: not in the manifest" in text


def test_installed_check_finds_the_wheel_of_the_package_among_several(tmp_path):
    manifest, _wheel, pkg, _key = _release(tmp_path)
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    other = tmp_path / "site" / "vrsi_center"
    other.mkdir()
    (other / "__init__.py").write_bytes(b"z = 3\n")
    doc["artifacts"].append({"file": "vrsi_center-9.9.9-py3-none-any.whl", "kind": "wheel", "sha256": "00", "files": [
        {"path": "vrsi_center/__init__.py", "sha256": hashlib.sha256(b"z = 3\n").hexdigest()}]})
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    assert "1 installed files" in _run("installed", manifest, "--path", other)[1]
    assert "2 installed files" in _run("installed", manifest, "--path", pkg)[1]
    (other / "__init__.py").write_bytes(b"z = 4\n")
    assert _run("installed", manifest, "--path", other)[0] == v.FAILED


def test_unusable_inputs_exit_2(tmp_path):
    manifest, wheel, _pkg, _key = _release(tmp_path)
    assert _run("package", tmp_path / "none.json", wheel)[0] == v.UNUSABLE
    bad = tmp_path / "bad.json"
    for content in ("{", "[]", '{"format": "x"}', '{"format": "vrsi-release/1", "artifacts": []}',
                    '{"format": "vrsi-release/1", "artifacts": [{"file": 1}]}',
                    '{"format": "vrsi-release/1", "artifacts": [{"file": "a", "sha256": "b", "files": [1]}]}'):
        bad.write_text(content, encoding="utf-8")
        status, text = _run("package", bad, wheel)
        assert status == v.UNUSABLE and "not a vRSI release manifest" in text
    key = tmp_path / "k.pub"
    for content in ("", "ssh-ed25519 AAAA", "vrsi-ed25519 !!!", "vrsi-ed25519 AAAA"):
        key.write_text(content, encoding="ascii")
        assert _run("package", manifest, wheel, "--key", key)[0] == v.UNUSABLE
    key.write_text("vrsi-ed25519 %s\n" % base64.b64encode(bytes(32)).decode(), encoding="ascii")
    assert _run("package", manifest, wheel, "--key", key)[0] == v.UNUSABLE  # no signature file
    (tmp_path / "m.json.sig").write_text('{"format": "vrsi-signature/1", "algorithm": "ed25519"}', encoding="utf-8")
    assert _run("package", manifest, wheel, "--key", key)[0] == v.UNUSABLE
    wheel.unlink()
    assert _run("package", manifest, wheel)[0] == v.UNUSABLE
    nowheel = tmp_path / "nowheel.json"
    nowheel.write_text('{"format": "vrsi-release/1", "artifacts": [{"file": "a.tgz", "sha256": "b"}]}', encoding="utf-8")
    assert _run("installed", nowheel, "--path", tmp_path)[0] == v.UNUSABLE


def test_every_message_exists_in_every_language_with_the_same_fields():
    import string

    for key, texts in v.MESSAGES.items():
        assert set(texts) == set(v.LANGS), key
        fields = {frozenset(f for _t, f, _s, _c in string.Formatter().parse(t) if f) for t in texts.values()}
        assert len(fields) == 1, key


def test_language_choice(tmp_path, monkeypatch):
    manifest, wheel, _pkg, _key = _release(tmp_path)
    assert "仅完整性" in _run("package", manifest, wheel, "--lang", "zh")[1]
    monkeypatch.setenv("VRSI_LANG", "xx")
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    assert v.pick_language() == "de"
    monkeypatch.delenv("LC_ALL")
    monkeypatch.setenv("LANG", "C")
    assert v.pick_language() == "en"


def test_json_output_and_installed_lookup_without_import(tmp_path):
    manifest, wheel, _pkg, _key = _release(tmp_path)
    status, text = _run("package", manifest, wheel, "--json")
    doc = json.loads(text)
    assert status == v.UNSIGNED and doc["status"] == "integrity-only" and doc["release"]["version"] == "9.9.9"
    assert [c["passed"] for c in doc["checks"]] == [None, True]
    assert os.path.basename(v.find_installed()) == "vrsi"


def test_runs_as_a_script_with_nothing_but_the_standard_library(tmp_path):
    manifest, wheel, _pkg, _key = _release(tmp_path)
    done = subprocess.run([sys.executable, "-I", "-S", os.path.join(TOOLS, "verify", "vrsi_verify.py"),
                           "package", str(manifest), str(wheel), "--lang", "en"], stdout=subprocess.PIPE, check=False)
    assert done.returncode == v.UNSIGNED and b"INTEGRITY ONLY" in done.stdout
    done = subprocess.run([sys.executable, "-I", "-S", os.path.join(TOOLS, "verify", "vrsi_verify.py"),
                           "installed", str(manifest)], stdout=subprocess.PIPE, check=False)
    assert done.returncode == v.UNUSABLE  # -S: no site-packages, so no vrsi to find
