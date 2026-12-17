"""The kernel-optimisation example (examples/kernel_opt) records a real loop faithfully.

Runs the NumPy back-end with few generations and repeats. NumPy is not a dependency of vRSI, so the
test runs where it is installed (the CI jobs with the ``all`` extras, which bring it through pyarrow).
"""

import json
import os
import sys

import pytest

np = pytest.importorskip("numpy")

EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "kernel_opt")


@pytest.fixture()
def example(monkeypatch):
    monkeypatch.syspath_prepend(EXAMPLE)
    for name in ("kernel_loop", "run_kernel_test"):
        sys.modules.pop(name, None)
    import kernel_loop
    import run_kernel_test
    return kernel_loop, run_kernel_test


def test_generated_kernels_compute_softmax_and_the_unsafe_one_overflows(example):
    loop, _ = example
    be = loop.NumpyBackend()
    normal, large = (64, 100, 1.0), (32, 300, 100.0)
    be.prepare([normal, large], seed=3)
    safe = dict(loop.NUMPY_START, dtype="float32", chunk=16, inplace=True, recip=True)
    unsafe = dict(safe, stable=False)
    for shape in (normal, large):
        err, us = be.run(loop.numpy_source(safe), shape, repeats=1, warmup=0)
        assert err is not None and err <= 1e-5 and us > 0
    assert be.run(loop.numpy_source(unsafe), normal, 1, 0)[0] <= 1e-5
    assert be.run(loop.numpy_source(unsafe), large, 1, 0)[0] is None       # exp overflows in float32
    assert be.run(loop.numpy_source(dict(unsafe, dtype="float64")), large, 1, 0)[0] <= 1e-5


def test_mutation_changes_one_or_two_choices_and_names_them(example):
    loop, _ = example
    import random
    rng = random.Random(0)
    for _ in range(50):
        child, op = loop.mutate(rng, loop.NUMPY_START, loop.NUMPY_CHOICES)
        diff = {k for k in child if child[k] != loop.NUMPY_START[k]}
        assert 1 <= len(diff) <= 2 and op == "+".join("%s:%s" % (k, child[k]) for k in op_keys(op))
        assert diff == set(op_keys(op))


def op_keys(op):
    return [part.split(":")[0] for part in op.split("+")]


def test_store_matches_the_loop_and_findings_come_from_the_store(example, tmp_path, monkeypatch):
    loop, runner = example
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["run_kernel_test.py", "--quick", "--generations", "4", "--out", str(out)])
    assert runner.main() == 0
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert all(result["checks"].values()) and not result["vrsi_read_back"]["mismatches"]
    back = result["vrsi_read_back"]
    assert back["values_checked"] == 3 * (result["loop"]["candidates"] - 1)
    # every accepted kernel that is wrong on a holdout shape is wrong exactly where the loop's own run says
    by_hash = {c["hash"][7:19]: c for h in result["history"] for c in h["children"]}
    ids = [loop.shape_id(s) for s in loop.SHAPES["numpy"]["holdout"]]
    for short, shapes in back["accepted_but_wrong_on_holdout"].items():
        assert by_hash[short]["accepted"] and set(shapes) <= set(ids)
    import zipfile
    with zipfile.ZipFile(str(tmp_path / "vrsi_kernel_test_result.zip")) as z:
        names = z.namelist()
        text = b"".join(z.read(n) for n in names)
    assert any(n.endswith("result.json") for n in names)
    assert not any("/keys/" in n or "/context/" in n for n in names)   # no key, no host or user name
    assert str(tmp_path).encode() not in text
    from vrsi.core.store import Store
    assert Store(str(out / "vrsi-store")).verify().ok


def test_the_run_names_the_kernel_opt_template(example, tmp_path, monkeypatch):
    _, runner = example
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["run_kernel_test.py", "--quick", "--out", str(out)])
    assert runner.main() == 0
    from vrsi.core.store import Store
    recs = list(Store(str(out / "vrsi-store")).records())
    types = [r["t"] for r in recs]
    assert [r["template"] for r in recs if r["t"] == "template"] == ["kernel-opt"]
    assert {"artifact", "eval", "decision", "item_index"} <= set(types)
