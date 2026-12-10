"""The committed conformance suite must be reproducible byte-for-byte on every platform."""
import json
import os
import subprocess
import sys

import pytest

from vrsi import Store
from vrsi.core.bitset import Bitset
from vrsi.core.canonical import canonicalize

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CONF = os.path.join(ROOT, "conformance")


def _tree(path):
    out = {}
    for d, _, files in os.walk(path):
        for f in files:
            p = os.path.join(d, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, path).replace(os.sep, "/")] = fh.read()
    return out


def test_regenerates_identically(tmp_path):
    out = str(tmp_path / "conf")
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "make_conformance.py"), out], check=True)
    fresh, committed = _tree(out), _tree(CONF)
    assert sorted(fresh) == sorted(committed)
    for name in fresh:
        assert fresh[name] == committed[name], name


def test_valid_store():
    st = Store(os.path.join(CONF, "valid", "basic"))
    rep = st.verify()
    assert rep.ok, rep.errors
    with open(os.path.join(CONF, "valid", "basic.expected.json")) as fh:
        exp = json.load(fh)
    assert rep.records == exp["records"] and rep.head == exp["head"]
    assert [r["t"] for r in st.records()] == exp["types"]


with open(os.path.join(CONF, "invalid", "expected.json")) as _fh:
    _INVALID = json.load(_fh)


@pytest.mark.parametrize("name", sorted(_INVALID))
def test_invalid_stores(name):
    rep = Store(os.path.join(CONF, "invalid", name)).verify()
    assert not rep.ok
    assert any(_INVALID[name] in e for e in rep.errors), rep.errors


def test_vectors():
    with open(os.path.join(CONF, "vectors", "vectors.json"), encoding="utf-8") as fh:
        v = json.load(fh)
    for case in v["jcs"]:
        assert canonicalize(json.loads(case["input"])) == case["canonical"]
    for case in v["bitset"]:
        assert Bitset.from_indices(case["n"], case["indices"]).encode() == case["b64"]
        assert Bitset.decode(case["b64"], case["n"]).indices() == case["indices"]
