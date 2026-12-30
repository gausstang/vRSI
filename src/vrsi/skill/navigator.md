# vRSI navigator

This one file tells a coding assistant everything it needs to use vRSI in a project: what vRSI does, where to get
it, how to record a loop, how to check the result, where errors and debug output go, and how to report a problem.
It needs no plugin and no framework. Put it in the project and tell the assistant to read it, for example with one
line in `AGENTS.md` or `CLAUDE.md`: "Before writing code that uses vRSI, read navigator.md."

Written for vRSI 0.1.0a6. Check the installed version with `vrsi --version`; get the file that matches it with
`vrsi skill navigator`.

## 1. What vRSI is

vRSI records what a recursive self-improvement (RSI) loop did, into a local, append-only, hash-chained log (a
*store* directory), and shows it. A loop of this kind proposes candidates (prompts, memory, skills, configs, code,
LoRA adapters, weights), evaluates them item by item and accepts or rejects them.

Features:

* Python library `vrsi` (Python 3.8+, no dependencies): `vrsi.Recorder` writes candidates, per-item evaluations,
  decisions, model calls, training runs and agent tool calls.
* `vrsi verify` checks that a store is complete and unedited (hash chain, schema, sequence, checkpoints).
* Facts per decision: scores per split, items gained and lost, p-values (`vrsi compare`), and every number traced
  back to the log lines it came from (`vrsi trace`).
* A local dashboard (`vrsi serve`, 127.0.0.1 only, with login) and a self-contained HTML report (`vrsi report`).
* Templates that show one kind of loop (`vrsi template list`), the same item across evaluations (`vrsi items`).
* Importers for files a loop already left behind (LoRA/PEFT adapters, training output, per-step numbers, lm-eval
  samples, and the logs of autoresearch, PenguinHarness, OpenEvolve, ShinkaEvolve and verl: `vrsi import-autoresearch`,
  `import-penguin`, `import-openevolve`, `import-shinka`, `import-verl`), `vrsi watch`, which follows the files of a running
  OpenEvolve or ShinkaEvolve search from a separate process, a live adapter for GEPA, a Hugging Face `Trainer` callback, a Claude Code hook for tool calls, and an adapter SDK
  (`vrsi.sdk`).
* Exports to JSONL, CSV, SQLite, Parquet and Grafana (`vrsi export`, `vrsi metrics`).
* Privacy tools: content is stored as hashes, item ids as keyed hashes; erasure and the GDPR record (`vrsi gdpr`);
  optional encryption (`pip install "vrsi[crypto]"`).
* A separate package, `vrsi-center`, shows the numbers of several stores (on several machines) on one page.

What vRSI does not do: it never decides for the loop, never changes what the loop does, never sends anything over
the network and has no telemetry. It does not measure serving or training performance, and it does not say whether
a model improved: it states recorded facts. Evidence levels E0 to E4 are an optional interpretation, off by default.

## 2. Where to get it

```bash
pip install vrsi            # the library and the `vrsi` command
pip install "vrsi[crypto]"  # with encryption; "vrsi[parquet]" for Parquet export, "vrsi[all]" for both
pip install vrsi-center     # only if the user wants several stores on one page
vrsi doctor                 # checks the environment
vrsi demo ./demo-store      # a simulated run to look at, no model or GPU needed
```

* Python: PyPI packages `vrsi` and `vrsi-center`. Node.js: the npm package `@vrsi/vrsi` (a verifier and reader).
* Source, releases and documentation: https://github.com/gausstang/vRSI, this version at
  https://github.com/gausstang/vRSI/tree/v0.1.0a6. Licence Apache-2.0.
* Every release has a signed manifest on its GitHub release page. The user can check a downloaded or installed
  package with `tools/verify/vrsi_verify.py` from the source (guide: `docs/verify-package.md`); the release key's
  fingerprint is in `SECURITY.md`.
* If `import vrsi` fails, ask the user how they install it. Do not guess another package index or URL.

## 3. Rules that must hold in every integration

1. **Bypass only.** Add recording calls beside the loop. Never let a value returned by vRSI change what the loop
   does. Keep the loop's own accept rule; pass its verdict to `rec.decide`.
2. **No raw content.** Never write prompts, answers, documents, user names or paths into labels, reasons, tool
   names, metric names or run names. `rec.artifact(text)` stores only a SHA-256.
3. **One writer per store.** Only the process that decides (the control loop) opens a `Recorder`. Workers return
   their results to it; threads may share its one `Recorder`. Independent loops each get their own store. A second
   writer is refused with `StoreLocked`, never merged.
4. **Results stay per item.** Pass the result of every item to `rec.eval`, not only the mean.
5. **Do not hide failures.** `strict=True` (default) raises on a recording error: use it while integrating. For
   production runs use `Recorder(..., strict=False)`; errors are then counted in `rec.errors` and logged.
6. **No network code, telemetry or new dependency** for vRSI.
7. **Never commit a store** (it holds a key file). Add the store directory to `.gitignore`.

## 4. The minimal integration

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
    rec.decide(child, "accept" if accepted else "reject", base=parent, metric="acc",
               family="round-1", members=[child])             # (d)
