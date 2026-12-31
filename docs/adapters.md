# Recording training and tool calls

**English** · [简体中文](zh-CN/adapters.md) · [日本語](ja/adapters.md) · [한국어](ko/adapters.md) · [Español](es/adapters.md) · [Deutsch](de/adapters.md) · [Français](fr/adapters.md)

vRSI records two more parts of an RSI loop besides candidates, evaluations and decisions: how weights were trained, and which tools an agent called. Both adapters only read. They store facts as reported, never content, and a recording problem never stops the training or the agent. Record formats: [data format §6.2](data-format.md).

## 1. Training: full fine-tuning, LoRA, QLoRA

### 1.1 Hugging Face `Trainer`, recorded live

```python
import vrsi
from vrsi.adapters.hf import trainer_callback

rec = vrsi.Recorder("./vrsi-store", run="sft-1")
base = rec.artifact(hash="sha256:...", kind="weights")   # optional
cb = trainer_callback(rec, base=base)
trainer = Trainer(model=model, args=args, train_dataset=ds, callbacks=[cb])
trainer.train()
model.save_pretrained("out/adapter")
cb.record_output("out/adapter")
rec.close()
```

The same callback works with `SFTTrainer` (TRL) and with tools that drive a `Trainer`. It writes:

* One `train` record when training begins: adapter settings read from `model.peft_config` (method, rank, alpha, dropout, target modules), quantisation read from `model.config.quantization_config`, hyperparameters, example count, total and trainable parameter counts, device, library version.
* One `train_log` record each time the trainer logs: loss, learning rate, gradient norm, evaluation metrics. A NaN or infinite value is kept by name in `nonfinite`.
* One `artifact` record per saved checkpoint that is a single weight file (kind `adapter` or `weights`), linked to the training by its `train` field.
* One `train_end` record when training finishes. A training that raises writes none, and the dashboard lists it as a training without an end record.

### 1.2 A finished adapter directory

```bash
vrsi import-adapter STORE path/to/adapter --run sft-1 [--quant-bits 4] [--base sha256:...] [--label NAME]
```

This reads `adapter_config.json`, hashes the weight file, and imports the loss curve from `trainer_state.json` if the tool left one. It needs none of the training libraries, so it covers adapters written by PEFT, LLaMA-Factory, Axolotl, Unsloth and other tools that use the PEFT layout. Everything it writes is marked as imported (`src` = `imp`). `training_args.bin` is a pickle and is never opened.

**QLoRA.** An adapter directory does not say whether the base model was quantised during training: a QLoRA adapter looks the same as a LoRA adapter. vRSI records quantisation only when the callback observes it live or when you pass `--quant-bits`. Without either, the `quant` field is absent, which means "not recorded", not "not quantised".

### 1.3 A finished full fine-tuning directory

```bash
vrsi import-train STORE path/to/output --run sft-1 [--base-model NAME] [--base sha256:...] [--label NAME]
```

For a training that updated all weights (no adapter). This hashes the weight file (`model.safetensors` or `pytorch_model.bin`) and imports the loss curve from `trainer_state.json`. The Hugging Face `Trainer` writes that file into each `checkpoint-<step>` directory, so when the directory you give has none, the state of its highest-numbered checkpoint is read and the command says which file it read. The directory does not name the base model: pass `--base-model`. Older transformers versions wrote the path the model was loaded from into `config.json`; when it is there and you pass no name, it is used and marked as inferred. A directory with `adapter_config.json` is refused: use `import-adapter` for it.

### 1.4 A log of numbers per step (JSONL or CSV)

```bash
vrsi import-scalars STORE train_log.jsonl --run sft-1 [--step iteration] [--epoch epoch] [--columns loss,lr]
                    [--trainer megatron-lm] [--base-model NAME] [--train ID]
```

For tools that write their own log (Megatron-LM, your own loop): export the numbers as JSONL (one object per line) or CSV (with a header row; `.tsv` with tabs) and import the file. One column holds the step (`step`, or the one `--step` names). Every other column whose value is a number becomes a metric of a `train_log` record; text, empty cells and nested values are left out. A line without a whole step number of at least 0 is skipped and counted, and the command prints the count.

Without `--train` a new `train` record is written with what you state (`--trainer`, `--base-model`, `--base`, `--label`): the file itself says nothing about the settings of the training. With `--train ID` the numbers are added to that training, for example an evaluation log next to the training log. TensorBoard event files and Weights & Biases runs are not read.

