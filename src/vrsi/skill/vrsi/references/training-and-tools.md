# Training, evaluation files and tool calls

## A training loop you can edit

```python
import vrsi

with vrsi.Recorder("./vrsi-train-store", run="sft-1") as rec:
    base = rec.artifact(hash="sha256:" + "0" * 64, kind="weights", label="base")   # optional; use the real hash
    tr = rec.train(base=base, base_model="Qwen3-4B",
                   peft={"type": "LORA", "r": 16, "alpha": 32, "targets": ["q_proj", "v_proj"]},
                   quant={"bits": 4, "type": "nf4"},            # only if the base really was quantised
                   hp={"lr": 2e-4, "batch": 8}, data={"n": 1000})
    for step, loss in enumerate([2.1, 1.7, 1.4], start=1):
        rec.train_log(tr, step, {"loss": loss})                 # the dashboard draws the metric named "loss"
    rec.train_end(tr, steps=3)
    rec.artifact(b"adapter bytes", kind="adapter", parents=[base], op="train", train=tr)
```

Leave `peft` out for a full fine-tuning and `quant` out when nothing was quantised. vRSI stores no "method" name:
a LoRA with `quant` is what the dashboard shows as QLoRA.

## Hugging Face `Trainer`, `SFTTrainer` (TRL)

<!-- not run by the test: needs transformers and a model -->
```python
from vrsi.adapters.hf import trainer_callback

cb = trainer_callback(rec, base=base)            # base is optional
trainer = Trainer(model=model, args=args, train_dataset=ds, callbacks=[cb])
trainer.train()
model.save_pretrained("out/adapter")
cb.record_output("out/adapter")
```

The callback reads the adapter settings, quantisation, hyperparameters and every logged number by itself.

## Results that already exist as files

```bash
vrsi import-adapter STORE path/to/adapter --run sft-1 [--quant-bits 4]      # PEFT layout: LoRA, QLoRA
vrsi import-train   STORE path/to/output  --run sft-1 [--base-model NAME]   # full fine-tuning output directory
vrsi import-scalars STORE train_log.jsonl --run sft-1 [--step iteration]    # numbers per step, JSONL or CSV
vrsi import-lm-eval STORE samples_TASK.jsonl --run sft-1 --artifact sha256:... --split dev
vrsi import-autoresearch STORE results.tsv --run NAME                        # or .auto/log.jsonl of pi-autoresearch
vrsi import-penguin STORE scoreboard.yaml --run NAME                         # PenguinHarness; needs vrsi[yaml]
vrsi import-openevolve STORE out/checkpoints/checkpoint_N --run NAME         # add --trace out/evolution_trace.jsonl
vrsi import-shinka STORE results/programs.sqlite --run NAME                  # ShinkaEvolve
vrsi watch STORE openevolve out --run NAME                                   # while the search runs (or: shinka DB)
vrsi import-verl STORE path/to/validation_data_dir --run NAME                # verl: each sample over the steps
```

* Imported records are marked as imported. An adapter directory does not say whether the base was quantised:
  pass `--quant-bits` only when the user confirms it.
* `import-lm-eval` needs the artifact recorded first (for example by `import-train`) and `--split`: ask the user
  whether the documents were used for selection (`dev`) or held out (`holdout`).
* `import-autoresearch` reads the experiment log of an autoresearch loop (`results.tsv` of karpathy/autoresearch,
  `.auto/log.jsonl` of pi-autoresearch). The log holds no code: artifact ids are hashes of the commit id or the run
  number, and every comparison rests on one measurement per side. Descriptions are stored only with
  `--descriptions`. For `results.tsv` ask the user whether a lower number is better (the default) before importing.
* `import-penguin` reads a PenguinHarness `scoreboard.yaml`: the score of every run per case, never the averages
  the file states. One run takes one agent on one model setting; where the file holds several the command lists
  them, so ask the user which (`--agent`, `--model`). The file holds no decisions and no content of a version.
* `import-openevolve` and `import-shinka` read the programs of an evolutionary search: the hash of each program's
  code, its parent and the one number the framework stored for it, so every comparison rests on one measurement
  per side. An OpenEvolve checkpoint holds only the programs still in the population; if the run wrote
  `evolution_trace.jsonl`, pass it with `--trace` to get the others back.
* `vrsi watch STORE openevolve|shinka PATH --run NAME` reads the same files while the search runs, from a process
  of its own, and records what is new (every OpenEvolve checkpoint as it appears, so programs a later checkpoint
  drops are kept; one decision per change of the best program). It changes nothing in the search and keeps no
  state file: started again, it writes only what is new. It holds the store's writer lock: give it its own store
  or run. Stop it with Ctrl+C.
* `import-verl` reads the `<step>.jsonl` files verl writes with `trainer.validation_data_dir`: the score of every
  validation sample at every step, a sample being known by the hash of its prompt. It imports no curve and no
  text. Show the result with `vrsi items STORE --metric score`.
* TensorBoard event files, Weights & Biases runs and OpenCompass directories are not read. Export numbers to
  JSONL or CSV and use `import-scalars`, or record through `rec.eval`.

## A running GEPA search

Create `adapter = GepaAdapter("./vrsi-store", run="gepa-1")` (from `vrsi.adapters.gepa`), pass it to GEPA as
`callbacks=[adapter]` and call `adapter.close()` after the search. It records every candidate and proposal (hash
only), per-item minibatch and validation scores and GEPA's decisions while the search runs. It only listens. Pass
`kind="code"` or `kind="skill"` when the candidates are not prompts.

## Serving engines (vLLM, SGLang, llama.cpp, Ollama)

To record a request the loop sends to a serving engine, call `rec.model_call(provider, model, tok=...,
engine="vllm")` beside the request the loop already makes. Token counts and timing are stored, never the messages.
vRSI never calls the engine itself.

## Tool calls of an agent

```python
import vrsi

with vrsi.Recorder("./vrsi-tools-store", run="agent-1") as rec:
    @rec.tool(server="local")                    # returns and raises exactly what the tool does
    def search(query):
        return ["result"]

    search("what was asked")                     # arguments and result are hashed and measured, then dropped

    rec.tool_call("fetch", harness="my-agent", outcome="error", latency_ms=12.5)   # from your own hook
```

`outcome` is `ok`, `error` or `denied`. Tool names are stored as given: no personal data in tool names.

Programmatic tool calling (the model writes a program that calls tools): record each call where the harness runs it
with `via="code"` and `parent=<id of the code run>` (Claude API: `block.caller.tool_id`), and the code run itself
with `call=<its id>`; calls the model asked for directly get `via="direct"`. `@rec.tool` leaves `via` out.
Details: `docs/adapters.md`, section 2.2.

Claude Code has a ready hook: `vrsi hook claude-code STORE --settings` prints the settings block to merge into
`.claude/settings.json`. Show the block to the user and let them decide; do not edit their settings unasked. Other
harnesses call `rec.tool_call` from their own hook or plugin.
