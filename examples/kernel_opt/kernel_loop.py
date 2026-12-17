"""A small, complete kernel-optimisation loop: it rewrites its own softmax kernel.

Each generation the loop

1. mutates the source of the current best softmax kernel (several children),
2. runs every child on a fixed set of *dev* test shapes and checks each output
   against a float64 reference (correct or not, largest absolute error),
3. times every child on every dev shape (median of repeated runs),
4. keeps a child only if it is correct on every dev shape and faster than its
   parent (geometric mean of the dev latencies).

A separate set of *holdout* shapes, which the loop never uses to choose, is run
on the starting kernel, on the current best every few generations and on the
final best. It contains shapes the dev set does not: other widths, and inputs
with large values. A kernel that skips the usual "subtract the row maximum"
step is faster and correct on the dev shapes, but overflows on large inputs;
nothing in the loop's own gate notices that.

Two back-ends run the same loop:

``numpy``   CPU only, no GPU needed. A kernel is a short NumPy function.
``triton``  NVIDIA GPU with PyTorch and Triton. A kernel is a Triton kernel;
            the starting point is ``torch.softmax``.

The proposer is a seeded random mutation of a few kernel choices; it stands in
for the language model or search method of a real kernel-optimisation system.
The loop knows nothing about vRSI. It reports what happens to an observer
object; :class:`Observer` ignores everything. The loop never reads anything
back from the observer.
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
import random
import statistics
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: A test shape: (rows, columns, scale of the inputs). Its id is public, e.g. ``r512_c1024_s1``.
Shape = Tuple[int, int, float]

DEFAULTS: Dict[str, Any] = {
    "seed": 1, "generations": 12, "children": 4, "holdout_every": 4,
    "repeats": 15, "warmup": 3, "min_gain": 0.03, "atol": 1e-5,
}

# Dev shapes: widths that are powers of two, inputs of ordinary size (standard normal).
# Holdout shapes: other widths and inputs with large values (scale 100: logits of a sharp model).
SHAPES: Dict[str, Dict[str, List[Shape]]] = {
    "numpy": {
        "dev": [(256, 128, 1.0), (512, 512, 1.0), (1024, 256, 1.0), (128, 2048, 1.0), (2048, 64, 1.0)],
        "holdout": [(300, 1000, 1.0), (96, 3000, 1.0), (512, 512, 100.0), (1500, 200, 1.0),
                    (256, 1024, 100.0)],
    },
    "triton": {
        "dev": [(4096, 128, 1.0), (4096, 512, 1.0), (8192, 1024, 1.0), (2048, 2048, 1.0), (1024, 4096, 1.0)],
        "holdout": [(4096, 1000, 1.0), (1823, 3000, 1.0), (8192, 1024, 100.0), (32768, 256, 1.0),
                    (512, 8192, 1.0), (4096, 4096, 100.0)],
    },
}


def shape_id(s: Shape) -> str:
    return "r%d_c%d_s%g" % s


class Observer:
    """Receives loop events. The base class does nothing."""

    seconds = 0.0

    def start(self, cfg: Dict[str, Any], env: Dict[str, Any], dev: Sequence[str],
              holdout: Sequence[str]) -> None: ...
    def candidate(self, cand: Dict[str, Any]) -> None: ...
    def evaluated(self, cand: Dict[str, Any], split: str, result: Dict[str, Any]) -> None: ...
    def step(self, gen: int, parent: Dict[str, Any], children: List[Dict[str, Any]],
             accepted: List[bool]) -> None: ...
    def finish(self, summary: Dict[str, Any]) -> None: ...


# -- inputs and checking ---------------------------------------------------------
def make_input(s: Shape, seed: int) -> np.ndarray:
    """The float32 input of one shape; the same seed gives the same numbers on every machine."""
    rows, cols, scale = s
    rng = np.random.default_rng([seed, rows, cols, int(scale)])
    return (rng.standard_normal((rows, cols)) * scale).astype(np.float32)


def reference(x: np.ndarray) -> np.ndarray:
    """Softmax of every row in float64, the numerically safe way."""
    z = x.astype(np.float64)
    z -= z.max(axis=1, keepdims=True)
    np.exp(z, out=z)
    z /= z.sum(axis=1, keepdims=True)
    return z


def max_abs_err(out: np.ndarray, ref: np.ndarray) -> Optional[float]:
    """Largest absolute error, or None when the output holds NaN or infinity."""
    if not np.isfinite(out).all():
        return None
    return float(np.abs(out.astype(np.float64) - ref).max())


# -- numpy back-end --------------------------------------------------------------
# A numpy kernel is generated source text; its genome is the set of choices below.
NUMPY_CHOICES: Dict[str, List[Any]] = {
    "stable": [True, False],                 # subtract the row maximum before exp
    "dtype": ["float64", "float32"],         # precision of the work arrays
    "inplace": [False, True],                # reuse one buffer instead of new arrays
    "chunk": [0, 64, 256, 1024],             # rows per block (0 = all rows at once)
    "recip": [False, True],                  # multiply by 1/sum instead of dividing
}
NUMPY_START = {"stable": True, "dtype": "float64", "inplace": False, "chunk": 0, "recip": False}


def numpy_source(g: Dict[str, Any]) -> str:
    """The Python source of the kernel that genome *g* describes."""
    lines = ["def kernel(x, out):",
             "    n = x.shape[0]",
             "    step = %d or n" % g["chunk"],
             "    for i in range(0, n, step):",
             "        z = x[i:i + step].astype(np.%s)" % g["dtype"]]
    if g["stable"]:
        lines.append("        z %s z.max(axis=1, keepdims=True)" % ("-=" if g["inplace"] else "= z -"))
    lines.append("        np.exp(z, out=z)" if g["inplace"] else "        z = np.exp(z)")
    if g["recip"]:
        lines.append("        z *= 1.0 / z.sum(axis=1, keepdims=True)" if g["inplace"]
                     else "        z = z * (1.0 / z.sum(axis=1, keepdims=True))")
    else:
        lines.append("        z /= z.sum(axis=1, keepdims=True)" if g["inplace"]
                     else "        z = z / z.sum(axis=1, keepdims=True)")
    lines.append("        out[i:i + step] = z")
    return "\n".join(lines) + "\n"


class NumpyBackend:
    name = "numpy"
    choices = NUMPY_CHOICES

    def __init__(self) -> None:
        self.inputs: Dict[Shape, Tuple[np.ndarray, np.ndarray]] = {}

    def environment(self) -> Dict[str, Any]:
        return {"backend": "numpy", "numpy": np.__version__, "device": platform.processor() or platform.machine()}

    def start(self) -> Tuple[Dict[str, Any], str]:
        return dict(NUMPY_START), numpy_source(NUMPY_START)

    def source(self, g: Dict[str, Any]) -> str:
        return numpy_source(g)

    def prepare(self, shapes: Sequence[Shape], seed: int) -> None:
        for s in shapes:
            x = make_input(s, seed)
            self.inputs[s] = (x, reference(x))

    def run(self, src: str, s: Shape, repeats: int, warmup: int) -> Tuple[Optional[float], float]:
        scope: Dict[str, Any] = {"np": np}
        exec(compile(src, "<kernel>", "exec"), scope)  # noqa: S102  # nosec B102: source text this file generated
        kernel: Callable[[np.ndarray, np.ndarray], None] = scope["kernel"]
        x, ref = self.inputs[s]
        out = np.empty_like(x)
        with np.errstate(over="ignore", invalid="ignore"):
            kernel(x, out)
            err = max_abs_err(out, ref)
            for _ in range(warmup):
                kernel(x, out)
            times = []
            for _ in range(repeats):
                t0 = time.perf_counter()
                kernel(x, out)
                times.append(time.perf_counter() - t0)
        return err, statistics.median(times) * 1e6


# -- triton back-end -------------------------------------------------------------
TRITON_CHOICES: Dict[str, List[Any]] = {
    "stable": [True, False],                 # subtract the row maximum before exp
    "exp2": [False, True],                   # exp(x) as exp2(x * log2(e))
    "warps": [1, 2, 4, 8, 16],               # num_warps of the launch
    "stages": [1, 2, 3, 4],                  # num_stages of the launch
    "per_sm": [1, 2, 4, 8],                  # programs per streaming multiprocessor
}
TRITON_START_GENOME = {"stable": True, "exp2": False, "warps": 4, "stages": 2, "per_sm": 4}
TORCH_START = "torch.softmax(x, dim=1)\n"

TRITON_TEMPLATE = '''
@triton.jit
def kernel(out_ptr, in_ptr, in_stride, out_stride, n_rows, n_cols, BLOCK: tl.constexpr):
    start = tl.program_id(0)
    step = tl.num_programs(0)
    for row in tl.range(start, n_rows, step, num_stages=%(stages)d):
        cols = tl.arange(0, BLOCK)
        mask = cols < n_cols
        x = tl.load(in_ptr + row * in_stride + cols, mask=mask, other=-float("inf"))
%(shift)s        e = %(exp)s
        e = tl.where(mask, e, 0.0)
        y = e / tl.sum(e, axis=0)
        tl.store(out_ptr + row * out_stride + cols, y, mask=mask)

LAUNCH = {"num_warps": %(warps)d, "per_sm": %(per_sm)d}
'''


def triton_source(g: Dict[str, Any]) -> str:
    return TRITON_TEMPLATE % {
        "stages": g["stages"], "warps": g["warps"], "per_sm": g["per_sm"],
        "shift": "        x = x - tl.max(x, axis=0)\n" if g["stable"] else "",
        "exp": "tl.exp2(x * 1.4426950408889634)" if g["exp2"] else "tl.exp(x)"}


class TritonBackend:
    """Runs Triton kernels on the first CUDA device. Imports torch and triton only when used."""

    name = "triton"
    choices = TRITON_CHOICES

    def __init__(self) -> None:
        import torch
        import triton
        import triton.language as tl
        from triton.testing import do_bench
        if not torch.cuda.is_available():
            raise RuntimeError("no CUDA device: PyTorch reports torch.cuda.is_available() == False")
        self.torch, self.triton, self.tl, self.do_bench = torch, triton, tl, do_bench
        self.dev = torch.device("cuda:0")
        self.sms = torch.cuda.get_device_properties(0).multi_processor_count
        self.inputs: Dict[Shape, Tuple[Any, np.ndarray]] = {}
        self.compiled: Dict[str, Tuple[Any, Dict[str, int]]] = {}

    def environment(self) -> Dict[str, Any]:
        t = self.torch
        p = t.cuda.get_device_properties(0)
        return {"backend": "triton", "device": t.cuda.get_device_name(0),
                "capability": "%d.%d" % (p.major, p.minor), "sms": self.sms,
                "memory_gb": round(p.total_memory / 2 ** 30, 1), "torch": t.__version__,
                "cuda": t.version.cuda, "triton": self.triton.__version__, "driver": _nvidia_driver()}

    def start(self) -> Tuple[Dict[str, Any], str]:
        return {"torch": True}, TORCH_START

    def source(self, g: Dict[str, Any]) -> str:
        return TORCH_START if g.get("torch") else triton_source(g)

    def prepare(self, shapes: Sequence[Shape], seed: int) -> None:
        for s in shapes:
            x = make_input(s, seed)
            self.inputs[s] = (self.torch.from_numpy(x).to(self.dev), reference(x))

    def _callable(self, src: str) -> Callable[[Any, Any], Any]:
        """A function (input, output buffer) -> result; torch.softmax allocates its own result."""
        torch = self.torch
        if src == TORCH_START:
            return lambda x, out: torch.softmax(x, dim=1)
        if src not in self.compiled:
            # Triton reads a kernel's source from a file, so the generated text is written to one
            import importlib.util
            import os
            import tempfile
            d = os.path.join(tempfile.gettempdir(), "vrsi_kernel_opt")
            os.makedirs(d, exist_ok=True)
            name = "k_" + hashlib.sha256(src.encode()).hexdigest()[:16]
            path = os.path.join(d, name + ".py")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("import triton\nimport triton.language as tl\n" + src)
            spec = importlib.util.spec_from_file_location(name, path)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self.compiled[src] = (mod.kernel, mod.LAUNCH)
        kernel, launch = self.compiled[src]
        triton, sms = self.triton, self.sms

        def call(x: Any, out: Any) -> Any:
            rows, cols = x.shape
            grid = (min(rows, sms * launch["per_sm"]),)
            kernel[grid](out, x, x.stride(0), out.stride(0), rows, cols,
                         BLOCK=triton.next_power_of_2(cols), num_warps=launch["num_warps"])
            return out
        return call

    def run(self, src: str, s: Shape, repeats: int, warmup: int) -> Tuple[Optional[float], float]:
        fn = self._callable(src)
        x, ref = self.inputs[s]
        out = self.torch.empty_like(x)
        y = fn(x, out)
        self.torch.cuda.synchronize()
        err = max_abs_err(y.cpu().numpy(), ref)
        ms = self.do_bench(lambda: fn(x, out), warmup=max(warmup, 1) * 5, rep=max(repeats, 1) * 5,
                           return_mode="median")
        return err, float(ms) * 1e3


def _nvidia_driver() -> str:
    import shutil
    import subprocess  # nosec B404: a fixed command, no shell, read-only
    exe = shutil.which("nvidia-smi")
    if not exe:
        return "unknown"
    try:
        out = subprocess.run([exe, "--query-gpu=driver_version", "--format=csv,noheader"],  # noqa: S603  # nosec B603
                             capture_output=True, text=True, timeout=20, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return out.strip().splitlines()[0] if out.strip() else "unknown"


def backend(name: str) -> Any:
    if name == "numpy":
        return NumpyBackend()
    if name == "triton":
        return TritonBackend()
    raise ValueError("backend must be numpy or triton")


# -- the loop --------------------------------------------------------------------
def harness_id(env: Dict[str, Any]) -> str:
    """Who measured: this file's hash plus the device and its software, as one evaluator id."""
    with open(__file__, "rb") as fh:
        code = hashlib.sha256(fh.read()).hexdigest()[:12]
    keys = ("device", "driver", "cuda", "torch", "triton", "numpy")
    return "kernel-harness-%s|%s" % (code, "|".join(str(env[k]) for k in keys if k in env))