### 1.5 Any other training loop

```python
tr = rec.train(base=base, peft={"type": "LORA", "r": 16, "alpha": 32, "targets": ["q_proj", "v_proj"]},
               quant={"bits": 4, "type": "nf4"}, hp={"lr": 2e-4, "batch": 8}, data={"n": len(examples)})
for step, loss in loop():
    rec.train_log(tr, step, {"loss": loss})
rec.train_end(tr, steps=step)
rec.artifact(adapter_bytes, kind="adapter", parents=[base], op="train", train=tr)
```

### 1.6 Limits

* Weight files larger than 1 GiB are not hashed while training runs, because hashing blocks the training loop (`hash_limit` changes this). Such a checkpoint gets no artifact record. Weights split over several files are not hashed either.
* The base weights are not hashed automatically. Pass `base=` if you recorded them.
* Of a local model path only the last component is stored, so no directory with a user name enters the log.
* Tested with transformers 5.27 and peft 0.22 on CPU with a real LoRA training. Reading the quantisation of a bitsandbytes model is tested against its config object, not yet on a GPU.
* `import-train` and `import-scalars` write no `train_end` record: a directory or a log file does not say how the training ended.
* `import-train` is tested against the output directory of a real full fine-tuning (transformers 5.27, CPU).
* The dashboard draws the loss curve from the metric named `loss`. A log that calls it otherwise (for example `lm loss`) is stored and counted in full, but its curve is not drawn.

## 2. Tool calls of an agent harness

### 2.1 Claude Code

```bash
vrsi hook claude-code STORE --settings [--run NAME]   # creates the store, prints the settings
vrsi hook claude-code STORE --flush  [--run NAME]     # write waiting tool calls into the log now
```

Merge the printed `hooks` block into `.claude/settings.json` (project) or `~/.claude/settings.json`. From then on:

* `PostToolUse`, `PostToolUseFailure` and `PermissionDenied` each produce one `tool_call` record with outcome `ok`, `error` or `denied`.
* A record holds the tool name, MCP server, agent type, outcome, the duration Claude Code measured, the sizes of input and result, and keyed hashes of input, result, session id and call id. Input, result, working directory and transcript path are not stored.
* The hook process only appends the prepared record to `spool/` in the store (about 50 ms, in the background). When Claude finishes a turn (`Stop`) or the session ends (`SessionEnd`), the waiting records are written into the hash-chained log in one segment. Until then they are not in the log, the dashboard or exports; `--flush` writes them at once.
* The hook prints nothing, always exits with status 0 and is registered as `async`, so it cannot block or change a tool call. A failure is one line in `hook-errors.log` in the store.

Not observable through these hook events, and therefore not recorded: a call the user cancelled while it ran, a call the user refused in a permission dialog, and a call rejected before any hook ran (unknown tool, invalid input). Encrypted stores are not supported by the hook.

### 2.2 A Python agent loop or another harness

```python
@rec.tool(server="local")            # returns and raises exactly what the tool does
def search(query): ...

rec.tool_call("search", harness="my-agent", outcome="ok", session=sid, call=cid,
              args=arguments, result=output, latency_ms=12.5)
```

`args` and `result` are hashed with the store's key and measured, then dropped. Data without a canonical JSON form leaves hash and size out.

**Programmatic tool calling.** When the model writes a program that calls your tools (for example the Claude API's
programmatic tool calling), each call still comes back to your code to run. Record it where you run it, with the
caller the API names:

```python
for block in response.content:
    if block.type == "server_tool_use":          # e.g. code_execution: the code run, its code as a keyed hash
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, via="direct")
    elif block.type == "tool_use":
        output = run_tool(block.name, block.input)
        from_code = block.caller.type != "direct"
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, result=output,
                      via="code" if from_code else "direct",
                      parent=block.caller.tool_id if from_code else None)
```

The calls of one code run then share `parent`, which equals the `call` of the code run's record. The dashboard counts
them per tool in the column "From code": their results went to the program, not into the model's context. The
decorator `@rec.tool` cannot tell how a call was made and leaves `via` out.

### 2.3 Limits

