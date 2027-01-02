# Adapter SDK: connect your loop to vRSI

**English** · [简体中文](zh-CN/adapter-sdk.md) · [日本語](ja/adapter-sdk.md) · [한국어](ko/adapter-sdk.md) · [Español](es/adapter-sdk.md) · [Deutsch](de/adapter-sdk.md) · [Français](fr/adapter-sdk.md)

An adapter sits beside an RSI loop and reports what the loop did. It never takes part in the loop. This SDK makes an adapter one small class: you say what it can see, write one method per event of your loop, and a test kit checks that it keeps the rules. Adapters that ship with vRSI are described in [Recording training and tool calls](adapters.md).

## 1. Start in two commands

```bash
vrsi adapter new my-loop          # writes my_loop_adapter.py and test_my_loop_adapter.py
python test_my_loop_adapter.py    # or: pytest test_my_loop_adapter.py
```

```text
declaration              pass
loop_repeatable          pass
same_result              pass
no_errors                pass
log_valid                pass
declared_types           pass
numbers_match            pass
survives_write_failure   pass
survives_missing_store   pass
no_network               pass
```

The test passes as written, with a small stand-in loop. What is left: replace the stand-in loop with a call of your loop, and fill the hooks with what your loop reports.

## 2. The adapter class

```python
from vrsi.sdk import Adapter

class MyLoopAdapter(Adapter):
    name = "my-loop"
    via = "callback"                              # callback | files | protocol | api
    observes = ("artifact", "eval", "decision")   # what this adapter can report

    def on_start(self, item_ids):
        self.dev = self.rec.item_index("dev", item_ids)

    def on_candidate(self, text, parent_text, results, accepted):
        parent = self.rec.artifact(parent_text, kind="prompt")
        cand = self.rec.artifact(text, kind="prompt", parents=[parent])
        self.rec.eval(cand, self.dev, results, metric="acc")
        self.rec.decide(cand, "accept" if accepted else "reject", base=parent, metric="acc")
```

Inside a hook, `self.rec` is a `vrsi.Recorder`: every recording call of the library is available. Keyword arguments of the adapter go to the recorder (`run`, `name`, `metrics`, `labels`, `seed`, `background`, `encrypt` ...).

| attribute | meaning |
|---|---|
| `name` | short identifier, written to the log |
| `via` | where the adapter attaches: `callback` (a callback of the framework), `files` (files the loop writes), `protocol` (traffic between the loop and a service), `api` (calls the loop makes itself) |
| `observes` | record types it reports: `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` |
| `roles` | optional, with `model_call`: `proposer`, `evaluator`, `judge`, `other` |
| `version` | optional version text |
| `source` | `"obs"` (default) for an adapter that watches a running loop; `"imp"` for one that reads what a finished loop left behind |

## 3. The contract

- **Bypass only.** The adapter records in observe mode; reuse mode is refused. Every `on_...` method returns `None`, whatever its body returns, so nothing flows back into the loop.
- **A failure never reaches the loop.** An exception inside an `on_...` method, a full disk or a store that cannot be opened is logged and counted in `adapter.errors`; the loop goes on. `strict=True` raises instead; use it while developing.
- **Declared reach.** `observes` is written to the log as an `adapter` record ([data format §6.2](data-format.md)). A stage the adapter does not list is outside its reach; a listed stage without records had nothing reported. The dashboard can tell the two apart and never has to guess.
- Hooks are plain methods: `async def` and generators are refused when the class is defined. Methods not named `on_...` are ordinary methods without this protection.

## 4. Connecting it to the loop

**The loop has callbacks or you can edit it:** call the hooks.

```python
adapter = MyLoopAdapter("./vrsi-store", run="exp-1")
adapter.on_start(item_ids)
for ... in my_loop:
    adapter.on_candidate(text, parent_text, results, accepted)
adapter.close()
```

