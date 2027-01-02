# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/). The data format has its own version (`vrsi/0.1`).

## [Unreleased]

## [0.1.0a7] - 2027-01-02

Seventh alpha. Bypass capture goes further: `vrsi watch` follows a running OpenEvolve or ShinkaEvolve search from
a separate process, and the format records what the proposer was shown (`artifact.shown`), evaluations that failed
before a score (`eval.outcome`, `eval.error`), tool calls made from code (`tool_call.via`, `tool_call.parent`), and
the run's budget and how it ended (`run.budget`, `run_end`). All new fields are optional additions to `vrsi/0.1`; a
log without them is unchanged and valid. Also new: `navigator.md` for coding assistants, one log format for the
whole package, and one command for every quality check.

### Added
- **The run's budget and how it ended: `run.budget` and the record `run_end`** (decision of the project owner,
  2026-12-31). RSI papers compare gains under a fixed budget, and a run that finished could not be told apart
  from one that crashed. `run.budget` holds what the loop was given at the start (any of `usd`, `tokens`,
  `evals`, `secs`, `iterations`); `run_end` holds how the run ended (`done`, `budget`, `stopped` or `error` with
  the exception's class name only), the artifact the loop picked and what it used, in the same units.
  `Recorder(budget=...)` and `Recorder.end(...)` write them; the recorder never writes an end by itself, and the
  last `run_end` of a resumed run counts. The GEPA adapter writes `run_end` from GEPA's end event (best candidate,
  metric calls, iterations) and from an error that ends the search; GEPA's events do not hold its budget, so it is
  passed with the adapter. OpenEvolve and ShinkaEvolve do not write either into their files. The dashboard's
  overview shows per run how it ended ("not reported" without a `run_end`) and the share of the budget used, in
  all seven languages; `trace` links `run_end` to its best artifact. Optional fields added to `vrsi/0.1`; a log
  without them is unchanged.
- **Evaluations that failed before a score: `eval.outcome` and `eval.error`** (decision of the project owner,
  2026-12-31). Every RSI search system loses candidates before they get a score (a crash, a timeout, code that
  does not compile, a guard that refuses it, a machine that fails), and papers report this as the bug rate. An
  `eval` may now carry `outcome`: `error`, `timeout`, `invalid` or `infra` (absent = `ok`); with such an outcome it
  holds no results and no `mean`, so a framework's stand-in score of 0 is never recorded as a score. `error` names
  the class or kind of the error; the message is never stored. `Recorder.eval(..., None, outcome=, error=)` writes
  it, and `@rec.evaluator` records an exception of the wrapped function this way before raising it unchanged.
  Failed evaluations are kept apart from scored ones: every mean, comparison, statistic and item view leaves them
  out, and the dashboard and the offline report count them per run (column "failed before a score", all seven
  languages). The OpenEvolve reader records a program stored as `{"error": 0.0}` as failed (`timeout` where it
  says so, the kind of error from `artifacts_json`); the ShinkaEvolve reader records a program its metadata marks
  `evaluation_failed` as failed instead of with 0.0 and false; both in the importers and in `vrsi watch`, and a
  failure is not written twice. Data format: added to `vrsi/0.1`, both optional; a log without them is unchanged
  and valid; a reader built before 2026-12-31 rejects a log that uses them (`docs/data-format.md`, section 11).
  Guide: `docs/adapters.md`, sections 7 to 7.2 (en + zh-CN). Installed `vrsi` grows to 1.49 MB in 120 files
  (measured; wheel 0.51 MB).
- **What the proposer was shown besides the parents: `artifact.shown`** (decision of the project owner,
  2026-12-30). Many RSI loops put other candidates into the prompt next to the parent (inspirations, examples from
  an archive or from the best candidates). The optional field `shown` on `artifact` lists up to 64 ids of such
  recorded artifacts; it never holds the artifact itself or one of its parents, and ids are unique.
  `Recorder.artifact(..., shown=)` writes it; `pd` is `pseudo` when one of the ids is a keyed hash. The ShinkaEvolve
  reader fills it from `archive_inspiration_ids` and `top_k_inspiration_ids`, both in `vrsi import-shinka` and in
  `vrsi watch ... shinka`; a database without these columns still imports, without `shown`. Data format: added to
  `vrsi/0.1`, optional; a log without it is unchanged and valid; a reader built before 2026-12-30 rejects a log
  that uses it (`docs/data-format.md`, section 11). Guide: `docs/adapters.md`, section 7.2 (en + zh-CN).
  Installed size unchanged (measured: 1.48 MB, 120 files, wheel 0.50 MB).