```

* `kind` is one of `prompt`, `memory`, `skill`, `config`, `code`, `weights`, `adapter`, `workflow`, `data`,
  `other`. Any other value is refused.
* Results: a list of `bool`, of `float` or of `int` with `k=` (successes out of k), aligned with the item list; or
  a dict from item id to result for a subset.
* Split names: `search` (used to propose), `dev` (used to select), `holdout` (never used to choose). Say which one
  the items really are. If the loop has no held-out items, record none; do not relabel.
* Verdicts: `accept`, `reject`, `hold`.
* Rounds: the format has no round number. Pass `family="round-N", members=[...]` (all candidates of that round) to
  `rec.decide`; the dashboard counts one step per family.
* A decision needs a candidate that differs from its base: `rec.decide(x, ..., base=x)` is refused
  (`/cand: must differ from base`). When the loop proposes its current best again, record the evaluation and skip
  the decision.
* The same `run` name again continues that run. Use a new run name for a new experiment.
* The propose stage is recorded only by `rec.model_call(provider, model, tok={...}, role="proposer")`; only token
  counts and timing are stored, never messages. Do not invent a model call for a loop that proposes by rule.

Training, lm-eval results, tool calls and adapters: see section 8 for where the details are.

## 5. After the change, prove it

```bash
vrsi verify ./vrsi-store                 # exit 0: chain, schema, sequence and checkpoints hold
vrsi compare ./vrsi-store --cand sha256:... --base sha256:... --metric acc
vrsi report ./vrsi-store --out report.html
vrsi serve ./vrsi-store --port 8765      # local dashboard on 127.0.0.1; first login admin / admin
```

* `vrsi compare` needs the full ids (`sha256:` and 64 hexadecimal digits) as `rec.artifact` returned them or as
  `vrsi cat ./vrsi-store --type artifact` prints them.
* `vrsi serve` runs until it is stopped. Start it in a second terminal or give the user the command; never leave
  it running unasked. Tell the user to change the default login.

Run the loop once (a short run is enough), then `vrsi verify`. Report to the user what was recorded and which
stages of the loop are not in the log.

## 6. Errors, debug output and logs

vRSI writes no log file of its own. A command prints its result on standard output and its errors (`error: ...`)
on standard error. Everything else goes to Python's `logging`, under loggers named after each module
(`vrsi.core.recorder`, `vrsi.dashboard.server`, `vrsi_center.server`, ...), so the loggers `vrsi` and `vrsi_center`
hold them all. The log never holds payloads, prompts, keys or passwords.

* **The log of the commands** `vrsi` and `vrsi-center`: standard error, one line per record, for example
  `2026-12-27T12:40:01Z WARNING vrsi.core.recorder: failed to record eval (loop continues)` (time in UTC).
  `VRSI_LOG_LEVEL` = `DEBUG`, `INFO` (default), `WARNING` or `ERROR`; `VRSI_LOG_FORMAT` = `text` (default) or
  `json` (one object per line: `ts`, `level`, `logger`, `msg`, `exc`). To keep it, redirect standard error to a file.
* **Inside the user's program**: vRSI adds no handler; the program configures logging as for any library. Python
  shows `WARNING` and `ERROR` anyway. To see more: `logging.basicConfig(level=logging.INFO)` and
  `logging.getLogger("vrsi").setLevel(logging.DEBUG)`. Do not add `print` calls or handlers to vRSI itself.
* **Recording errors** with `strict=False`: counted in `rec.errors` and logged on the `vrsi` logger; records
  dropped by `Recorder(background=True, on_full="drop")` are counted in `rec.dropped`.
* **A full traceback** instead of a one-line `error:` message: `VRSI_DEBUG=1 vrsi verify STORE` (PowerShell:
  `$env:VRSI_DEBUG=1`). `VRSI_DEBUG` also sets the log level to `DEBUG`.
* **Crash dumps** (off by default, local only, redacted): `VRSI_CRASH_DUMP=1` or `vrsi --crash-dump <command>`.
  Dumps are JSON files in `VRSI_CRASH_DIR`, else `~/.local/state/vrsi/crash/` (Windows: `%LOCALAPPDATA%\vrsi\crash\`).
  Read them with `vrsi crash-report list`, `vrsi crash-report show`, delete with `vrsi crash-report delete`.
  They cover errors of the `vrsi` command, not errors inside the user's own program.
* **Exit codes** of every command: `0` ok, `1` a check failed, `2` usage error, `3` runtime error (missing store,
  wrong key, permission).
* `vrsi doctor` checks Python, the system, sqlite3 and the optional packages; `vrsi info STORE` shows a store.

## 7. Reporting a problem

* Bugs: open an issue at https://github.com/gausstang/vRSI/issues. Attach the output of `vrsi doctor --json` and,
  if a store is involved, `vrsi verify STORE --json`, and a minimal reproduction (ideally with `vrsi demo` data).
  A crash dump helps; show it to the user with `vrsi crash-report show` before it is shared.
* **Never attach a store, key files or payloads**: they may hold personal data.
* Security problems: never a public issue. Use the private "Report a vulnerability" button on the Security tab of
  https://github.com/gausstang/vRSI (see `SECURITY.md`).
* Draft the report for the user; do not post it yourself unless the user asks.

## 8. Where the details are

* The installed package holds two Agent Skills with every recording call explained and tested:
  `vrsi` (recording, training, tool calls, all commands) and `vrsi-adapter` (writing an adapter). Find them with
  `python -c "import vrsi.skill; print(vrsi.skill.SOURCE)"`, or install them for a coding tool with
  `vrsi skill install <tool>` (`vrsi skill list` names the tools).
* `vrsi <command> --help` for the options of a command. Do not invent flags.
* Guides in the source, `docs/`: `quickstart.md`, `data-format.md`, `adapters.md`, `adapter-sdk.md`,
  `templates.md`, `debugging.md`, `faq.md`, `gdpr.md`, `security.md`, `center.md`, `spec-card.md` (English and
  `docs/zh-CN/`).

## 9. What to tell the user plainly

* vRSI states facts; it does not judge whether the model improved.
* What the loop does not report is not in the log. Name the stages you could not connect.
* A store holds pseudonymised data and a key. Erasure and the GDPR record: `vrsi gdpr --help`.
