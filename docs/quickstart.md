# Quickstart

**English** · [简体中文](zh-CN/quickstart.md)

Five minutes, on any laptop. You need Python 3.8 or later and nothing else: no GPU, no local model, no API key.
vRSI never calls a model itself. Your loop calls the model, through an API or any other way, and hands the results
to vRSI.

Every command on this page was run with vRSI 0.1.0a2 on Linux with Python 3.13 on 2026-12-10.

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

## What this version does not do

* Robots, embodied vision-language-action models and edge devices: reserved interfaces only, nothing implemented.
* Open-ended loops without a fixed evaluation can be recorded, but the dashboard has no view made for them.
* The dashboard keeps the whole store in memory, about 35 KB per candidate.
* vRSI never judges and never decides for your loop.

The full list is in the [README](../README.md#what-vrsi-can-and-cannot-do).

## Next

[Installation in detail](installation.md) · [Training and tool calls](adapters.md) · [Templates](templates.md) ·
[Skills for coding assistants](coding-tools.md) · [Debugging](debugging.md) · [Security](security.md) ·
[Product card](spec-card.md)
