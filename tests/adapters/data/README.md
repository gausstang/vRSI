# Test data written by real tools

* `full_ft/`: output directory of a 20-step full fine-tuning of a one-layer GPT-2 with random weights
  (transformers 5.27.0, torch 2.15.0, CPU): `config.json`, `model.safetensors` and the `trainer_state.json` of
  both checkpoints, unchanged. The other checkpoint files (optimizer, pickled arguments) are left out.
* `lm_eval/`: the two samples files of `lm_eval --model dummy --log_samples` (lm-eval 0.4.13) on two toy tasks of
  12 documents: one multiple-choice task (metric `acc`), one generation task with two filters (metrics
  `exact_match` and `bleu`), unchanged.

# Test data built by hand

* `autoresearch/results.tsv`: the example table in `program.md` of karpathy/autoresearch (2026-12-20), unchanged.
  No tool wrote it.
* `autoresearch/log.jsonl`: a log in the form pi-autoresearch 2.4.0 writes `.auto/log.jsonl` (config, run, hook,
  ignore and unignore lines; field names from its source), built by hand. No session of the tool wrote it.
* `penguin/scoreboard.yaml`: the scoreboard of the example Benchmark shipped in `@penguinharness/rsi-workbench`
  0.2.0 (`workbenches/benchmark/seeds/example-benchmark/scoreboard.yaml`, Apache-2.0), unchanged. Its own text
  says it is example data, not a real evaluation: three evaluations of versions 1 to 3, two Cases, two Runs each.
