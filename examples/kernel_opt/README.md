# Kernel optimisation: a loop that rewrites its own softmax kernel, recorded by vRSI

[中文](README.zh-CN.md)

A small, complete kernel-optimisation loop, recorded live by vRSI through the built-in template
`kernel-opt`. It runs on a CPU in a few seconds with NumPy, and on an NVIDIA GPU with Triton.
It needs no model download, no dataset and no network.

It is a test of vRSI, not a research result: the kernel is a row softmax and the proposer is a
seeded random mutation that stands in for the language model or search method of a real system.

## What the loop does

Each generation the loop

1. makes several children of the current best kernel by changing one or two of its choices
   (subtract the row maximum or not, precision, buffer reuse, rows per block; on the GPU also
   `exp` or `exp2`, `num_warps`, `num_stages`, programs per multiprocessor),
2. runs every child on the five **dev** shapes and compares each output with a float64 reference
   (correct when the largest absolute error is at most `1e-5`),
3. times every child on every dev shape (median of repeated runs),
4. keeps a child only if it is correct on every dev shape and at least 3 % faster than its parent
   (geometric mean of the dev latencies).

A kernel that was already tried is not tried again. The **holdout** shapes are never used to choose.
They hold widths that are not powers of two and inputs with large values (scale 100), and they are
run on the starting kernel, on the best kernel every 4 generations and at the end.

The starting kernel is a plain NumPy softmax (`numpy`) or `torch.softmax` (`triton`).

## What vRSI records

| fact | vRSI record |
|---|---|
| the test shapes, e.g. `r512_c1024_s1` | `item_index` for `dev` and `holdout`, public ids |
| every kernel version | `artifact` of kind `code`: SHA-256 of its source, parent, the change (`op`), the choices (`label`). The source itself is not stored |
| correct or not, per shape | `eval`, metric `correct` |
| largest absolute error, per shape | `eval`, metric `max_abs_err` (lower is better); a shape whose output holds NaN or infinity has no value |
| median latency, per shape | `eval`, metric `latency_us` (lower is better) |
| who measured | `evaluator` = hash of `kernel_loop.py` + device + driver and library versions |
| keep or drop | `decision` with the loop's reason, paired with the parent on `latency_us` |

vRSI does not compile, run, time or judge any kernel. The numbers are the loop's own.

## What the test checks

`run_kernel_test.py` runs the loop once with vRSI and checks:

| check | meaning |
|---|---|
| `store_verifies` | hash chain, schema, sequence and checkpoints of the store are valid |
| `store_matches_loop` | correctness, error and latency of every kernel on every dev shape, and every decision, read back from the store equal the loop's own |
| `every_candidate_recorded` | one `artifact` per kernel the loop tried |
| `report_rendered` | the offline HTML report could be built from the store |

From the store alone it then lists the holdout shapes on which a kernel the loop accepted is wrong,
and the holdout shapes on which the best kernel is slower than the starting one. It also reports the
time spent inside vRSI calls and the size of the store. Measured times vary from run to run, so two
runs do not take the same decisions; the test makes no claim of that kind.

On the CPU of the machine this example was written on, a typical run makes the dev shapes about 4
times faster and accepts a kernel that does not subtract the row maximum and works in float32. That
kernel is correct on every dev shape and gives NaN on the two holdout shapes with large inputs. The
loop's gate does not see it; `vrsi items` shows it shape by shape.

## Run it on a CPU

```bash
python -m pip install vrsi numpy
python run_kernel_test.py              # a few seconds
python run_kernel_test.py --quick      # 3 generations
```

## Run it on an NVIDIA GPU (Linux)

Needs an NVIDIA driver that supports the GPU (for an RTX 50 series card: driver 570 or newer) and a
PyTorch build with CUDA; the PyTorch wheels for Linux on PyPI include CUDA and Triton.

```bash
./setup_env.sh                                     # ./.venv with vRSI, numpy, torch (and Triton)
./.venv/bin/python run_kernel_test.py --backend triton --quick    # about a minute
./.venv/bin/python run_kernel_test.py --backend triton            # 12 generations, a few minutes
```

On Windows, Triton comes from the separate package `triton-windows`; this example was not run there.

## Look at the result

```bash
vrsi verify kernel_test_out/vrsi-store
vrsi items kernel_test_out/vrsi-store --metric correct --split holdout
vrsi items kernel_test_out/vrsi-store --metric latency_us --split holdout
vrsi serve kernel_test_out/vrsi-store                 # dashboard with the kernel-opt diagram
```

`kernel_test_out/report.html` is the offline report. `kernel_test_out/result.json` holds every number
of the test; the script also writes `vrsi_kernel_test_result.zip` with the store (without its key),
the log and the report.

Options: `--seed N`, `--generations N`, `--out DIR`, `--quick`.

## Use it for your own kernels

`kernel_loop.py` is the loop; `run_kernel_test.py` holds the adapter (`VrsiObserver`, about 60 lines)
that turns the loop's events into records. To record your own kernel search, call the same
`Recorder` methods from your harness: one `artifact` per kernel version, three `eval` records per
evaluation (`correct`, `max_abs_err`, `latency_us`), one `decision` per keep or drop. See
[docs/kernel-optimisation.md](../../docs/kernel-optimisation.md).
