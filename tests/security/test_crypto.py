import base64
import json
import os

import pytest

from conftest import needs_crypto

pytestmark = [needs_crypto, pytest.mark.crypto]

from vrsi.core.store import LogWriter, Store, StoreError  # noqa: E402

PW = b"correct horse battery staple"


def _art(i):
    import hashlib
    return {"hash": "sha256:" + hashlib.sha256(str(i).encode()).hexdigest(), "kind": "prompt", "parents": []}


def _make(path, kdf="scrypt", alg="AES-256-GCM", n=4):
    st = Store.create(path, encrypt=True, secret=PW, kdf=kdf, alg=alg)
    with LogWriter(st) as w:
        w.append("run", {"mode": "observe"}, run="r")
        for i in range(n):
            w.append("artifact", _art(i), run="r")
    return st


@pytest.mark.parametrize("alg", ["AES-256-GCM", "ChaCha20-Poly1305"])
def test_encrypted_roundtrip(store_path, alg):
    _make(store_path, alg=alg)
    with open(os.path.join(store_path, "log", "000001.jsonl"), "rb") as fh:
        raw = fh.read()
    assert b"prompt" not in raw and b'"t":"enc"' in raw
    st = Store(store_path, PW)
    recs = list(st.records())
    assert [r["t"] for r in recs] == ["seg", "run"] + ["artifact"] * 4 + ["checkpoint"]
    rep = st.verify()
    assert rep.ok and rep.decrypted_lines == 5, rep.errors


def test_argon2id_when_available(store_path):
    from vrsi.security.crypto import argon2_available
    if not argon2_available():
        pytest.skip("Argon2id not supported by this OpenSSL")
    _make(store_path, kdf="argon2id")
    assert Store(store_path, PW).verify().ok


def test_wrong_passphrase(store_path):
    _make(store_path)
    with pytest.raises(Exception, match="wrong passphrase"):
        Store(store_path, b"nope")


def test_verify_without_key_checks_structure(store_path):
    _make(store_path)
    st = Store(store_path)
    rep = st.verify()
    assert rep.ok and rep.decrypted_lines == 0 and rep.encrypted_lines == 5
    with pytest.raises(StoreError):
        list(st.records())


def test_ciphertext_tamper_and_splice(store_path):
    _make(store_path)
    path = os.path.join(store_path, "log", "000001.jsonl")
    with open(path, "rb") as fh:
        lines = fh.read().split(b"\n")[:-1]
    obj = json.loads(lines[2])
    ct = bytearray(base64.b64decode(obj["ct"]))
    ct[0] ^= 1
    obj["ct"] = base64.b64encode(bytes(ct)).decode()
    from vrsi.core.canonical import canonical_bytes
    lines[2] = canonical_bytes(obj)
    with open(path, "wb") as fh:
        fh.write(b"\n".join(lines) + b"\n")
    rep = Store(store_path, PW).verify()
    assert not rep.ok
    assert any("authentication failed" in e for e in rep.errors)


def test_shred_segment(store_path):
    from vrsi.core import gdpr
    _make(store_path)
    st = Store(store_path, PW)
    gdpr.shred_segment(st, 1, reason="request")
    st = Store(store_path, PW)
    rep = st.verify()
    assert rep.ok, rep.errors
    assert rep.shredded_segments == [1]
    types = [r["t"] for r in st.records()]
    assert "artifact" not in types  # shredded content unreadable
    assert "erase" in types


def test_dek_file_tamper_detected(store_path):
    _make(store_path)
    p = os.path.join(store_path, "keys", "000001.dek")
    with open(p) as fh:
        doc = json.load(fh)
    doc["nonce"] = base64.b64encode(b"\0" * 12).decode()
    os.chmod(p, 0o600)
    with open(p, "w") as fh:
        json.dump(doc, fh)
    rep = Store(store_path, PW).verify()
    assert not rep.ok


def test_payload_store_crypto_shredding(store_path):
    from vrsi.core import gdpr
    from vrsi.core.payload import PayloadStore
    st = Store.create(store_path)
    PayloadStore.enable(st)
    st = Store(store_path)
    ps = PayloadStore(st)
    assert ps.encrypted
    r1 = ps.put(b"alice prompt 1", subject="alice")
    r2 = ps.put(b"alice prompt 2", subject="alice")
    r3 = ps.put(b"bob prompt", subject="bob")
    r4 = ps.put(b"anon item")
    assert ps.get(r1) == b"alice prompt 1"
    for root, _, files in os.walk(os.path.join(store_path, "payload")):
        for f in files:
            with open(os.path.join(root, f), "rb") as fh:
                assert b"prompt" not in fh.read()
        assert "alice" not in root
    erased = gdpr.erase_subject(st, "alice")
    assert sorted(erased) == sorted([r1, r2])
    with pytest.raises(KeyError):
        ps.get(r1)
    assert ps.get(r3) == b"bob prompt"
    gdpr.erase_ref(st, r4)
    with pytest.raises(KeyError):
        ps.get(r4)
    erases = [r for r in Store(store_path).records(types=("erase",))]
    assert len(erases) == 2 and erases[0]["ref"].startswith("hmac:")
    assert Store(store_path).verify().ok
