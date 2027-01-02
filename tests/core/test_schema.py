import json
import os

import pytest

from vrsi.core.schema import RECORD_TYPES, json_schema, validate_record

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")

ENV = {"v": "vrsi/0.1", "id": "01a24eff-d896-756c-a6f4-bfe497db9d46", "run": "r", "seq": 1,
       "ts": "2026-01-01T00:00:00.000000001Z", "tns": "1767225600000000001", "prev": "0" * 64,
       "pd": "none", "src": "obs"}
H1 = "sha256:" + "1" * 64
H2 = "sha256:" + "2" * 64
P1 = "hmac:" + "3" * 64
IDX = "01a24eff-d896-756c-a6f4-bfe497db9d47"


def r(t, **body):
    d = dict(ENV, t=t)
    d.update(body)
    return d


def ev(**more):
    """A valid binary eval of ten items, plus the fields under test."""
    return r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=10, k=1,
             bits="CQE=", mean=0.3, **more)


def fe(**more):
    """An evaluation of ten items that failed before a score, plus the fields under test."""
    return r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=10, k=1, **more)


VALID = [
    fe(outcome="error"),
    fe(outcome="timeout", error="TimeoutError", cost={"secs": 3.0}),
    fe(outcome="invalid", error="SyntaxError", attempt=2, after=IDX),
    fe(outcome="infra", error="subprocess.CalledProcessError"),
    ev(outcome="ok"),
    r("run", mode="observe"),
    r("run", mode="reuse", reuse=["eval_cache"], holdout_budget=3, metrics=[
        {"name": "acc", "lower_is_better": False, "score_type": "binary"}], labels={"team": "a"},
      x={"org.example/note": {"any": [1, 2]}}),
    r("item_index", split="dev", ver=1, n=2, items=["q1", "q2"], hash=H1),
    r("item_index", split="dev", ver=1, n=1, items=[P1], hash=H1, pd="pseudo"),
    r("artifact", hash=H1, kind="prompt", parents=[], op="seed", gen=0),
    r("artifact", hash=P1, kind="memory", parents=[H1], pd="pseudo"),
    r("artifact", hash=H2, kind="code", parents=[H1], shown=["sha256:" + "4" * 64]),
    r("artifact", hash=H2, kind="code", parents=[], shown=[H1, P1], pd="pseudo"),
    r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=10, k=1,
      bits="CQE=", mean=0.3),
    r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=3, k=4,
      counts=[0, 4, 2], mean=0.5, seed=1),
    r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="loss", n=2, k=1,
      scores=[0.25, -1.5], mean=-0.625, mask="Aw==", cost={"usd": 0.01, "secs": 2}),
    ev(attempt=1),
    ev(attempt=2, after=IDX, feedback={"kind": "verdict"}),
    ev(attempt=3, feedback={"kind": "hint", "items": "CQE=", "hints": [H1, H2, H1]}),
    ev(attempt=2, feedback={"kind": "error", "items": "CQE=", "hints": [P1, P1, P1]}, pd="pseudo"),
    r("stats", base=H1, cand=H2, split="dev", metric="acc", index=IDX, n=10, sum_d=2, sum_d2=4,
      n10=1, n01=3, log_e=0.5),
    r("decision", artifact=H2, verdict="accept", by="rsi", base=H1, evidence="E2"),
    r("model_call", provider="openai", model="gpt-x", tok={"in": 5, "out": 7}, params={"temperature": 0.2}),
    r("latent", hash=H1, space=H2, dtype="f16", shape=[4096], pd="none"),
    r("read", query="contrast", snapshot=10, outcome="ok", latency_ms=1.5, result=H1),
    r("erase", target="payload", ref="payload:x", reason="request", key_destroyed=True),
    r("run", mode="observe", budget={"usd": 12.5, "evals": 500, "iterations": 40}),
    r("run_end", outcome="done"),
    r("run_end", outcome="budget", best=H1, used={"usd": 12.4, "tokens": 9000, "secs": 3600.5}),
    r("run_end", outcome="stopped", used={"iterations": 7}, budget={"iterations": 40}),
    r("run_end", outcome="error", error="torch.cuda.OutOfMemoryError"),
    r("run_end", outcome="done", best=P1, pd="pseudo"),
]