* Only Claude Code has a ready-made hook adapter. Other harnesses use `rec.tool_call` from their own hook or plugin.
* The Claude Code hook sees each tool call Claude Code runs. When a script that Claude runs with Bash calls programs or services itself, the hook records one `Bash` call; what the script did inside is not in the log.
* A store has one writer at a time. Point the hook at its own store, not at a store that a running loop is writing to; a flush that finds the store busy leaves the spool for the next flush.
* Tool names are stored as given. Do not put personal data into tool names you define yourself.

## 3. Evaluation results

### 3.1 lm-evaluation-harness

```bash
lm_eval --model ... --tasks TASK --output_path out --log_samples
vrsi import-lm-eval STORE out/.../samples_TASK_<time>.jsonl --run sft-1 --artifact sha256:... --split dev
                    [--filter NAME] [--scores] [--task NAME]
```

This writes one `eval` record per metric, with the result of every document, for the artifact you name: the weights or the adapter that was evaluated. It must be recorded in the run already, for example by `import-train`. From each line only `doc_id`, the filter name and the metric values are read. Documents, prompts and answers do not enter the log, and document ids are stored as keyed hashes like all item ids.

* `--split` is required: the file cannot tell whether these documents were used for selection (`dev`) or held out (`holdout`).
* A metric whose values are all 0 or 1 is recorded as passed or failed per document, any other as a score per document. `--scores` keeps every metric as scores.
* A metric under an lm-eval filter other than `none` is recorded as `metric@filter`.
* A metric without a single number per document (`bleu`, `perplexity`) is left out and named in the output. Corpus-level values are in lm-eval's `results_*.json`, which is not read.
* Checked against files written by lm-eval 0.4.13.

### 3.2 Limits

* OpenCompass result directories are not read yet. Any evaluator can record through `rec.eval`.

## 4. Experiment logs of a loop

### 4.1 autoresearch loops

An autoresearch loop lets a coding agent change a program, run one benchmark and keep the change when the number got better. Its log is imported after the fact:

```bash
vrsi import-autoresearch STORE results.tsv     --run NAME [--metric COLUMN] [--higher-is-better] [--descriptions]
vrsi import-autoresearch STORE .auto/log.jsonl --run NAME [--descriptions]
```

* `results.tsv` is the file `program.md` of karpathy/autoresearch tells the agent to write: columns `commit`, the metric (`val_bpb`), `memory_gb`, `status` (`keep`, `discard`, `crash`) and `description`. The file does not say which column is the metric or which direction is better: the first column that is not `commit`, `status` or `description` is taken and a lower number counts as better, unless you say otherwise.
* `.auto/log.jsonl` is the log of pi-autoresearch. It names its metric and direction itself. A `config` line starts a new baseline segment, as in the tool.

What is written, all marked as imported:

* One `artifact` of kind `code` per experiment. **The log does not hold the code, so the artifact id is the hash of a name, not of the code**: of the commit id where the row has a commit of its own, else of the run's name and number (pi-autoresearch commits only what it keeps). The label says which. The parent is the experiment kept last before the row; the log does not state it, so `parents` is marked as inferred.
* One `eval` per row that holds a measurement: the single number the benchmark gave, on an item index with one item. A crashed run has no measurement and gets no `eval`.
* One `decision` per row: `keep` as accept, every other status as reject, with the run number and the status in the reason. The comparison recorded with a decision is the pair of single measurements, so it says `n` = 1. A row that measured the kept code again adds a second evaluation of the same artifact.

What this shows that the log alone does not: `vrsi items STORE --metric val_bpb` lists every measurement in order, each decision names the two evaluations it rests on, and every one of them is one measurement against one measurement. vRSI adds no estimate of the noise.

### 4.2 Limits

* `results.tsv` was run on a file a real session wrote: karpathy/autoresearch at commit `228791fb`, driven by opencode 2.6.7 on 2026-12-22 on one RTX 5070 Ti with 16 GB, a baseline and four experiments (three kept, two discarded). `train.py` was changed before the baseline so that it runs on that GPU: a smaller batch, and PyTorch's attention in place of the precompiled kernel, which has no build for it. The five stored values and the five decisions equal the file. Not in that file: a crashed experiment. The reader was written against `program.md` of karpathy/autoresearch (as of 2026-12-20).
* `.auto/log.jsonl` is experimental: written against the source of pi-autoresearch 2.4.0 and tested with a log file built by hand in the form that source writes. **Not yet run on a log that pi-autoresearch wrote in a real session.**
* The import is a record made after the fact. The hash chain protects what was imported from the moment of the import; it cannot show whether the log file was edited before.
* The description of a row is free text the agent wrote; it is stored only with `--descriptions`, in the artifact label, cut to 200 characters.
* pi-autoresearch's `confidence` is its own number. It is copied into the reason of the decision and named as such; vRSI does not recompute it.
* Not imported: memory use, timing, secondary metrics, hook lines, the reasons the agent gave, and the time of each experiment (the records carry the time of the import). The output names what was left out.
* In pi-autoresearch's mode with several objectives only the number in `metric` is imported.
* A rewind of the branch by hand cannot be seen in either log; the inferred parent is then wrong for the rows after it.
* A log in which one metric name is lower-is-better in one part and higher-is-better in another is refused.

