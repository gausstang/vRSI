---
name: vrsi-adapter
description: Write, test or package a vRSI adapter with the adapter SDK (vrsi.sdk) of the Python library vrsi. An adapter is a small class that sits beside a self-improvement loop or framework and reports its candidates, evaluations and decisions to vRSI without changing the loop. Use when someone asks to connect a framework, optimiser, trainer or agent harness to vRSI, to support a loop whose code cannot or should not be edited, to import the files a finished loop left behind, or to run or fix an adapter contract test (check_adapter).
license: Apache-2.0
---

# vRSI adapter: connect a loop or framework to vRSI

An adapter is one class. It says what it can see of a loop (`observes`), has one method per event of the loop
(`on_...`), and writes records through `self.rec`, a `vrsi.Recorder`. A test kit runs the loop with and without
the adapter and checks that the adapter changed nothing.

Which calls record what (`rec.artifact`, `rec.eval`, `rec.decide`, `rec.model_call`, training, tool calls) is the
subject of the skill `vrsi`. Read it for the recording calls and their rules; they all hold inside a hook.

## Adapter or plain recording calls

* The user owns the loop and edits it freely, for one project: plain recording calls (skill `vrsi`) are enough.
* The loop is a framework used by many, must not be edited, has callbacks, or only left files behind; or the
  integration is to be reused, tested or shipped: write an adapter.

## Rules of an adapter

1. **Nothing flows back.** Every `on_...` method returns `None` whatever its body returns. Never make the loop
   read anything from the adapter. Reuse mode is refused.
2. **A failure never reaches the loop.** An exception inside a hook, a full disk or a store that cannot be opened
   is counted in `adapter.errors` and logged; the loop goes on. So a broken hook is silent: while developing create
   the adapter with `strict=True`, which raises, and check `adapter.errors == 0` after a run.
3. **Declare only what the adapter can really see.** `observes` lists the record types it reports. A stage that
   happens where the adapter cannot look (for example the accept rule inside a function) is left out, and the
   dashboard then shows it as outside the adapter's reach, not as "nothing happened". Do not guess a decision from
   scores, and do not declare a type "for later": the test fails for a declared type that was never written and for
   a written type that was not declared.
4. **No raw content, no network, no new dependency**, as in the skill `vrsi`. Hooks get prompts and answers as
   arguments: pass them to `rec.artifact`, which keeps only a hash, and nowhere else.
5. **Hooks are plain methods.** `async def` and generators are refused when the class is defined. A method not
   named `on_...` is an ordinary method without the protection of rule 2.

## Steps

```bash
vrsi adapter new my-loop          # writes my_loop_adapter.py and test_my_loop_adapter.py
python test_my_loop_adapter.py    # passes as written, with a stand-in loop
vrsi adapter list                 # adapters that installed packages register
```

1. Find where the adapter can attach, and set `via`: `callback` (the framework calls you, or you wrap one of its
   functions), `files` (it reads files the loop wrote), `protocol` (traffic between the loop and a service), `api`
   (calls the loop makes itself).
2. List the events the loop really shows there and set `observes` to the record types they give: `artifact`,
   `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end`. With `model_call`,
   `roles` may name the roles it reports (`proposer`, `evaluator`, `judge`, `other`).
3. Write one `on_...` method per event.
4. Connect it (next section).
5. In the test file replace the stand-in loop by a call of the real loop with a fixed seed, and `expected` by the
   counts and means the loop itself reports. Run it until every check passes.
6. Tell the user what the adapter reports and which stages it cannot see.

## A whole adapter with its test

The loop below stands for a framework: its code is not edited. Its decisions happen inside `run`, so the adapter
can see evaluations only and declares exactly that.

