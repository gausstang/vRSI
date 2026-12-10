"""Generate the language-neutral conformance suite in ./conformance.

Usage: python scripts/make_conformance.py [OUT_DIR]

The suite is deterministic (fixed clock, ids, keys) and avoids platform libm
functions, so every implementation on every platform must reproduce it
byte-for-byte. Python and JavaScript tests both consume it.
"""

import itertools
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from vrsi import Recorder, Store  # noqa: E402
from vrsi.core.bitset import Bitset  # noqa: E402
from vrsi.core.canonical import canonicalize  # noqa: E402
from vrsi.core.ids import UUID7Generator  # noqa: E402

START_NS = 1767225600_000_000_000  # 2026-01-01T00:00:00Z
STORE_ID = "019b7712-0000-7000-8000-000000000000"
PSEUDONYM_KEY = bytes(range(32))


def clock():
    t = [START_NS]

    def f():
        t[0] += 1_500_000
        return t[0]
    return f


def make_basic(path):
    c = clock()
    counter = itertools.count()
    ids = UUID7Generator(clock_ns=c, randbits=lambda k: next(counter) % (1 << k))
    Store.create(path, store_id=STORE_ID, created_ns=START_NS)
    with open(os.path.join(path, "keys", "pseudonym.key"), "wb") as fh:
        fh.write(PSEUDONYM_KEY)
    r = Recorder(path, run="conformance", mode="reuse", reuse=["contrast", "holdout_gate"],
                 name="conformance", metrics=[{"name": "acc"}], holdout_budget=1, seed=0,
                 labels={"suite": "basic"}, clock_ns=c, id_gen=ids, writer_tag="vrsi/conformance",
                 context="off")  # the suite must not depend on the machine that generates it
    dev = r.item_index("dev", ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota"])
    pub = r.item_index("search", ["p1", "p2", "p3"], public=True)
    a = r.artifact("Answer carefully.", kind="prompt", gen=0, label="seed")
    b = r.artifact("Answer carefully. Show your work.", kind="prompt", parents=[a], op="append", gen=1)
    r.eval(a, dev, [True, False, False, True, False, False, True, False, True], metric="acc",
           evaluator="exact-match@1", seed=1, cost={"secs": 1.25})
    r.eval(b, dev, [True, True, False, True, True, False, True, False, True], metric="acc",
           evaluator="exact-match@1", seed=1)
    r.eval(b, dev, {"alpha": True, "beta": True, "gamma": True}, metric="acc", evaluator="exact-match@1", seed=2,
           src="inf", inferred=["seed", "evaluator"])
    r.eval(a, pub, [2, 0, 4], metric="pass", k=4, evaluator="sampler")
    r.eval(b, pub, [0.5, 0.25, 1.0], metric="f1", evaluator="f1")
    r.model_call("anthropic", "claude-x", response={"type": "message", "model": "claude-x",
                 "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 90},
                 "stop_reason": "end_turn"}, role="proposer", artifact=b, params={"temperature": 0.5})
    r._write("stats", {"base": a, "cand": b, "split": "dev", "metric": "acc", "index": dev.id,
                       "n": 9, "sum_d": 2, "sum_d2": 2, "n10": 0, "n01": 2})
    r.decide(b, "accept", base=a, by="human", gate="manual", reason="conformance")
    r._write("read", {"query": "contrast", "snapshot": 5, "outcome": "denied", "latency_ms": 0.5,
                      "split": "holdout"})
    r._write("latent", {"hash": "sha256:" + "a" * 64, "space": "sha256:" + "b" * 64, "dtype": "f16",
                        "shape": [8]})
    r._write("erase", {"target": "payload", "ref": "payload:" + "0" * 8, "reason": "request",
                       "key_destroyed": False})
    r._write("env", {"level": "basic", "os": {"system": "Linux", "release": "6.1.0", "machine": "aarch64"},
                     "py": {"impl": "CPython", "version": "3.12.0"}, "vrsi": "0.1.0", "cpus": 8, "pid": 4242,
                     "pkgs": {"numpy": "2.0.0"}, "git": "0123456789abcdef0123456789abcdef01234567"})
    tr = r.train(base=b, base_model="org/base-model", trainer={"name": "transformers", "version": "5.0.0"},
                 peft={"type": "LORA", "r": 8, "alpha": 16, "dropout": 0.05, "targets": ["q_proj", "v_proj"]},
                 quant={"bits": 4, "type": "nf4", "double": True, "compute": "bfloat16", "lib": "bitsandbytes"},
                 hp={"lr": 0.0002, "epochs": 1, "batch": 4, "seed": 0}, data={"n": 128},
                 params={"total": 1000000, "trainable": 4096}, steps=32)
    r.train_log(tr, 16, {"loss": 1.5, "learning_rate": 0.0001}, epoch=0.5)
    r.train_log(tr, 32, {"loss": float("nan"), "grad_norm": 0.25}, epoch=1)
    r.train_end(tr, steps=32, epoch=1, secs=12.5)
    r.artifact(hash="sha256:" + "d" * 64, kind="adapter", parents=[b], op="train", train=tr)
    r.tool_call("mcp__files__read", harness="claude-code", server="files", agent="Explore",
                session="session-1", call="call-1", args={"path": "notes.txt"}, result="hello",
                latency_ms=12)
    r.tool_call("Bash", harness="claude-code", outcome="denied", session="session-1", call="call-2",
                args={"command": "true"})
    r.declare_adapter("example-loop", via="callback", version="1.0",
                      observes=["artifact", "eval", "decision", "model_call"], roles=["proposer"])
    r.declare_template("example-template", "e" * 64)
    r._writer.rotate()
    r._write("artifact", {"hash": "sha256:" + "c" * 64, "kind": "config", "parents": [b]},
             x={"org.example/branch": "after-rotation"})
    r.close()
    shutil.rmtree(os.path.join(path, "keys"))
    os.remove(os.path.join(path, ".lock"))


def mutate(src, dst, fn):
    shutil.copytree(src, dst)
    p = os.path.join(dst, "log", "000001.jsonl")
    with open(p, "rb") as fh:
        lines = fh.read().split(b"\n")[:-1]
    lines = fn(lines)
    with open(p, "wb") as fh:
        fh.write(b"\n".join(lines) + (b"\n" if lines and lines[-1] != b"<torn>" else b""))
    if lines and lines[-1] == b"<torn>":
        with open(p, "rb") as fh:
            data = fh.read()
        with open(p, "wb") as fh:
            fh.write(data[: -len(b"<torn>")] + b'{"v":"vrsi/0.1","t":"ar')


INVALID = {
    "edited-field": ("hash chain broken", lambda L: L[:4] + [L[4].replace(b'"kind":"prompt"', b'"kind":"config"')] + L[5:]),
    "deleted-line": ("hash chain broken", lambda L: L[:4] + L[5:]),
    "swapped-lines": ("hash chain broken", lambda L: L[:4] + [L[5], L[4]] + L[6:]),
    "non-canonical": ("canonical", lambda L: L[:3] + [L[3].replace(b'{"', b'{ "', 1)] + L[4:]),
    "truncated-checkpoint": ("checkpoint sidecar mismatch", lambda L: L[:-1]),
    "torn-tail": ("torn tail", lambda L: L + [b"<torn>"]),
}


def main(out):
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)
    basic = os.path.join(out, "valid", "basic")
    make_basic(basic)
    st = Store(basic)
    rep = st.verify()
    assert rep.ok, rep.errors
    with open(os.path.join(out, "valid", "basic.expected.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"records": rep.records, "segments": rep.segments, "head": rep.head,
                   "types": [r["t"] for r in st.records()]}, fh, indent=1)
        fh.write("\n")
    for name, (needle, fn) in INVALID.items():
        mutate(basic, os.path.join(out, "invalid", name), fn)
    with open(os.path.join(out, "invalid", "expected.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({k: v[0] for k, v in INVALID.items()}, fh, indent=1, sort_keys=True)
        fh.write("\n")
    vectors = {
        "jcs": [{"input": s, "canonical": canonicalize(json.loads(s))} for s in [
            '{"b":2,"a":1,"c":{"z":[3,2,1],"y":null}}',
            '[1.0, 1e21, 1e-7, 0.1, -0.0, 9007199254740991, 5e-324]',
            '{"\\u20ac":1,"\\r":2,"\\ufb33":3,"1":4,"\\ud83d\\ude00":5,"\\u0080":6,"\\u00f6":7}',
            '"\\u0000\\u001f\\"\\\\/\\b\\f\\n\\r\\t\\u007f\\u2028"',
            '{"num":333333333.33333329,"neg":-0.0000033333333333333333,"big":1.7976931348623157e308}',
        ]],
        "bitset": [{"n": n, "indices": idx, "b64": Bitset.from_indices(n, idx).encode()} for n, idx in [
            (0, []), (1, [0]), (8, [7]), (9, [8]), (10, [0, 3, 8]), (16, list(range(16))), (17, [16])]],
    }
    os.makedirs(os.path.join(out, "vectors"))
    with open(os.path.join(out, "vectors", "vectors.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(vectors, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# vRSI conformance suite (vrsi/0.1)\n\n"
                 "Generated by `scripts/make_conformance.py`; do not edit by hand.\n\n"
                 "* `valid/basic/` must verify with no errors; `valid/basic.expected.json` lists the\n"
                 "  record count, final chain head and record types in order.\n"
                 "* every store in `invalid/` must FAIL verification; `invalid/expected.json` gives a\n"
                 "  substring of the expected error from the reference implementation.\n"
                 "* `vectors/vectors.json`: RFC 8785 canonicalisation and bitset encoding vectors.\n\n"
                 "An independent implementation is conformant when it reproduces all three.\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "conformance"))
