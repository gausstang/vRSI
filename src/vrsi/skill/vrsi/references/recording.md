# Recording calls

Every example runs as written. `rec` is a `vrsi.Recorder`.

## Open a recorder

```python
import vrsi

rec = vrsi.Recorder(
    "./vrsi-store",            # created if missing
    run="exp-2",               # omit for a generated id
    name="prompt search",      # shown in the dashboard; no personal data
    metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"},
             {"name": "f1", "lower_is_better": False, "score_type": "continuous"}],
    seed=7,
    labels={"team": "eval"},
    strict=True,               # False: log and count errors instead of raising
)
```

Other options: `background=True` (write from a thread; call `rec.flush()` or `rec.close()`), `encrypt=True` with
`passphrase=` (needs `pip install "vrsi[crypto]"`; a store keeps the form it was created with),
`interpret=True` (also store vRSI's evidence level with each decision), `pseudonymize_items=False` (only for
public benchmark ids). Always close the recorder (`with` block or `rec.close()`).

## Items, candidates, evaluations

```python
dev = rec.item_index("dev", ["a", "b", "c", "d", "e", "f"])
holdout = rec.item_index("holdout", ["x", "y", "z"], public=True)   # public=True: ids stored as given

base = rec.artifact("You are a careful assistant.", kind="prompt", label="baseline")
cand = rec.artifact("You are a careful assistant. Think step by step.", kind="prompt",
                    parents=[base], op="rewrite", gen=1)

rec.eval(base, dev, [True, False, True, False, False, True], metric="acc", evaluator="exact-match", seed=1)
rec.eval(cand, dev, [True, True, True, False, True, True], metric="acc", evaluator="exact-match", seed=1)
rec.eval(cand, dev, [0.9, 0.8, 1.0, 0.2, 0.7, 0.95], metric="f1")            # scores per item
rec.eval(cand, dev, {"a": True, "c": False}, metric="acc", seed=2)             # a subset, by item id
```

* An artifact whose content you cannot or must not read: `rec.artifact(hash="sha256:<64 hex>", kind="weights")`.
* The same content gives the same id, and is written once per run.
* `label`, `op` and `evaluator` are short names. Never put content or personal data there.

Wrap an existing evaluation function without changing what it returns:

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):
    return [True, True, False, True, True, True]     # list aligned with dev, or {item_id: result}

results = evaluate("You are a careful assistant. Be brief.")   # recorded; `results` is what the function returned
```

A candidate that failed before it got a score (it raised, timed out, did not compile, or the machine failed) is
recorded without results, never as a score of 0:

```python
rec.eval(cand, dev, None, metric="acc", outcome="timeout", error=TimeoutError)   # or "error", "invalid", "infra"
```

* `error` is an exception, its class or a class name; only the class name is stored, never the message.
* Failed evaluations are counted apart and left out of every mean and comparison.
* `@rec.evaluator` records an exception of the wrapped function this way, then raises it unchanged.

## Budget and the end of the run

```python
# the budget the loop was given goes to the recorder: vrsi.Recorder(..., budget={"usd": 20.0, "evals": 500})
rec.end("budget", best=cand, used={"usd": 19.6, "evals": 412})   # "done", "budget", "stopped" or "error"
```

* Call `rec.end` where the loop decides it is finished; closing the recorder writes no end. A run without one shows
  as "not reported".
* `error=` (with `"error"`) keeps only the exception's class name. If the run resumes and ends again, the last end counts.

## Decisions and the facts behind them

```python
facts = rec.facts(cand, base=base, metric="acc")
dev_facts = facts["splits"][0]
# {"split": "dev", "n": 6, "base_mean": 0.5, "cand_mean": 0.83, "effect": 0.33, "gained": 2, "lost": 0, "p": 0.5, ...}

accepted = dev_facts["effect"] > 0                   # the LOOP's rule; vRSI has none
rec.decide(cand, "accept" if accepted else "reject", base=base, metric="acc", by="rsi")
```

`rec.facts` is a read for display or for the loop's own, already existing rule. Do not introduce a new accept rule
because vRSI offers numbers. `by` is `rsi` (the loop), `human` or `gate`. `reason=` takes a short text without
personal data.

Several candidates tested against one base in one round: pass the same `family="round-3"` and
`members=[...all candidate ids...]` to each `decide`; the adjusted p-value is then recorded as `p_adj`.

A decision whose candidate is its own base is refused (`/cand: must differ from base`). When a loop can propose
its current best again, guard the call with `if cand != base:`.

## A whole loop

A loop that proposes without a model, may propose its current best again, and runs in rounds:

```python
import random

import vrsi

ITEMS = {"a": 0.2, "b": 0.4, "c": 0.6, "d": 0.8}           # item id -> input
LABELS = {"a": False, "b": False, "c": True, "d": True}


def evaluate(threshold):
    return [(x >= threshold) == LABELS[item_id] for item_id, x in ITEMS.items()]


rng = random.Random(0)
with vrsi.Recorder("./vrsi-loop-store", run="threshold-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as loop_rec:
    split = loop_rec.item_index("dev", list(ITEMS))
    best = 0.9
    best_results = evaluate(best)
    best_id = loop_rec.artifact("threshold=%.1f" % best, kind="config")
    loop_rec.eval(best_id, split, best_results, metric="acc")
    for round_no in range(6):
        step = rng.choice([-0.2, -0.1, 0.0, 0.1])                    # proposed without a model: nothing to record
        candidate = round(min(1.0, max(0.0, best + step)), 1)
        results = evaluate(candidate)
        accepted = sum(results) > sum(best_results)                                    # the loop's own rule
        cand_id = loop_rec.artifact("threshold=%.1f" % candidate, kind="config", parents=[best_id], op="perturb")
        loop_rec.eval(cand_id, split, results, metric="acc")
        if cand_id != best_id:                              # the loop proposed its current best again: no decision
            loop_rec.decide(cand_id, "accept" if accepted else "reject", base=best_id, metric="acc",
                            family="round-%d" % round_no, members=[cand_id])
        if accepted:
            best, best_results, best_id = candidate, results, cand_id
```

* `family` names the round: the dashboard counts one step per family. `members` lists every candidate decided in
  that round against the same base.
* The same content is one artifact, written once per run with the parents it had the first time. A later round
  that proposes it again adds an evaluation and a decision, not a second artifact.
* What this loop does not record: the propose stage (no model call), and a decision for a round whose candidate
  was the current best. Say both to the user.

## Model calls

```python
rec.model_call("openai", "gpt-x", tok={"in": 812, "out": 164}, role="proposer", latency_ms=930.0)
```

Only the provider, the model name, token counts and timing are stored, never messages. `response=` accepts the
response object of the common SDKs and reads the token usage from it. `role` is `proposer`, `evaluator`, `judge`
or `other`.

## Check from Python

```python
rec.close()
report = vrsi.Store("./vrsi-store").verify()
assert not report.errors, report.errors
```

## Reuse mode (only when the user asks for it)

`Recorder(mode="reuse", reuse=[...])` lets the loop query its own history (`rec.reuse`). This makes vRSI part of
the loop, so it is off by default. Do not turn it on to "improve" a loop on your own initiative.

## Adapters

For a loop the user cannot edit, or to package an integration: `vrsi adapter new my-loop` writes an adapter class
and a contract test that checks the adapter never changes the loop's result. Run the test it writes. How to write
the adapter is the subject of the skill `vrsi-adapter`, installed together with this one.
