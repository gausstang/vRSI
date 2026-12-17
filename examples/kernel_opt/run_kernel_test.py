#!/usr/bin/env python3
"""vRSI kernel-optimisation test: record a real loop that rewrites its own softmax kernel.

Runs the loop of ``kernel_loop.py`` once, with vRSI recording through the
built-in template ``kernel-opt``, and then checks

  1. integrity: the store passes ``vrsi verify``,
  2. fidelity: correctness, error and latency of every kernel on every shape,
     and every accept/reject decision, read back from the store equal what the
     loop computed itself,
  3. overhead: seconds spent inside vRSI calls,

and lists, from the store alone, what the loop's own gate did not see: holdout
shapes on which an accepted kernel is wrong, and holdout shapes on which the
best kernel is slower than the starting one.

The loop's choices depend on measured times, so two runs on one machine do
not take identical decisions; the test therefore makes no claim of that kind.

Everything is local. No network, no model download, no dataset download.
Results go to ``kernel_test_out/`` and ``vrsi_kernel_test_result.zip``.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import time
import zipfile
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import vrsi
    from vrsi.core.store import Store
    from vrsi.core.view import View
except ImportError:
    sys.exit("vRSI is missing. Install it first:  python -m pip install vrsi")

import kernel_loop as loop  # noqa: E402  (after the check that vRSI is installed, which names the fix)

METRICS = [{"name": "correct", "lower_is_better": False, "score_type": "binary"},
           {"name": "max_abs_err", "lower_is_better": True, "score_type": "continuous"},
           {"name": "latency_us", "lower_is_better": True, "score_type": "continuous"}]


class VrsiObserver(loop.Observer):
    """Adapter: turns loop events into vRSI records. Returns nothing to the loop."""

    def __init__(self, path: str, run: str) -> None:
        self.path, self.run_name = path, run
        self.seconds = 0.0
        self.rec: Any = None
        self.idx: Dict[str, Any] = {}
        self.evaluator = ""

    def _timed(fn):  # type: ignore[no-untyped-def]
        def wrapped(self, *a, **kw):  # type: ignore[no-untyped-def]
            t0 = time.perf_counter()
            try:
                return fn(self, *a, **kw)
            finally:
                self.seconds += time.perf_counter() - t0
        return wrapped

    @_timed
    def start(self, cfg, env, dev, holdout):  # type: ignore[no-untyped-def]
        self.evaluator = env["harness"]
        attached = vrsi.attach(
            "kernel-opt", self.path, run=self.run_name, name="softmax kernel optimisation (%s)" % cfg["backend"],
            framework={"name": "vrsi-kernel-opt-example", "version": "1"}, metrics=METRICS,
            holdout_budget=cfg["generations"] // cfg["holdout_every"] + 2, seed=cfg["seed"],
            labels={"backend": cfg["backend"], "device": str(env.get("device", "")),
                    "atol": str(cfg["atol"])})
        self.rec = attached.rec
        # test shapes are public ids such as r512_c1024_s1: no personal data, stored in clear
        self.idx["dev"] = self.rec.item_index("dev", dev, public=True)
        self.idx["holdout"] = self.rec.item_index("holdout", holdout, public=True)

    @_timed
    def candidate(self, cand):  # type: ignore[no-untyped-def]
        label = json.dumps(cand["genome"], sort_keys=True, separators=(",", ":"))
        self.rec.artifact(cand["source"], kind="code", parents=[cand["parent"]] if cand["parent"] else [],
                          op=cand["op"], gen=cand["gen"], label=label)

    @_timed
    def evaluated(self, cand, split, result):  # type: ignore[no-untyped-def]
        idx, h, ev = self.idx[split], cand["hash"], self.evaluator
        self.rec.eval(h, idx, result["correct"], metric="correct", evaluator=ev, cost={"secs": result["secs"]})
        # an output with NaN or infinity has no error value: only the finite ones are recorded
        errs = {item: e for item, e in zip(idx.items, result["err"]) if e is not None}
        self.rec.eval(h, idx, errs, metric="max_abs_err", evaluator=ev)
        self.rec.eval(h, idx, result["latency_us"], metric="latency_us", evaluator=ev)

    @_timed
    def step(self, gen, parent, children, accepted):  # type: ignore[no-untyped-def]
        members = [c["hash"] for c in children]
        for c, ok in zip(children, accepted):
            d = c["dev"]
            reason = "%d/%d dev shapes correct, dev geomean %.1f us vs parent %.1f us" % (
                sum(d["correct"]), len(d["correct"]), d["geomean_us"], parent["dev"]["geomean_us"])
            self.rec.decide(c["hash"], "accept" if ok else "reject", base=parent["hash"], metric="latency_us",
                            gate="dev-correct-and-faster", reason=reason, family="gen-%d" % gen, members=members)

    @_timed
    def finish(self, summary):  # type: ignore[no-untyped-def]
        self.rec.close()


def read_back(store_path: str, run: str, summary: Dict[str, Any]) -> Dict[str, Any]:
    """Compare what vRSI stored with what the loop computed, and list findings from the store alone."""
    st = Store(store_path)
    report = st.verify()
    view = View.load(st)
    mism: List[str] = []

    def stored(h: str, split: str, metric: str) -> Optional[List[Any]]:
        ev = view.latest_eval(run, h, split, metric)
        if ev is None:
            return None
        if metric == "correct":
            return ev.solved().to_bools()
        present = ev.present()
        vals = ev.as_floats()
        return [v if p else None for v, p in zip(vals, present.to_bools())]

    def same(a: Optional[List[Any]], b: List[Any]) -> bool:
        if a is None or len(a) != len(b):
            return False
        return all((x is None and y is None) or (x is not None and y is not None and abs(float(x) - float(y))
                                                 <= 1e-9 * max(1.0, abs(float(y)))) for x, y in zip(a, b))

    checked = 0
    for h in summary["history"]:
        for c in h["children"]:
            d = c["dev"]
            for metric, want in (("correct", d["correct"]), ("max_abs_err", d["err"]), ("latency_us", d["latency_us"])):
                checked += 1
                if not same(stored(c["hash"], "dev", metric), want):
                    mism.append("dev %s of %s" % (metric, c["hash"][7:19]))
    decisions = {(x["artifact"], x.get("family")): x for x in view.decisions.get(run, [])}
    for h in summary["history"]:
        for c in h["children"]:
            x = decisions.get((c["hash"], "gen-%d" % h["gen"]))
            if x is None or x["verdict"] != ("accept" if c["accepted"] else "reject") or x.get("base") != h["parent"]:
                mism.append("decision of %s" % c["hash"][7:19])
    # findings: only from the store
    holdout_ids = summary["holdout_shapes"]
    wrong: Dict[str, List[str]] = {}
    for x in view.decisions.get(run, []):
        if x["verdict"] != "accept":
            continue
        ok = stored(x["artifact"], "holdout", "correct")
        if ok is not None and not all(ok):
            wrong[x["artifact"]] = [s for s, v in zip(holdout_ids, ok) if not v]
    slower: List[Dict[str, Any]] = []
    root_lat = stored(summary["root"], "holdout", "latency_us")
    best_lat = stored(summary["best"], "holdout", "latency_us")
    if root_lat and best_lat:
        for s, r, b in zip(holdout_ids, root_lat, best_lat):
            if r is not None and b is not None and b > r:
                slower.append({"shape": s, "start_us": r, "best_us": b})
    return {"verify_ok": bool(report.ok), "records": report.records, "values_checked": checked,
            "mismatches": mism,
            "artifacts": sum(1 for (r, _h) in view.artifacts if r == run),
            "accepted_but_wrong_on_holdout": {k[7:19]: v for k, v in wrong.items()},
            "holdout_slower_than_start": slower}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", default="numpy", choices=["numpy", "triton"],
                    help="numpy: CPU, no GPU needed (default); triton: NVIDIA GPU with PyTorch + Triton")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--generations", type=int, default=loop.DEFAULTS["generations"])
    ap.add_argument("--out", default=os.path.join(os.getcwd(), "kernel_test_out"))
    ap.add_argument("--quick", action="store_true", help="smoke test: 3 generations, fewer repeats")
    a = ap.parse_args()
    try:
        kernels = loop.backend(a.backend)
    except (ImportError, RuntimeError) as e:
        sys.exit("The %s back-end cannot run here: %s" % (a.backend, e))
    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    os.makedirs(a.out)
    cfg: Dict[str, Any] = {"backend": a.backend, "seed": a.seed, "generations": a.generations}
    if a.quick:
        cfg.update(generations=3, holdout_every=3, repeats=5, warmup=1)
    run_name = "kernel-opt-%s-seed%d" % (a.backend, a.seed)
    store_path = os.path.join(a.out, "vrsi-store")
    log_fh = open(os.path.join(a.out, "console.log"), "w", encoding="utf-8", newline="\n")

    def say(msg: str = "") -> None:
        print(msg, flush=True)
        log_fh.write(msg + "\n")
        log_fh.flush()

    host = {"python": platform.python_version(), "os": platform.system(), "os_release": platform.release(),
            "machine": platform.machine(), "vrsi": getattr(vrsi, "__version__", "?")}
    say("vRSI kernel-optimisation test | " + json.dumps(host))
    obs = VrsiObserver(store_path, run_name)
    summary = loop.run_loop(cfg, obs, log=say, kernels=kernels)
    say("environment | " + json.dumps(summary["environment"]))
    back = read_back(store_path, run_name, summary)
    report_ok = True
    try:
        from vrsi.dashboard.server import render_report
        with open(os.path.join(a.out, "report.html"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(render_report(Store(store_path), run_name, "holdout", "correct"))
    except Exception as e:  # the report is a convenience; the test result does not depend on it
        report_ok = False
        say("report could not be rendered: %r" % (e,))
    checks = {"store_verifies": back["verify_ok"], "store_matches_loop": not back["mismatches"],
              "every_candidate_recorded": back["artifacts"] == summary["candidates"],
              "report_rendered": report_ok}
    store_bytes = sum(os.path.getsize(os.path.join(d, f)) for d, _s, fs in os.walk(store_path) for f in fs)
    result = {"test": "vrsi-kernel-opt/1", "host": host, "environment": summary["environment"],
              "config": summary["config"], "checks": checks,
              "overhead": {"seconds_loop": summary["seconds"], "seconds_inside_vrsi": summary["observer_seconds"],
                           "inside_vrsi_percent": 100.0 * summary["observer_seconds"] / summary["seconds"],
                           "store_bytes": store_bytes, "records": back["records"]},
              "loop": {k: summary[k] for k in ("root", "best", "best_genome", "root_dev_us", "best_dev_us",
                                               "candidates", "accepted", "holdout_reads")},
              "best_source": summary["best_source"], "vrsi_read_back": back, "history": summary["history"]}
    with open(os.path.join(a.out, "result.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, indent=1, sort_keys=True)

    say("\n================ RESULT ================")
    say("dev latency (geomean)  start %.1f us -> best %.1f us  (%.2fx)"
        % (summary["root_dev_us"], summary["best_dev_us"], summary["root_dev_us"] / summary["best_dev_us"]))
    say("holdout correct        start %d/%d -> best %d/%d"
        % (sum(summary["root_holdout"]["correct"]), len(summary["holdout_shapes"]),
           sum(summary["best_holdout"]["correct"]), len(summary["holdout_shapes"])))
    say("candidates %d, accepted by the loop %d" % (summary["candidates"], summary["accepted"]))
    for h, shapes in back["accepted_but_wrong_on_holdout"].items():
        say("accepted by the loop but wrong on holdout: %s on %s" % (h, ", ".join(shapes)))
    for s in back["holdout_slower_than_start"]:
        say("best is slower than the start on holdout %s: %.1f us vs %.1f us" % (s["shape"], s["best_us"],
                                                                                  s["start_us"]))
    say("overhead: %.3f s inside vRSI of %.1f s (%.2f%%), store %d records / %.0f KB"
        % (summary["observer_seconds"], summary["seconds"], result["overhead"]["inside_vrsi_percent"],
           back["records"], store_bytes / 1024))
    for name, ok in checks.items():
        say("[%s] %s" % ("PASS" if ok else "FAIL", name))
    if back["mismatches"]:
        say("mismatches: %s" % back["mismatches"][:10])
    log_fh.close()
    # printed only, not logged: the path may hold the user name, and the log goes into the result file
    print("\nper shape: vrsi items %s --metric correct --split holdout" % store_path)

    parent = os.path.dirname(a.out.rstrip("/\\")) or "."
    zip_path = os.path.join(parent, "vrsi_kernel_test_result.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for d, subdirs, fs in os.walk(a.out):
            for private in ("keys", "context"):  # the pseudonym key, and host name, user and directories
                if private in subdirs:            # of the run's context file, never leave the machine
                    subdirs.remove(private)
            for f in fs:
                if f == ".lock":
                    continue
                full = os.path.join(d, f)
                z.write(full, os.path.relpath(full, parent))
    print("\nSend back this file: %s" % os.path.abspath(zip_path))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
