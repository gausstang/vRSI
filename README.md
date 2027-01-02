# vRSI — Visible and Verifiable Recursive Self-Improvement

**A local, zero-dependency, tamper-evident and visual data flow for self-improving AI loops.**

**English** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Deutsch](README.de.md) · [Français](README.fr.md)

[Quickstart](docs/quickstart.md) · [Install](docs/installation.md) · [Data format](docs/data-format.md) · [Training & tool calls](docs/adapters.md) ·
[Adapter SDK](docs/adapter-sdk.md) ·
[Coding assistants](docs/coding-tools.md) ·
[Templates](docs/templates.md) · [Kernel optimisation](docs/kernel-optimisation.md) ·
[Centre node](docs/center.md) ·
[Debugging](docs/debugging.md) · [Security & zero trust](docs/security.md) · [GDPR](docs/gdpr.md) ·
[Test environment](docs/test-environment.md) ·
[Verify a package](docs/verify-package.md) · [Engineering](docs/engineering.md) ·
[Product card](docs/spec-card.md) · [FAQ](docs/faq.md)

> Status: **0.1.0a7 (alpha)**. The data format `vrsi/0.1` is a draft; minor versions only add optional fields.
>
> Release key fingerprint: `4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a` ([how to check a package](docs/verify-package.md)).