## 5. A running search

### 5.1 GEPA

GEPA (`gepa.optimize`, `optimize_anything`, the GEPA optimiser of DSPy) calls the objects in its `callbacks` list at every step. vRSI's adapter is such an object:

```python
from vrsi.adapters.gepa import GepaAdapter

with GepaAdapter("./vrsi-store", run="gepa-1") as adapter:      # kind="prompt" by default; "code", "skill" ...
    result = gepa.optimize(seed_candidate=..., trainset=..., valset=..., callbacks=[adapter], ...)
```

It only listens: nothing it does reaches the search, and GEPA itself catches whatever a callback raises. Written while the search runs:

* One `artifact` per candidate and per proposal, **also for a proposal GEPA rejects**. The id is the SHA-256 of the candidate's canonical JSON (component name and text); the text is never stored. GEPA's own state file does not keep the text of a rejected proposal, so its hash exists only when the run was recorded live.
* Per proposal: the scores of the parent and of the proposal on the same minibatch, item by item (split `search`), and GEPA's decision with the reason GEPA gave, for example "New subsample score 1.0 not better than old score 3.0" or "Passed acceptance ... but was not selected by the selection strategy".
* Per candidate added to GEPA's pool: its score on every validation item it was evaluated on (split `dev`).
* Per merge: the merged candidate with both parents, and whether it was added.
* At the end: the candidate GEPA returns as best against the seed, with every other validation-scored candidate as the family of that selection, and a `run_end` record: outcome `done`, that candidate, and the metric calls and iterations GEPA used. When an error ends the search (GEPA's error event says it will not continue), `run_end` says `error` with the exception's class name.

GEPA's events do not carry its budget (`max_metric_calls` and the other stop conditions). To record it, pass it with the adapter: `GepaAdapter(store, run=..., budget={"evals": 500})`. The overview then shows the share of it the run used.

GEPA's W&B and MLflow tracking shows these numbers; here each of them is a line of a hash-chained log that anyone can recompute from: `vrsi verify`, `vrsi compare`, `vrsi items STORE --metric score`.

For a finished run that was not recorded live, `tools/replay/import_gepa_state.py` reads GEPA's `gepa_state.bin`; a candidate gets the same artifact id either way.

### 5.2 Limits

* Run against GEPA 0.1.4 with a real `gepa.optimize` search on a toy task without a language model: one proposal per iteration, several proposals per iteration with a selection strategy, and merges. The validation scores, lineage and best candidate in the store equal what GEPA returns (`tests/adapters/test_gepa_live.py`; CI runs it in the jobs with the `all` extras, which install GEPA 0.1.4; elsewhere it runs where GEPA is installed). **Not yet run with a language model, through `optimize_anything` or inside DSPy.**
* Not recorded: prompts, model outputs, trajectories, the reflective dataset, token cost and budget, a minibatch evaluation after which GEPA made no proposal, and the minibatch scores of a merge.
* The scores of an iteration are read from GEPA's own record of it (`state.full_program_trace`) when the iteration ends. If that record and the events of the iteration disagree, nothing of the iteration is written and the failure is counted in `adapter.errors`.
* Two candidates with the same text are one artifact; it keeps the parents it was first recorded with.
* Ids of training and validation examples are stored as keyed hashes; `public_ids=True` stores them in clear.
* An example drawn twice in one minibatch is recorded once (its first score), as in the importer of the state file.

## 6. A file of evaluations

### 6.1 PenguinHarness scoreboard

PenguinHarness keeps one `scoreboard.yaml` per Benchmark. Each entry is one evaluation of an Agent State version: the model it ran on and, per Case, the score of every Run (0 to 100) next to averages that the model wrote. PenguinHarness shows those averages as written; its reader states that nothing recomputes them. The file is imported after the fact:

```bash
pip install "vrsi[yaml]"                                  # reading YAML needs PyYAML
vrsi import-penguin STORE scoreboard.yaml --run NAME [--agent ID] [--model PROVIDER/MODEL_ID@THINKING] [--split dev]
```

One run of the store takes the evaluations of one agent on one model setting, because scores of different agents or models do not measure the same thing. Where the file holds several, the command stops and lists them; choose with `--agent` and `--model`.

What is written, all marked as imported:

* One `artifact` of kind `other` per Agent State version. **The scoreboard holds no content of a version, so the artifact id is the hash of a name** (agent id and version); the label says so. The parent is the different version evaluated last before the version's first evaluation; the file does not state it, so `parents` is marked as inferred.
* One item index per distinct list of Case ids.
* Per evaluation, one `eval` per Run position, holding the score of that Run for every Case that has one. `seed` holds the Run's position in the Case's list (1, 2, ...): PenguinHarness has no seeds, and the position is what tells the Runs of one evaluation apart. `evaluator` holds the model setting.

**No average of the file is stored.** Every mean in the store is computed from the Run scores, so `vrsi items STORE --metric score` and `vrsi compare` rest on numbers anyone can recompute. The command also prints how many averages of the file differ from the average of the scores they stand for by more than the rounding PenguinHarness prescribes (two decimals): a Case's score against its Runs, an evaluation's score against its Case scores. It counts; it does not refuse or correct anything.

### 6.2 Limits

* Experimental: written against the scoreboard format of `@penguinharness/rsi-workbench` 0.2.0 (its reader `scoreboard.ts` and its Skills) and tested with the scoreboard of the example Benchmark that package ships, which its own text calls example data, and with files built by hand. **Not yet run on a scoreboard that a real PenguinHarness evaluation wrote.**
* No `decision` is written. The file holds evaluations, not decisions: whether a version was accepted is not in it, and a candidate that PenguinHarness rejected never enters it.
* The import is a record made after the fact. The hash chain protects what was imported from the moment of the import; it cannot show whether the file was edited before.
* Importing the same file again adds its evaluations a second time. Import a scoreboard once, into a new run.
* Not imported: cost, duration, session ids, summaries and the time of each evaluation (the records carry the time of the import; the order of the file is kept).
* An entry that PenguinHarness's own reader drops as out of shape is skipped by the same rules, and so is an entry that lists a Case twice. The command prints how many.
* The pairing of Run 1 with Run 1 in a comparison of two versions follows the position in the file; the Runs are independent repetitions, so another pairing is as valid.

## 7. Programs of an evolutionary search

OpenEvolve and ShinkaEvolve keep what a search produced as a set of programs: each with an id, its code, the id of its parent and the numbers its evaluation returned. Both are imported after the fact, into the same records.

```bash
vrsi import-openevolve STORE out/checkpoints/checkpoint_100 --run NAME [--trace out/evolution_trace.jsonl] [--metric combined_score] [--lower-is-better]
vrsi import-shinka     STORE results/programs.sqlite        --run NAME
```

What is written, all marked as imported:

* One `artifact` of kind `code` per program. **The id is the SHA-256 of the program's code**, which both frameworks store. Two programs with the same code are one artifact. The parent is the one the framework wrote down.
* One `eval` per program and metric: the number the framework stored, on an item index with one item. **These frameworks keep one number per program, not a result per test case**, so a comparison of two programs rests on one measurement per side (`n` = 1). vRSI adds no estimate of the noise.
* A program whose evaluation **failed before a score** gets one `eval` of the main metric with its `outcome` (`error` or `timeout`; the kind of error where the files name it) and no number, so it is counted as failed and never as a score of 0.
* One `decision` for the program the framework tracks as its best (`best_program_id`), against the oldest ancestor of it that the files hold.

Neither framework writes its budget (iterations, generations, API cost limit) or how the run ended into these files, so no `run.budget` or `run_end` is recorded for them.

### 7.1 OpenEvolve

A checkpoint directory holds the programs **in the population at that moment**. A program that the population limit removed is gone from it, and a program in the checkpoint can name a parent that is no longer there; the command prints how many do.

If the run had `evolution_trace.enabled: true`, pass its `evolution_trace.jsonl` with `--trace`. Each of its lines names a parent, a child and the metrics of both, so the programs the checkpoint lost come back with their scores and their place in the lineage. The trace holds their code only when the run set `include_code: true`; without it such a program is recorded by its id (the artifact id is then the hash of a name, and the label says so).

One metric is imported, `combined_score` unless you name another with `--metric`. OpenEvolve ranks by `combined_score` and a higher value is better; for another metric the files do not say which direction is better, so say it with `--lower-is-better` where it applies.

OpenEvolve stores `{"error": 0.0}` for a program whose evaluation raised, with `"timeout": true` when it ran out of time. Such a program is recorded as failed (`outcome` `error` or `timeout`). Where evaluator artifacts are on, `error_type` in the program's `artifacts_json` gives the kind of error (an exception's class name, or `crash`, `memory_limit` ...); the error message is not read.

