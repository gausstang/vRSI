# Product card

**English** · [简体中文](zh-CN/spec-card.md) · [日本語](ja/spec-card.md) · [한국어](ko/spec-card.md) · [Español](es/spec-card.md) · [Deutsch](de/spec-card.md) · [Français](fr/spec-card.md)

**vRSI 0.1.0a6** (alpha, released 2026-12-23) · card of 2026-12-29 · updated with every change
([engineering.md](engineering.md), R14) · what changed: [CHANGELOG](../CHANGELOG.md)

"Measured" below means: `python tools/audit/footprint.py` on one cloud machine (4 virtual cores Intel Xeon 2.30 GHz,
16 GB, Ubuntu 24.04, Python 3.13.18, local disk). Other machines give other numbers; run the script on yours.

## 1. Systems and processors

| | state |
|---|---|
| Linux x86-64, CPython 3.8 to 3.14 | **tested**: whole test suite on 2026-12-10 (3.13 with every change) |
| CPython 3.15 (pre-release) | core tested on 2026-12-10; encryption **not** (its tests are skipped there: `cryptography` does not load on 3.15) |
| Linux ARM64, macOS (Apple silicon), Windows, Alpine (musl) | **tested**: whole test suite in the hosted test run of 2026-12-10 |
| Windows 11 (one PC) | installed and `vrsi skill install` used on 2026-12-09; test suite not run |
| 32-bit ARM, RISC-V, other processors, PyPy | **not tested**. No compiled code in `vrsi`, so nothing is known to prevent it |
| Edge and robot devices | not tested; reserved interfaces only |

## 2. Minimum configuration

| | |
|---|---|
| Python | CPython 3.8 or later |
| Required packages | none (standard library only) |
| Optional | `cryptography` (encryption at rest), `pyarrow` (Parquet export), `pyyaml` (reading a PenguinHarness scoreboard), `vrsi-center` (centre node), Node.js 18 (npm reader) |
| Processor | no minimum stated; one core is enough for the numbers in section 5 |
| Memory | about 25 MiB for a recording process (section 4); the dashboard needs more as the store grows |
| Disk | 1.4 MB installed, plus the store (section 6) |
| Network, GPU | not needed |

## 3. Security

| | |
|---|---|
| Network | `vrsi` connects to no other machine and has no telemetry; the dashboard listens on `127.0.0.1` / `::1` only |
| Dashboard | login required (password stored as salted scrypt hash); shows data, changes none; initial login `admin` / `admin` **until you change it** |
| Integrity | hash-chained log; `vrsi verify` finds every edit, deletion, insertion and reordering of log lines |
| Personal data (GDPR) | no raw content by default (hashes and pseudonyms); erasure and retention commands; machine and user names kept in an erasable local file, not in the log |
| Encryption at rest | optional, off by default (AES-256-GCM or ChaCha20-Poly1305) |
| Zero-trust strict mode | optional, off by default |
| Log | one format for the whole package: the commands write it to standard error (UTC time, level, logger, message; `VRSI_LOG_FORMAT=json` for one JSON object per line); no payloads, prompts, keys, passwords or client addresses ([debugging.md](debugging.md), "The log") |
| Crash dumps | optional, off by default; one local JSON file per unexpected error, owner-only, without host name, user name, paths, log records or secrets; the newest 20 are kept; never sent ([debugging.md](debugging.md), section 8) |
| Centre node (`vrsi-center`) | separate package; TLS 1.3 with pinned certificates; receives the metrics table only, never the raw log |
| Audit | security audit of 2026-12-08: all findings fixed except two, which stay open: the default login (decision of the project owner) and build actions pinned by tag, not by hash |
| Known limits | the origin of a package can be checked only with the signed manifest of its release, which is not inside the package (attached to the release on GitHub); outside strict mode a rewrite of the whole store is not detected; the manifest `vrsi.json` is outside the hash chain |

Details: [security.md](security.md), [gdpr.md](gdpr.md), [verify-package.md](verify-package.md).

## 4. Memory (measured)

One candidate = one artifact + one evaluation of 200 true/false items + one decision = 4 records.

| | 1,000 candidates | 10,000 | 100,000 |
|---|---|---|---|
| `import vrsi` | 17 MiB (the Python interpreter alone: 11 MiB) | same | same |
| Recording process, peak | 25 MiB | 68 MiB | 507 MiB |
| `vrsi verify`, peak | 23 MiB | 68 MiB | 200 MiB |
| Dashboard with the summary loaded, peak | 62 MiB | 380 MiB | 3,572 MiB |

Memory grows with the run: about 5 KB per candidate in the recording process and about 35 KB per candidate in the
dashboard, which keeps every record in memory. A dashboard for runs beyond some ten thousand candidates needs a
machine sized for it. Each login check takes about 32 MiB for a moment (scrypt); at most two run at once.

