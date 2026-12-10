# Replay of the paper 1.0 runs into vRSI

These two scripts test vRSI on real data: the 69 closed-loop runs of paper 1.0
(gausstang/rsi-agent, Qwen3-8B proposer editing a Qwen3-4B executor harness on BIRD
text-to-SQL, sign test + BH gate). No GPU is needed; the scripts only read the logs.

```
python tools/replay/import_rsi_agent_v1.py RUNS_DIR STORE_DIR      # read-only importer
python tools/replay/verify_paper1.py RUNS_DIR STORE_DIR [--json out] # recompute and compare
```

`RUNS_DIR` holds the `F_<condition>_s<seed>/` folders written by `run_loop.py`
(`items_detail.jsonl.gz`, `items.jsonl`, `candidates.csv`, `rounds.csv`,
`block_eval.csv`, `proposals.jsonl`, `run_manifest.json`). The input is not part of
this repository (BIRD-derived, CC BY-SA 4.0; archived with the 1.0 dataset).

## Result of the replay (2026-12-07)

Input: the 69 run folders from `results_2026-11-13.tar.gz` without LoRA adapters and
prompts; all 726 files matched `manifest_2026-11-13.sha256` of the 1.0 repository.

| Check (statistics from the vRSI store only) | Compared | Mismatches |
| --- | ---: | ---: |
| per-candidate `n_pos`, `n_neg`, dev gain, sign-test p | 15,987 candidates | 0 |
| BH pass set per round (q = 0.10, invalid proposals count as p = 1) | 2,098 rounds | 0 |
| accepted candidate per round (sign + BH conditions) | 1,920 rounds | 0 |
| V pass@1 at every block boundary | 345 block evaluations | 0 |
| decision `stats` record = the round's comparison (after the fix below) | 15,987 | 0 |
| BH pass set rebuilt from the store alone (decision `family_size`) | 2,098 rounds | 0 |
| vRSI's interpretation (the importer opts in with `interpret=True`): evidence level >= E2 exactly when the candidate passed BH | 15,987 | 0 |

Rounds with an accepted harness change, recomputed from the store, equal the paper:
M 7/400, M-noE 7/400, M-noP 9/400, M-h 5/400, M-m50 2/200, M-tool0 2/120.
M-judge (8B self-assessment decides) logged 178/200; the execution gate recomputed by
vRSI would have accepted 3, and vRSI rates 176 of the 178 self-judged acceptances below
E2 (110 at E0: no paired gain at all). F-closed (no evaluation) 248/320.

Import: 69 runs in about 55 s on one CPU core; the store is 39 MB (the raw logs are
339 MB, mostly SQL text that vRSI does not store).

## What the replay exposed in vRSI

1. **No Benjamini-Hochberg helper.** vRSI had only e-BH. Added `vrsi.core.stats.bh(p, q,
   family_size=None)`; it reproduces the 1.0 gate exactly (also tested against the 1.0
   reference implementation on random inputs).
2. **The BH family cannot be rebuilt from the store alone.** Proposals that fail to
   parse produce no artifact, so vRSI never sees them, but the 1.0 gate counts them as
   p = 1. Using only what is in the store, 6 of 2,098 rounds get a different BH pass
   set. **Fixed:** decisions now carry `family` and `family_size` (all proposals of the
   step, including failed ones); with them the store alone reproduces all 2,098 rounds.
3. **Evidence levels ignore multiplicity.** `E2` means "dev gain significant at
   alpha = 0.05" for one test. In the sign + BH conditions, 54 distinct candidates that
   failed BH were labelled `E2` (21 more passed BH but lost the one-per-round
   tie-break). With several candidates per round, E2 over-states the evidence.
   **Fixed:** `decide(..., family=, members=, family_size=)` computes the BH-adjusted
   p-value (`p_adj`, stored in the decision) and E2 then needs `p_adj <= alpha`. With
   `alpha = q = 0.10`, ">= E2" equals the 1.0 BH pass for all 15,987 candidates.
4. **Bug, fixed: the decision `stats` record mixed item draws.** When a candidate was
   evaluated in two rounds (different 200-item draws, distinct seeds), E3 merged both
   replicates and `decide()` wrote the merged counts under the index of the last draw
   only (4 of 15,987 decisions). The record now always holds the single comparison on
   the index it names; the merged result stays in the evidence level.
5. **Useful signal for the product.** For the M-judge runs vRSI flags 176 of the 178
   self-judged acceptances as below E2 (110 at E0: no paired gain at all), which is the
   kind of audit vRSI is meant to make visible.
6. Smaller notes: decision `by` has no value for an LLM judge or a random (blind)
   selector, so the importer uses `by="rsi"` with `gate="judge8b"` / `"blind"`; the
   evaluated system is harness x executor checkpoint, and vRSI has no composite-artifact
   notion, so the importer keys artifacts as `<harness>@<executor ckpt>` without a
   lineage edge across executor updates; `pair_evals` pairs a candidate with the
   latest base eval on the same index, and the replay had to select the round by seed.
