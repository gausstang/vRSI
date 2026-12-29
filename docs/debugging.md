# Debugging vRSI

**English** · [简体中文](zh-CN/debugging.md) · [日本語](ja/debugging.md) · [한국어](ko/debugging.md) · [Español](es/debugging.md) · [Deutsch](de/debugging.md) · [Français](fr/debugging.md)

## 1. First steps

```bash
vrsi --version
vrsi doctor                  # Python, OS/CPU, sqlite3, cryptography (ok / missing / BROKEN), Argon2id, pyarrow
vrsi info STORE              # store id, format, segments, head seq, encryption, runs
vrsi verify STORE            # exit 0 = valid, 1 = problems found (listed), 3 = could not run
vrsi verify STORE --json     # machine-readable report
```

Exit codes of every command: `0` ok, `1` check failed (verify, validate, evidence below threshold where applicable),
`2` usage error, `3` runtime error (missing store, wrong key, permission problem, ...), `141` the reader of a pipe
closed it before the output ended (`vrsi cat STORE | head`), which is not an error.

Get a full Python traceback instead of a one-line `error:` message:

```bash
VRSI_DEBUG=1 vrsi verify STORE          # Windows PowerShell: $env:VRSI_DEBUG=1; vrsi verify STORE
```

### The log

A command prints its result on standard output and its errors (`error: ...`) on standard error. Everything else,
what happens while it runs, goes to the standard `logging` module: a server that started, a login left at the
default, a record that could not be written, a table the centre refused, a link that broke. The commands `vrsi`
and `vrsi-center` write that log to standard error, one line per record:

```
2026-12-27T12:40:01Z WARNING vrsi.core.recorder: failed to record eval (loop continues)
```

The time is UTC; then the level (`DEBUG`, `INFO`, `WARNING`, `ERROR`), the logger and the message. Every module logs
under its own name (`vrsi.core.recorder`, `vrsi.dashboard.server`, `vrsi_center.server`, ...), so the loggers `vrsi`
and `vrsi_center` hold them all. Two variables change it:

| variable | values | default |
|---|---|---|
| `VRSI_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO`; `DEBUG` when `VRSI_DEBUG` is set |
| `VRSI_LOG_FORMAT` | `text`, or `json`: one object per line with `ts`, `level`, `logger`, `msg`, and `exc` with a traceback | `text` |