INVALID = [
    (ev(outcome="error"), "/bits: a failed evaluation"),
    (fe(outcome="error", mean=0.0), "/mean: a failed evaluation"),
    (fe(outcome="error", mask="AAA="), "/mask: a failed evaluation"),
    (fe(outcome="ok"), "exactly one"),
    (fe(), "exactly one"),
    (ev(error="ValueError"), "/error: only with an outcome"),
    (fe(outcome="error", error="division by zero"), "/error"),
    (fe(outcome="crash"), "/outcome"),
    (r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=10, k=1, bits="CQE="),
     "mean is required"),
    (r("run", mode="observe", extra=1), "unknown field"),
    (r("run", mode="observe", reuse=["eval_cache"]), "observe mode"),
    (r("bogus"), "unknown record type"),
    (dict(r("run", mode="observe"), v="vrsi/9"), "/v"),
    (dict(r("run", mode="observe"), tns="1"), "does not match ts"),
    (dict(r("run", mode="observe"), seq=-1), "/seq"),
    (dict(r("run", mode="observe"), seq=True), "/seq"),
    (r("item_index", split="dev", ver=1, n=3, items=["q1"], hash=H1), "len(items)"),
    (r("item_index", split="dev", ver=1, n=1, items=[P1], hash=H1), "pd must be 'pseudo'"),
    (r("item_index", split="Dev", ver=1, n=1, items=["a"], hash=H1), "/split"),
    (r("artifact", hash=H1, kind="prompt", parents=[H1]), "own parent"),
    (r("artifact", hash=H1, kind="code", parents=[], shown=[H2, H2]), "ids must be unique"),
    (r("artifact", hash=H1, kind="code", parents=[], shown=[H1]), "cannot be shown to the proposer that made it"),
    (r("artifact", hash=H1, kind="code", parents=[H2], shown=[H2]), "a parent is not repeated here"),
    (r("artifact", hash=H1, kind="code", parents=[], shown=[P1]), "shown holds a pseudonym"),
    (r("artifact", hash=H1, kind="code", parents=[], shown=["md5:x"]), "/shown/0"),
    (r("artifact", hash=H1, kind="code", parents=[], shown=[H2] * 65), "/shown: 65 items"),
    (r("artifact", hash="sha1:abc", kind="prompt", parents=[]), "/hash"),
    (r("artifact", hash=H1, kind="spaceship", parents=[]), "/kind"),
    (r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=10, k=1, mean=0.1), "exactly one"),
    (r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=10, k=2,
       bits="CQE=", mean=0.1), "k == 1"),
    (r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=3, k=2,
       counts=[0, 3, 1], mean=0.1), "exceeds k"),
    (r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=3, k=1,
       scores=[float("nan"), 1, 1], mean=0.1), "non-finite"),
    (r("eval", artifact=H1, evaluator="e", split="dev", index=IDX, metric="acc", n=8, k=1,
       bits="CQE=", mean=0.1), "bytes"),
    (ev(after=IDX), "attempt is 2 or more"),
    (ev(attempt=1, feedback={"kind": "hint"}), "attempt is 2 or more"),
    (ev(attempt=0), "/attempt"),
    (ev(attempt=2, after=ENV["id"]), "follow itself"),
    (ev(attempt=2, feedback={}), "/feedback/kind"),
    (ev(attempt=2, feedback={"kind": "praise"}), "/feedback/kind"),
    (ev(attempt=2, feedback={"kind": "hint", "items": "CQ=="}), "feedback/items: "),
    (ev(attempt=2, feedback={"kind": "hint", "hints": [H1]}), "needs feedback.items"),
    (ev(attempt=2, feedback={"kind": "hint", "items": "CQE=", "hints": [H1]}), "one hint per item"),
    (ev(attempt=2, feedback={"kind": "hint", "items": "CQE=", "hints": [H1, P1, H1]}), "pd must be 'pseudo'"),
    (ev(attempt=2, feedback={"kind": "hint", "text": "try again"}), "unknown field"),
    (r("stats", base=H1, cand=H1, split="dev", metric="acc", index=IDX, n=1, sum_d=0, sum_d2=0,
       n10=0, n01=0), "differ"),
    (r("stats", base=H1, cand=H2, split="dev", metric="acc", index=IDX, n=1, sum_d=0, sum_d2=0,
       n10=1, n01=1), "n10 + n01"),
    (r("decision", artifact=H1, verdict="maybe", by="rsi"), "/verdict"),
    (r("artifact", hash=P1, kind="prompt", parents=[]), "pd must be 'pseudo'"),
    (r("run", mode="observe", x={"Bad Key": 1}), "/x"),
    (r("run", mode="observe", labels={"k": "v" * 300}), "/labels"),
    (r("run", mode="observe", budget={}), "/budget: name at least 1"),
    (r("run", mode="observe", budget={"usd": -1}), "/budget/usd"),
    (r("run", mode="observe", budget={"gpu_hours": 3}), "unknown field"),
    (r("run_end"), "/outcome: required field missing"),
    (r("run_end", outcome="crashed"), "/outcome"),
    (r("run_end", outcome="done", error="ValueError"), "only with outcome 'error'"),
    (r("run_end", outcome="error", error="out of memory on GPU 0"), "/error"),
    (r("run_end", outcome="done", used={}), "/used: name at least 1"),
    (r("run_end", outcome="done", used={"evals": 1.5}), "/used/evals"),
    (r("run_end", outcome="done", best="md5:x"), "/best"),
    (r("run_end", outcome="done", best=P1), "field best holds a pseudonym"),
]


