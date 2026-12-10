---
name: vrsi
description: Record a self-improving AI loop with the vRSI Python library (pip package vrsi) so that it can be verified and shown. Use when code proposes candidates (prompts, memory, skills, configs, LoRA adapters, weights), evaluates them item by item and accepts or rejects them, when someone asks to add vRSI, to record or audit an RSI, prompt-optimisation, self-training or fine-tuning loop, to import SFT, LoRA or lm-eval results, to record agent tool calls, or to verify, view or export a vRSI store.
license: Apache-2.0
---

# vRSI: record a self-improvement loop

vRSI writes what a recursive self-improvement (RSI) loop did into a local, append-only, hash-chained log (a
*store* directory) and shows it. It only records and reports. It never decides for the loop, never sends anything
anywhere, and has no dependencies (Python 3.8+).

## Rules that must hold in every integration

1. **Bypass only.** Add recording calls beside the loop. Never let a value returned by vRSI change what the loop
   does. Keep the loop's own accept rule; pass its verdict to `rec.decide`.
2. **No raw content.** Never write prompts, answers, documents, user names or paths into labels, reasons, tool
   names, metric names or run names. `rec.artifact(text)` stores only a SHA-256, item ids are stored as keyed
   hashes. Use `private=True` for content that may identify a person.
3. **One writer per store.** One `Recorder` at a time writes to a store. Use a separate store for a hook.
4. **Results stay per item.** Pass the result of every item to `rec.eval`, not only the mean.
5. **Do not hide failures.** `strict=True` (default) raises on a recording error: use it while integrating.
   For production runs use `Recorder(..., strict=False)`; errors are then counted in `rec.errors`.
6. **Do not add network code, telemetry or a new dependency** for vRSI. The dashboard is local.
7. **Never commit a store** (it holds a key file). Add the store directory to `.gitignore`.

## Install and check

```bash
pip install vrsi          # if not published yet: pip install from the wheel or repository the user names
vrsi doctor               # checks the environment
vrsi demo ./demo-store    # a simulated run to look at, no model or GPU needed
```

If `import vrsi` fails, ask the user how they install it. Do not guess a package index or URL.

## The minimal integration

Find in the user's loop: (a) the list of evaluation items, (b) where a candidate is created, (c) where it is
evaluated, (d) where it is accepted or rejected. Add one call at each place:

```python
import vrsi

item_ids = ["q1", "q2", "q3", "q4"]              # the loop's own ids of its evaluation items
with vrsi.Recorder("./vrsi-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                     # (a) once per split
    parent = rec.artifact("prompt v1", kind="prompt")         # (b) returns the id "sha256:..."
    rec.eval(parent, dev, [True, False, False, True], metric="acc", seed=1)    # (c)

    child = rec.artifact("prompt v2", kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, [True, True, False, True], metric="acc", seed=1)

    accepted = True                                           # the loop's own rule decides
    rec.decide(child, "accept" if accepted else "reject", base=parent, metric="acc")   # (d)
```

* `kind` is one of `prompt`, `memory`, `skill`, `config`, `code`, `weights`, `adapter`, `workflow`, `data`,
  `other`. Any other value is refused.
* Results: a list of `bool` (passed or failed), of `float` (scores) or of `int` with `k=` (successes out of k),
  aligned with the item list; or a dict from item id to result for a subset.
* Split names: `search` (used to propose), `dev` (used to select), `holdout` (never used to choose). Say which
  one the items really are. If the loop has no held-out items, record none; do not relabel.
* Verdicts: `accept`, `reject`, `hold`.
* Same `run` name again continues that run: its records are added after the old ones. Use a new run name for a
  new experiment, and after a trial run that stopped half way delete the trial store or change the run name.
* `seed=` of `rec.eval` is the seed of that one evaluation (a repeat with another seed is a replicate). Leave it
  out when the evaluation has no seed.

## Where a loop and vRSI do not fit, and what to do

* **The loop proposes its current best again.** A decision needs a candidate that differs from its base.
  `rec.decide(x, ..., base=x)` is refused (`/cand: must differ from base`), and with `strict=True` that stops the
  loop. Guard the call: `if child != parent: rec.decide(...)`. Still record the evaluation. Tell the user that
  such a round has an evaluation and no decision record.
* **Rounds.** The format has no round number. The dashboard counts one *step* per `family` of decisions, so pass
  `family="round-3", members=[child]` (all candidates of that round) to `rec.decide`. Without `family` the
  decisions are recorded and the step counts stay 0.
* **Proposing without a model.** The propose stage is recorded only by
  `rec.model_call(..., role="proposer")`. A loop that proposes by a random change or a rule has nothing to
  record there. Do not invent a model call; tell the user the stage is not in the log.

A loop with all three: `references/recording.md`, section "A whole loop".

More calls (model calls, an evaluator wrapper, reading facts back, families of candidates): read
`references/recording.md`. Training (SFT, LoRA, QLoRA), lm-eval results and agent tool calls: read
`references/training-and-tools.md`.

## After the change, prove it

```bash
vrsi verify ./vrsi-store                 # exit 0: chain, schema, sequence and checkpoints hold
vrsi compare ./vrsi-store --cand sha256:... --base sha256:... --metric acc
vrsi report ./vrsi-store --out report.html
vrsi serve ./vrsi-store --port 8765      # local dashboard on 127.0.0.1; first login admin / admin
```

* `vrsi compare` needs the full ids (`sha256:` and 64 hexadecimal digits) as `rec.artifact` returned them or as
  `vrsi cat ./vrsi-store --type artifact` prints them. The dashboard shows shortened ids; those are refused.
* `vrsi serve` does not return: it serves until it is stopped (Ctrl+C). Start it in the background or in a second
  terminal, or give the user the command to run. Never leave it running unasked. 8765 is the default port.

Run the loop once (a short run is enough), then `vrsi verify`. Report to the user what was recorded and what was
not. All commands: `references/commands.md`.

## What to tell the user plainly

* vRSI states facts: scores per split, items gained and lost, p-values. It does not say whether the model
  improved. Evidence levels E0 to E4 are an optional interpretation, off by default (`Recorder(interpret=True)`).
* What the loop does not report is not in the log. Name the stages you could not connect.
* A store holds pseudonymised data and a key. Erasure and the GDPR record: `vrsi gdpr --help`.