**Contents:** [Description](#description) · [What vRSI can and cannot do](#what-vrsi-can-and-cannot-do) ·
[Requirements](#requirements) · [Install](#install) · [Usage instructions](#usage-instructions) ·
[Code information](#code-information) · [Dataset information](#dataset-information) · [Methodology](#methodology) ·
[Evidence levels](#evidence-levels) · [CLI](#cli) · [Development](#development) · [Citation](#citation) ·
[License and contributing](#license-and-contributing)

## Description

A recursive self-improvement (RSI) loop proposes a candidate (a prompt, memory, skill, config, adapter...), evaluates it
item by item, and accepts or rejects it. vRSI records that loop as an append-only, hash-chained log and answers two questions
every loop gets wrong sooner or later:

1. **What exactly happened?** Every evaluation is kept item by item, so each decision is shown with the facts behind it:
   scores on every split side by side, items gained and lost, p-values. vRSI records and reports these facts faithfully; it
   does not judge whether the model improved. Evidence levels E0 to E4 are an optional, clearly labelled interpretation
   and are off by default.
2. **Can the loop reuse its own history without fooling itself?** An opt-in reuse mode serves pull-only, snapshot-bound
   queries (eval cache, uncertainty-aware parent selection, fixed/broken items, regression guard) under split-specific
   leakage rules, with the holdout available only through a budgeted pass/fail gate.

## What vRSI can and cannot do

Stated for 0.1.0a7. The same table is on the [product card](docs/spec-card.md), section 8.

**It can, today**

* Record a self-improvement loop of any length as a verifiable log: candidates with their lineage, evaluations item
  by item, decisions, model calls (token counts only), training runs and tool calls. The format sets no number of
  rounds and no end point.
* Work with any model you call through an API (OpenAI, Anthropic, a local server, anything else). vRSI never calls a
  model itself and needs no GPU, no local model and no API key: your loop makes the calls and hands over the results.
* Show the loop: a local dashboard and an offline HTML report with scores on every split, the same item across
  evaluations (wrong first, right later), a state machine of the run, and every number traceable to its log lines.
* Record text models and vision-language models alike, when they are evaluated on a set of items and the loop then
  changes a prompt, a memory, a skill, a configuration or the weights.
* Record training (full fine-tuning, LoRA, QLoRA) and import finished training directories, logs of numbers per step
  and lm-evaluation-harness results ([guide](docs/adapters.md)).
* Record a running GEPA search through its callbacks, and import the experiment log of an autoresearch loop
  ([guide](docs/adapters.md), sections 4 and 5).
* Record kernel optimisation: each kernel version with its correctness and latency per test shape, through the
  template `kernel-opt` ([guide](docs/kernel-optimisation.md)). vRSI does not compile, run or time a kernel.
* Check a store (`vrsi verify`), export it (JSON lines, CSV, SQLite, Parquet, Grafana), and send metrics only to a
  centre node with the separate package `vrsi-center`.

**It fits best**

Loops with a bounded evaluation: a fixed set of items and a score. The dashboard, the item view and the comparisons
are built around "evaluate on a fixed item set".

**It cannot, today**

| | state |
|---|---|
| Robots, embodied vision-language-action models, edge devices | **Reserved interfaces only, nothing implemented.** Such a model can be written down as kind `other` with your own namespaced `x` fields, but there is no adapter for it, and action trajectories, sensor data and real-robot episodes are not recorded |
| Open-ended loops (no fixed evaluation; driven by novelty or an archive) | The process can be recorded, but the dashboard has **no view** for novelty, archive coverage or behavioural diversity |
| Ready-made adapter for OpenAI or Anthropic SDK calls | None: you add one line, `rec.model_call(...)`, after each call |
| Very large runs in the dashboard | The dashboard holds the whole store in memory, about 35 KB per candidate (about 3.5 GB at 100,000 candidates). Recording and `vrsi verify` are not affected |
| Judging, deciding, controlling | Never. vRSI does not judge whether the model improved, does not accept or reject for your loop, and the dashboard has no control buttons. This is by design and will stay |
| Hosted service, telemetry | None. vRSI is not a hosted service, not an agent framework and not an optimiser |

vRSI is not legal advice: you remain the controller of your data.

## Principles

* **Local by default.** No telemetry, no update checks. The store dashboard binds to `127.0.0.1` / `::1` only. Nothing
  is sent anywhere unless you install the separate package `vrsi-center` and start `vrsi-center uplink`, which sends
  numbers only to the centre node you name.
* **Non-intrusive.** Observe mode (default) never feeds anything back into the loop; the evaluator wrapper returns exactly
  what your evaluator returned; recording failures can be made non-fatal.
* **Data minimisation by default.** Raw text is never logged. Item ids are HMAC pseudonyms by default. Optional payload store
  with per-subject keys and crypto-shredding for erasure. A generated GDPR Art. 30 record.
* **Verifiable.** RFC 8785 canonical JSON lines, SHA-256 chain across segments, checkpoints, a JSON Schema, and a
  conformance suite that the Python and the JavaScript implementations both pass byte-for-byte.
* **Portable.** Pure Python standard library, Python 3.8 to 3.15 (CPython; PyPy should work but is not yet tested), x86-64 and ARM64 (Raspberry Pi, RK3588,
  Jetson), Linux, macOS and Windows. Optional extras: `crypto` (encryption), `parquet` (Spark/Hive export).
* **Zero trust, when you want it.** A strict mode (off by default, so debugging stays easy) re-verifies on every read,
  anchors history with a key kept outside the store, enforces least privilege and fails closed.

## Requirements

| | |
|---|---|
| Python | CPython 3.8 to 3.15. PyPy should work but is not tested |
| Required Python packages | **none**: the core uses the standard library only |
| Optional Python packages | `cryptography>=49` (`>=47` on Python 3.8) for encryption at rest, extra `crypto`; `pyarrow>=14.0.1` for Parquet export, extra `parquet`; `pyyaml>=6.0.1` for reading a PenguinHarness scoreboard, extra `yaml`; the separate package `vrsi-center` for the centre node |
| Node.js (optional) | 18 or later, only for the npm package `@vrsi/vrsi` (a second, independent verifier); it has no dependencies |
| Operating system | Linux, macOS, Windows; x86-64 and ARM64 |
| Hardware | no GPU, no network, no model and no API key; one CPU core and about 25 MiB of memory for a recording process; 1.4 MB on disk plus the store (measured numbers: [product card](docs/spec-card.md)) |
| Development | `pip install -e ".[dev]"` adds pytest, pytest-cov, ruff, mypy, build, twine, bandit and pip-audit |

## Install

```bash
pip install --pre vrsi                    # core: no dependencies (--pre because the version is an alpha)
uv pip install --prerelease=allow vrsi    # the same with uv
pip install --pre "vrsi[crypto]"          # + optional at-rest encryption (cryptography)
pip install --pre "vrsi[parquet]"         # + Parquet export (pyarrow)
pip install --pre "vrsi[yaml]"            # + reading YAML files such as a PenguinHarness scoreboard (PyYAML)
npm install @vrsi/vrsi                    # Node.js verifier + CLI front-end (forwards to Python)
```

First steps in five minutes: [docs/quickstart.md](docs/quickstart.md).
Details, offline installs and edge devices: [docs/installation.md](docs/installation.md).

## Usage instructions

A longer walk-through, including several processes writing to one store, is in [docs/quickstart.md](docs/quickstart.md).

### 1. Try it without a GPU, a model or an API key

```bash
vrsi demo ./demo-store          # a simulated RSI run (synthetic data, labelled simulated=true)
vrsi verify ./demo-store        # check chain, schema, sequence, checkpoints
vrsi serve ./demo-store         # local read-only dashboard; open the printed URL and log in (new: admin / admin)
vrsi report ./demo-store --out report.html   # self-contained offline HTML report
vrsi report ./demo-store --aggregate-only --out overview.html   # cross-run counts only, no hashes
# dashboard, report and command line speak en, zh-CN, ja, ko, es, de, fr: switch in the page, or set --lang / VRSI_LANG
```

### 2. Use it in your loop

```python
import vrsi

with vrsi.Recorder("./vrsi-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                 # ids are pseudonymised (HMAC) by default
    parent = rec.artifact(prompt_v1, kind="prompt")       # only the SHA-256 is stored, never the text
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)   # list[bool] -> bitset; ints -> counts; floats -> scores

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)
    rec.model_call("openai", "gpt-x", response=api_response)  # token usage only, never messages

    dev_facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # per split: n, scores, gained, lost, p, ci
    accept = dev_facts["effect"] > 0 and dev_facts["p"] < 0.05           # the loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

### 3. Wrap an existing evaluator without changing its behaviour

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

### 4. Reuse mode (opt-in, per feature)

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

### 5. Load the recorded data

A store is a directory of plain JSON-lines files (`log/NNNNNN.jsonl`, one record per line) and can be read with any
JSON reader. To read it with checks, or to hand it to other tools:

```bash
vrsi verify ./vrsi-store --json                        # integrity check first (exit code 1 on failure)
vrsi cat ./vrsi-store --type eval                      # the records of one type
vrsi export ./vrsi-store --format csv --out ./export   # also jsonl, sqlite, parquet, grafana; with SQL table definitions
vrsi metrics ./vrsi-store --out metrics.csv            # numbers only, one table
```

```python
import csv, glob                                       # any tool that reads CSV works the same way
for path in sorted(glob.glob("export/eval-*.csv")):    # one file per record type and range of sequence numbers
    with open(path, newline="", encoding="utf-8-sig") as f:
        evals = list(csv.DictReader(f))
```

The fields of every record type are specified in [docs/data-format.md](docs/data-format.md) and in the JSON Schema
[schema/vrsi-0.1.schema.json](schema/vrsi-0.1.schema.json).

### 6. Import what a framework already wrote

Finished training directories, lm-evaluation-harness samples, autoresearch logs, PenguinHarness scoreboards,
OpenEvolve checkpoints, ShinkaEvolve databases and verl validation files are read with the `vrsi import-*` commands in
the [CLI](#cli) table ([guide](docs/adapters.md)).

## Evidence levels

Evidence levels are **vRSI's interpretation** of the recorded facts, not part of them, and they are **off by default**: the
log, the dashboard and the report then hold facts only (verdicts, scores per split, items gained and lost, p-values).
Turn them on with `Recorder(..., interpret=True)` (stores the level with each decision), the dashboard switch
"Show vRSI's interpretation", `vrsi serve --interpretation` / `vrsi report --interpretation`, or `vrsi evidence`.
Wherever a level is shown it is labelled as vRSI's interpretation.

| level | meaning |
|---|---|
| E0 | the candidate has an evaluation (point estimate only) |
| E1 | positive paired gain on a non-holdout split; the split with the most items decides, so a minibatch gain that a larger set contradicts stays at E0 |
| E2 | dev gain is significant: exact sign test (binary) or paired t (continuous), p < α and CI above 0 (adjusted p when a family of candidates is declared). For a metric declared `exact`, a positive gain is enough |
| E3 | ≥ 2 dev replicates with distinct seeds, each positive, merged result significant |
| E4 | significant on the holdout, within the declared holdout budget |

Each evidence result lists **why the next level is not reached**, so the dashboard can tell you exactly what to run next.

## CLI

| command | purpose |
|---|---|
| `vrsi init STORE [--encrypt]` | create a store |
| `vrsi verify STORE [--json]` | verify chain, canonical form, schema, sequence, segments, checkpoints (exit 1 on failure) |
| `vrsi cat STORE [--type T] [--since N] [--until N]` | print records |
| `vrsi items STORE --metric M` | the same item across evaluations: its recorded result in each, in log order |
| `vrsi compare STORE --cand H --base H --metric M` | recorded facts of a candidate versus a base, every split side by side |
| `vrsi evidence STORE --cand H --base H --metric M` | the same facts plus vRSI's interpretation (evidence level) |
| `vrsi export STORE --format jsonl\|csv\|sqlite\|parquet\|grafana --out DIR [--incremental]` | files for MySQL, Postgres, Hive/Spark, Grafana |
| `vrsi serve STORE` / `vrsi report STORE` | local dashboard / offline HTML report |
| `vrsi import-adapter STORE DIR --run R [--quant-bits 4]` | import a PEFT adapter directory (LoRA, QLoRA): settings, loss curve, weight file hash |
| `vrsi import-train STORE DIR --run R [--base-model NAME]` | import the output directory of a full fine-tuning: loss curve, weight file hash |
| `vrsi import-scalars STORE FILE --run R [--step COLUMN] [--train ID]` | import a training log of numbers per step from a JSONL or CSV file |
| `vrsi import-lm-eval STORE FILE --run R --artifact ID --split SPLIT` | import per-document results from an lm-evaluation-harness samples file |
| `vrsi import-autoresearch STORE FILE --run R [--descriptions]` | import the experiment log of an autoresearch loop (`results.tsv` or `.auto/log.jsonl`): experiments, measurements, keep or discard ([guide](docs/adapters.md)) |
| `vrsi import-penguin STORE scoreboard.yaml --run R` | import the evaluations of a PenguinHarness scoreboard: the score of every run per case, no stored average; needs `vrsi[yaml]` ([guide](docs/adapters.md)) |
| `vrsi import-openevolve STORE CHECKPOINT --run R [--trace FILE]` | import the programs of an OpenEvolve checkpoint: code hashes, lineage, one score per program; the trace adds programs the checkpoint lost ([guide](docs/adapters.md)) |
| `vrsi import-shinka STORE programs.sqlite --run R` | import the programs of a ShinkaEvolve database: code hashes, lineage, score and correctness per program ([guide](docs/adapters.md)) |
| `vrsi watch STORE openevolve\|shinka PATH --run R` | follow the files of a running OpenEvolve or ShinkaEvolve search from a separate process and record what is new; the search is not changed ([guide](docs/adapters.md)) |
| `vrsi import-verl STORE DIR --run R` | import the per-sample validation files of a verl training (`<step>.jsonl`): each sample over the training steps ([guide](docs/adapters.md)) |
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | start a new adapter: an adapter class and its contract test ([guide](docs/adapter-sdk.md)) |
| `vrsi adapter list` | list adapters registered by installed packages |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | list, inspect, copy, import, export and use templates: one CSV file per kind of RSI loop ([guide](docs/templates.md)) |
| `vrsi skill list\|install\|plugin\|navigator` | write `navigator.md`, the one file that tells any coding assistant how to use vRSI, or put the vRSI skills for coding assistants (recording a loop, writing an adapter) where Codex, Claude Code, WorkBuddy, opencode, VS Code, Trae, Antigravity or Gemini CLI reads them, or write them as a plugin ([guide](docs/coding-tools.md)) |
| `vrsi metrics STORE [--out FILE]` | the store's metrics as one CSV table: numbers only, nothing of a record's content |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | centre node for many sub-nodes, the sender on a sub-node, and a key with certificate for the link between them ([guide](docs/center.md)) |
| `vrsi hook claude-code STORE --settings` | record Claude Code tool calls through its hooks ([guide](docs/adapters.md)) |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | GDPR tooling |
| `vrsi zerotrust status\|harden [STORE]` | zero-trust status and hardening |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | schema, SQL DDL, environment check, simulated run |
| `vrsi crash-report list` / `show` / `delete` | read and delete local crash dumps (off by default; turn on with `VRSI_CRASH_DUMP=1`, nothing is sent) |

`python -m vrsi ...` works everywhere `vrsi` does. Global flags: `--zero-trust`, `--require-encryption`, `--crash-dump`.

## Code information

vRSI is written in Python (standard library only) with a second verifier in JavaScript. Source layout:

| path | content |
|---|---|
| `src/vrsi/core/` | the recorder (`recorder.py`), the append-only hash-chained store (`store.py`), RFC 8785 canonical JSON (`canonical.py`), hashes, pseudonyms and UUIDv7 ids (`ids.py`), item bitsets (`bitset.py`), paired statistics (`stats.py`), recorded facts per split (`facts.py`), schema checks (`schema.py`), GDPR tooling (`gdpr.py`), optional payload store (`payload.py`) |
| `src/vrsi/cli/` | the `vrsi` command line |
| `src/vrsi/dashboard/` | the local dashboard server, the process diagram and its state machine, the offline report; web files in `static/` |
| `src/vrsi/adapters/`, `src/vrsi/hooks/`, `src/vrsi/sdk/` | importers and live adapters for training tools and RSI frameworks, the Claude Code hook, the adapter SDK and its contract test |
| `src/vrsi/exporters/`, `src/vrsi/metrics/` | export to JSON lines, CSV, SQLite, Parquet and Grafana; the metrics table |
| `src/vrsi/interpret/`, `src/vrsi/reuse/` | optional evidence levels and the opt-in reuse mode, both outside the core |
| `src/vrsi/security/` | login, zero-trust mode, optional encryption |
| `src/vrsi/templates/`, `src/vrsi/icons/`, `src/vrsi/skill/`, `src/vrsi/locale/` | templates per kind of RSI loop (one CSV file each), icons, skills for coding assistants, messages in 7 languages |
| `packages/vrsi-center/` | separate package: centre node, metrics uplink, certificates for the TLS 1.3 link |
| `npm/` | Node.js package `@vrsi/vrsi`: reader and verifier, CLI front-end |
| `schema/`, `conformance/` | JSON Schema of the format; conformance suite that both implementations must pass |
| `examples/` | runnable loops: `live_selftrain` (CPU), `live_llm` (a local model server), `kernel_opt` |
| `tests/` | pytest suite; `tests/adapters/data/` holds the files of real tools used as test data |
| `tools/` | change audit, robustness and footprint audit, release manifest and signature, package check, replay of paper 1.0 |
| `audit/` | one reviewed change record per change, and the baseline of all audited files |

## Dataset information

vRSI is software, not a dataset. It ships no training or evaluation data and collects none. The data it handles is
the record that your own loop writes into a local store. The repository contains these data files:

| data | where | what it is |
|---|---|---|
| Simulated run | made by `vrsi demo STORE` | a synthetic RSI run (264 records), every record labelled `simulated=true`; for trying vRSI only |
| Conformance suite | `conformance/` | one valid store (31 records in 2 segments, its final chain head and record types in `valid/basic.expected.json`), six stores that must fail verification (edited field, deleted line, swapped lines, non-canonical line, torn tail, truncated checkpoint) and canonicalisation and bitset test vectors; generated by `scripts/make_conformance.py` |
| Test data from real tools | `tests/adapters/data/` | files written by real tools (transformers, lm-evaluation-harness, autoresearch, verl, OpenEvolve, ShinkaEvolve, PenguinHarness) or built by hand in their form; the origin, version and licence of every file are in its [README](tests/adapters/data/README.md) |

What a store holds about your run: SHA-256 hashes of candidates (never their text), item ids as HMAC pseudonyms (by
default), the result per item of every evaluation, decisions, token counts of model calls, numbers of training runs
and tool-call metadata. Raw text is never written to the log. Host name, user name and directories go to an erasable
local context file outside the log. Format: [docs/data-format.md](docs/data-format.md); data protection:
[docs/gdpr.md](docs/gdpr.md).

The results of the tests reported in the vRSI paper are archived separately on Zenodo:
[doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## Methodology

vRSI records and reports; it does not decide. What happens to the data, in order:

1. **Recording.** The loop calls the `Recorder` (or an adapter calls it). A candidate is stored as the SHA-256 of its
   content with its parents and the operation that made it. An evaluation is stored item by item, aligned with a
   declared item index: booleans as a bitset, integers as counts, floats as scores. Item ids are replaced by HMAC
   pseudonyms with a key kept in the store's `keys/` directory.
2. **Encoding.** Every record is one line of canonical JSON (RFC 8785, numbers as in RFC 7493) with a UUIDv7 id, a
   sequence number and `prev`, the SHA-256 of the previous line. Lines are appended to segment files, and each segment
   is closed by a checkpoint record. Writes are locked to one writer per store.
3. **Verification.** `vrsi verify` reads every line and checks, in order: valid JSON, canonical bytes, `prev` equals
   the hash of the previous line, sequence numbers, schema, segment structure and checkpoints. Any edited, deleted,
   inserted or reordered line, or a torn tail, is reported. The Python and the JavaScript verifiers are written
   separately and both pass the conformance suite byte for byte.
4. **Facts.** For a candidate and its base on the same items, vRSI pairs the results item by item and reports, per
   split: the number of items, both scores, the items gained and lost, the mean difference with its 95 % interval,
   and a one-sided p-value: the exact sign (McNemar) test on discordant pairs for binary metrics, the paired t-test
   for continuous ones. When the loop declares a family of candidates, the Benjamini-Hochberg adjusted p is shown as
   well. The statistics are stored in mergeable form (counts and sums), so results of several runs can be combined.
5. **Display and export.** The dashboard, the offline report, `vrsi items` and the exports are computed from the log
   only; every number links back to the log lines it came from. The evidence levels are an optional reading of
   these facts and are labelled as vRSI's interpretation.

The loop's own decision rule stays in the loop: vRSI records the decision it made, never makes one.

## How vRSI is engineered

vRSI keeps records that others must be able to check, so its own engineering is checkable too. Each requirement in
the [engineering handbook](docs/engineering.md) names the test or tool that enforces it, and a test fails if a
requirement loses its check.

* **Every change is audited.** A change can be recorded only when the tests, lint, strict type checks and a
  security scan pass, and it is then reviewed by someone other than its author. CI and the pre-push hook refuse any
  file that no change record accounts for ([`audit/`](audit/), `tools/change_audit/`).
* **Every change updates the product card and the release notes**, or its record says why it leaves them as they
  are ([spec-card.md](docs/spec-card.md), [CHANGELOG.md](CHANGELOG.md)).
* **One output rule.** A command prints its result on standard output and its errors on standard error; everything
  else goes through Python `logging` in one format, as text or JSON. Lint rules block stray `print` calls.
* **The format cannot drift.** CI regenerates the JSON Schema and the conformance suite of valid and tampered logs
  and fails on any difference.
* **Tested as users install it.** The tests run against the built wheel on Python 3.8 to 3.14 on Linux (x86-64 and
  ARM64), macOS and Windows, on Alpine (musl), and the JavaScript tests on Node 18 to 22.
* **The core stays small and local.** No third-party dependency and no code that reaches another machine in the
  core; a layout test enforces which package may import what.
* **Verifiable releases.** Each release comes with a signed manifest; one script that needs only the standard
  library checks that a package is complete, unchanged and from the maintainers
  ([verify-package.md](docs/verify-package.md)).
* **Ready for coding assistants.** Skills for the usual coding tools say how to use vRSI and how to write an adapter
  ([coding-tools.md](docs/coding-tools.md)).

## Development

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [docs/test-environment.md](docs/test-environment.md).

## Citation

If you use vRSI in research, please cite the software archive. Citation metadata is in [CITATION.cff](CITATION.cff)
(GitHub shows it under "Cite this repository").

```bibtex
@software{vrsi,
  author    = {{vRSI contributors}},
  title     = {{vRSI: Visible and Verifiable Recursive Self-Improvement}},
  version   = {0.1.0a4},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25225469},
  url       = {https://github.com/gausstang/vRSI}
}
```

Test results reported with the software: [doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## License and contributing

vRSI is licensed under the Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Contributions are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains the development set-up, the checks a change
must pass (tests, ruff, mypy, bandit) and the change record every change needs ([docs/engineering.md](docs/engineering.md)).
Report bugs and ask for features through the [issue tracker](https://github.com/gausstang/vRSI/issues); report
security problems privately as described in [SECURITY.md](SECURITY.md).