@pytest.mark.parametrize("rec", VALID, ids=lambda d: d["t"])
def test_valid(rec):
    assert validate_record(rec) == []


@pytest.mark.parametrize("rec,needle", INVALID, ids=[n for _, n in INVALID])
def test_invalid(rec, needle):
    errs = validate_record(rec)
    assert errs, "expected errors"
    assert any(needle in e for e in errs), errs


def test_published_schema_is_current():
    path = os.path.join(ROOT, "schema", "vrsi-0.1.schema.json")
    with open(path, encoding="utf-8") as fh:
        shipped = json.load(fh)
    assert shipped == json_schema(), "run: vrsi schema --out schema/vrsi-0.1.schema.json"
    pkg = os.path.join(ROOT, "src", "vrsi", "schema", "vrsi-0.1.schema.json")
    with open(pkg, encoding="utf-8") as fh:
        assert json.load(fh) == shipped


def test_schema_covers_all_types():
    s = json_schema()
    assert set(s["$defs"]) == set(RECORD_TYPES) | {"enc"}


def test_jsonschema_agrees_when_available():
    jsonschema = pytest.importorskip("jsonschema")
    v = jsonschema.Draft202012Validator(json_schema())
    for rec in VALID:
        assert not list(v.iter_errors(rec)), rec["t"]
    # structural (non-semantic) failures must be caught by JSON Schema too
    for rec, needle in INVALID:
        if needle.startswith("/") or needle in ("unknown field", "unknown record type"):
            assert list(v.iter_errors(rec)), needle


@pytest.mark.parametrize("value", [[], {}, None, 3, ["run"]])
def test_a_type_that_is_not_text_is_refused_not_raised(value):
    errs = validate_record({"t": value})
    assert errs and "unknown record type" in errs[0]
