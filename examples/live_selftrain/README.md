# Live test: a self-training loop recorded by vRSI

[中文](README.zh-CN.md)

A small but complete recursive self-improvement loop that runs on a laptop CPU in a few minutes,
recorded live by vRSI. It needs no GPU, no model download, no dataset and no network.

It is a test of vRSI, not a research result: the model is tiny and the puzzle is easy.

## What the loop does

A 2-layer transformer (about 100k parameters) starts from random weights and teaches itself to fill
the empty cells of 4x4 sudoku grids. Nobody gives it answers. In every generation a parent is drawn
from an archive of all accepted candidates, and three children are made from it. Each child

1. samples several answers for fresh puzzles,
2. keeps only the answers that an exact checker confirms,
3. fine-tunes on its own confirmed answers, so the weights change,
4. is compared with its parent, puzzle by puzzle, on a fixed dev set of 400 puzzles.

The self-training recipe (sampling temperature, samples per puzzle, puzzle difficulty, learning rate,
steps) belongs to the candidate. It is inherited and mutated, so the loop also searches over how it
improves itself. A child enters the archive when its dev pass@1 is higher than its parent's. This
rule is deliberately weak, so that vRSI has something to say about it. A holdout set of 1000 puzzles
is evaluated a few times and never used for decisions.

Compared with the loops vRSI had seen before (paper 1.0: harness search with a statistical gate;
GEPA: prompt optimisation), this one changes weights, keeps an archive with a lineage tree, mutates
its own improvement recipe, uses a deterministic evaluator, and tracks pass@1 next to pass@k.

## What is tested

`run_live_test.py` runs the same loop three times with the same seed: without vRSI, with vRSI
(observe mode), and without vRSI again. Then it checks:

| check | meaning |
|---|---|
| `loop_is_reproducible_without_vrsi` | the two runs without vRSI took identical decisions |
| `same_decisions_with_vrsi` | the run with vRSI took exactly the same decisions (non-interference) |
| `store_verifies` | hash chain, schema, sequence and checkpoints of the store are valid |
| `store_matches_loop` | scores and accept/reject decisions read back from the store equal the loop's own |
| `report_rendered` | the offline HTML report could be built from the store |

It also reports the time spent inside vRSI calls, the wall-clock difference, the store size, and the
evidence level (E0 to E4) vRSI gives to each decision of the loop.

## Run it

```bash
python -m pip install torch                      # any recent version; CPU build is enough
python -m pip install vrsi-0.1.0a2-py3-none-any.whl   # or: pip install -e ../..  from a checkout
python run_live_test.py                          # about 5 to 15 minutes on a desktop CPU
python run_live_test.py --quick                  # 2-minute smoke test
```

A smaller PyTorch download on Linux x86-64: `python -m pip install torch --index-url https://download.pytorch.org/whl/cpu`.

Options: `--seed N`, `--generations N`, `--threads N`, `--device cuda` (the default `cpu` is what makes
the three runs comparable bit for bit; on a GPU the first check may fail for reasons unrelated to vRSI).

Output: `live_test_out/` (`result.json`, `console.log`, `report.html`, `vrsi-store/`) and
`vrsi_live_test_result.zip` with the same content except the store's `keys/` directory. Look at the run afterwards with
`python -m vrsi serve live_test_out/vrsi-store`.

The files contain puzzle ids, scores, weight hashes, timings and the versions of Python, PyTorch and
the operating system. They contain no host name, no user name, no paths and no model weights.

## Files

* `selftrain_loop.py`: the loop. It does not import vRSI; it reports events to an observer object and
  never reads anything back from it.
* `run_live_test.py`: the vRSI adapter (`VrsiObserver`, about 60 lines) and the test protocol.