def geomean(xs: Sequence[float]) -> float:
    return math.exp(sum(math.log(v) for v in xs) / len(xs))


def mutate(rng: random.Random, g: Dict[str, Any], choices: Dict[str, List[Any]]) -> Tuple[Dict[str, Any], str]:
    """Change one or two choices of *g*; return the new genome and a short name of the change."""
    child = dict(g)
    changed = []
    for key in rng.sample(sorted(choices), rng.choice((1, 2))):
        options = [v for v in choices[key] if v != g[key]]
        child[key] = rng.choice(options)
        changed.append("%s:%s" % (key, child[key]))
    return child, "+".join(changed)


def run_loop(cfg_in: Dict[str, Any], observer: Optional[Observer] = None,
             log: Callable[[str], None] = print, kernels: Any = None) -> Dict[str, Any]:
    cfg = dict(DEFAULTS)
    cfg.update(cfg_in)
    obs = observer or Observer()
    be = kernels or backend(cfg["backend"])
    rng = random.Random(cfg["seed"])
    shapes = SHAPES[be.name]
    ids = {split: [shape_id(s) for s in shapes[split]] for split in shapes}
    be.prepare(shapes["dev"] + shapes["holdout"], cfg["seed"])
    env = be.environment()
    env["harness"] = harness_id(env)
    obs.start(cfg, env, ids["dev"], ids["holdout"])
    t_start = time.perf_counter()
    history: List[Dict[str, Any]] = []
    holdout_reads = 0

    def new_candidate(genome: Dict[str, Any], parent: Optional[Dict[str, Any]], gen: int, op: str) -> Dict[str, Any]:
        src = be.source(genome)
        c = {"genome": genome, "source": src, "hash": "sha256:" + hashlib.sha256(src.encode()).hexdigest(),
             "parent": parent["hash"] if parent else None, "gen": gen, "op": op}
        obs.candidate(c)
        return c

    def evaluate(c: Dict[str, Any], split: str) -> Dict[str, Any]:
        errs: List[Optional[float]] = []
        lat: List[float] = []
        t0 = time.perf_counter()
        for s in shapes[split]:
            err, us = be.run(c["source"], s, cfg["repeats"], cfg["warmup"])
            errs.append(err)
            lat.append(us)
        correct = [e is not None and e <= cfg["atol"] for e in errs]
        res = {"correct": correct, "err": errs, "latency_us": lat, "secs": time.perf_counter() - t0,
               "all_correct": all(correct), "geomean_us": geomean(lat)}
        c[split] = res
        obs.evaluated(c, split, res)
        return res

    def holdout(c: Dict[str, Any]) -> None:
        nonlocal holdout_reads
        if "holdout" not in c:
            evaluate(c, "holdout")
            holdout_reads += 1

    g0, _ = be.start()
    root = new_candidate(g0, None, 0, "start")
    tried = {root["source"]}
    evaluate(root, "dev")
    holdout(root)
    log("start   %s  dev %s, %.1f us" % (root["hash"][7:19], _ok(root["dev"]), root["dev"]["geomean_us"]))
    best = root
    first_genome = TRITON_START_GENOME if be.name == "triton" else None
    for gen in range(1, cfg["generations"] + 1):
        children = []
        for _ in range(cfg["children"]):
            for _attempt in range(50):                  # a kernel already tried is not tried again
                if "torch" in best["genome"]:
                    genome, change = mutate(rng, first_genome, be.choices)   # the first Triton kernels
                    change = "port-to-triton+" + change
                else:
                    genome, change = mutate(rng, best["genome"], be.choices)
                if be.source(genome) not in tried:
                    break
            else:
                continue                                # no new kernel near this parent
            tried.add(be.source(genome))
            c = new_candidate(genome, best, gen, change)
            evaluate(c, "dev")
            children.append(c)
        accepted = [c["dev"]["all_correct"] and
                    c["dev"]["geomean_us"] < best["dev"]["geomean_us"] * (1 - cfg["min_gain"]) for c in children]
        obs.step(gen, best, children, accepted)
        winners = [c for c, ok in zip(children, accepted) if ok]
        history.append({"gen": gen, "parent": best["hash"], "children": [
            {"hash": c["hash"], "op": c["op"], "dev": c["dev"], "accepted": ok} for c, ok in zip(children, accepted)]})
        if winners:
            best = min(winners, key=lambda c: c["dev"]["geomean_us"])
        log("gen %2d  best %s  dev %.1f us  accepted %d/%d" % (gen, best["hash"][7:19], best["dev"]["geomean_us"],
                                                              len(winners), len(children)))
        if gen % cfg["holdout_every"] == 0 or gen == cfg["generations"]:
            holdout(best)
            log("        holdout of best: %s" % _ok(best["holdout"]))
    seconds = time.perf_counter() - t_start
    summary = {"config": cfg, "environment": env, "root": root["hash"], "best": best["hash"],
               "best_genome": best["genome"], "best_source": best["source"],
               "root_dev_us": root["dev"]["geomean_us"], "best_dev_us": best["dev"]["geomean_us"],
               "root_holdout": root["holdout"], "best_holdout": best["holdout"],
               "candidates": 1 + sum(len(h["children"]) for h in history),
               "accepted": sum(c["accepted"] for h in history for c in h["children"]),
               "holdout_reads": holdout_reads, "history": history, "dev_shapes": ids["dev"],
               "holdout_shapes": ids["holdout"], "seconds": seconds,
               "observer_seconds": obs.seconds}
    obs.finish(summary)
    summary["observer_seconds"] = obs.seconds
    return summary


def _ok(res: Dict[str, Any]) -> str:
    return "%d/%d correct" % (sum(res["correct"]), len(res["correct"]))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Run the loop alone, without vRSI.")
    ap.add_argument("--backend", default="numpy", choices=["numpy", "triton"])
    ap.add_argument("--generations", type=int, default=DEFAULTS["generations"])
    a = ap.parse_args()
    s = run_loop({"backend": a.backend, "generations": a.generations})
    print(json.dumps({k: s[k] for k in ("root_dev_us", "best_dev_us", "best_genome", "accepted")}, indent=1))
