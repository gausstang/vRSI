# Test data written by real tools

* `full_ft/`: output directory of a 20-step full fine-tuning of a one-layer GPT-2 with random weights
  (transformers 5.27.0, torch 2.15.0, CPU): `config.json`, `model.safetensors` and the `trainer_state.json` of
  both checkpoints, unchanged. The other checkpoint files (optimizer, pickled arguments) are left out.
* `lm_eval/`: the two samples files of `lm_eval --model dummy --log_samples` (lm-eval 0.4.13) on two toy tasks of
  12 documents: one multiple-choice task (metric `acc`), one generation task with two filters (metrics
  `exact_match` and `bleu`), unchanged.
