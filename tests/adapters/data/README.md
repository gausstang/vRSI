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
* `autoresearch/results_5070ti.tsv`: the `results.tsv` of a real session, unchanged: karpathy/autoresearch at commit
  `228791fb` driven by opencode 2.6.7 on one RTX 5070 Ti with 16 GB, 2026-12-22, a baseline and four experiments.
  `train.py` was changed before the baseline to run on that GPU (smaller batch, PyTorch attention). This file is
  not built by hand; it is listed here because the other autoresearch files are.
* `autoresearch/log.jsonl`: a log in the form pi-autoresearch 2.4.0 writes `.auto/log.jsonl` (config, run, hook,
  ignore and unignore lines; field names from its source), built by hand. No session of the tool wrote it.
* `verl/validation/`: three files in the form verl 0.9.0 writes into `trainer.validation_data_dir`
  (`<step>.jsonl`; fields `input`, `output`, `gts`, `score`, `step` and the reward function's extras), five
  arithmetic questions listed in a different order at each step, built by hand. No verl training wrote them.
* `verl/real_531dd74/`: six of the 100 validation samples of a real verl training, lines unchanged, from all four
  files it wrote (`0`, `2`, `4`, `6.jsonl`): verl 0.11.0.dev at commit `531dd74a`, `main_ppo` with GRPO on GSM8K
  (MIT licence), Qwen2.5-0.5B-Instruct, 2026-12-22, one RTX 5070 Ti. verl scored every sample 0 in that run.
* `verl/real_531dd74_flexible/`: the same lines with `score` computed again by verl's own GSM8K scorer of that
  commit (`reward_score/gsm8k.py`, `method="flexible"`) on the stored outputs; the six samples were picked for
  six different paths over the steps. Not written by verl in this form.
* `penguin/scoreboard.yaml`: the scoreboard of the example Benchmark shipped in `@penguinharness/rsi-workbench`
  0.2.0 (`workbenches/benchmark/seeds/example-benchmark/scoreboard.yaml`, Apache-2.0), unchanged. Its own text
  says it is example data, not a real evaluation: three evaluations of versions 1 to 3, two Cases, two Runs each.

# Test data written by real runs on a toy task

The task: a program `f()` that returns a number; the score is that number divided by 10. In place of a language
model, `stub_llm.py` (kept next to the data) answers every request with one edit of the returned number.

* `openevolve/checkpoint_12/` and `openevolve/evolution_trace.jsonl`: written by `openevolve-run` of OpenEvolve
  0.4.1, 12 iterations, 2 islands, population limit 6, with the files in `openevolve/task/`, unchanged.
* `shinka/programs.sqlite`: written by `ShinkaEvolveRunner` of ShinkaEvolve 0.0.8 (PyPI `shinka-evolve`),
  10 generations, 2 islands, with the files in `shinka/task/`, unchanged. The task declares the program that
  returns 3 invalid, so the database holds one program that is not correct.