**Limit of this alpha.** The dashboard holds the whole store in memory and does not load details on demand: plan
about 35 KB per candidate, which is about 3.5 GB at 100,000 candidates. Recording and `vrsi verify` are not affected.

## 5. Processor (measured)

| | 1,000 candidates | 10,000 | 100,000 |
|---|---|---|---|
| Recording, per candidate | 0.4 ms | 0.4 ms | 0.4 ms |
| `vrsi verify` | 0.2 s | 2 s | 20 s |
| Dashboard, first summary | 0.5 s | 4 s | 50 s |
| Dashboard left idle for 30 s | under 0.01 s | 0.02 s | 0.15 s |

Recording runs inside the process of the loop, on one core, with no thread of its own unless `background=True` is
asked for. `import vrsi` takes about 30 ms.

## 6. Storage (measured)

| | |
|---|---|
| Installed `vrsi` | 1.48 MB, 120 files (wheel: 0.50 MB) |
| Installed `vrsi-center` | 0.07 MB, 23 files |
| Store | 2.2 KB per candidate as defined in section 4 (about 0.55 KB per record): 2.2 MB, 22 MB and 221 MB for the three sizes |
| Growth | append-only JSON lines in segments of 64 MB; not compressed; nothing is deleted unless you run the erasure or retention commands |

## 7. Not measured

Memory and processor use of `vrsi-center`, of encryption and of the exports; any machine other than the one above;
Windows, macOS and ARM numbers; real loops with model calls (the measured loop records prepared results).

## 8. Scope: what it does and what it does not

| | state in this version |
|---|---|
| Loops with a bounded evaluation (a fixed set of items, a score) | **supported**; the dashboard, the item view and the comparisons are built for this |
| Models called through an API; text and vision-language models evaluated on items | **supported**; vRSI calls no model itself and needs no GPU, no local model and no API key |
| Training (full fine-tuning, LoRA, QLoRA) and tool calls | **supported**, recorded live or imported; a tool call can say whether the model asked for it or a program the model wrote made it (programmatic tool calling), and which code run that was |
| Kernel optimisation (correctness and latency of each kernel version per test shape) | **supported** through the template `kernel-opt` ([guide](kernel-optimisation.md)); vRSI does not compile, run or time a kernel and needs no GPU library |
| Experiment logs of autoresearch loops (`results.tsv` of karpathy/autoresearch, `.auto/log.jsonl` of pi-autoresearch) | **imported after the fact** ([guide](adapters.md), section 4): `results.tsv` run on the file of a real session (karpathy/autoresearch at commit `228791fb`, opencode 2.6.7, 2026-12-22); `.auto/log.jsonl` experimental, not yet run on a log pi-autoresearch wrote; the log holds no code, so artifact ids are hashes of commit ids or run numbers |
| A running GEPA search | **recorded live** through GEPA's `callbacks` ([guide](adapters.md), section 5); run against GEPA 0.1.4 on a toy task without a language model, not yet with a language model or inside DSPy |
| Evaluations in a PenguinHarness `scoreboard.yaml` | **imported after the fact, experimental** ([guide](adapters.md), section 6): the score of every run per case, no stored average; tested with the example scoreboard shipped in `@penguinharness/rsi-workbench` 0.2.0, not yet run on a scoreboard a real evaluation wrote; no decisions (the file holds none) |
| Programs of an OpenEvolve checkpoint (and its evolution trace) and of a ShinkaEvolve `programs.sqlite` | **imported after the fact** ([guide](adapters.md), section 7): code hashes, lineage, one number per program and metric, the framework's best program; run against OpenEvolve 0.4.1 and ShinkaEvolve 0.0.8 on a toy task with a stand-in for the language model, not yet with a real language model or task. **Also followed while the search runs** (`vrsi watch`, a separate process that reads the same files and changes nothing in the search): run next to a live OpenEvolve 0.4.1 search on the toy task; ShinkaEvolve only in tests |
| Per-sample validation files of a verl training (`validation_data_dir`) | **imported after the fact** ([guide](adapters.md), section 8): each sample over the training steps, no curves; run on the files of a verl 0.11.0.dev training (commit `531dd74a`, 2026-12-22) in which verl scored every sample 0, and checked for the pairing of score and sample on the same files scored again with verl's own scorer |
| Open-ended loops (no fixed evaluation; driven by novelty or an archive) | can be recorded; **no dashboard view** for novelty, archive coverage or behavioural diversity |
| Robots, embodied vision-language-action models, edge devices | **reserved interfaces only**, nothing implemented: no adapter; action trajectories, sensor data and real-robot episodes are not recorded |
| Ready-made adapter for OpenAI or Anthropic SDK calls | none; one line `rec.model_call(...)` after each call |
| Judging, deciding for the loop, controlling it | never, by design |

First steps: [quickstart](quickstart.md).