### 7.2 ShinkaEvolve

`programs.sqlite` keeps every program of the run, correct or not. Two metrics are imported per program as stored: `combined_score` and `correct` (whether the program passed the task's validation). The copy of the first program that ShinkaEvolve makes for another island is the same code and was not evaluated again; it adds no artifact and no measurement. The database is opened read-only.

ShinkaEvolve also writes which programs it put into the prompt next to the parent (`archive_inspiration_ids`, `top_k_inspiration_ids`). They become the artifact's `shown` list: what the model was shown when it wrote the program, besides the parent. Only programs already recorded are listed, never the program itself or its parent; where two programs have the same code, they are one artifact and are listed once.

A program whose evaluation failed is stored with `combined_score` 0.0 and `correct` false. Recent versions mark it in the program's metadata (`evaluation_failed`); such a program is recorded as failed (`outcome` `error`) instead of with these two numbers. A proposal that produced no program at all (ShinkaEvolve's `attempt_log`) has no candidate to record and is not read.

### 7.3 Following a running search: `vrsi watch`

`vrsi watch` reads the same files **while the search runs**, from a process of its own next to it, and records what is new a few seconds after the framework writes it:

```bash
vrsi watch STORE openevolve out                     --run NAME [--interval 5] [--metric combined_score] [--lower-is-better]
vrsi watch STORE shinka     results/programs.sqlite --run NAME [--interval 5]
```