At `DEBUG` the dashboard and the centre log every request (method, path, status; never the client's address) and
the centre the traceback of every connection it closed. The log holds no payloads, prompts, keys or passwords.

A program that imports vRSI configures logging itself, as for any library; vRSI adds no handler then. Without any
configuration Python still shows `WARNING` and `ERROR` on standard error. To see more:

```python
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger("vrsi").setLevel(logging.DEBUG)
```

## 2. Recording problems inside your loop

* `Recorder(strict=True)` (default) raises on invalid input. This is what you want while integrating.
* `Recorder(strict=False)` logs the problem on the `vrsi` logger and keeps your loop running. Use it in production runs.
* The `@rec.evaluator` wrapper never raises because of vRSI, whatever `strict` says; it always returns your evaluator's
  result unchanged.
* `Recorder(background=True)` writes from a thread. Validation errors surface at `flush()`/`close()`. With
  `on_full="drop"` the number of dropped records is in `rec.dropped` and reported on close.
* Look at what was written: `vrsi cat STORE --type eval --since 0 | head` (decrypts if you give the key).
* Validate a hand-written or converted file before importing it: `vrsi validate records.jsonl`.

## 3. Messages from `vrsi verify` and what to do

| message | meaning | what to do |
|---|---|---|
| `torn tail (N bytes without newline)` | the process or machine died mid-write | harmless; the next writer truncates it and records the removed bytes in a `seg.torn` field |
| `hash chain broken (prev mismatch)` | a line was edited, inserted, deleted or reordered | treat the store as tampered; restore from backup; compare with `vrsi cat` around that seq |
| `seq N, expected M` | a line is missing or duplicated | as above |
| `line is not in RFC 8785 canonical form` | a tool rewrote the file (pretty-printer, editor, `jq`) | never edit stores in place; export, transform, re-import |
| `checkpoint sidecar mismatch` / `checkpoint count` / `last-hash mismatch` | a closed segment was truncated or changed | restore that segment |
| `segment gap: 000004 follows 000002` | a whole segment file is missing | restore it, or `vrsi gdpr shred-segment` was used wrongly (shredding keeps the file) |
| `wrapped data key file was altered` | `keys/NNNNNN.dek` was replaced | restore the key file; a shredded segment shows as shredded, not altered |
| `zero-trust: closed segment is not anchored` | strict mode expects anchors but the segment was written without them | written before strict mode was on; accept or re-export under strict mode |
| `zero-trust: anchor MAC mismatch (history rewritten ...)` | the chain is internally consistent but does not match your external anchor key | assume the store was rewritten; also check you use the right anchor key |
| schema messages (`eval: missing field ...`) | a record violates the `vrsi/0.1` schema | find the writer; `vrsi verify --shallow` checks chain only |

## 4. Common runtime errors

| error | cause | fix |
|---|---|---|
| `store is locked by another writer` | one writer per store (OS file lock) | stop the other process; readers (`cat`, `serve`, `verify`) never need the lock. Use one store per process or per run directory |
| `this store writer belongs to process N; process M cannot write through it` | a child started with `fork` tried to write through the `Recorder` it inherited; refused so that the hash chain stays intact | return the results to the process that opened the `Recorder` and record them there ([quickstart, section 7](quickstart.md#7-if-your-program-runs-several-processes)) |
| `not a vRSI store (missing vrsi.json)` | wrong path | point at the directory that contains `vrsi.json` |
| `store is encrypted; unlock it ...` | no key given | `VRSI_PASSPHRASE=...`, `--passphrase-file`, or `--key-file` |
| `DecryptionError` / authentication failed | wrong passphrase or modified ciphertext | check the passphrase; if correct, the data was modified |
| `encryption unavailable` / `cryptography: BROKEN` | extra not installed or bindings fail on this Python | `pip install "vrsi[crypto]"`; on pre-release Pythons use a released one |
| `existing store is not encrypted; encryption cannot be added later` | encryption is chosen at `init` | create a new encrypted store and re-record, or export and keep the plaintext store protected |
| `zero-trust: unsafe store permissions` | strict mode and group/world-accessible files | `vrsi zerotrust harden STORE` (sets 0700/0600) |
| `zero-trust: the anchor key must live outside the store` | `VRSI_ANCHOR_KEY` points inside the store | move the key, e.g. to `~/.config/vrsi/anchor.key` |
| `PayloadDisabled` | payload store is off by default | `vrsi payload enable STORE` only if you really need raw content; read docs/gdpr.md first |
| `--format parquet` fails | `pyarrow` missing or no wheel for this Python/CPU | `pip install "vrsi[parquet]"` on Python ≥ 3.10, or export CSV and convert elsewhere |

## 5. Reuse mode

Every reuse answer is an `Advice` with `outcome` = `ok`, `denied`, `budget_exhausted`, `timeout` or `error`, and
`value=None` unless ok. Your loop must continue with its own default when `adv.ok` is false; vRSI never blocks it.
The reason for `denied` and the traceback for `error` are logged on the `vrsi` logger.

* `denied`: the feature is not in `reuse=[...]`, the recorder is in observe mode, a leakage rule refused the query (for
  example a holdout query outside `holdout_gate`), or, in zero-trust mode, the log failed verification.
* `budget_exhausted`: the declared `holdout_budget` is used up.
* `timeout`: the query took longer than the reuse timeout (default 2 s, `rec.reuse.timeout = 5.0` to change it).
* Every answered query is itself logged as a `read` record with the snapshot seq and a hash of the answer, so
  `vrsi cat STORE --type read` shows exactly what the loop saw.

## 6. Dashboard

```bash
vrsi serve STORE                 # prints http://127.0.0.1:PORT/   log in there (a new dashboard: admin / admin)
vrsi serve STORE --port 8765
```

* `401 log in first`, or the login page instead of the dashboard: log in with your user name and password (a new
  dashboard: `admin` / `admin`; change both under *Account*). Restarting the server ends every login.
* `421 Misdirected Request`: the `Host` header is not `127.0.0.1`, `localhost` or `[::1]`. Use one of those; through an
  SSH tunnel use `http://127.0.0.1:LOCALPORT/`.
* The right password is refused, and the server printed `dashboard locked after N failed authentication attempts`
  (zero-trust mode, 10 failures): restart the server. Without zero trust, five wrong passwords in a row lock that user
  name for one minute.
* Back at the login page after a long session: a login lasts 8 hours; log in again. Forgotten password: stop the
  server, delete `<store>/keys/dashboard-users.json` and start again; the login is `admin` / `admin` again.
* Zero-trust mode fails closed: if verification fails, the dashboard shows the error instead of data.
* Nothing loads and the browser console mentions CSP: something tried to load an external resource; vRSI's pages do not,
  so check browser extensions.
* Binding to `0.0.0.0` or a LAN address is refused by design. Use an SSH tunnel for remote viewing.

### The insecure debug switch

For short debugging sessions where the login gets in the way (for example scripting `curl` against the JSON endpoints):

```bash
vrsi serve STORE --insecure-debug-no-auth
```

This turns off the login and the Host check, and prints a large warning to stderr at startup:

```
################################################################################
#  WARNING: vRSI dashboard started with --insecure-debug-no-auth               #
#  Login and Host checks are OFF. Any local process or any web page open in a  #
#  browser on this machine (via DNS rebinding) can read this dashboard.        #
...
```

It still binds to loopback only and is still read-only. It is refused together with `--zero-trust`. Do not use it on
shared machines.

## 7. Zero-trust mode

```bash
vrsi zerotrust status [STORE]     # what is always on, what strict mode adds, anchor key location, permission problems
vrsi --zero-trust verify STORE    # verify with anchors and permissions enforced
VRSI_ZERO_TRUST=1 python train.py # strict mode for the Recorder via environment
```

If strict mode is too slow on very long logs, keep it on for `verify` and the dashboard and disable `verify_reads` for the
recorder by passing an explicit policy (`Recorder(..., zero_trust=vrsi.security.zerotrust.Policy.strict(verify_reads=False))`), and document that choice.

## 8. Reporting a bug

Run `vrsi doctor --json` and `vrsi verify STORE --json`, and attach both. **Do not attach the store itself, key files or
payloads**; they may contain personal data. A minimal reproduction with `vrsi demo` data is ideal. Security problems go to
the private channel in [SECURITY.md](../SECURITY.md), not to public issues.

### Crash dumps (off by default)

A bug in vRSI ends a command with a Python traceback instead of a one-line `error:` message. To keep a record of it
for a bug report, turn on crash dumps and run the command again:

```bash
VRSI_CRASH_DUMP=1 vrsi verify STORE     # or: vrsi --crash-dump verify STORE
                                        # Windows PowerShell: $env:VRSI_CRASH_DUMP=1; vrsi verify STORE
vrsi crash-report list                  # newest first
vrsi crash-report show                  # the newest, exactly as it is on disk; or give a name from the list
vrsi crash-report delete NAME           # or --all
```

- **Local only.** The dump is one JSON file in `VRSI_CRASH_DIR`, else `~/.local/state/vrsi/crash/`
  (`%LOCALAPPDATA%\vrsi\crash\` on Windows, a folder of the user's own), with owner-only permissions on Linux
  and macOS. Nothing is sent anywhere; you decide what
  to attach to an issue. The newest 20 dumps are kept, older ones are deleted.
- **What it holds:** vRSI, data format and Python versions, the operating system and processor, the command words
  and options, the names of the `VRSI_*` variables that are set (values only for `VRSI_LANG`, `VRSI_ZERO_TRUST`,
  `VRSI_DEBUG`, `VRSI_CRASH_DUMP`, `VRSI_LOG_LEVEL`, `VRSI_LOG_FORMAT`), and the error with its causes and traceback (file, line, function; the code line
  only for vRSI's and Python's own files).
- **What it does not hold:** log records, payloads, prompts, keys, passphrases or passwords. Host name, user name and
  every absolute path (home, working directory, stores, files given to the command) are replaced by `<host>`,
  `<user>` and `<path>`; vRSI's and Python's own directories by `<vrsi>` and `<python>`. Error messages are cut at
  500 characters.
- **Read it before you share it.** An error message raised with text from your data could still carry some of it;
  `vrsi crash-report show` prints exactly what would be shared.
- Only errors that are bugs write a dump. Usage errors, the one-line `error:` messages (missing store, wrong key,
  ...) and Ctrl-C do not. Crashes of the Python interpreter itself (a segmentation fault) and errors inside your own
  program that uses vRSI as a library are not covered.

## 9. Trace a number, and find where a run was recorded

Every number in the dashboard and the report is computed from records in the log. Underlined numbers can be clicked:
a panel lists the records behind the number, each with its file and line number, the SHA-256 of that line, whether it
links to the line before it, its origin (observed, inferred, imported), which fields vRSI computed itself, and a
recomputation of the stored value from the per-item results ("40 / 60 = 0.667. Recorded: 0.667. Matches."). The same
from the command line:

```bash
vrsi trace STORE 0193c1a2            # record id, unique id prefix (8+ characters) or seq number
vrsi trace STORE 412 --json          # the same as JSON
vrsi env STORE                       # host, user, directories, command line, runtime of every session
vrsi env STORE --no-host             # runtime facts only
vrsi env STORE --erase               # delete the local context files
```

```python
rec = vrsi.Recorder("store", run="exp-1", source="obs", context="host")   # the defaults
rec.eval(cand, dev, results, metric="acc", src="inf", inferred=["seed"])  # this record: seed was reconstructed
vrsi.Recorder("store", run="old-run", source="imp", context="off")        # importing finished logs
```

What you can check by hand: line *N* of the named segment file is the record, and `sha256sum` of that line (without
its newline) is the hash shown.

**Origin.** `src` says how a record was captured: `obs` taken live from the loop, `inf` reconstructed by an adapter,
`imp` loaded from logs after the run. `inferred` names single fields that were reconstructed. The card "Where the data
comes from" counts the records of a run by origin and lists what the run did not record (decisions without a base,
evaluations without a seed, no holdout split, ...). A value that was not recorded is shown as "–"; vRSI never fills one
in. vRSI records what the loop or its adapter reports; it cannot check that the loop itself evaluated honestly.

**Run environment.** Each time a recorder opens the store it writes an `env` record (OS, CPU architecture, Python,
vRSI and ML package versions, CPU count, process id, git commit, host name as a pseudonym) and, at the default level
`host`, a local file `STORE/context/<hex>.json` with host name, user name, working directory, store path, script path,
interpreter path, command line and a few environment variables (`CUDA_VISIBLE_DEVICES`, `OMP_NUM_THREADS`,
`SLURM_JOB_ID`, ...). Values of options whose name contains key, token, secret, pass, auth or cred, and arguments that
look like credentials, are replaced by `***`; this is a best effort, so do not pass secrets on the command line.
Choose the level with `Recorder(context=...)` or `VRSI_CONTEXT`: `host` (default), `basic` (the `env` record only, no
host pseudonym, no file), `off`. The local files are shown by `vrsi env` and by the live dashboard, and are left out
of exports and of reports unless you pass `vrsi report --include-host`. Encrypted stores get no context file.

## 10. Process diagram of the loop

The single-run view of the dashboard and the report starts with a process diagram: one box per stage of the loop, with
the counts read from that stage's records, and arrows for the data that moved between stages. It is drawn from the
records of the run and from nothing else.

| stage | records |
|---|---|
| `propose` | `model_call`, `role` = `proposer` |
| `candidate` | `artifact` |
| `evaluate` | `eval`; `model_call`, `role` = `evaluator` / `judge` |
| `compare` | `stats` |
| `decide` | `decision` |
| `accepted` | `decision`, `verdict` = `accept` |
| `reuse` | `read` |
| `model_other` | `model_call`, `role` = `other` / — |

* The diagram **follows the loop**. Candidates, evaluate, compare, decide and accepted are always drawn, because every
  kind of loop shares those records. Propose, reuse queries and other model calls get a box only when the run has such
  records or declares the stage (a run in `reuse` mode declares reuse queries); otherwise they are named in a line
  under the diagram. A record type without a stage of its own (today `latent`) gets a box named after the type as soon
  as the run has such a record, so new record types appear without a change to the dashboard. The layout is computed
  from the boxes and arrows present.
* When the run carries an **adapter declaration** (an `adapter` record, written by `vrsi.sdk.Adapter` or
  `Recorder.declare_adapter`), an empty box says which of two things it is: the adapter reports that record type and
  reported nothing ("not recorded", and a declared type gets its box before its first record), or the type is outside
  what the adapter reports (dotted box, "outside the adapter's view": the loop may have the stage, vRSI cannot see it).
  The line under the diagram names the adapter and the record types it declared. Without a declaration neither is
  known and the box only says "not recorded".
* A **dashed box** has no record in the log. vRSI cannot tell whether the loop skipped that stage or ran it without
  reporting it, and the diagram does not say either.
* The numbers on an **arrow** are recorded links out of the total, for example `20 / 21`: 20 of 21 artifacts have at
  least one evaluation. The difference is what the log does not connect. A dashed arrow has no link at all.
* The **highlighted box** wrote the most recent record of the run. In a loop that has stopped moving, this is the
  last stage that reported anything.
* **Click a box** to open its latest records with file, line number and hash (section 9).
* Record types that describe no stage (`run`, `item_index`, `env`, ...) are counted under the diagram, so the boxes
  plus that line add up to every record of the run.
* In the live dashboard the diagram is read again (`GET /api/v1/flow?run=...`) whenever the server reports new records (`GET /api/v1/events`, a stream that carries the size of the log and nothing from the records). The tables below
  it do not; when they are behind, the page says so and offers a refresh. The diagram is read-only.

## 11. State machine of the run

Above the process diagram, the single-run view shows the run as a state machine (`vrsi.dashboard.machine`). It is read
from the log of the run, in log order, and from nothing else.

* A **state** is a stage. For a run that was set up from a template, the states are the stages of exactly that
  template version, at the template's positions and with the template's numbers. A record is in every stage whose
  record type and `where` it matches; one that matches several (an accepting `decision` in the built-in templates)
  passes through them in the template's order. A record type that no stage of the template holds gets a box of its
  own, marked *not in template*. For a run without a template, or when this machine does not hold the recorded
  version, the states are the stages of section 10 that have records, in the order they first appeared.
* An **arrow** from A to B carries a count: how often a record in B came directly after a record in A in the log of
  this run. It says what the log holds next to what. It does not say that A caused B: two writers that log at the same
  time (a trainer and an evaluator) show up as moves back and forth between their stages.
* A record in the state the run is already in is a **stay**, not a move. A box shows how often the run entered it;
  its tooltip also gives the number of stays. If the template draws an arrow from a stage to itself, the stays are
  counted on that arrow.
* With a template, every arrow says whether **the template draws it**. An arrow of the template that the log never
  showed is dashed and carries `0`. A move that happened and that the template does not draw is drawn with a
  dash-dot line and the words *not in template*. Both are facts about the log and the template. vRSI does not call
  either one right or wrong.
* The **highlighted box** (*current*) is the state of the latest record. In the live dashboard it moves when new
  records arrive.
* **Click a box or an arrow** for its latest records with file, line number and hash (section 9). For an arrow these
  are the records that arrived in B.
* **Looking back.** The slider and the two step buttons show the state machine as it stood after the first *n*
  records of the run (`GET /api/v1/flow?run=...&upto=n`); *Follow the log* returns to the live view. The steps are
  records, not rounds: the data format has no field that says which round of the loop a record belongs to (an
  `artifact` may carry `gen` and a `decision` may carry `family`, the other records carry neither), so vRSI does not
  cut the log into rounds. The offline report holds one moment and has no slider. The process diagram of section 10
  always shows the whole run.
* Records that describe the run itself (`run`, `env`, `template`, ...) are in no state, unless a stage of the
  template holds them.
* **Colours.** Two kinds of marks are kept apart. *Recorded facts* are coloured as what they are: the verdicts of
  the decisions in a state, records whose `outcome` is not `ok` (`error` in red, others in amber), moves and record
  types the template does not have (amber), a failed verification of the log (red, under the diagram), and the time
  since the latest record (plain text; no threshold is applied to it). *Rules of the template's author* are listed
  under the diagram with the number each one read; a rule that holds puts a bar and a flag in its level's colour on
  its stage, or colours its arrow. vRSI has no rule of its own and a rule never acts on the loop
  ([templates.md](templates.md) section 4.1).

## 12. The same item across evaluations

A self-improving loop is read item by item: the same question, answered wrongly at first and rightly later, or the
other way round. An `eval` record holds one result per item, so the course of every item is in the log. The card
"The same item across evaluations" and the command `vrsi items` line these results up.

```
vrsi items STORE --metric acc                      # split dev, the latest 40 evaluations, 200 items
vrsi items STORE --metric acc --lineage sha256:... # only this candidate and its ancestors
vrsi items STORE --metric acc --path wrong_right   # only the items that were wrong first and right last
vrsi items STORE --metric acc --item q017 --evals 0 --limit 0 --json
```

* **Columns** are the `eval` records of the chosen run, split and metric, in the order of the log. Each carries its
  record id; on the page the column number opens the log line with file, line number and hash (section 9), and the
  mean recomputed from the stored per-item results.
* **Rows** are items, matched by item id across all item indexes those evaluations name, in order of first
  appearance. A cell is what that evaluation recorded for the item: right or wrong for binary results, the number
  of successes for counts, the score otherwise; empty when the evaluation has no result for the item (not in its
  index, or left out by its `mask`).
* **Groups** exist only when every evaluation shown is binary. A group names the first and the last recorded result
  of an item and whether a result in between differs: `wrong_right`, `right_wrong`, `right_back`, `wrong_back`,
  `right`, `wrong`, `none`. That is a description of the row, not a judgement, and it covers the evaluations shown,
  not earlier ones that were cut off.
* **Between two neighbouring evaluations** the command and the column's tooltip give how many items have a result in
  both and how many of them went up or down (as numbers; for a metric where lower is better, down is the
  improvement).
* **Attempts and hints.** A loop can record that an evaluation is a later attempt at the same items, which attempt
  it follows and what the system was shown in between (`eval.attempt`, `after`, `feedback`;
  [data-format.md](data-format.md) section 6.2, `Recorder.eval(..., attempt=2, after=first_id, feedback="hint",
  hints={item: text})`). Such a column is marked ↻ and gives, against the attempt it follows, how many items went up
  or down. An item that was shown something before the attempt has a bar on top of its cell (`*` in the command),
  with the hash of what it was shown; the text itself is never stored. So "wrong, shown a hint, right" can be read
  off one row, and each part of it opens its log line.
* Where the writer records no attempts, a column is only marked when it evaluates **the same candidate as the column
  before**; the view then cannot tell "corrected after a hint" from "evaluated again". There is no round number in
  the format. The view shows what is recorded and nothing else.
* **Different evaluators.** Every comparison of two evaluations states whether their `evaluator` fields differ
  (`evaluator_differs`, with the two values). Where they do, vRSI shows a warning: on the page above the item
  table, the table of the first and the latest artifact and the decisions table, with ⚠ on the column number or the
  change; in `vrsi items` on a line under the column; in `vrsi compare` and `vrsi evidence` on standard error, so
  that standard output stays one JSON document. The warning is display only: the numbers, the recorded decision,
  the `stats` record and the evidence level are the same as without it, and vRSI does not refuse the comparison.
  Whether two evaluator ids stand for the same scorer is for the reader to judge; vRSI compares the strings.
* The page and the offline report hold the latest 40 evaluations and the first 200 items; the command reads
  everything. Item ids appear as they are in the log (pseudonyms by default). The view is not part of the metrics
  sent to a centre node and not part of `vrsi metrics`.
