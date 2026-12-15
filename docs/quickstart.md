# Quickstart

**English** · [简体中文](zh-CN/quickstart.md) · [日本語](ja/quickstart.md) · [한국어](ko/quickstart.md) · [Español](es/quickstart.md) · [Deutsch](de/quickstart.md) · [Français](fr/quickstart.md)

Five minutes, on any laptop. You need Python 3.8 or later and nothing else: no GPU, no local model, no API key.
vRSI never calls a model itself. Your loop calls the model, through an API or any other way, and hands the results
to vRSI.

Every command on this page was run with vRSI 0.1.0a4 on Linux with Python 3.13 on 2026-12-15.

## 1. Install

Pick one. The version is an alpha, so pip and uv must be told to accept a pre-release.

```bash
pip install --pre vrsi
uv pip install --prerelease=allow vrsi
```

Optional, for Node.js users: `npm install @vrsi/vrsi` gives a verifier and the same `vrsi` command (run it as
`npx vrsi ...`). Its `verify` runs in Node.js; the other commands are passed to the Python package, which must be
installed too.

Check the installation:

```bash
vrsi doctor
```

It prints the version, the platform and `ok` at the end.

## 2. Look at a simulated run

```bash
vrsi demo ./demo-store
vrsi verify ./demo-store
```

`demo` writes a simulated run of a prompt-improvement loop (synthetic data, marked as simulated). `verify` checks the
hash chain and prints `OK: 264 records in 1 segments, head ...`.

## 3. Open the dashboard

```bash
vrsi serve ./demo-store
```

Open the printed address (`http://127.0.0.1:PORT/`) in a browser on the same machine and log in with user name
`admin` and password `admin`. **Change both at once** under *Account* at the bottom of the page; the new password needs
at least 8 characters. The page and the terminal warn until you do. The dashboard listens on this machine only and changes no data. Stop it with Ctrl+C.

## 4. Write an offline report

```bash
vrsi report ./demo-store --out report.html
```

One HTML file that opens without a server and without a network.

## 5. Follow the same item across evaluations

```bash
vrsi items ./demo-store --metric acc
```

For every evaluation, in log order: the candidate, its mean, the decision, and how many items went up or down against
the evaluation before. Below that: the items grouped by their first and last result, for example "wrong first, right
last". `--metric` is required in this version; `acc` is the metric of the demo.

## 6. Record your own loop

Save as `loop.py` and run it. The two result lists stand for what your own evaluator returns.

```python
import vrsi

item_ids = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]
prompt_v1, prompt_v2 = "Answer briefly.", "Think step by step, then answer."
results_v1 = [True, False, False, True, False, True, False, False]   # one result per item, from YOUR evaluator
results_v2 = [True, True, False, True, True, True, False, True]

with vrsi.Recorder("./my-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                     # ids are stored as pseudonyms, never as text
    parent = rec.artifact(prompt_v1, kind="prompt")           # only the SHA-256 is stored, never the prompt
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)

    facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # n, scores, gained, lost, p, ci
    accept = facts["effect"] > 0                              # your loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

```bash
python loop.py
vrsi verify ./my-store
vrsi items ./my-store --metric acc
vrsi serve ./my-store
```

`items` reports two evaluations and "3 wrong first, right last".

If your loop calls a model through an API, add one line after each call, inside the `with` block. Only the provider,
the model name and the token counts are stored, never the messages:

```python
response = client.messages.create(...)                  # your own call, here with the Anthropic SDK
rec.model_call("anthropic", "your-model-name", response=response)

response = client.chat.completions.create(...)          # or with the OpenAI SDK
rec.model_call("openai", "your-model-name", response=response)
```

## 7. If your program runs several processes

**One store, one writer.** Only one `Recorder` at a time may have a store open for writing. vRSI enforces this with a
lock on the file `.lock` inside the store, because every record gets the next number of one gap-free sequence
(`seq`) and the hash of the record before it. Two writers would produce the same numbers twice.

**Which process records: the one that decides.** That is the control loop: the process that makes a candidate, collects
its results and accepts or rejects it. Workers, evaluation subprocesses and model servers do not open the store. They
return their results (one result per item, token counts) to the control process, and the control process records them
with `rec.eval(...)` and `rec.model_call(...)`. Threads inside the control process may share its one `Recorder`.

```python
from concurrent.futures import ProcessPoolExecutor
import vrsi

ITEMS = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]

def score(job):                       # runs in a worker process: no vRSI here
    prompt, item = job
    return my_evaluator(prompt, item)  # YOUR evaluator, returns True or False

def evaluate(pool, prompt):
    return list(pool.map(score, [(prompt, item) for item in ITEMS]))

if __name__ == "__main__":            # the control process: the only one that records
    with ProcessPoolExecutor() as pool, \
         vrsi.Recorder("./my-store", run="exp-1",
                       metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
        dev = rec.item_index("dev", ITEMS)
        base = rec.artifact("Answer briefly.", kind="prompt")
        rec.eval(base, dev, evaluate(pool, "Answer briefly."), metric="acc", seed=1)
        # ... new candidates, rec.eval(...), rec.decide(...) as in section 6
```

**A second writer is refused, never merged.** A second `Recorder` on the same store, in another process or in the same
one, fails at once with

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` is a subclass of `vrsi.StoreError`. Nothing is written. The lock is released when the first `Recorder` is
closed or when its process ends, also after a crash; then the store can be opened again and the new records continue
the same sequence. Reading is not writing: `vrsi serve`, `verify`, `report`, `items`, `metrics` and
`vrsi-center uplink` read a store while the loop is still writing into it.

**A `Recorder` writes only in the process that opened it.** On Linux, `multiprocessing` starts workers with `fork` by
default, and a forked child inherits the parent's open `Recorder` together with its lock. A write from the child through
that copy is refused, because the two processes would otherwise write the same sequence numbers and break the hash
chain:

```
vrsi.core.store.StoreLocked: this store writer belongs to process 4101; process 4117 cannot write through it. ...
```

As with any record that cannot be written, the `Recorder` counts it in `rec.errors`, logs it and lets the loop go on;
with `strict=True` the error is raised. Nothing reaches the store, and closing the copy in the child leaves the
parent's lock and records as they are. Record in the control process, as in the example above.

**Several independent loops: one store each.** Two experiments, or one loop per GPU, each get their own directory:
`vrsi.Recorder("./store-a", ...)` and `vrsi.Recorder("./store-b", ...)`. To watch them on one page, start one
`vrsi-center uplink` per store and a centre node ([guide](center.md)); the centre shows the numbers of every store side
by side.

Several processes writing into one store is not supported in this version.

## What this version does not do

* Robots, embodied vision-language-action models and edge devices: reserved interfaces only, nothing implemented.
* Open-ended loops without a fixed evaluation can be recorded, but the dashboard has no view made for them.
* The dashboard keeps the whole store in memory, about 35 KB per candidate.
* vRSI never judges and never decides for your loop.

The full list is in the [README](../README.md#what-vrsi-can-and-cannot-do).

## Next

[Installation in detail](installation.md) · [Training and tool calls](adapters.md) · [Templates](templates.md) ·
[Skills for coding assistants](coding-tools.md) · [Debugging](debugging.md) · [Security](security.md) ·
[Product card](spec-card.md) · [FAQ](faq.md)