* **The search is not changed.** Nothing is imported into it, nothing is added to its configuration, and nothing is written into its directory. The watcher reads the files every `--interval` seconds (default 5); the database is opened read-only. Stop it with Ctrl+C (or SIGTERM): it stops between two reads and closes the store cleanly. `--once` reads once and stops.
* **It sees states the framework later removes.** For OpenEvolve it reads every `checkpoints/checkpoint_<N>` as it appears, oldest first, once its `metadata.json` is complete (OpenEvolve writes that file last). A program that a later checkpoint no longer holds is therefore still recorded, with its code and its place in the lineage; reading only the last checkpoint after the run loses it. `evolution_trace.jsonl` is read too when it exists. In a run of OpenEvolve 0.4.1 on the toy task (30 iterations, a checkpoint every 3, population limit 6, trace off) the watcher recorded 27 of the 31 programs and 7 changes of the best program; the last checkpoint alone holds 6 programs.
* **Each change of the best program is a decision**, with the time it was seen: one `decision` each time the program the framework tracks as best changes, against its oldest recorded ancestor (gate `<framework>-best-program`).
* **Records are marked `obs`** (taken while the run went on), not `imp`; the `adapter` record says they came through files (`via` = `files`).
* **It keeps no state file.** The log says what is recorded: a measurement is written only when the run does not yet hold as many measurements of that code and metric as the files give. A watcher that was stopped can be started again with the same command and writes only what is new; the same holds for `vrsi import-openevolve` and `vrsi import-shinka` run again on the same files.
* While it runs, the watcher holds the store's writer lock, like any `Recorder`; give it a store (or at least a run) of its own. The dashboard and other readers work at the same time.

### 7.4 Limits