7. Note on the 1.0 data (not a vRSI issue): `diff_hash` in `candidates.csv` includes
   the candidate's name, so it is not a content id; duplicates (`dup_of`) have
   different `diff_hash`. The importer hashes the harness content without `name`,
   which is the dedup key `run_loop.py` uses, and duplicates collapse correctly.

# Replay of public GEPA runs into vRSI (external data)

`import_gepa_state.py` imports any GEPA run directory (`gepa_state.bin`, written by
GEPA, `optimize_anything` and DSPy-GEPA) and then checks the store against the file.

```
python tools/replay/import_gepa_state.py STORE_DIR NAME=RUN_DIR [NAME=RUN_DIR ...] [--json out]
```

`gepa_state.bin` is a pickle. The importer never unpickles it with `pickle.load`: a
restricted reader builds plain containers only, and classes named in the file become
inert placeholders, so no code from the file runs (`tests/test_import_gepa.py` holds a
hostile file). The input data is not part of this repository.

## Result (2026-12-07)

Input: five saved runs from the public artifact of "optimize_anything" (ACM CAIS 2026),
github.com/gepa-ai/optimize-anything-artifact, MIT licence, folder
`acm_cais_artifact_evaluation/domains/`. Import + check of all five: 0.6 s, 1,165
records, store 660 KB, hash chain verified, 0 mismatches against the state files, and
GEPA's acceptance rule (minibatch sum greater than the parent's) recomputed from the
store holds for all 177 decisions.

| Run (what is optimised) | Iterations | Accepted / rejected / no proposal | Val items | Val seed -> best (as published) | Accepted: E0 / E1 / E2 | Final choice vs seed on val, paired | Level of final choice |
| --- | ---: | ---: | ---: | --- | ---: | --- | --- |
| aime_math (system prompt, AIME) | 33 | 9 / 24 / 0 | 45 | 0.4667 -> 0.5778 | 5 / 4 / 0 | +11.1 pp, p = 0.11, adjusted for 9 candidates p = 0.58 | E1 |
| arc_agi (agent code, ARC-AGI) | 68 | 9 / 17 / 42 | 200 | 0.565 -> 0.935 | 2 / 2 / 5 | +37.0 pp, adjusted p = 2e-18 | E2 |
| gskill bleve (skill text) | 28 | 2 / 20 / 6 | 50 | 0.28 -> 0.84 | 1 / 0 / 1 | +56.0 pp, adjusted p = 2e-7 | E2 |
| gskill jinja (skill text) | 10 | 4 / 5 / 1 | 50 | 0.52 -> 0.76 | 2 / 0 / 2 | +24.0 pp, adjusted p = 0.008 | E2 |
| circle_packing (solver code), imported with `--exact` | 87 | 27 / 60 / 0 | 1 | 1.926 -> 2.636 | 0 / 0 / 27 | +0.710, exact | E2 |

The table shows the levels after the three changes described below. The adjusted
p-value is Benjamini-Hochberg over all candidates scored on the validation set, each
compared with the seed. `--exact` for circle_packing assumes that the packing score is
deterministic and that the single instance (n = 26) is the whole target; the state file
cannot confirm this.

## What this data has and lacks

* Has: per-item scores of every kept candidate on the validation set; per-item scores
  of parent and proposal on each minibatch (paired, also for rejected proposals); the
  lineage; the text of kept candidates.
* Lacks: the text of rejected proposals (126 of 177 decisions; only in `run.log` for some runs);
  per-item test (holdout) results, which exist only as totals in the logs, so no run can
  reach E4; model calls, tokens and cost; replicates, so no run can reach E3;
  timestamps (the store holds the import time).

## What the replay exposed in vRSI

1. **E1 hid a contradicted gain. Fixed.** E1 needed a positive paired gain on any
   non-holdout split. GEPA accepts on a 3-item minibatch, so every accepted candidate was
   at least E1, including 10 of 24 (multi-item runs) whose validation score is lower than
   the parent's (arc_agi candidate 1: +1 of 3 on the minibatch, -29 pp on 200 validation
   items). Now the split with the most items decides; these 10 are E0 with
   `contradicted` set.
2. **Single-instance optimisation had no evidence path. Fixed.** circle_packing has one
   item; paired tests over items do not apply and all 27 acceptances stayed at E1. A
   metric can now be declared `exact` (deterministic score, dev items are the complete
   target): a positive gain is E2, and E2 is the highest level for such a metric.
3. **Selection on the validation set was not accounted for. Fixed in the importer,
   documented in the spec.** The final choice is recorded as one more decision against
   the seed with a `family` of all candidates scored on the validation set, so its E2
   uses the adjusted p-value. No format change was needed. Not covered: the chain of
   per-step acceptances, each against its own parent, has no common base and is still
   tested one by one.
4. **Open: duplicate items in one evaluation are not representable.** GEPA drew the same item
   twice in one minibatch (arc_agi, once); `item_index` requires unique ids, so the
   importer keeps the first draw.
5. **Open: split names are fixed.** The importer has to map "minibatch" to `search` and
   "validation" to `dev` for the evidence levels to apply.