**The loop has no callbacks:** wrap a function of the loop. The wrapper returns the function's result unchanged, then reports it. An exception of the function passes through and is not reported.

```python
loop.evaluate = adapter.watch(loop.evaluate, adapter.on_evaluated)
# on_evaluated(result, *args, **kwargs) is called after each loop.evaluate(*args, **kwargs)
```

**The loop is finished and left files:** set `via = "files"` and `source = "imp"`, read the files and call the hooks; every record is then marked as imported.

**Several adapters in one run** share one recorder; each writes its own declaration.

```python
with vrsi.Recorder("./vrsi-store", run="exp-1") as rec:
    loop_adapter = MyLoopAdapter(rec)
    trainer_cb = vrsi.adapters.hf.trainer_callback(rec)
```

## 5. The test kit

```python
from vrsi.sdk.testing import check_adapter

def run_loop(adapter):                 # adapter is None or a started MyLoopAdapter
    return my_loop(seed=0, adapter=adapter)        # the loop's own outcome, plain data

def expected(outcome):                 # optional: what the log must hold
    return {"records": {"eval": len(outcome)},
            "verdicts": {"accept": sum(1 for o in outcome if o.accepted)},
            "means": [o.score for o in outcome]}

def test_my_adapter():
    check_adapter(MyLoopAdapter, run_loop, expect=expected).assert_ok()
```

`run_loop` must be repeatable (fixed seed), because the kit compares runs. It runs the loop without the adapter, with it, with every write failing, with writes failing from the middle of the run, and with a store that cannot be opened.

| check | what must hold |
|---|---|
| `declaration` | the class attributes are a valid declaration |
| `loop_repeatable` | two runs without the adapter return equal results |
| `same_result` | the run with the adapter returns the same result |
| `no_errors` | the adapter started and counted no failure |
| `log_valid` | the written store passes `vrsi verify` |
| `declared_types` | it wrote every record type and model-call role it declares, and none it does not declare |
| `numbers_match` | the log holds the counts and means the loop itself reports (only with `expect`) |
| `survives_write_failure` | with failing writes: same result, no exception, failures counted |
| `survives_missing_store` | with a store that cannot be opened: same result |
| `no_network` | the adapter adds no connection or name lookup that leaves the machine |

`print(report)` shows the table from §1 and the time of one loop run with and without the adapter. `workdir=` keeps the written stores for inspection.

## 6. Shipping an adapter as its own package

An adapter does not have to live in the vRSI repository. Register the class under the entry point group `vrsi.adapters`:

```toml
[project.entry-points."vrsi.adapters"]
my-loop = "my_package.adapter:MyLoopAdapter"
```

```bash
vrsi adapter list                 # reads package metadata; runs no adapter code
```

```python
from vrsi import sdk
sdk.installed()                   # [{"name": "my-loop", "target": "...", "package": "...", ...}]
cls = sdk.load("my-loop")         # imports the package that registered it
```

Listing reads package metadata only. `sdk.load()` imports the package, so call it only for a package you chose to install.

## 7. Reading the declarations

```python
from vrsi.sdk import declared
declared(view, run)
# {"adapters": [...], "observes": ["artifact", "decision", "eval"], "roles": None}   or None
```

For viewers and tools. `None` means the run has no declaration: nothing is known about its reach. `roles` is `None` when an adapter reports model calls without naming roles. The dashboard summary carries the same object as `adapters`.

## 8. Limits

- A closed environment with no callbacks, no files, no standard protocol and no code you can wrap cannot be observed. The only way in is to call the recording API from inside it.
- The kit shows that the adapter did not change the loop in the runs it made. It is a test, not a proof.
- `no_network` counts socket connections and name lookups made through Python's `socket` module in the same process. Traffic of a child process or a native library is not seen.
- The adapters shipped with vRSI (`hf-trainer`, `peft-dir`, `claude-code`) write their declaration, but are not yet subclasses of `Adapter`.
