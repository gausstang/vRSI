# Recording a kernel-optimisation loop

**English** · [简体中文](zh-CN/kernel-optimisation.md) · [日本語](ja/kernel-optimisation.md) · [한국어](ko/kernel-optimisation.md) · [Español](es/kernel-optimisation.md) · [Deutsch](de/kernel-optimisation.md) · [Français](fr/kernel-optimisation.md)

A kernel-optimisation loop writes a candidate kernel (by hand, with a language model or with a search),
tests it for correctness and speed, keeps it if it is better, and starts again from the kernel it kept.
That is the same loop as prompt or skill optimisation, so vRSI records it with the records it already
has. This page says which record holds which fact, and gives the lines to add to your own benchmark
harness. A complete example that runs on a CPU or an NVIDIA GPU is in
[examples/kernel_opt](../examples/kernel_opt/README.md).

vRSI does not compile, run, time or check a kernel, and it adds no dependency on PyTorch, Triton or
CUDA. Your harness measures; vRSI records what it measured, so that every number can later be traced
to a test shape and checked against the hash chain.

## 1. Which record holds which fact

| fact | record | notes |
|---|---|---|
| the test cases (shape, dtype, input range) | `item_index`, one per split | a public id per case, e.g. `M4096_N4096_K4096_bf16`; `public=True` stores the ids in clear |
| the cases the search uses to choose | split `dev` | |
| cases the search never uses to choose | split `holdout` | the holdout budget and leakage rules of vRSI apply as for any other loop |
| a kernel version | `artifact`, `kind="code"` | the content is the kernel's source and build options; only its SHA-256 and size are stored, never the source. `parents` names the version it was made from, `op` the change |
| correct or not, per case | `eval`, metric `correct` | a list of booleans aligned with the index |
| numerical error, per case | `eval`, metric `max_abs_err` | optional; record only the cases with a finite value (a mapping from case id to value) |
| speed, per case | `eval`, metric `latency_us` | declare it `lower_is_better`, so that comparisons count a lower time as a gain |
| who measured | `evaluator` of every `eval` | one id for the harness and the machine: hash of the benchmark script + GPU + driver + library versions |
| keep or drop | `decision` | your loop's verdict and reason; with `base` and `metric` vRSI also records the paired comparison with the parent |

One `eval` record holds one metric, so one evaluation of a kernel gives two or three `eval` records.

## 2. The lines to add to your harness

```python
import vrsi

METRICS = [{"name": "correct", "lower_is_better": False, "score_type": "binary"},
           {"name": "latency_us", "lower_is_better": True, "score_type": "continuous"}]
CASES = ["M1024_N1024_K1024_bf16", "M4096_N4096_K4096_bf16", "M8192_N1024_K4096_bf16"]
EVALUATOR = "gemm-bench-3f9a1c2e|RTX 5070 Ti|570.153|torch 2.9|triton 3.5"   # your harness + machine

with vrsi.attach("kernel-opt", "./store", run="gemm-search-1", metrics=METRICS) as run:
    rec = run.rec
    dev = rec.item_index("dev", CASES, public=True)
    start = rec.artifact(start_source, kind="code")
    for source, parent, change in my_search():                  # your proposer
        h = rec.artifact(source, kind="code", parents=[parent], op=change)
        ok, latency = my_bench(source, CASES)                   # your harness: lists aligned with CASES
        rec.eval(h, dev, ok, metric="correct", evaluator=EVALUATOR)
        rec.eval(h, dev, latency, metric="latency_us", evaluator=EVALUATOR)
        keep = all(ok) and my_gate(latency)                     # your rule, not vRSI's
        rec.decide(h, "accept" if keep else "reject", base=parent, metric="latency_us",
                   gate="correct-and-faster", reason="your reason in words")
```

`vrsi.attach("kernel-opt", ...)` records that the run uses the built-in template `kernel-opt`, so the
dashboard draws its diagram: kernel versions, correctness and latency on the dev cases, comparison,
decision, accepted and rejected, and correctness on the holdout cases. Without a template, create a
`vrsi.Recorder` with the same `metrics`; the records are the same.

When the source must not pass through vRSI at all, hash it yourself and pass
`rec.artifact(hash="sha256:<hex>", kind="code", ...)`.

## 3. What this shows

- **A kernel that is faster on average but wrong on one case.** `vrsi items STORE --metric correct`
  lists every case of every evaluation; the dashboard's item table does the same. An average speed-up
  does not hide a case that went from right to wrong.
- **Faster on the dev cases, not on the holdout cases.** Evaluate the starting kernel and the kernel you
  keep on the holdout split; `vrsi items STORE --metric latency_us --split holdout` and the comparison
  of the two show it case by case.
- **A change of harness or machine.** When two compared evaluations name different evaluators, vRSI
  warns in the dashboard, the report, `vrsi compare` and `vrsi items`. A benchmark script that was
  edited during the search, or a run moved to another GPU or driver, then shows up instead of passing
  as a speed-up. This only works if the evaluator id changes when the script or the machine changes, so
  build it from the script's hash and the device, as above.
- **The lineage of every kernel**: which version it was made from, by which change, with its
  correctness and speed.

## 4. Limits

- vRSI records what your harness reports. Whether a measurement is sound (warm-up, clock locking,
  caching of inputs, the tolerance of the correctness check) is your harness's responsibility.
- Latency is recorded because in this loop it is the score that the loop optimises. vRSI does not
  observe the performance of a training or serving system.
- The template is marked `experimental`: it was run with the example in `examples/kernel_opt`, not yet
  with a named kernel-search framework.
