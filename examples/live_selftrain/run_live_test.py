#!/usr/bin/env python3
"""vRSI live test: record a real, running self-improvement loop.

Runs the loop of ``selftrain_loop.py`` three times with the same seed:

  A1, A2  without vRSI      (is the loop itself reproducible on this machine?)
  B       with vRSI recording, observe mode

and then checks

  1. non-interference: B took exactly the same decisions as A1 (same digest),
  2. overhead: seconds spent inside vRSI calls and wall-clock difference,
  3. integrity: the store passes ``vrsi verify``,
  4. fidelity: scores and accept/reject decisions read back from the store
     equal what the loop computed itself,
  5. evidence: which of the loop's accepted candidates vRSI rates E0-E4.

Everything is local. No network, no model download, no dataset download.
Results go to ``live_test_out/`` and ``vrsi_live_test_result.zip``.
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
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import torch
except ImportError:
    sys.exit("PyTorch is missing. Install it first:  python -m pip install torch")
try:
    import vrsi
    from vrsi.core.store import Store
    from vrsi.core.view import View, paired
except ImportError:
    sys.exit("vRSI is missing. Install the wheel next to this script:  "
             "python -m pip install vrsi-*.whl")

import selftrain_loop as loop  # noqa: E402  (after the check that vRSI is installed, which names the fix)


class VrsiObserver(loop.Observer):
    """Adapter: turns loop events into vRSI records. Returns nothing to the loop."""

    def __init__(self, path: str, run: str) -> None:
        self.path, self.run_name = path, run
        self.seconds = 0.0
        self.rec: Any = None
        self.idx: Dict[str, Any] = {}
        self.k = 0
        self.seed = 0
        self.root = ""
        self.accepted: List[str] = []

    def _timed(fn):  # type: ignore[no-untyped-def]
        def wrapped(self, *a, **kw):  # type: ignore[no-untyped-def]
            t0 = time.perf_counter()
            try:
                return fn(self, *a, **kw)
            finally:
                self.seconds += time.perf_counter() - t0
        return wrapped

    @_timed
    def start(self, cfg, dev, holdout):  # type: ignore[no-untyped-def]
        self.k, self.seed = cfg["eval_k"], cfg["seed"]
        self.rec = vrsi.Recorder(
            self.path, run=self.run_name, name="live self-training loop (4x4 sudoku)",
            framework={"name": "vrsi-live-selftrain", "version": "1"},
            metrics=[{"name": "pass1", "lower_is_better": False, "score_type": "binary"},
                     {"name": "passk", "lower_is_better": False, "score_type": "binary"}],
            holdout_budget=cfg["generations"] // cfg["holdout_every"] + 1, seed=cfg["seed"],
            labels={"loop": "selftrain-archive", "task": "sudoku4", "device": str(cfg["device"]),
                    "eval_k": str(cfg["eval_k"])},
            interpret=True)  # the report lists vRSI's evidence level of every decision
        # synthetic puzzles, no personal data: ids are stored in clear
        self.idx["dev"] = self.rec.item_index("dev", dev, public=True)
        self.idx["holdout"] = self.rec.item_index("holdout", holdout, public=True)

    @_timed
    def candidate(self, cand):  # type: ignore[no-untyped-def]
        r = cand["recipe"]
        label = "temp=%.2f k=%d blanks=%.1f lr=%.1e steps=%d | solved %d fresh puzzles" % (
            r["temp"], r["k"], r["size"], r["lr"], r["steps"], cand["new_examples"])
        self.rec.artifact(hash=cand["hash"], kind="weights", op="self-train" if cand["parent"] else None,
                          parents=[cand["parent"]] if cand["parent"] else [], gen=cand["gen"], label=label)
        if not cand["parent"]:
            self.root = cand["hash"]

    @_timed
    def evaluated(self, cand, split, pass1, passk, secs):  # type: ignore[no-untyped-def]
        self.rec.eval(cand["hash"], self.idx[split], pass1, metric="pass1", evaluator="exact-checker",
                      cost={"secs": secs})
        self.rec.eval(cand["hash"], self.idx[split], passk, metric="passk", evaluator="exact-checker",
                      seed=self.seed + 7)
        if cand["hash"] == self.root and split == "dev":
            self.rec.decide(self.root, "accept", reason="initial random weights")

    @_timed
    def step(self, gen, parent, children, accepted):  # type: ignore[no-untyped-def]
        members = [c["hash"] for c in children]
        for c, ok in zip(children, accepted):
            self.rec.decide(c["hash"], "accept" if ok else "reject", base=parent["hash"], metric="pass1",
                            gate="dev-gain", reason="dev pass@1 %.4f vs parent %.4f"
                            % (c["dev"]["s1"], parent["dev"]["s1"]),
                            family="gen-%d" % gen, members=members)
            if ok:
                self.accepted.append(c["hash"])

    @_timed
    def finish(self, summary):  # type: ignore[no-untyped-def]
        if summary["best"] != self.root:
            # choosing the best of the whole archive is itself a selection over all accepted candidates
            self.rec.decide(summary["best"], "accept", base=self.root, metric="pass1", by="rsi",
                            gate="best-of-run", reason="highest dev pass@1 in the archive",
                            family="best-of-run", members=self.accepted)
        self.rec.close()


def environment(device: str) -> Dict[str, Any]:
    env = {"python": platform.python_version(), "implementation": platform.python_implementation(),
           "os": platform.system(), "os_release": platform.release(), "machine": platform.machine(),
           "cpu_count": os.cpu_count(), "torch": torch.__version__, "torch_threads": torch.get_num_threads(),
           "vrsi": getattr(vrsi, "__version__", "?"), "device": device,
           "cuda_available": torch.cuda.is_available()}
    if torch.cuda.is_available():
        env["cuda_device"] = torch.cuda.get_device_name(0)
    return env


def read_back(store_path: str, run: str, summary: Dict[str, Any]) -> Dict[str, Any]:
    """Compare what vRSI stored with what the loop computed itself."""
    st = Store(store_path)
    report = st.verify()
    view = View.load(st)
    out: Dict[str, Any] = {"verify_ok": bool(report.ok), "records": report.records}
    mism: List[str] = []
    decisions = {(d["artifact"], d.get("family")): d for d in view.decisions.get(run, [])}
    levels: Dict[str, Dict[str, int]] = {"accept": {}, "reject": {}}
    for h in summary["history"]:
        for c in h["children"]:
            ev = view.latest_eval(run, c["hash"], "dev", "pass1")
            evk = view.latest_eval(run, c["hash"], "dev", "passk")
            if ev is None or abs(ev.rec["mean"] - c["dev_pass1"]) > 1e-9:
                mism.append("dev pass1 of %s" % c["hash"][:19])
            if evk is None or abs(evk.rec["mean"] - c["dev_passk"]) > 1e-9:
                mism.append("dev passk of %s" % c["hash"][:19])
            d = decisions.get((c["hash"], "gen-%d" % h["gen"]))
            verdict = "accept" if c["accepted"] else "reject"
            if d is None or d["verdict"] != verdict or d.get("base") != h["parent"]:
                mism.append("decision of %s" % c["hash"][:19])
                continue
            lv = d.get("evidence", "none")
            levels[verdict][lv] = levels[verdict].get(lv, 0) + 1
    out["mismatches"] = mism
    out["evidence_of_loop_decisions"] = levels
    n_art = sum(1 for (r, _h) in view.artifacts if r == run)
    out["artifacts"] = n_art
    if n_art != summary["candidates"]:
        mism.append("artifact count %d != %d" % (n_art, summary["candidates"]))
    from vrsi.interpret import evidence_for
    final: Dict[str, Any] = {}
    for metric in ("pass1", "passk"):
        ev = evidence_for(view, run, summary["best"], summary["root"], metric)
        ho = view.pair_evals(run, summary["root"], summary["best"], "holdout", metric)
        entry = ev.to_dict()
        if ho:
            ps = paired(ho[-1][0], ho[-1][1])
            entry["holdout"] = {"effect": ps.mean, "p": ps.p_greater(), "n": ps.n}
        final[metric] = entry
    out["best_vs_start"] = final
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--generations", type=int, default=loop.DEFAULTS["generations"])
    ap.add_argument("--device", default="cpu", help="cpu (default, reproducible) or cuda")
    ap.add_argument("--threads", type=int, default=0, help="CPU threads for PyTorch (0 = PyTorch default)")
    ap.add_argument("--out", default=os.path.join(os.getcwd(), "live_test_out"))
    ap.add_argument("--quick", action="store_true", help="2-minute smoke test (6 generations)")
    a = ap.parse_args()
    if a.threads:
        torch.set_num_threads(a.threads)
    if a.device != "cpu" and not torch.cuda.is_available() and a.device.startswith("cuda"):
        sys.exit("CUDA is not available in this PyTorch build; run without --device")
    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    os.makedirs(a.out)
    cfg = {"seed": a.seed, "device": a.device, "generations": 6 if a.quick else a.generations}
    if a.quick:
        cfg["holdout_every"] = 3
    run_name = "live-selftrain-seed%d" % a.seed
    store_path = os.path.join(a.out, "vrsi-store")
    log_path = os.path.join(a.out, "console.log")
    log_fh = open(log_path, "w", encoding="utf-8", newline="\n")

    def say(msg: str = "") -> None:
        print(msg, flush=True)
        log_fh.write(msg + "\n")
        log_fh.flush()

    env = environment(a.device)
    say("vRSI live test | " + json.dumps(env))
    runs: Dict[str, Dict[str, Any]] = {}
    for tag, with_vrsi in (("A1", False), ("B", True), ("A2", False)):
        say("\n=== run %s: %s ===" % (tag, "WITH vRSI recording" if with_vrsi else "without vRSI"))
        obs = VrsiObserver(store_path, run_name) if with_vrsi else None
        runs[tag] = loop.run_loop(cfg, obs, log=say)
        say("run %s done in %.1f s, digest %s" % (tag, runs[tag]["seconds"], runs[tag]["trail"][:16]))

    a1, a2, b = runs["A1"], runs["A2"], runs["B"]
    deterministic = a1["trail"] == a2["trail"]
    same = a1["trail"] == b["trail"]
    base_secs = (a1["seconds"] + a2["seconds"]) / 2
    back = read_back(store_path, run_name, b)
    report_path = os.path.join(a.out, "report.html")
    report_ok = True
    try:
        from vrsi.dashboard.server import render_report
        with open(report_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(render_report(Store(store_path), run_name, "dev", "pass1"))
    except Exception as e:  # the report is a convenience; the test result does not depend on it
        report_ok = False
        say("report could not be rendered: %r" % (e,))

    checks = {
        "loop_is_reproducible_without_vrsi": deterministic,
        "same_decisions_with_vrsi": same,
        "store_verifies": back["verify_ok"],
        "store_matches_loop": not back["mismatches"],
        "report_rendered": report_ok,
    }
    store_bytes = sum(os.path.getsize(os.path.join(d, f)) for d, _s, fs in os.walk(store_path) for f in fs)
    result = {
        "test": "vrsi-live-selftrain/1", "environment": env, "config": b["config"], "checks": checks,
        "overhead": {"seconds_without_vrsi": [a1["seconds"], a2["seconds"]],
                     "seconds_with_vrsi": b["seconds"], "seconds_inside_vrsi": b["observer_seconds"],
                     "inside_vrsi_percent": 100.0 * b["observer_seconds"] / b["seconds"],
                     "wall_clock_difference_percent": 100.0 * (b["seconds"] - base_secs) / base_secs,
                     "store_bytes": store_bytes, "records": back["records"]},
        "loop": {k: b[k] for k in b if k not in ("history", "config")},
        "vrsi_read_back": back, "digests": {t: r["trail"] for t, r in runs.items()},
        "history": b["history"],
    }
    with open(os.path.join(a.out, "result.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, indent=1, sort_keys=True)

    say("\n================ RESULT ================")
    say("capability  start -> best   dev pass@1 %.3f -> %.3f   holdout pass@1 %.3f -> %.3f"
        % (b["root_dev_pass1"], b["best_dev_pass1"], b["root_holdout_pass1"], b["best_holdout_pass1"]))
    say("headroom    start -> best   dev pass@%d %.3f -> %.3f   holdout pass@%d %.3f -> %.3f"
        % (cfg.get("eval_k", loop.DEFAULTS["eval_k"]), b["root_dev_passk"], b["best_dev_passk"],
           cfg.get("eval_k", loop.DEFAULTS["eval_k"]), b["root_holdout_passk"], b["best_holdout_passk"]))
    say("candidates %d, accepted by the loop %d" % (b["candidates"], b["accepted"]))
    say("vRSI evidence of the loop's decisions: %s" % json.dumps(back["evidence_of_loop_decisions"],
                                                                 sort_keys=True))
    say("best vs start (pass1): level %s, next level blocked by: %s"
        % (back["best_vs_start"]["pass1"]["level"], back["best_vs_start"]["pass1"]["reasons"]))
    say("overhead: %.2f s inside vRSI of %.1f s (%.2f%%), wall clock %+.1f%% vs runs without vRSI, "
        "store %d records / %.0f KB"
        % (b["observer_seconds"], b["seconds"], result["overhead"]["inside_vrsi_percent"],
           result["overhead"]["wall_clock_difference_percent"], back["records"], store_bytes / 1024))
    for name, ok in checks.items():
        say("[%s] %s" % ("PASS" if ok else "FAIL", name))
    if not deterministic:
        say("NOTE: the loop is not bit-reproducible on this device even without vRSI, so the "
            "non-interference check is inconclusive. Use --device cpu.")
    if back["mismatches"]:
        say("mismatches: %s" % back["mismatches"][:10])
    log_fh.close()

    zip_path = os.path.join(os.path.dirname(a.out.rstrip("/\\")) or ".", "vrsi_live_test_result.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for d, subdirs, fs in os.walk(a.out):
            if "keys" in subdirs:
                subdirs.remove("keys")           # the store's pseudonym key never leaves the machine
            for f in fs:
                if f == ".lock":
                    continue
                full = os.path.join(d, f)
                z.write(full, os.path.relpath(full, os.path.dirname(a.out.rstrip("/\\")) or "."))
    print("\nSend back this file: %s" % os.path.abspath(zip_path))
    ok = all(checks.values())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