- **Tool calls made from code (programmatic tool calling)** (decision of the project owner, 2026-12-30). A model
  can write a program that calls tools, and only the program's output goes into the model's context (for example
  the Claude API's programmatic tool calling). Two optional fields on `tool_call` now record this: `via` is
  `direct` (the model asked for the call) or `code` (a program the model wrote made it), and `parent` is the keyed
  hash of the code run's id, so the calls of one code run share it and it equals the `call` of that run's own
  record. `parent` is only valid with `via` `code`. `Recorder.tool_call(..., via=, parent=)` writes them; the
  decorator `@rec.tool` cannot tell how a call was made and leaves `via` out; the Claude Code hook is unchanged.
  The dashboard and the offline report show a column "From code" in the tool-call table, in all seven languages.
  Data format: added to `vrsi/0.1`, both fields optional; a log without them is unchanged and valid; a reader
  built before 2026-12-30 rejects a log that uses them (`docs/data-format.md`, section 11). Guide:
  `docs/adapters.md`, section 2.2 (en + zh-CN). Installed `vrsi` grows to 1.48 MB in 120 files together with `vrsi watch` (measured; wheel 0.50 MB).
- **`vrsi watch`: follow the files of a running OpenEvolve or ShinkaEvolve search from a separate process**
  (request of the project owner, 2026-12-29: capture the information of an RSI loop in bypass mode;
  no format change). `vrsi watch STORE openevolve|shinka PATH --run NAME [--interval 5] [--once]` runs
  next to the search, reads the files the framework writes anyway every few seconds and records what is new. The
  search is not changed: nothing is imported into it, added to its configuration or written into its directory;
  the database is opened read-only. For OpenEvolve every `checkpoints/checkpoint_<N>` is read as it appears (once
  its `metadata.json`, written last, is complete), so a program a later checkpoint drops is still recorded with its
  code and lineage; each change of the program the framework tracks as best is one `decision`. Records are marked
  `obs`, the `adapter` record says `via` = `files`. No state file: the log says what is recorded, so a watcher
  started again writes only what is new; it stops between two reads on Ctrl+C or SIGTERM. Run next to a live
  OpenEvolve 0.4.1 search on the toy task of the test data (30 iterations, a checkpoint every 3, population limit
  6, trace off): 27 of the 31 programs and 7 changes of the best program recorded, where the last checkpoint holds 6
  programs. ShinkaEvolve was watched only in tests that add rows to a copy of the real run's database. Guide:
  `docs/adapters.md` section 7.3 (English and Simplified Chinese). Installed `vrsi` grows to 1.47 MB in 120 files
  (measured; wheel 0.50 MB).
- **`navigator.md`: one file that tells any coding assistant how to use vRSI** (request of the project owner,
  2026-12-22). No plugin, skills directory or framework is needed: the developer puts the file in the project and
  points the assistant to it (for example one line in `AGENTS.md` or `CLAUDE.md`). It says what vRSI does and does
  not do, where to download it and how to check a package, the rules of an integration, the minimal recording code,
  how to prove the result, where errors, debug output and crash dumps go, how to report a bug or a security
  problem, and where the two skills hold the details. It ships inside the package; `vrsi skill navigator [--to FILE]
  [--force]` writes it (default `./navigator.md`) and never replaces an edited copy without `--force`. The tests of
  the skills also check it: its example runs and its store verifies, every command and option it names exists, its
  lists of kinds and verdicts are the format's, the files it names exist, it names the package's version, and it
  stays at 200 lines or fewer, so that an assistant reads all of it.
  English only, like the skills. Installed `vrsi` grows to 1.45 MB in 118 files (measured; wheel 0.49 MB). The data
  format, recording and the dashboard are unchanged.

### Changed
- **Release 0.1.0a7** (approved by the project owner, 2027-01-02): version 0.1.0a7 for `vrsi`, `vrsi-center` and
  npm (`0.1.0-alpha.7`), also in `navigator.md` and `CITATION.cff`; the pages changed since 0.1.0a6 brought up to
  date in Japanese, Korean, Spanish, German and French (README command rows and section "How vRSI is engineered";
  `adapters.md` on programmatic tool calling, failed evaluations, `shown`, budgets and `vrsi watch`;
  `coding-tools.md` on `navigator.md`; `data-format.md` on the new fields and `run_end`; `debugging.md` on the log;
  `engineering.md`, `releasing.md` and the product card), code blocks identical to English; conformance manifests
  regenerated; quickstart run again. Footprint measured again: installed `vrsi` 1.51 MB in 120 files (wheel
  0.51 MB); recording 0.57 ms per candidate on this run of the shared cloud machine, within the spread seen
  before, so the card keeps its time and memory numbers.
- `vrsi import-openevolve` and `vrsi import-shinka` run again on the same files into the same run write nothing
  new (they added every measurement a second time). A measurement of a program is written only when the run does
  not yet hold as many measurements of that code and metric as the files give, and a best-program decision only
  when the best program differs from the last one recorded.
- **One log format for the whole package** (request of the project owner, 2026-12-27): output now follows one rule
  (requirement R15 in `docs/engineering.md`). A command prints its result on standard output and its errors on
  standard error; everything else goes through `logging.getLogger(__name__)`. The commands `vrsi` and
  `vrsi-center` write that log to standard error as `2026-12-27T12:40:01Z WARNING vrsi.core.recorder: message`;
  `VRSI_LOG_LEVEL` (default `INFO`, `DEBUG` with `VRSI_DEBUG`) and `VRSI_LOG_FORMAT` (`text` or `json`) change it
  (`docs/debugging.md`, "The log"). Moved to the log: the start messages of the dashboard and the centre node
  (address, certificate fingerprint, the warning about the default login, the insecure-debug banner), the
  dashboard's lock after failed logins, an unreadable accounts file, and the uplink's "sending metrics" / "metrics
  not sent" lines, which were on standard output and are now on standard error. Loggers are named after their
  module (`vrsi.core.recorder`, `vrsi_center.server`, ...), so a configuration of the logger `vrsi` still covers
  the library; the `vrsi: ` and `WARNING: ` prefixes in messages are gone because the logger name and level say it.
- A request that raises in the dashboard or the centre is logged with its traceback at `ERROR`, without the
  client's address (it was printed by the standard library with the address). The request log under
  `VRSI_DEBUG` no longer holds the client's address either.
- The centre node logs a warning for every metrics table it refuses (unknown certificate, sub-node in its own
  container, wrong size, not a metrics table, too many stores), with the sub-node's name, never its address.
- Crash dumps keep the values of `VRSI_LOG_LEVEL` and `VRSI_LOG_FORMAT`.
- Lint: ruff rules `T20` (no `print`), `TID251` (no `sys.stdout`, `sys.stderr`, `traceback.print_exc`,
  `logging.basicConfig`), `LOG` and `G` outside the command-line modules, tools, scripts and examples; new
  `tests/test_logging.py` checks the format and that every module logs under its own name.

### Documentation
- README (English and Simplified Chinese): new section "How vRSI is engineered" that lists the checks every change
  goes through (change audit, product card and release notes, output rule, format conformance, tests on the
  installed wheel, layout rules, signed releases, skills for coding assistants) and where each one lives.

### Engineering
- One command runs every quality check before a pull request: `python tools/change_audit/change_audit.py gates`
  (tests, ruff, mypy, bandit, then the change audit), the same checks a change record and CI run.
- Branch coverage has a floor: `fail_under = 90` in `pyproject.toml` (93 % on 2026-12-29). The tests gate of a
  change record and a CI job run the tests with `--cov` and fail below it.
- GitHub Actions in `ci.yml` and `release.yml` are pinned to a commit instead of a movable tag, with the version in
  a comment; no action changes version.
- `docs/engineering.md` (English and Simplified Chinese): the gate table names `gates` and the coverage floor; the
  known-gaps section no longer says that no package has been signed.

## [0.1.0a6] - 2026-12-23

Sixth alpha. Importers and one live adapter for the frameworks RSI loops are commonly built with: autoresearch,
GEPA, PenguinHarness, OpenEvolve, ShinkaEvolve and verl. The verl and autoresearch (`results.tsv`) imports were run
on files of real runs; the others are marked with what they were run against. The README has the sections a
journal's code check asks for, in all seven languages. The data format is unchanged (`vrsi/0.1`); recording,
statistics and decisions are unchanged.

### Changed
- **Release 0.1.0a6** (approved by the project owner, 2026-12-23): version 0.1.0a6 for `vrsi`, `vrsi-center` and
  npm (`0.1.0-alpha.6`); the README sections added for the journal's code check, the new adapter guide sections
  (`docs/adapters.md`, sections 4 to 8), the `vrsi[yaml]` extra and the new rows of the product card in Japanese,
  Korean, Spanish, German and French; conformance manifests regenerated, quickstart run again. Footprint measured
  again: installed `vrsi` 1.42 MB in 117 files (wheel 0.48 MB), from 1.32 MB, because of the new importers. The
  recording code did not change, so the card keeps its time and memory numbers (this run's times on the shared
  cloud machine varied between 0.53 and 0.89 ms per candidate).
- **README completed for a journal's code check** (request of the project owner, 2026-12-23): the English and
  Chinese READMEs now have the sections such a check asks for: a contents line, description, requirements (Python,
  optional packages with their lowest versions, Node.js, operating systems, hardware), usage instructions in
  numbered steps including how to load a store and its exports, code information (source layout), dataset
  information (vRSI ships no dataset; what the demo, the conformance suite and the test data are, and what a store
  holds), methodology (recording, encoding, verification, paired statistics, display), citation with the Zenodo
  DOIs, and licence and contribution. `CITATION.cff` lists the two Zenodo DOIs. The other five
  READMEs followed in the release. No change to code or data format.
- **CI runs the real GEPA searches** (request of the project owner, 2026-12-20): the test jobs with the `all`
  extras (Python 3.12 on x86-64 and ARM Linux) install GEPA 0.1.4, the version the adapter was run against, so
  the four tests of `tests/adapters/test_gepa_live.py` that run `gepa.optimize` are no longer skipped there.
  GEPA stays out of the package's dependencies and extras.
- **autoresearch import run on the `results.tsv` of a real session** (test of the project owner, 2026-12-22):
  karpathy/autoresearch at commit `228791fb`, driven by opencode 2.6.7 on one RTX 5070 Ti, a baseline and four
  experiments; `train.py` was changed before the baseline to run on that GPU. The five stored values and
  decisions equal the file, which is test data now. The guide and the product card say this for `results.tsv`;
  the `.auto/log.jsonl` reader stays experimental. No change to the importer's behaviour.
- **verl import run on the files of a real training** (test of the project owner, 2026-12-22): verl
  0.11.0.dev at commit `531dd74a`, GRPO on GSM8K with Qwen2.5-0.5B-Instruct, four validation files of 100
  lines. All lines were read and the 400 stored scores equal the files. verl scored every sample 0 in that
  run, so the pairing of score and sample was checked on the same files scored again with verl's own GSM8K
  scorer (`flexible` mode): 400 of 400 equal. The guide and the product card say this instead of
  "experimental"; six real samples are test data now. Found on the real files and written into the guide:
  verl's `uid` is a new value at every validation, so it cannot follow a sample. No change to the importer's
  behaviour or to the data format.

### Added
- **Import of the per-sample validation files of a verl training** (request of the project owner, 2026-12-20):
  `vrsi import-verl STORE DIR --run NAME` reads the `<step>.jsonl` files verl writes with
  `trainer.validation_data_dir` and records the score of every validation sample at every step, so `vrsi items`
  shows each sample over the training. A sample is known by the SHA-256 of its prompt, stored as a keyed
  pseudonym; no prompt, output or ground truth is stored and no curve is read. Per step one `artifact` of kind
  `weights` (the hash of the run name and step: the files hold no weights). Experimental: written against the
  source of verl 0.9.0 and tested with a directory built by hand in that form, not yet run on files a verl
  training wrote. No new dependency; the data format is unchanged. Guide in English and Simplified Chinese
  (`docs/adapters.md`, section 8).
- **Import of the programs of an OpenEvolve or ShinkaEvolve search** (request of the project owner, 2026-12-20):
  `vrsi import-openevolve STORE CHECKPOINT --run NAME [--trace evolution_trace.jsonl]` and `vrsi import-shinka
  STORE programs.sqlite --run NAME`. Per program one `artifact` of kind `code` whose id is the SHA-256 of the
  program's code, with the parent the framework wrote down, and one `eval` per metric with the number the
  framework stored (OpenEvolve: `combined_score` or the metric named; ShinkaEvolve: `combined_score` and
  `correct`); one `decision` for the program the framework tracks as its best. These frameworks keep one number
  per program, so a comparison rests on one measurement per side. An OpenEvolve checkpoint holds only the
  programs still in its population; the evolution trace, where the run wrote one, adds the others. Run against
  OpenEvolve 0.4.1 and ShinkaEvolve 0.0.8: one real search each on a toy task with a local stand-in for the
  language model; not yet run on a search with a real language model or task. No new dependency; the data format
  is unchanged. Guide in English and Simplified Chinese (`docs/adapters.md`, section 7).
- **Import of a PenguinHarness scoreboard** (request of the project owner, 2026-12-20): `vrsi import-penguin STORE
  scoreboard.yaml --run NAME` reads the evaluations of one agent on one model setting. Per Agent State version it
  writes one `artifact` (the hash of the agent id and version: the file holds no content), and per evaluation one
  `eval` per Run position with the score of that Run for every Case. No average of the file is stored: every mean
  in the store is computed from the Run scores, and the command prints how many averages of the file differ from
  the average of the scores they stand for. No `decision` is written, because the file holds none. Experimental:
  written against the format of `@penguinharness/rsi-workbench` 0.2.0 and tested with the example scoreboard
  that package ships and with files built by hand, not yet run on a scoreboard a real evaluation wrote. Reading
  YAML needs the new optional extra `vrsi[yaml]` (PyYAML, also part of `vrsi[all]`); the core stays without
  dependencies and the data format is unchanged. Guide in English and Simplified Chinese (`docs/adapters.md`,
  section 6).
- **Live recording of a GEPA search** (request of the project owner, 2026-12-20): `vrsi.adapters.gepa.GepaAdapter`
  is an object for GEPA's `callbacks` list. While the search runs it writes one `artifact` per candidate and per
  proposal (the hash of its text, also for a proposal GEPA rejects, whose text GEPA's state file does not keep),
  the per-item minibatch scores of parent and proposal, GEPA's decision with the reason GEPA gave, the per-item
  validation scores of every candidate added to the pool, merges with both parents, and at the end GEPA's choice
  of the best candidate with the other scored candidates as its family. It only listens; a failure is counted and
  never reaches the search. Candidate ids equal those of `tools/replay/import_gepa_state.py`. Run against GEPA
  0.1.4 with real `gepa.optimize` searches on a toy task without a language model (one and several proposals per
  iteration, merges): validation scores, lineage and best candidate in the store equal GEPA's result. Not yet run
  with a language model or inside DSPy. No new dependency (vRSI does not import GEPA); the data format is
  unchanged. Guide in English and Simplified Chinese (`docs/adapters.md`, section 5).
- **Import of autoresearch experiment logs** (request of the project owner, 2026-12-20): `vrsi import-autoresearch
  STORE FILE --run NAME` reads `results.tsv` as `program.md` of karpathy/autoresearch has the agent write it, and
  `.auto/log.jsonl` of pi-autoresearch. Per experiment it writes one `artifact` of kind `code`, one `eval` with the
  single number the benchmark gave (none for a crashed run) and one `decision` (`keep` as accept, any other status
  as reject), all marked as imported; the comparison recorded with a decision says that it rests on one measurement
  per side. The log holds no code, so an artifact id is the hash of the commit id or of the run's name and number,
  and the parent (the experiment kept last before the row) is marked as inferred. Descriptions are stored only with
  `--descriptions`; memory use, timing, secondary metrics and hook lines are not imported, and pi-autoresearch's
  `confidence` is copied into the decision's reason as its own number. Experimental: tested with the example table
  of `program.md` and a hand-built log in the form of pi-autoresearch 2.4.0, not yet run on a log from a real
  session. Read-only, no new dependency; the data format is unchanged (`vrsi/0.1`). Command texts in all seven
  languages; guide in English and Simplified Chinese (`docs/adapters.md`, section 4).

## [0.1.0a5] - 2026-12-17

Fifth alpha. Support for loops that optimise a compute kernel: a built-in template, a guide and an example, tried
on an NVIDIA GPU with Triton. One fix in the dashboard overview. The data format is unchanged (`vrsi/0.1`);
recording, statistics and decisions are unchanged.

### Added
- **Kernel optimisation** (request of the project owner, 2026-12-17). A built-in template `kernel-opt` for loops
  that rewrite a compute kernel and keep the faster version: kernel versions (`artifact` of kind `code`, only the
  hash of the source is stored), correctness, numerical error and latency on each dev test shape, the comparison
  with the parent, the decision, and correctness, error and latency on holdout shapes. Labels in all seven
  languages. A guide, `docs/kernel-optimisation.md` (English and Simplified Chinese), says which record holds which
  fact and gives the lines to add to a benchmark harness; latency is declared `lower_is_better`, and the
  evaluator id built from the harness's hash and the device makes the existing evaluator warning fire when the
  harness or the machine changes. vRSI does not compile, run or time a kernel and gains no dependency. The data
  format is unchanged.
- **Example `examples/kernel_opt`**: a loop that mutates its own row-softmax kernel, recorded through `kernel-opt`.
  It runs on a CPU with NumPy in a few seconds, or on an NVIDIA GPU with Triton (starting from `torch.softmax`).
  `run_kernel_test.py` checks that the store verifies and that every number and decision read back from it equals
  the loop's own, and lists from the store the holdout shapes on which an accepted kernel is wrong. Tested in CI
  where NumPy is installed.

### Fixed
- **Overview: holdout means of different metrics were mixed.** The "first → last" columns of the overview took
  the first and the last evaluation mean of a split whatever its metric, so a run with two metrics on its holdout
  could show, for example, a share as "first" and a latency as "last". There is now one series per split and
  metric, keyed `"<split> · <metric>"`, with `share` telling whether the means are shares. The change of a share
  is still shown in percentage points; the change of any other mean is shown in the metric's own unit.

### Changed
- Version 0.1.0a5 for `vrsi`, `vrsi-center` (requires `vrsi==0.1.0a5`) and the npm package (`0.1.0-alpha.5`);
  conformance manifests regenerated (only the writer version changes); quickstart re-run with 0.1.0a5. The kernel
  optimisation guide is now in all seven languages (machine-generated translations).

## [0.1.0a4] - 2026-12-15

Fourth alpha. One change for users: a warning when a paired comparison uses two different evaluators, added after
review of the SoftwareX submission. The data format is unchanged (`vrsi/0.1`); recording, statistics and decisions
are unchanged.

### Added
- **Warning when a paired comparison mixes evaluators** (decision of the project owner, 2026-12-14, answering a
  reviewer of the SoftwareX submission). Every comparison of a base and a candidate evaluation now names the
  `evaluator` of each and says whether they differ (`evaluators`, `evaluator_differs` in `vrsi compare`,
  `Recorder.facts` and the dashboard data; `evaluator` on each column and `evaluator_differs` on each comparison in
  `vrsi items --json`). Where they differ, vRSI shows a warning: in the dashboard and the offline report above the
  decisions table, the table of the first and the latest artifact and the item table, with ⚠ on the compared value;
  in `vrsi items` on a line under the column; in `vrsi compare` and `vrsi evidence` on standard error. Display only:
  no number, decision, `stats` record or evidence level changes, and no comparison is refused. Texts in all seven
  languages; documented in `docs/debugging.md` section 12 and `docs/data-format.md` (all seven languages). The data
  format is unchanged.

### Changed
- Version 0.1.0a4 for `vrsi`, `vrsi-center` (requires `vrsi==0.1.0a4`) and the npm package (`0.1.0-alpha.4`);
  conformance manifests regenerated (only the writer version changes); quickstart re-run with 0.1.0a4.

## [0.1.0a3] - 2026-12-14

Third alpha, the version the SoftwareX submission refers to. New: local crash dumps (off by default), a writer that
refuses writes from a forked child, the quickstart and FAQ, the stated limits in the README, and the options of the
example `examples/live_llm` used for the paper's tests. The data format is unchanged (`vrsi/0.1`).

### Added
- **Quickstart** (`docs/quickstart.md`, English and Simplified Chinese): install with pip, uv or npm, the simulated
  run, `vrsi verify`, the dashboard with its first login, the offline report, `vrsi items`, and a short loop of your
  own, with the line that records a model call made through an API. Every command on the page was run with 0.1.0a3.
- **What vRSI can and cannot do**, in the README (English and Simplified Chinese) and as section 8 of the product
  card (seven languages). Stated limits: robots, embodied vision-language-action models and edge devices have
  reserved interfaces only; vRSI fits loops with a bounded evaluation on a fixed set of items best; open-ended
  loops can be recorded but the dashboard has no view made for them; there is no ready-made adapter for OpenAI or
  Anthropic SDK calls. This replaces the README section "What vRSI is not".

- **Several processes** (`docs/quickstart.md` section 7 and the new `docs/faq.md`, English and Simplified Chinese):
  only the process that decides (the control loop) records; workers and evaluation subprocesses return their results to
  it. A second writer on the same store is refused with `StoreLocked`, never merged; a `Recorder` writes only in the
  process that opened it; independent loops use one store each and can be watched together on a centre node. The FAQ is linked
  from the README (English and Simplified Chinese).
- **Example `examples/live_llm`: options used by the SoftwareX paper's tests.** `--task gsm8k --data test.jsonl`
  (a fixed seeded draw of GSM8K test items, exact check of the final number; new file `tasks.py`, the 24 game moved
  behind the same interface and gives the same decision digest as before), `--no-think` (asks Ollama or vLLM not to
  think before answering), and `--retry` (after the loop, the start and the final best candidate answer again the
  holdout items they got wrong, recorded as a second `eval` with `attempt: 2`, `after` and `feedback`; never used for
  a decision; `result.json` compares first attempts only). The fake model of `--mock` answers word problems too.
  Example code only; the `vrsi` package is unchanged by this entry.
- **Local crash dumps, off by default** (requested by the project owner, 2026-12-12). With `VRSI_CRASH_DUMP=1` or
  `vrsi --crash-dump <command>`, an unexpected error of a command writes one JSON file to a local directory
  (`VRSI_CRASH_DIR`, else `~/.local/state/vrsi/crash/`, `%LOCALAPPDATA%\vrsi\crash\` on Windows), owner-only on Linux and macOS, before
  the usual traceback. It holds versions, OS, command and options, and the traceback; host name, user name and paths
  are replaced by placeholders, and it holds no log record, payload, key or passphrase. Nothing is sent. The newest 20
  are kept (two dumps within one clock step get different names; on Windows the clock moves in steps of about
  15 ms). New command `vrsi crash-report list|show|delete` to read a dump before sharing it and to delete dumps.
  Without crash dumps on, an unexpected error now ends with one line saying how to turn them on. Messages in seven
  languages; guide in `docs/debugging.md` section 8 (English and Simplified Chinese).

### Fixed
- **A child process can no longer break the hash chain through an inherited writer.** A process started with `fork`
  inherits an open `Recorder` (or `LogWriter`, `BackgroundWriter`) together with its lock, so the lock did not stop it:
  a write from the child gave two processes the same sequence numbers and broke the chain beyond repair. The writer
  now remembers the process that opened it and refuses a write, a queued write or a wait from any other process with
  `StoreLocked`; a `Recorder` counts and logs it like any record it cannot write (raises with `strict=True`). Closing
  the inherited copy in the child writes nothing and leaves the parent's lock held.

### Changed
- **Version 0.1.0a3** for `vrsi`, `vrsi-center` (which requires `vrsi==0.1.0a3`) and the npm package `@vrsi/vrsi`
  (`0.1.0-alpha.3`); `CITATION.cff`, the status line of the seven READMEs, the product card (seven languages), the
  installation and package-check pages and the conformance manifests name the new version.
- **Japanese, Korean, Spanish, German and French documentation brought up to date** (machine-generated, not yet
  reviewed by native speakers): new pages `quickstart.md` and `faq.md`, the crash-dump part of `debugging.md`
  section 8, the crash-dump row and the quickstart link of the product card, and in each README the section on what
  vRSI can and cannot do, the install commands with `--pre`, the `vrsi crash-report` row and the `--crash-dump` flag.
  The English and Chinese quickstart and FAQ link to all seven languages.
- README install commands (all seven languages) say `pip install --pre vrsi` and
  `uv pip install --prerelease=allow vrsi`, because the published version is an alpha, and no longer say that the
  package may be unpublished.
- The product card (seven languages) and the notes of 0.1.0a1 no longer announce an improvement planned for a later
  version. The memory limit of the dashboard is still stated where it was.

## [0.1.0a2] - 2026-12-10

Second alpha, on the day of the first. The Python code is the same as in 0.1.0a1. The reason for a new version is
the npm package: it is published for the first time, under its new name `@vrsi/vrsi`, and one signed manifest
covers the PyPI packages and the npm package of this version. 0.1.0a1 stays on PyPI with its own signed manifest.

### Changed
- **The npm package is named `@vrsi/vrsi`** (decision of the project owner, 2026-12-10). The npm registry refused
  the name `vrsi` as too similar to an existing package, so nothing was ever published under that name. Install
  with `npm install @vrsi/vrsi`, load with `require("@vrsi/vrsi")`; the command is still `vrsi`. The Python
  packages keep their names.
- **0.1.0a1 is signed.** The project owner signed the manifest of 0.1.0a1 with the release key on 2026-12-10;
  manifest and signature are attached to the release `v0.1.0a1` on GitHub. `vrsi_verify.py package` with the four
  files from PyPI, the public key and the fingerprint reports "verified" (status 0). `docs/verify-package.md` and
  the product card (seven languages each) no longer say that nothing is signed. The installation page (seven languages) says that the packages are
  published and that pip needs `--pre` or the version for an alpha.
- `docs/releasing.md` (English and Simplified Chinese): what the first PyPI release taught about trusted
  publishers. Both projects need identical publisher values, and a pending publisher creates one project per run.

### Fixed
- Release workflow: `npm publish dist/vrsi-*.tgz` was read by npm as the GitHub repository `dist/vrsi-...tgz`, so
  the npm job of the 0.1.0a1 release stopped before anything was published. The path is now `./dist/...`.

## [0.1.0a1] - 2026-12-10

First public version (alpha), for Linux first. Tested on the hosted test run of 2026-12-10 on Linux (x86-64 and
ARM64, glibc and musl), Windows and macOS.

**Known limit of 0.1.0a1** (decision of the project owner, 2026-12-10: the alpha is released as it is and says so).
The dashboard holds the whole store in memory and does not load details on demand: about 35 KB per candidate, about
3.5 GB at 100,000 candidates ([product card](docs/spec-card.md), section 4). Recording and `vrsi verify` are not
affected.

### Added
- **Release key.** The project owner created the release key on their own machine on 2026-12-10. The public key is
  `vrsi-release.pub` in the repository (also in the sdist); its fingerprint,
  `4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`, is in `README.md`, `SECURITY.md` and
  `docs/verify-package.md`. No package has been signed yet: the manifest of a release is signed after the Release
  workflow has built the packages.
- **Product card** (request of the project owner, 2026-12-10): `docs/spec-card.md` (English and Simplified Chinese),
  one page with the systems and processors and how far each was tested, the minimum configuration, security, and
  measured memory, processor and disk use for runs of 1,000, 10,000 and 100,000 candidates. The numbers come from
  the new `tools/audit/footprint.py`. Rule of the project owner, now requirement R14: every change updates the
  product card and these release notes. `change_audit.py record` refuses a change that does neither, unless it is
  given the reason (`--spec-card-unchanged WHY`, `--release-notes-unchanged WHY`); the record keeps the answer under
  `companions`.
- **The same item across evaluations** (direction of the project owner, 2026-12-10: the core of RSI is the course of
  one question from a wrong answer to a corrected one). New command `vrsi items STORE --metric M` (`--split`,
  `--lineage`, `--path`, `--item`, `--evals`, `--limit`, `--json`) and a new dashboard and report card: one row per
  item, one column per `eval` record in log order, items matched by id across item indexes; counts of items by first
  and last recorded result; items up and down between neighbouring evaluations; every column opens its log line.
  No rule: the view shows recorded results only. `docs/debugging.md` section 12.
- **Format: attempts and feedback on `eval`** (decision of the project owner, 2026-12-10, option A). Three optional
  fields, added to `vrsi/0.1`: `attempt` (which attempt at these items), `after` (the `eval` of the attempt it
  follows) and `feedback` (`kind`: none, verdict, error, hint, reference, critique, other; `items`: which items were
  shown something; `hints`: the hash of what each was shown, never the text). `Recorder.eval` takes `attempt`,
  `after`, `feedback`, `hints`, `private_hints`. The item view marks later attempts, compares each with the attempt
  it follows and marks the items that were shown something; `vrsi trace` follows `after`. Logs without the fields
  are unchanged; a reader built before this change rejects a log that uses them. `docs/data-format.md` section 6.2.
- **A second skill for coding assistants: `vrsi-adapter`** (request of the project owner, 2026-12-09). It teaches an
  assistant to write, test and package an adapter for a framework with the adapter SDK: when an adapter is the right
  form, its rules, the steps from `vrsi adapter new` to a passing contract test against the real loop, the ways to
  connect, and what each failing check of `check_adapter` means. Its example is run by the tests. `vrsi skill
  install` now copies both skills (`vrsi/` and `vrsi-adapter/`) into the tool's skills directory, and the one plugin
  `vrsi` holds both. In Python, `vrsi.skill.target()` now returns the skills directory and `vrsi.skill.install()`
  takes it (before: the directory of the single skill); `vrsi.skill.SKILLS` names the skills.

- **Colours and the template author's own rules on the state machine** (no change to the data format).
  - Recorded facts are coloured: verdicts of the decisions in a state, records with an outcome other than `ok`,
    moves and record types the template does not have, a failed verification, and the age of the latest record as
    plain text. No threshold of vRSI's is applied to any of them.
  - New optional template section `[alerts]`: rules written by the author of the template (`stage`, `move`, `quiet`,
    `streak`; one number, one comparison, one fixed value; level `info`, `warn` or `alarm`). The dashboard lists every
    rule with the number it read and marks the stage or arrow of a rule that holds, labelled as the rules of the
    template's author. vRSI ships no rule and the built-in templates have none; a rule is display only and never
    stops, gates or changes the loop. Templates without `[alerts]` keep their hash. `vrsi.templates.alerts`;
    `docs/templates.md` section 4.1 and `docs/debugging.md` section 11 (English and Simplified Chinese).
  - The live page reads the state machine again every 30 seconds, for the age of the latest record and `quiet` rules.
- **A skill and plugins for coding assistants.** `vrsi` ships one Agent Skill (`SKILL.md` and three reference
  files) that tells a coding assistant how to record a loop with the library and which rules to keep: record beside
  the loop, no raw content, results per item, verify afterwards. `vrsi skill install TOOL [--user]` copies it to
  where Codex, Claude Code, WorkBuddy (CodeBuddy Code), opencode, VS Code, Trae, Antigravity or Gemini CLI reads
  skills; `vrsi skill plugin TOOL DIR` writes a local plugin (Claude Code, Codex, WorkBuddy) or extension (Gemini
  CLI) and prints the tool's install commands; `vrsi skill list` shows the directories. Nothing is downloaded or
  published, and the plugin holds no code. The skill's examples run in the tests and its commands and options are
  checked against the command line. `vrsi.skill`; `docs/coding-tools.md` (English and Simplified Chinese).
- **State machine of the run** in the dashboard and the report (no change to the data format). The diagram by the
  run's template became a state machine: every stage is a state, every arrow carries how often a record in one stage
  came directly after a record in another, and the state of the latest record is highlighted and follows the log.
  With a template, each arrow says whether the template draws it: arrows of the template that never happened carry
  `0`, moves the template does not draw are marked *not in template*, without a verdict on either. Runs without a
  template get the same card from the stages that have records. Boxes and arrows open the log lines behind them. A
  slider shows the machine after the first *n* records of the run (`GET /api/v1/flow?run=...&upto=n`). There is no
  view by round: the format has no field that names the round of a record. `vrsi.dashboard.machine`;
  `docs/debugging.md` section 11 (English and Simplified Chinese).
- **Reading finished supervised fine-tuning runs from files** (no change to the data format):
  - `vrsi import-train STORE DIR --run R`: the output directory of a full fine-tuning (no PEFT adapter). Hashes the
    weight file and imports the loss curve from `trainer_state.json`; when the directory has none, the state of its
    highest-numbered `checkpoint-<step>` directory is read and named. `vrsi.adapters.train_dir`.
  - `vrsi import-scalars STORE FILE --run R`: a training log of numbers per step in JSONL or CSV (for tools with
    their own log, such as Megatron-LM, after export). Lines without a usable step are skipped and counted.
    `--train ID` adds a file to an existing training. `vrsi.adapters.scalars`.
  - `vrsi import-lm-eval STORE FILE --run R --artifact ID --split SPLIT`: per-document results from an
    lm-evaluation-harness samples file as `eval` records. Documents, prompts and answers are not read into the log.
    `vrsi.adapters.lm_eval`.
  - Built-in template `sft-data`: data recipe, training, weights, evaluation, decision, for loops that change the
    training data each round.
  - Documentation in seven languages (`docs/adapters.md` sections 1.3, 1.4 and 3).
  - Tests use files written by the real tools: transformers 5.27 (full fine-tuning on CPU) and lm-eval 0.4.13.

- **Top-down engineering rules, an audit of every change, and package verification for customers.**
  `docs/engineering.md` (seven languages) sets the levels from mission to customer, the requirements R1 to R13 with
  the check behind each, the life of a change, the review checklist and the quality gates.
  `tools/change_audit/change_audit.py` keeps `audit/baseline.json` (SHA-256 of every file at the audited starting
  state) and one record per change in `audit/changes/` (reason, author, file hashes before and after, high-risk
  files, results of tests, lint and type check, review). `check` fails when any file is not in a recorded state,
  when records do not follow one another, or when a reviewed record was edited; `check --release` also needs every
  record approved by someone other than its author. It needs neither git nor a hosting service; CI, the Release
  workflow and `tools/hooks/pre-push` run it.
  `tools/verify/vrsi_verify.py` is the customers' checker: one file, standard library only, seven languages.
  `package` compares package files with a release manifest and checks the manifest's Ed25519 signature against the
  maintainers' public key and its fingerprint; `installed` compares the installed package file by file. Exit status
  0 verified, 1 failed, 2 cannot run, 3 integrity only (no key given). `tools/release/make_release.py` writes the
  manifest (package hashes, the wheel's file list, the change-audit state), creates the release key and signs; it
  refuses to sign a build whose change audit has problems. Guide: `docs/verify-package.md` (seven languages). No
  release key exists yet.
- **Centre node (`vrsi center DIR`).** One page, behind a login, for the metrics of many sub-nodes: the latest table
  of every store, CSV export, numbers only. The centre has no code that opens a store. Guide: `docs/center.md`
  (7 languages).
- **Uplink (`vrsi uplink STORE --center HOST:PORT ...`).** A process on the sub-node that sends the store's metrics
  table every 30 seconds over TLS 1.3. Each side accepts exactly the certificate file of the other side; RSA keys are
  refused. `vrsi cert NAME` makes a P-256 key and certificate (needs `vrsi[crypto]`, or use OpenSSL). A sub-node in
  the centre's own network namespace (same container) is refused on both ends.
- **Metrics table (`vrsi.metrics`, `vrsi metrics STORE`, format `vrsi-metrics/1`).** One flat CSV table of counts and
  numbers per run and stage; nothing of a record's content. Both pages export it (`GET /api/v1/metrics.csv`); it is
  the only export a page has. `vrsi.metrics.from_csv` reads it back strictly.
- **The dashboard draws a run by its template.** A run set up from a template gets a card with the template's
  stages, arrows, positions and icons, filled with numbers counted from the run's records; a box opens the latest
  log lines behind it, live and in the offline report. Only the exact recorded version is drawn: when the machine
  does not hold it, the page says so. `GET /api/v1/summary` carries it as `template`, `GET /api/v1/flow` refreshes its
  numbers; no new route, the server stays read-only.
- **Icons (`vrsi.icons`).** 18 built-in stage icons; a template may name its own PNG or JPEG files by path in
  `[icons]` (at most 256 KiB, type read from the file's first bytes, never from its name). An image that cannot be
  shown is named on the page and replaced by the default icon. The page receives the image, never the path. A
  stage's `icon` must now be a built-in name or one the template defines.
- **Templates (`vrsi.templates`, `vrsi template`): one CSV file describes one kind of RSI loop.** A template names
  the sources that report a loop and their adapters (`[sources]`, `[params]`) and the diagram to show for it
  (`[stages]`, `[edges]`, `[tiles]`, `[labels]` in seven languages, `[icons]` as file paths). Reading is strict: an
  unknown section, column, record type or field, a dangling reference or a cell a spreadsheet would run as a
  formula makes the whole file invalid, with every problem listed. Comma, semicolon and tab separators and a byte
  order mark are accepted; the content hash does not depend on them. Four built-in templates, all marked
  `experimental`: `generic`, `selftrain`, `hf-lora`, `claude-code`. Your own templates are kept as numbered,
  never-overwritten versions in a library directory (`VRSI_TEMPLATES`). `vrsi template
  list|show|validate|new|import|export|use`; `vrsi.attach(template, store, run=...)` sets a run up and gives the
  adapter objects. A template never installs or downloads an adapter: a missing one is named together with the
  `vrsi adapter new` command that starts it, and an adapter of a separately installed package is loaded only when
  named in `allow=`. Guide: `docs/templates.md` (seven languages).
- **Format: record type `template`** (`template`, `hash`): which template, in which version, a run was set up
  with. Additive; counted as a setup record by the process diagram. JSON Schema and conformance vectors regenerated.
- **The process diagram reads adapter declarations.** With an `adapter` record in the run, an empty box says whether
  the adapter reports that record type and reported nothing ("not recorded") or the type is outside what the adapter
  reports (dotted box, "outside the adapter's view"). A declared record type gets its box before its first record;
  a line under the diagram names the adapter and what it declared. `adapter` records themselves are counted as setup
  records, not drawn as a stage. `flow()` returns `unseen` and `adapters` in addition.
- `examples/live_llm/`: a loop in which a local language model rewrites its own playbook for the 24 game,
  recorded live by vRSI including model calls; replay protocol that checks non-interference on non-deterministic GPUs.
- `examples/live_selftrain/`: a small weight-updating self-training loop (4x4 sudoku, CPU, no downloads) recorded
  live by vRSI, with a three-run protocol that checks non-interference, overhead, store integrity and fidelity.
- **Adapter SDK (`vrsi.sdk`): an adapter for a new RSI environment is one small class.** Subclass
  `vrsi.sdk.Adapter`, declare what it can see (`name`, `via`, `observes`, `roles`) and write one `on_...` method per
  event of the loop. The base class enforces the bypass contract: it records in observe mode only, every hook returns
  `None`, and an exception in a hook, a failed write or a store that cannot be opened is counted in `adapter.errors`
  and never reaches the loop (`strict=True` raises, for development). `adapter.watch(fn, hook)` reports the calls of
  a function of a loop that has no callbacks. Guide in seven languages: `docs/adapter-sdk.md`.
- **Adapters declare what they can observe.** New record type `adapter` (`name`, `version`, `via`, `observes`,
  `roles`), written once per adapter and run; `Recorder.declare_adapter()`, `vrsi.sdk.declared(view, run)` and the
  `adapters` entry of the dashboard summary. A viewer can tell a stage that is outside an adapter's reach from a stage
  that had nothing reported. The shipped adapters (`hf-trainer`, `peft-dir`, `claude-code`) write their declaration.
- **Adapter test kit**: `vrsi.sdk.testing.check_adapter(AdapterClass, run_loop, expect=...)` runs a loop without the
  adapter, with it, with failing writes and with a store that cannot be opened, and checks ten properties: same
  result as without the adapter, no failures, valid log, written types equal declared types, counts and means equal
  the loop's own, survival of write failures, no added network use.
- `vrsi adapter new NAME` writes a starting adapter and its contract test (which passes as written);
  `vrsi adapter list` lists adapters that installed packages register under the entry point group `vrsi.adapters`,
  from package metadata, without importing them. `vrsi.sdk.installed()` and `vrsi.sdk.load(name)`.
- **Training is part of the data flow (full fine-tuning, LoRA, QLoRA).** Three new record types: `train` (adapter
  settings, quantisation of the base model, hyperparameters, example count, parameter counts), `train_log` (loss and
  other logged numbers per step; NaN and infinite values are kept by name) and `train_end`. Artifacts get an optional
  `train` field that links weights or an adapter to the training that produced them. `Recorder.train()`,
  `.train_log()`, `.train_end()`. `vrsi.adapters.hf.trainer_callback(rec)` records a Hugging Face `Trainer` run live
  (reads `model.peft_config` and `model.config.quantization_config`); `vrsi import-adapter STORE DIR` and
  `vrsi.adapters.peft` import a finished PEFT adapter directory, whatever tool wrote it, without importing any
  training library. Quantisation is not stored in an adapter directory, so it is recorded only when observed live or
  given with `--quant-bits`.
- **Tool calls of an agent harness are part of the data flow.** New record type `tool_call`: tool, MCP server, agent
  type, outcome (`ok`, `error`, `denied`), duration, sizes, and keyed hashes of input, result, session id and call id;
  never the input or the result. `Recorder.tool_call()` and the lossless decorator `@rec.tool()`.
  `vrsi hook claude-code STORE` records Claude Code tool calls through its `PostToolUse`, `PostToolUseFailure` and
  `PermissionDenied` hooks: each call is appended to a spool, and the spool is written into the log in one segment
  when a turn or the session ends (`--flush` does it by hand; `--settings` prints the settings to register it).
- The dashboard and the report show a training table (settings, loss first and last, loss curve, end, outputs) and a
  tool-call table per tool; both are traceable to their records and list what was not recorded. Guide in seven
  languages: `docs/adapters.md`.
- **Process diagram of the loop.** The single-run view of the dashboard and of the report starts with a diagram built
  from the run's records: one box per stage (candidates, evaluate, compare, decide, accepted, and more where recorded),
  the counts read from that stage's records, and arrows that count recorded links between stages ("20 / 21 artifacts
  have an evaluation"). A stage without records is drawn dashed as "not recorded"; the stage that wrote the most
  recent record is highlighted; a click on a box opens its latest records in the trace panel. The live dashboard
  re-reads the diagram (`GET /api/v1/flow?run=...`). New module `vrsi.dashboard.flow`; the summary
  carries the diagram as `flow`. Read-only; no format change.
  The diagram adapts to the loop: the stages every loop shares are always drawn; propose, reuse queries and other
  model calls only when the run has such records or declares the stage (`mode` = `reuse`), otherwise they are named
  under the diagram; a record type without a stage definition gets a box of its own. The page computes the layout
  from the boxes and arrows it is given.
- **Every number can be traced to the log lines it was computed from.** `vrsi trace STORE <id|prefix|seq>` prints a
  record and the records behind it, each with its segment file and line number, the SHA-256 of that line, whether it
  links to the line before it, its origin, the fields vRSI computed itself, and a recomputation of the stored value
  from the per-item results. In the dashboard and the offline report the numbers are clickable and open the same
  information (`GET /api/v1/trace?id=...`; reports embed the records of the single-run view). New module `vrsi.core.trace`.
- **Origin of the data is recorded and shown.** `Recorder(source="obs"|"inf"|"imp")` sets the origin of a recorder's
  records; every recording call takes `src=` and `inferred=[field, ...]`. New optional envelope field `inferred`.
  The dashboard has a card "Where the data comes from" (records by origin, fields marked inferred) with a list of
  what the run did not record. The 1.0 replay importer now writes `src` = `imp` (it wrote `obs` before).
- **Run environment for debugging.** New record type `env`, one per recorder session: OS, CPU architecture, Python,
  vRSI and ML package versions, CPU count, process id, git commit, and the host name as a keyed pseudonym. Host name,
  user name, directories, masked command line and a few environment variables go to a local file
  `context/<hex>.json` that is not part of the log, is never exported, and can be deleted (`vrsi env STORE --erase`,
  recorded as `erase` with the new target `context`). `vrsi env STORE` prints the sessions; the live dashboard shows
  them; `vrsi report --include-host` embeds them. Levels: `Recorder(context="host"|"basic"|"off")` or `VRSI_CONTEXT`.

- Splits side by side: the single-run view has a table "First artifact and latest accepted artifact, split by
  split" (items compared, both scores, change, items gained and lost, p) so that a gain on the split used for
  selection and the result on a held-out split are read together; every decision row lists the same facts for
  each split that has a paired evaluation (`by_split`).
- `vrsi.core.facts.facts_for()` / `Recorder.facts()`: per-split recorded facts of a candidate versus a base.

- Dashboard: an "All runs" overview above the single-run view. Runs are grouped by a run label (default
  `condition`); per group and per run it shows steps (decision families), steps with an accepted change, accepted
  changes by recorded evidence level, accepted changes below E2, and the first and last score on every non-dev split.
  New endpoint `GET /api/v1/overview` (same token and Host checks) and `vrsi.dashboard.summary.overview()`.
- Dashboard, single run: decisions by verdict and evidence level; the lineage chart shows one column per step
  (decision family) with one dot per decision, so a run with hundreds of candidates fits on one screen; the decision
  table shows `p_adj`, `family_size`, step and gate.
- `vrsi report --aggregate-only [--group-by LABEL]`: a single offline HTML file with the overview only (counts and
  means; no artifact hashes, no per-candidate rows). The default report now holds the overview plus one run.
- Dashboard and offline report in seven languages: English, Simplified Chinese, Japanese, Korean, Spanish, German
  and French. Readers switch in the page (the choice is remembered in the browser). The default comes from
  `vrsi serve --lang` / `vrsi report --lang`, else the `VRSI_LANG` environment variable, else the browser language.
  Translations ship in the package (`dashboard/static/i18n.js`); nothing is fetched. Data values stay as recorded.
- Command line output in the same seven languages: messages, `--help` texts and the evidence explanations ("next
  level needs", also in the dashboard). The language is `VRSI_LANG`, else the system locale (`LC_ALL`, `LC_MESSAGES`,
  `LANG`), else English. JSON output, record contents, exit codes and option names do not change. New module
  `vrsi.i18n`; catalogs are JSON files in `vrsi/locale/`. The Python API returns English unless a caller activates a
  language (`vrsi.i18n.using("de")`). Not translated: argparse's own error messages, exception texts raised inside
  the library, and the output of `vrsi verify` after "error:" / "warning:".
- Documentation in the same seven languages: the README (`README.<lang>.md`) and the pages under `docs/`
  (`docs/<lang>/`: installation, debugging, security, GDPR, test environment, releasing, data format). Every page
  has a language switcher. Code blocks, commands, field names and messages quoted from the tools are identical in
  all languages. The English data format specification is the normative one. The translations are machine-written
  and have not yet been reviewed by native speakers.

- `vrsi.core.stats.bh` and `vrsi.core.stats.bh_adjust`: Benjamini-Hochberg step-up and adjusted p-values, with an optional
  `family_size` (hypotheses not listed count as p = 1).
- Multiplicity-aware evidence: `Recorder.decide(..., family=, members=, family_size=)`. Decisions gain the optional
  fields `family`, `family_size` (all proposals of the step, including ones that produced no candidate) and `p_adj`
  (BH-adjusted dev p-value); evidence level E2 then requires `p_adj <= alpha`. Format `vrsi/0.1` stays readable:
  the fields are optional.
- `tools/replay/`: read-only importer and verifier that replay the 69 runs of paper 1.0 into vRSI and recompute
  the sign test + BH gate (15,987 candidates, 0 mismatches).

- `tools/replay/import_gepa_state.py`: read-only importer for public GEPA run directories (restricted pickle reader).
- Metric declaration field `exact` (optional): deterministic score on the complete target. A positive dev gain is
  then E2 without a test, and E2 is the highest level.
- `Evidence.contradicted` and `Evidence.exact`.

### Changed
- Documentation in Japanese, Korean, Spanish, German and French brought up to date with the English pages for the
  alpha (step 3 of the release checklist): new pages `coding-tools.md` and `spec-card.md`; the state machine, the
  item view and the `[alerts]` rules; attempts and feedback in the data format; the `vrsi-center` package; the
  corrected installation page. The translations are machine-generated and not reviewed by native speakers.
- **The version is now `0.1.0a1`** (decision of the project owner, 2026-12-10): the first release is an alpha and
  says so in its number. `vrsi` and `vrsi-center` are `0.1.0a1`; the npm package is `0.1.0-alpha.1`, which is how
  semantic versioning writes the same thing. The Release workflow compared the Python and the npm number letter by
  letter and would have refused every pre-release; it now compares them in that form, and a test does the same.
  The data format is still `vrsi/0.1`. Nothing is published yet.
- **The centre node is a package of its own, `vrsi-center`** (decision of the project owner, 2026-12-08). It holds
  the centre node, the sender of a sub-node and the encrypted link, with the command `vrsi-center serve | uplink |
  cert` (before: `vrsi center`, `vrsi uplink`, `vrsi cert`) and the Python package `vrsi_center` (before:
  `vrsi.center`, `vrsi.metrics.uplink`, `vrsi.security.link`). `pip install vrsi` alone now installs no code that
  listens beyond its own machine or connects to another one; `tests/test_layout.py` checks this. The metrics table,
  `vrsi metrics` and the CSV export of the dashboard stay in `vrsi`. Source in `packages/vrsi-center`; released
  together with `vrsi` in the same version. `vrsi.i18n.translator` gives a separately installed package its own
  message catalogues; the centre page's texts moved to `center-i18n.js` in that package.
- **Evidence levels and reuse mode are outside the core** (same decision): `vrsi.interpret` (before:
  `vrsi.core.evidence`) and `vrsi.reuse` (before: `vrsi.core.reuse`). Recording, verifying and showing facts does not
  load them; `vrsi.Evidence`, `vrsi.evidence_for`, `vrsi.ReuseClient` and `vrsi.Advice` are no longer names of the
  top-level package (use `vrsi.interpret` and `vrsi.reuse`). Which comparison a decision's `stats` record describes is
  now chosen from the recorded evaluations alone (`vrsi.core.facts.decision_comparison`), no longer by the evidence
  code; the records written are the same as before. `Recorder.decide` computes and returns the evidence object
  only for a recorder created with `interpret=True`; any other recorder returns `None` there and never loads
  `vrsi.interpret` (ask with `Recorder.evidence`, which takes the recorded `p_adj`).
- **Documentation upkeep** (decision of the project owner, 2026-12-08): between releases only the English and
  Simplified Chinese pages are updated with each change; the pages in Japanese, Korean, Spanish, German and French
  are brought up to date before a release (`docs/engineering.md` section 3, `docs/releasing.md` step 3). The user
  interface and the command line stay in seven languages with every change.

- **The dashboard needs a login instead of the token in the URL.** User name and password; a new dashboard starts
  with `admin` / `admin`, which keeps working until it is changed, with a warning on the page and at start-up. The
  file `<store>/keys/dashboard-users.json` holds a salt and the scrypt hash per user, never the password. A login is a
  session cookie (`HttpOnly`, `SameSite=Strict`, 8 hours, kept in memory). The page has an *Account* card to change
  user name and password and to log out. `POST` is accepted for `/login`, `/logout` and `/account` only, and only from
  the page itself. Without a login the data routes answer 401 (before: 403). `make_server` no longer has a token;
  the policy field `dashboard_token_ttl_s` is now `dashboard_session_ttl_s`.
- **vRSI can now send over the network, when you start it.** "No network code" no longer holds: `vrsi uplink` and
  `vrsi center` (below) use the network, both only when started, both TLS 1.3 only. The store dashboard still binds
  to loopback only, and there is still no telemetry.
- **The dashboard's read interface has a version: `/api/v1/...`.** `summary`, `overview`, `trace` and `flow` moved
  from `/api/` to `/api/v1/`; the unversioned paths are gone (nothing was published). New `GET /api/v1/events`: a
  `text/event-stream` that sends one `log` event when the log files change, carrying the size of the log and nothing
  from the records. The page follows it instead of asking every 5 seconds. At most 8 streams at once; a stream ends
  after 5 minutes or when the login is no longer valid, and the browser connects again.
- **Source layout by responsibility.** The modules that lay flat under `vrsi/` moved into packages: `vrsi.core`
  (format, store, recorder, views, statistics, GDPR tools, the LLM usage mapping), `vrsi.security` (encryption,
  zero trust), `vrsi.exporters`, `vrsi.hooks` (the Claude Code hook, before `vrsi.adapters.claude_code`) and
  `vrsi.cli`. Files moved, logic unchanged; `import vrsi` and the `vrsi` command work as before. The old module
  paths (`vrsi.store`, `vrsi.cli`, ...) are gone without aliases, since nothing was published. Tests moved into
  the same directories, and `tests/test_layout.py` checks which package may import which.
- `vrsi.cli.common` holds what the command groups share (exit codes, opening a store, reading its key);
  `vrsi.cli.template` is the first command group in a file of its own.

- The GEPA importer (`tools/replay/import_gepa_state.py`) and the two live examples (`examples/live_selftrain/`,
  `examples/live_llm/`) create their recorder with `interpret=True`, because they report vRSI's evidence level of each
  decision and that level is stored only on request. The GEPA importer also marks its records as imported
  (`source="imp"`) and records no run environment of the importing machine (`context="off"`), like the paper 1.0
  importer. The explanations of the evidence rules for contradicted gains and exact metrics are translated in the six
  other languages, and the data-format spec and README of those languages describe both rules and the versioning rule
  for enumeration values.
- `stats.evals` lists the base evaluation and the candidate evaluation (it listed the candidate evaluation only).
- `/api/v1/summary` rows carry the ids of the records behind them (`id`, `rec`, `eval`, `stats`, `evals`) and `src`.
- **vRSI records and shows facts; evidence levels are an opt-in interpretation.** By default the log, the dashboard,
  the offline report and the command line hold recorded facts only: verdicts, scores on every split, items gained
  and lost, p-values. Evidence levels E0-E4 stay available, always labelled "vRSI's interpretation", and are off
  until asked for:
  - `Recorder.decide()` no longer writes `decision.evidence` unless the recorder was created with
    `interpret=True`. The `stats` record, `p_adj`, `family` and `family_size` are written as before. The format
    `vrsi/0.1` is unchanged (`evidence` was already optional); the spec now says it is an interpretation that
    writers leave out by default and readers must show apart from the facts.
  - Dashboard and report: a switch "Show vRSI's interpretation" (off by default; `vrsi serve --interpretation` and
    `vrsi report --interpretation` start with it on). Without it the page has no evidence levels: the overview
    shows decisions by verdict, the lineage is coloured by verdict, and the decision table lists the facts.
    A report written without `--interpretation` does not contain the levels at all. A level that is not stored
    in the log is computed from the facts when the switch is on (at alpha 0.05).
  - `GET /api/v1/summary` and `GET /api/v1/overview` return `evidence`, `levels`, `accept_levels`, `accepts_weak`,
    `weak_below` and `why_not_next` only with `?interpret=1`; `evidence_now` is gone (`evidence` is the stored
    level, else the computed one).
  - `vrsi evidence` prints the facts plus an `interpretation` block; the new `vrsi compare` prints the facts only.
  - The demo loop gates on its own rule (dev p < 0.05) instead of vRSI's level.

- The dashboard server keeps the parsed log and the verification result in memory and rebuilds them only when a log
  file changes (a 69-run, 60k-record store took about 7 s per page load before, 0.3 s after the first load).
- The embedded data of `vrsi report` is now `{"overview": ..., "summary": ...}`.

- Evidence level E1: when several non-holdout splits have a paired comparison, the one with the most items decides.
  A gain on a smaller split that a larger split does not confirm is now E0 with `contradicted` set (before: E1).

- Data format spec, §11 Versioning: minor versions may also add enumeration values (for example a new
  `artifact.kind`). Validation stays strict; until a value exists, record `other` and put the precise type in `x`.
  Documentation only: schema, code and conformance suite are unchanged.

### Fixed
- Two tests failed on the hosted CI of the first public commit although the product behaved correctly: on macOS
  the centre closes a plaintext connection with a reset, which `test_only_tls_1_3` did not accept as "no HTTP in
  the clear"; on Windows with Python 3.8 a test case of `test_user_image_refusals` had its 256 KiB input as its
  name, longer than Windows allows for an environment variable. Both tests corrected; no product code changed.
- The CI and Release workflows prepared their checkout for a repository with SHA-256 object IDs only
  (`git init --object-format=sha256`); in a repository with SHA-1 IDs, which is what GitHub creates, every job would
  have stopped at the checkout. They now clone, which takes the format from the repository; tried locally against
  both formats. Found by the final check before publication, 2026-12-10.
- `docs/installation.md` (all seven languages) still said that the repository is private and needs a credential. It
  now says that it is public, and the install lines use `git+https`.
- The source package (sdist) held the tests but not `tools/`, `scripts/`, `examples/`, `packages/`, `audit/`, `npm/`
  and `.github/`, which the tests read: in an unpacked sdist the test run stopped with four import errors. The sdist
  now holds them (1.16 MB instead of 0.99 MB), its tests pass, and a test keeps the list complete. Found by the
  pre-release check of 2026-12-10. The wheel is unchanged.
- `docs/installation.md` (English and Simplified Chinese) said that 32-bit ARM and RISC-V "all work" and named the
  old lower bounds `cryptography>=42` and `pyarrow>=12`. It now says what the product card says (x86-64 and ARM64
  tested, the others not tested) and names the real bounds (`cryptography>=49`, `>=47` on Python 3.8;
  `pyarrow>=14.0.1`). The boards in its table are marked as not tested themselves.
- This file: the "Unreleased" section had each heading several times; the entries are now under one heading each.
  No entry was changed or removed.

- The change audit left out every directory named `audit`, so the scripts in `tools/audit/` could change without a
  record. Only the audit's own data directory at the top of the project is left out now; the scripts enter the
  audited state with the record `20261210-spec-card`.
- **Findings of the first trial of the skill on a real loop** (2026-12-09; an assistant followed only the installed
  skill on a ten-round loop). The skill now says what to do where a loop and vRSI do not fit: a candidate that equals
  its base cannot be decided (`/cand: must differ from base`; with `strict=True` this stopped the loop), so the call
  is guarded and the round keeps its evaluation; rounds are named with `family=` so that the dashboard counts steps;
  a loop that proposes without a model has no record of the propose stage. It also explains `seed=` of `rec.eval`,
  what repeating a run name does after a run that stopped half way, that `vrsi serve` runs until stopped and on which
  port, and it has a whole loop as an example (`references/recording.md`), which the tests run. The format rule
  itself is unchanged (decision of the project owner).
- `vrsi compare` and `vrsi evidence` refuse an id that is not an artifact of the run (exit 3) and ask for the full
  id. Before, a shortened id as the dashboard shows it gave an empty `splits` list with exit 0, which read as "no
  data".
- A command whose output is cut by a pipe (`vrsi cat STORE | head`) ends quietly with exit 141 and no traceback.

- A recording failure inside the `@rec.evaluator` wrapper was counted twice in `Recorder.errors` with `strict=True`.

Found by a robustness and performance audit (fault injection, corruption fuzzing, kill -9 cycles, HTTP fuzzing,
cross-checks against Node.js, SciPy and statsmodels; scripts in `tools/audit/`).
- **A failed write no longer corrupts the log.** When a write failed half way (full disk), the partial line stayed in
  the segment and the next record was appended behind it. The partial line is now cut off again; if that is not
  possible the writer stops accepting records and the tail is repaired on the next open.
- **Background mode** (`Recorder(background=True)`): recording re-read the whole log on every decision (65 ms per
  candidate after 2,000 candidates, growing with the run; now 0.8 ms); decisions did not name their `stats` record;
  write errors were raised into loops that asked for `strict=False`; records appended after `close()` vanished
  without an error; a body changed by the caller after queuing was recorded in its changed form; `rec.dropped`,
  documented since 0.1.0, did not exist.
- A recorder that failed to start (for example a run reopened with another mode) kept the store locked.
- A recorder shared by threads could write two item indexes with the same version or the same artifact twice.
- `verify(deep=False)` reported every cleanly closed segment as an error.
- A damaged manifest, sidecar or log line surfaced as `JSONDecodeError`, `KeyError` or `UnicodeDecodeError`. Readers
  now raise `StoreError` naming the file and position, `verify` reports the damage, and the dashboard shows a damaged
  store as failed verification instead of answering 500.
- `verify` (Python and npm) also checks the sidecar fields `seg`, `bytes` and `next_seq`.
- An evaluation in which no item has a result was shown with a score of 0; it is now shown without a score.
- `parse_strict` accepted numbers beyond the range of a double (`1e400`) as infinity.
- `binom_tail_ge` raised on `p = 0` and `p = 1`.

- `Recorder.decide()`: the `stats` record now always holds the single paired comparison on the index it names.
  Before, when evidence level E3 merged replicates from different item draws, the merged counts were written
  under the index of the last draw.

### Security
- **Fixes after the audit of 2026-12-08** (login and centre node, not yet released):
  - Password checks are counted before the password is hashed and under a lock, and at most two run at once (a
    further login gets `429`). Before, wrong passwords sent at the same moment all reached scrypt: the limit of five
    could be passed and many logins at once could use up the machine's memory.
  - Wrong passwords are counted per user name and source address, within one minute. A stranger can no longer keep a
    user locked out from the user's own address. In strict mode a successful login starts the dashboard's count again.
  - Exported metrics files put an apostrophe before a name that a spreadsheet program would read as a formula.
  - The centre serves at most 64 connections at once (the store dashboard too), keeps at most 64 stores per sub-node,
    accepts a store's table at most every 5 seconds, and writes its tables readable by their owner only.
  - A damaged accounts file is named at start-up and answered with `500` while running, instead of a dropped
    connection; cost values in it are bounded.
  - The centre prints the fingerprint of its certificate at start-up, to compare with what the browser shows.
  - `vrsi zerotrust status` no longer says "no network code" and "GET-only"; it names the uplink, the centre and the
    login forms.
  - Lower bounds of the optional packages are versions without known advisories: `cryptography>=49` (`>=47` on
    Python 3.8, the last release for it) and `pyarrow>=14.0.1`.
  - CI lints `tools/` and `examples/` too and runs bandit and pip-audit.
  - After a failed write in an encrypted store the writer stops writing to that store, so a record number (and with
    it a nonce) is never used for two different contents.
  - `Recorder(path, encrypt=True)` on a store that was created unencrypted raises an error. Before, it wrote
    plaintext without saying so.
  - `vrsi verify` reports a line whose `t` is not text, and an encrypted line without a readable `ct`, as errors.
    Before, such a damaged line ended the command with a Python error.
- **Code quality after the same audit:** type checking is strict (`mypy --strict`); every broad exception handler
  states its reason; the five most complex functions (record rules, store verification, `Recorder.eval`, token usage
  reader, environment collector) are split into smaller ones with unchanged results (store verification compared with
  the previous version on 2,400 damaged stores).

### Performance
- Recording loop 2.3 ms to 0.6 ms per candidate; dashboard summary of a 16,000-candidate run 18 s to 0.75 s;
  evaluations and decisions on a million items from minutes to under a second (bitset operations were quadratic);
  exact sign test with 5,000 discordant pairs 0.63 s to 4 ms; deep verification 1.7 times faster;
  `Store.snapshot()` and `View.update()` read only the end of the log. Reference timings in `tools/audit/README.md`.

### Removed
- Unused code: `LogWriter.next_seq`, `Pseudonymizer.generate`, a private JSON helper in the dashboard server.

### Base
The state before the changes listed above. It was never released on its own; 0.1.0a1 contains it.
- Data format `vrsi/0.1`: RFC 8785 canonical JSON lines, segmented SHA-256 hash chain, gap-free sequence numbers,
  checkpoints and sidecars, 12 record types, JSON Schema, normative spec in English and Chinese.
- `Recorder` API with evaluator wrapper, item indexes with HMAC pseudonyms, artifacts as hashes, LLM usage extraction
  (OpenAI, Anthropic, Gemini, Ollama formats), latents, payload references.
- Statistics: bitset paired counts, mergeable paired statistics, exact sign/McNemar test, Student-t, Wilson, pass@k,
  betting e-process, e-BH.
- Evidence levels E0-E4 with "what the next level needs".
- Reuse mode (opt-in per feature): eval cache, Thompson parent selection, contrast, regression guard, metered holdout gate,
  advise; pull-only, snapshot-bound, fail-open, logged as `read` records.
- Optional encryption at rest (`vrsi[crypto]`): AES-256-GCM or ChaCha20-Poly1305, Argon2id or scrypt, per-segment keys,
  crypto-shredding.
- Zero-trust strict mode (off by default): verify on open and on read, fail closed, external anchor key, owner-only
  permissions, optional required encryption, dashboard token TTL and lockout.
- GDPR tools: Art. 30 record, subject/payload erasure, retention, segment shredding.
- Exports: JSONL, CSV + DDL (MySQL, PostgreSQL, SQLite, Hive), SQLite, Hive-partitioned Parquet, Grafana dashboard JSON;
  incremental.
- Local read-only dashboard (127.0.0.1 only) and offline HTML report; `--insecure-debug-no-auth` debug switch with warning.
- CLI: init, info, verify, validate, cat, evidence, export, ddl, serve, report, gdpr, payload, zerotrust, schema, doctor,
  demo.
- npm package `vrsi`: JCS, store reader and verifier, bitsets, CLI that forwards to Python.
- Conformance suite shared by the Python and JavaScript implementations.