```python
import random

from vrsi.sdk import Adapter
from vrsi.sdk.testing import check_adapter


class Loop:
    items = ["a", "b", "c", "d", "e", "f"]

    def evaluate(self, threshold):
        return [(i / 6 >= threshold) == (i >= 3) for i in range(6)]

    def run(self, seed=0, rounds=5):
        rng = random.Random(seed)
        best, best_score = 0.9, sum(self.evaluate(0.9))
        for _ in range(rounds):
            candidate = round(rng.uniform(0.0, 1.0), 1)
            score = sum(self.evaluate(candidate))
            if score > best_score:
                best, best_score = candidate, score
        return best, best_score


class ThresholdAdapter(Adapter):
    name = "threshold-loop"
    via = "callback"
    observes = ("artifact", "eval")              # the accept rule is inside run(): not visible, not declared

    def on_start(self, item_ids):
        self.dev = self.rec.item_index("dev", item_ids)

    def on_evaluated(self, results, threshold):  # the function's result first, then the arguments of the call
        cand = self.rec.artifact("threshold=%.1f" % threshold, kind="config")
        self.rec.eval(cand, self.dev, results, metric="acc")


def run_loop(adapter=None):                      # adapter is None or a started adapter
    loop = Loop()
    if adapter is not None:
        adapter.on_start(loop.items)
        loop.evaluate = adapter.watch(loop.evaluate, adapter.on_evaluated)   # returns evaluate's result unchanged
    return loop.run(seed=0)                      # the loop's own outcome, plain data, the same on every run


def expected(outcome):                           # what the log must hold, from what the loop itself reports
    return {"records": {"eval": 6}}


report = check_adapter(ThresholdAdapter, run_loop, expect=expected)
report.assert_ok()
print(report)                                    # one line per check, and the time with and without the adapter

with ThresholdAdapter("./vrsi-adapter-store", run="exp-1", strict=True) as adapter:    # a real run
    run_loop(adapter)
assert adapter.errors == 0
```

Then `vrsi verify ./vrsi-adapter-store` and `vrsi serve ./vrsi-adapter-store` as in the skill `vrsi`.

## Ways to connect

* **Callbacks, or a loop you may edit:** call `adapter.on_...(...)` at each event and `adapter.close()` at the end
  (or use `with`). Keyword arguments of the adapter go to the recorder: `run`, `name`, `metrics`, `labels`, `seed`.
* **No callbacks:** `obj.fn = adapter.watch(obj.fn, adapter.on_done)`. The hook gets the result, then the
  arguments of the call. When the function raises, the exception passes through and nothing is reported.
* **A finished loop that left files:** set `via = "files"` and `source = "imp"`, read the files, call the hooks.
  Every record is then marked as imported.
* **Several adapters in one run:** give each the same open `vrsi.Recorder` instead of a path.

## What the test kit checks, and what a failure means

`check_adapter(AdapterClass, run_loop, expect=expected, options={...}, workdir="kept")` runs the loop without the
adapter, with it, with every write failing, with writes failing from the middle, and with a store that cannot be
opened. `options` are keyword arguments for the adapter; `workdir` keeps the stores for a look with `vrsi cat`.

| check | when it fails |
|---|---|
| `declaration` | `name`, `via`, `observes` or `roles` is missing or not one of the allowed values |
| `loop_repeatable` | `run_loop(None)` gave two different results: fix the seed, return plain data, undo any patch |
| `same_result` | the loop's result changed with the adapter: something flows back, or shared state was touched |
| `no_errors` | a hook raised and it was counted: run once with `strict=True` to see the exception |
| `log_valid` | the store does not pass `vrsi verify` |
| `declared_types` | a declared type or role was never written, or an undeclared one was |
| `numbers_match` | counts, verdicts or means in the log differ from `expected` |
| `survives_write_failure`, `survives_missing_store` | the adapter let a storage error reach the loop |
| `no_network` | the adapter opened a connection or looked up a name |

`expected` may hold any of `{"records": {type: count}, "verdicts": {verdict: count}, "means": [mean of each
recorded evaluation, in order]}`.

## Where an adapter goes wrong

* A hook that records a decision for a candidate equal to its base is refused by the format; in an adapter this is
  a counted error, not an exception. Guard it as the skill `vrsi` says (`if cand != base:`).
* `run_loop` wraps a function of a module or class and does not restore it: the next run wraps the wrapper. Wrap
  on an instance, or restore the original in `finally`.
* The loop prints its outcome instead of returning it: capture what it prints and return that text.
* The kit shows that the adapter did not change the loop in the runs it made. It is a test, not a proof, and it
  does not see network traffic of a child process or a native library. Say so if the user asks for a guarantee.

## Shipping it as a package

Only when the user asks for a package. Register the class in the package's `pyproject.toml`; `vrsi adapter list`
then shows it without running its code:

```toml
[project.entry-points."vrsi.adapters"]
my-loop = "my_package.adapter:MyLoopAdapter"
```

Do not publish the package anywhere yourself.