* Run against OpenEvolve 0.4.1 and ShinkaEvolve 0.0.8 (PyPI `shinka-evolve`): one real search each on a toy task, 12 iterations with `openevolve-run` and 10 generations with `ShinkaEvolveRunner`, with a local stand-in for the language model that answers every request with a fixed edit. The checkpoint, trace and database those runs wrote are the test data (`tests/adapters/data`). **Not yet run on the output of a search with a real language model or a real task.** For ShinkaEvolve embeddings, meta-recommendations and prompt evolution were off.
* The import is a record made after the fact. The hash chain protects what was imported from the moment of the import; it cannot show whether the files were edited before. `vrsi watch` narrows that gap to one interval; it does not close it.
* Importing or watching the same files again writes nothing new. A file the framework changes in place after it was read (a program row updated later) is not read again: what was recorded first stands.
* `vrsi watch` was run on a live OpenEvolve 0.4.1 search on the toy task above. ShinkaEvolve was watched only in tests that add rows to a copy of the real run's database, not next to a running `ShinkaEvolveRunner`.
* No decision per program is written: neither framework accepts or rejects a single program, it adds every evaluated program to its population. The one decision recorded is the framework's choice of its best program.
* Not imported: prompts, model responses, change descriptions and diffs, evaluator artifacts and text feedback, embeddings, islands, archives and feature grids, model names, token use, cost and times. For ShinkaEvolve also the public and private metrics, which are free maps the task defines. For OpenEvolve every metric but the one chosen.
* OpenEvolve's trace is read as uncompressed JSONL; its JSON, HDF5 and compressed forms and its file of failed iterations are not read.
* A program whose code equals its parent's is the same artifact as the parent.

## 8. Validation samples over the steps of a training

### 8.1 verl

With `trainer.validation_data_dir` set, verl writes `<global step>.jsonl` into that directory at every validation: one line per generated sample with `input` (the prompt), `output`, `gts`, `score` (the reward of the sample) and the extra numbers the reward function returned. The directory is imported after the fact:

```bash
vrsi import-verl STORE path/to/validation_data_dir --run NAME [--metric score] [--lower-is-better]
vrsi items STORE --run NAME --metric score      # each sample over the steps
```

What it gives is the path of each validation sample over the training: wrong at step 0, right from step 100 on, wrong again at step 200. It does not import a loss or reward curve.

What is written, all marked as imported:

* The lines carry no id that stays with a sample over the steps (verl 0.11.0.dev writes a `uid`, but it is a new value at every validation), so **a sample is known by its prompt**: the item id is the SHA-256 of the `input` text, stored as a keyed pseudonym like every item id. The prompt, the output and the ground truth are never stored. The files may list the samples in a different order at each step; the same set of prompts is one item index.
* One `artifact` of kind `weights` per step. **The files hold no weights, so the artifact id is the hash of a name** (run name and step); the label says so. The parent is the step before it in the directory; the files do not state it, so `parents` is marked as inferred.
* One `eval` per step with the number of every sample. Where a prompt occurs several times in one step (`val_kwargs.n` above 1, or a prompt that is in the data twice), each further occurrence goes into a further `eval`, and `seed` holds the position of the occurrence (1, 2, ...).

### 8.2 Limits

* Run on files a verl training wrote: verl 0.11.0.dev at commit `531dd74a` (2026-12-22), `main_ppo` with GRPO on GSM8K, Qwen2.5-0.5B-Instruct, 6 training steps on one RTX 5070 Ti with 16 GB; four files of 100 lines. Every line was read, and the 400 stored scores equal the files line by line. **In that run verl scored every sample 0**: its GSM8K scorer accepts an answer only in the form `#### number`, which this small model does not write. Equal zeros do not show that a score went to the right sample, so that was checked on the same files with the `score` field computed again by verl's own GSM8K scorer in its `flexible` mode: 162 of the 400 scores are 1, all 400 stored scores equal the files, and a pairing that is off by one line would differ in 198 places. Not run: a verl training whose own scores differ between samples, other reward functions, `val_kwargs.n` above 1, the other trainers of verl. The importer was first written against the source of verl 0.9.0 (`RayPPOTrainer._write_generations`).
* Two different samples with the same prompt text cannot be told apart; they are read as two occurrences of one sample.
* A sample whose prompt changes between steps (for example a system prompt that carries the date) is a different sample at each step and has no path.
* No `decision` is written: verl makes none. The import is a record made after the fact; the hash chain protects what was imported from the moment of the import.
* One number per sample is imported: `score`, or the field named with `--metric`. Not imported: the generated output, the ground truth and the other fields. A value verl wrote as text (it does so for some number types of the reward function's extras) is not read as a number; such lines are counted as skipped.
* Importing the same directory again adds its measurements a second time. Import it once, into a new run.
