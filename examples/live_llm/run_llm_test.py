#!/usr/bin/env python3
"""vRSI live test with a real local language model.

  run B   the loop runs live against the local model, recorded by vRSI
  run A   the same loop without vRSI, replayed from the cached model replies

Because run A gets exactly the replies run B got, the two must take identical
decisions if vRSI does not interfere, even when the GPU is not deterministic.
Checks: same decisions, store integrity, store equals loop, model-call records
complete, report rendered. Also reports vRSI overhead, token use, the evidence
level of every decision, and how reproducible the endpoint itself is.

Needs only Python 3.8+ and vRSI. The endpoint must be on this machine.

  python run_llm_test.py --mock          # plumbing test, no model, seconds
  python run_llm_test.py --pilot         # 24 calls against the local endpoint it finds
  python run_llm_test.py                 # the full test
  python run_llm_test.py --model NAME --base-url http://127.0.0.1:8000/v1
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import vrsi
    from vrsi.core.store import Store
    from vrsi.core.view import View, paired
    from vrsi.interpret import evidence_for
except ImportError:
    sys.exit("vRSI is missing. Install the wheel next to this script:  python -m pip install vrsi-*.whl")

import llm_loop as loop  # noqa: E402  (after the check that vRSI is installed, which names the fix)
import tasks  # noqa: E402


class VrsiObserver(loop.Observer):
    """Adapter: turns loop events into vRSI records. Returns nothing to the loop."""

    def __init__(self, path: str, run: str, engine: str, task: Any = None) -> None:
        self.path, self.run_name, self.engine = path, run, engine
        self.task = task or tasks.Game24()
        self.first_eval: Dict[Any, str] = {}
        self.seconds = 0.0
        self.rec: Any = None
        self.idx: Dict[str, Any] = {}
        self.cfg: Dict[str, Any] = {}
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
    def start(self, cfg, splits):  # type: ignore[no-untyped-def]
        self.cfg = cfg
        self.rec = vrsi.Recorder(
            self.path, run=self.run_name, name="live LLM loop (%s)" % self.task.label,
            framework={"name": "vrsi-live-llm", "version": "1"},
            metrics=[{"name": "solved", "lower_is_better": False, "score_type": "binary"}],
            holdout_budget=1, seed=cfg["seed"],
            labels={"loop": "playbook-archive", "task": self.task.name, "model": str(cfg["model"])[:64]},
            interpret=True)  # the report lists vRSI's evidence level of every decision
        for split, ids in splits.items():        # puzzle ids / public GSM8K line numbers, no personal data
            self.idx[split] = self.rec.item_index(split, ids, public=True)

    @_timed
    def candidate(self, cand):  # type: ignore[no-untyped-def]
        # only the SHA-256 of the playbook is stored, never its text
        self.rec.artifact(cand["playbook"], kind="skill", op="self-rewrite" if cand["parent"] else None,
                          parents=[cand["parent"]] if cand["parent"] else [], gen=cand["gen"])
        if not cand["parent"]:
            self.root = cand["hash"]
            self.rec.decide(self.root, "accept", reason="initial empty playbook")

    @_timed
    def model_calls(self, role, artifact, calls):  # type: ignore[no-untyped-def]
        solver = role == "evaluator"
        params = {"temperature": self.cfg["solver_temperature" if solver else "proposer_temperature"],
                  "max_tokens": self.cfg["solver_max_tokens" if solver else "proposer_max_tokens"]}
        for c in calls:                         # token counts and timing only, never the messages
            self.rec.model_call("local", str(self.cfg["model"]), role=role, artifact=artifact,
                                response={"model": c["model"], "usage": c["usage"],
                                          "choices": [{"finish_reason": c["finish"]}]},
                                params=params, latency_ms=c["latency_ms"], engine=self.engine)

    @_timed
    def evaluated(self, cand, split, results, secs, tokens):  # type: ignore[no-untyped-def]
        self.first_eval[(cand["hash"], split)] = self.rec.eval(
            cand["hash"], self.idx[split], results, metric="solved", evaluator="exact-checker",
            cost={"secs": secs}, attempt=1 if self.cfg.get("retry") else None)

    @_timed
    def retried(self, cand, split, results, hints, secs, tokens):  # type: ignore[no-untyped-def]
        # second attempt at the wrong items; only the hash of what each was shown is stored
        if results:
            self.rec.eval(cand["hash"], self.idx[split], results, metric="solved", evaluator="exact-checker",
                          cost={"secs": secs}, attempt=2, after=self.first_eval[(cand["hash"], split)],
                          feedback="verdict", hints=hints)

    @_timed
    def step(self, gen, parent, children, proposals):  # type: ignore[no-untyped-def]
        members = [c["hash"] for c in children]
        for c in children:
            # family_size counts every proposal of the step, also those that gave no candidate
            self.rec.decide(c["hash"], c["verdict"], base=parent["hash"], metric="solved", gate=c["gate"],
                            family="gen-%d" % gen, members=members, family_size=proposals)
            if c["verdict"] == "accept":
                self.accepted.append(c["hash"])

    @_timed
    def finish(self, summary):  # type: ignore[no-untyped-def]
        if summary["best"] != self.root:
            self.rec.decide(summary["best"], "accept", base=self.root, metric="solved",
                            gate="best-of-run", family="best-of-run", members=self.accepted)
        self.rec.close()


def find_endpoint(base_url: str, model: Optional[str]) -> Any:
    """Find the local endpoint and its model. Only loopback addresses are ever contacted."""
    import urllib.request
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    tried = []
    for url, engine in ([(base_url, "")] if base_url else [("http://127.0.0.1:8000/v1", "vllm"),
                                                             ("http://127.0.0.1:11434/v1", "ollama")]):
        loop.require_loopback(url)
        try:
            with opener.open(url.rstrip("/") + "/models", timeout=10) as fh:
                names = [m["id"] for m in json.loads(fh.read().decode("utf-8")).get("data", [])]
        except Exception as e:
            tried.append("%s (%s)" % (url, type(e).__name__))
            if base_url and model:           # explicit address and name: trust them without a listing
                return url, model, engine
            continue
        if model:
            if names and model not in names:
                sys.exit("%s does not serve %r. It serves: %s" % (url, model, ", ".join(names)))
            return url, model, engine
        if len(names) == 1:
            return url, names[0], engine
        sys.exit("%s serves %d models, choose one with --model: %s" % (url, len(names), ", ".join(names)))
    sys.exit("no model endpoint answered on this machine: %s.\nStart vLLM first, for example:\n"
             "  vllm serve <model> --host 127.0.0.1 --port 8000\nor pass --base-url." % "; ".join(tried))


def gpu_info() -> List[str]:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used",
                              "--format=csv,noheader"], capture_output=True, text=True, timeout=20,
                             check=False)  # a failing nvidia-smi gives no lines: reported as "no GPU seen"
        return [ln.strip() for ln in out.stdout.splitlines() if ln.strip()]
    except (OSError, subprocess.SubprocessError):
        return []


def read_back(store_path: str, run: str, s: Dict[str, Any]) -> Dict[str, Any]:
    st = Store(store_path)
    rep = st.verify()
    view = View.load(st)
    out: Dict[str, Any] = {"verify_ok": bool(rep.ok), "records": rep.records}
    mism: List[str] = []
    decisions = {(d["artifact"], d.get("family")): d for d in view.decisions.get(run, [])}
    levels: Dict[str, Dict[str, int]] = {"accept": {}, "reject": {}}
    for h in s["history"]:
        for c in h["children"]:
            for split in ("search", "dev"):
                if c[split] is None:
                    continue
                ev = view.latest_eval(run, c["hash"], split, "solved")
                if ev is None or abs(ev.rec["mean"] - c[split]) > 1e-12:
                    mism.append("%s score of %s" % (split, c["hash"][:19]))
            d = decisions.get((c["hash"], "gen-%d" % h["gen"]))
            if d is None or d["verdict"] != c["verdict"] or d.get("base") != h["parent"] \
                    or d.get("family_size") != h["proposals"]:
                mism.append("decision of %s" % c["hash"][:19])
                continue
            lv = d.get("evidence", "none")
            levels[c["verdict"]][lv] = levels[c["verdict"]].get(lv, 0) + 1
    calls = [r for r in st.records(types=("model_call",), run=run)]
    out["model_call_records"] = len(calls)
    out["tokens_in_recorded"] = sum(r.get("tok", {}).get("in", 0) for r in calls)
    out["tokens_out_recorded"] = sum(r.get("tok", {}).get("out", 0) for r in calls)
    if len(calls) != s["model_calls"]:
        mism.append("model calls %d != %d" % (len(calls), s["model_calls"]))
    if (out["tokens_in_recorded"], out["tokens_out_recorded"]) != (s["tokens_in"], s["tokens_out"]):
        mism.append("token totals differ")
    n_art = sum(1 for (r, _h) in view.artifacts if r == run)
    if n_art != s["candidates"]:
        mism.append("artifact count %d != %d" % (n_art, s["candidates"]))
    retries = [r for r in st.records(types=("eval",), run=run) if r.get("attempt") == 2]
    out["retry_eval_records"] = len(retries)
    want = sum(1 for v in (s.get("retry") or {}).values() if v and v["tried"])
    if len(retries) != want:
        mism.append("retry evals %d != %d" % (len(retries), want))
    out["mismatches"] = mism
    out["evidence_of_loop_decisions"] = levels
    ev = evidence_for(view, run, s["best"], s["root"], "solved") if s["best"] != s["root"] else None
    if ev is not None:
        entry = ev.to_dict()
        # first attempts only: vRSI 0.1.0a2 pairs evaluations without looking at `attempt`
        first = [[e for e in view.evals_for(run, h, "holdout", "solved") if (e.rec.get("attempt") or 1) == 1]
                 for h in (s["root"], s["best"])]
        if first[0] and first[1]:
            ps = paired(first[0][-1], first[1][-1])
            entry["holdout"] = {"effect": ps.mean, "p": ps.p_greater(), "n": ps.n}
        out["best_vs_start"] = entry
    return out


def endpoint_repeatability(model: Any, cache: loop.CachedModel, cfg: Dict[str, Any], task: Any,
                           n: int = 8) -> Optional[str]:
    """Ask the endpoint again for a few cached solver calls: does it give the same text?"""

    puzzles = task.splits(cfg["seed"], {k: cfg["n_" + k] for k in ("search", "dev", "holdout")})["search"][:n]
    same = total = 0
    for p in puzzles:
        msgs = [{"role": "system", "content": task.solver_system % task.root_playbook},
                {"role": "user", "content": task.user_message(p)}]
        first = cache(msgs, cfg["solver_temperature"], cfg["solver_max_tokens"], cfg["seed"])
        again = model(msgs, cfg["solver_temperature"], cfg["solver_max_tokens"], cfg["seed"])
        total += 1
        same += first["content"] == again["content"]
    return "%d of %d" % (same, total)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", help="model name as the local endpoint knows it "
                                    "(default: the only model the endpoint serves)")
    ap.add_argument("--base-url", default="",
                    help="OpenAI-compatible endpoint on this machine (default: look for vLLM on "
                         "127.0.0.1:8000, then Ollama on 127.0.0.1:11434)")
    ap.add_argument("--engine", default="", help="free text for the record, e.g. ollama, vllm, llama.cpp")
    ap.add_argument("--mock", action="store_true", help="built-in fake model: tests the plumbing only")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--generations", type=int, default=loop.DEFAULTS["generations"])
    ap.add_argument("--parallel", type=int, default=loop.DEFAULTS["parallel"])
    ap.add_argument("--max-tokens", type=int, default=loop.DEFAULTS["solver_max_tokens"],
                    help="reply budget per puzzle; raise it for models that think before answering")
    ap.add_argument("--pilot", action="store_true",
                    help="only solve the 24 search puzzles once and print the score and speed, then stop")
    ap.add_argument("--no-think", action="store_true",
                    help="ask the endpoint not to think before answering (reasoning_effort=none for "
                         "Ollama, chat_template_kwargs enable_thinking=false for vLLM)")
    ap.add_argument("--task", default="game24", choices=["game24", "gsm8k"])
    ap.add_argument("--data", default="", help="--task gsm8k: path of GSM8K test.jsonl")
    ap.add_argument("--n-search", type=int, default=loop.DEFAULTS["n_search"])
    ap.add_argument("--n-dev", type=int, default=loop.DEFAULTS["n_dev"])
    ap.add_argument("--n-holdout", type=int, default=loop.DEFAULTS["n_holdout"])
    ap.add_argument("--retry", action="store_true",
                    help="at the end, ask start and best again on the holdout items they got wrong, "
                         "told only that the answer was wrong; recorded as attempt 2 (never used to decide)")
    ap.add_argument("--fresh", action="store_true", help="discard cached model replies of an earlier run")
    ap.add_argument("--out", default=os.path.join(os.getcwd(), "llm_test_out"))
    a = ap.parse_args()
    if not a.mock:
        a.base_url, a.model, guess = find_endpoint(a.base_url, a.model)
        a.engine = a.engine or guess
        print("endpoint %s, model %s" % (a.base_url, a.model))
    os.makedirs(a.out, exist_ok=True)
    store_path = os.path.join(a.out, "vrsi-store")
    # the fake model keeps its replies in a file of its own, so a later real run starts clean
    cache_path = os.path.join(a.out, "model_replies_mock.jsonl" if a.mock else "model_replies.jsonl")
    if a.fresh and os.path.exists(cache_path):
        os.remove(cache_path)
    if os.path.exists(store_path):
        shutil.rmtree(store_path)               # the store is rebuilt; cached replies make it cheap
    log_fh = open(os.path.join(a.out, "console.log"), "a", encoding="utf-8", newline="\n")

    def say(msg: str = "") -> None:
        print(msg, flush=True)
        log_fh.write(msg + "\n")
        log_fh.flush()

    extra = {"reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}} if a.no_think else {}
    task = tasks.load(a.task, a.data)
    answers = {it["q"]: str(it["gold"]) for it in getattr(task, "items", [])} if a.mock else {}
    raw = loop.MockModel(answers) if a.mock else loop.HttpModel(a.base_url, a.model, extra=extra)
    cfg = {"seed": a.seed, "generations": a.generations, "parallel": a.parallel,
           "solver_max_tokens": a.max_tokens, "n_search": a.n_search, "n_dev": a.n_dev,
           "n_holdout": a.n_holdout, "retry": bool(a.retry),
           "model": "mock" if a.mock else loop.short_model_name(a.model)}
    env = {"python": platform.python_version(), "os": platform.system(), "os_release": platform.release(),
           "machine": platform.machine(), "cpu_count": os.cpu_count(),
           "vrsi": getattr(vrsi, "__version__", "?"), "gpus": gpu_info(), "model": cfg["model"],
           "engine": a.engine or ("mock" if a.mock else "unspecified"), "no_think": bool(a.no_think),
           "task": tasks.describe(task, {k: cfg["n_" + k] for k in ("search", "dev", "holdout")})}
    say("vRSI live LLM test | " + json.dumps(env))
    for g in env["gpus"]:
        say("GPU: " + g)

    if a.pilot:

        ps = task.splits(a.seed, {k: cfg["n_" + k] for k in ("search", "dev", "holdout")})["search"]
        t0 = time.perf_counter()
        ok = out_tok = 0
        for i, p in enumerate(ps):
            r = raw([{"role": "system", "content": task.solver_system % task.root_playbook},
                     {"role": "user", "content": task.user_message(p)}],
                    0.0, a.max_tokens, a.seed)
            good, _shown, why = task.grade(p, r["content"])
            ok += good
            out_tok += int(r["usage"].get("completion_tokens") or 0)
            say("%2d  %-12s %s  (%s, finish=%s)" % (i + 1, task.item_id(p), "ok " if good else "no ",
                                                    why, r["finish"]))
        secs = time.perf_counter() - t0
        say("\npilot: solved %d of %d, %.1f s per puzzle one at a time, %.0f reply tokens per puzzle"
            % (ok, len(ps), secs / len(ps), out_tok / len(ps)))
        say("a full run makes roughly 1500 to 2500 calls; with --parallel %d expect about %.0f minutes"
            % (a.parallel, 2000 * secs / len(ps) / max(1, a.parallel) / 60))
        say("good range for the test: between 5 and 19 solved. Many 'no ANSWER line' with finish=length "
            "means --max-tokens is too small for this model.")
        return 0

    run_name = ("live-llm-seed%d" if a.task == "game24" else "live-llm-" + a.task + "-seed%d") % a.seed
    say("\n=== run B: live model, WITH vRSI recording ===")
    cache_b = loop.CachedModel(raw, cache_path)
    resumed = len(cache_b.data)
    if resumed:
        say("resuming: %d cached model replies are reused (use --fresh to start over)" % resumed)
    b = loop.run_loop(cfg, cache_b, VrsiObserver(store_path, run_name, env["engine"], task), log=say, task=task)
    say("run B done in %.1f s, %d model calls (%d live), digest %s"
        % (b["seconds"], b["model_calls"], cache_b.live_calls, b["trail"][:16]))

    say("\n=== run A: same loop without vRSI, replayed from the cached replies ===")
    replay_error = ""
    try:
        a_run: Optional[Dict[str, Any]] = loop.run_loop(cfg, loop.CachedModel(raw, cache_path, replay=True),
                                                        None, log=lambda *_: None, task=task)
    except loop.ReplayMiss as e:
        a_run, replay_error = None, str(e)
    same = a_run is not None and a_run["trail"] == b["trail"]
    say("run A %s" % ("digest %s" % a_run["trail"][:16] if a_run else "FAILED: " + replay_error))

    repeat = None
    if not a.mock:
        try:
            repeat = endpoint_repeatability(raw, cache_b, b["config"], task)
        except Exception as e:  # informational only
            say("repeatability probe failed: %r" % (e,))

    back = read_back(store_path, run_name, b)
    report_ok = True
    try:
        from vrsi.dashboard.server import render_report
        with open(os.path.join(a.out, "report.html"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(render_report(Store(store_path), run_name, "dev", "solved"))
    except Exception as e:
        report_ok = False
        say("report could not be rendered: %r" % (e,))

    checks = {"same_decisions_without_vrsi": bool(same), "store_verifies": back["verify_ok"],
              "store_matches_loop": not back["mismatches"], "report_rendered": report_ok}
    store_bytes = sum(os.path.getsize(os.path.join(d, f)) for d, _s, fs in os.walk(store_path) for f in fs)
    result = {
        "test": "vrsi-live-llm/1", "environment": env, "config": b["config"], "checks": checks,
        "resumed_from_cached_replies": resumed, "endpoint_same_reply_when_asked_again": repeat,
        "overhead": {"seconds_run": b["seconds"], "seconds_inside_vrsi": b["observer_seconds"],
                     "inside_vrsi_percent": 100.0 * b["observer_seconds"] / b["seconds"],
                     "store_bytes": store_bytes, "records": back["records"]},
        "loop": {k: b[k] for k in b if k not in ("history", "config")},
        "vrsi_read_back": back, "digests": {"B": b["trail"], "A": a_run["trail"] if a_run else None},
        "history": b["history"],
    }
    with open(os.path.join(a.out, "result.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, indent=1, sort_keys=True)

    say("\n================ RESULT ================")
    say("solved, start -> best:  dev %.3f -> %.3f   holdout %.3f -> %.3f"
        % (b["root_dev"], b["best_dev"], b["root_holdout"], b["best_holdout"]))
    for who, r in sorted((b.get("retry") or {}).items()):
        say("second attempt on holdout (%s): %d wrong answers asked again after 'not correct', %d fixed"
            % (who, r["tried"], r["fixed"]))
    say("candidates %d, accepted by the loop %d, model calls %d, tokens in/out %d/%d"
        % (b["candidates"], b["accepted"], b["model_calls"], b["tokens_in"], b["tokens_out"]))
    say("vRSI evidence of the loop's decisions: %s" % json.dumps(back["evidence_of_loop_decisions"],
                                                                 sort_keys=True))
    if "best_vs_start" in back:
        say("best vs start: level %s, holdout %s, next level blocked by: %s"
            % (back["best_vs_start"]["level"], back["best_vs_start"].get("holdout"),
               back["best_vs_start"]["reasons"]))
    say("overhead: %.2f s inside vRSI of %.1f s (%.3f%%)%s, store %d records / %.0f KB"
        % (b["observer_seconds"], b["seconds"], result["overhead"]["inside_vrsi_percent"],
           " [run was resumed, percentage not meaningful]" if resumed else "",
           back["records"], store_bytes / 1024))
    if repeat:
        say("endpoint gives the same reply when asked again: %s (information, not a check)" % repeat)
    for name, ok in checks.items():
        say("[%s] %s" % ("PASS" if ok else "FAIL", name))
    if back["mismatches"]:
        say("mismatches: %s" % back["mismatches"][:10])
    log_fh.close()

    parent = os.path.dirname(a.out.rstrip("/\\")) or "."
    zip_path = os.path.join(parent, "vrsi_llm_test_result.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for d, subdirs, fs in os.walk(a.out):
            if "keys" in subdirs:
                subdirs.remove("keys")           # the store's pseudonym key never leaves the machine
            for f in fs:
                if f != ".lock":
                    full = os.path.join(d, f)
                    z.write(full, os.path.relpath(full, parent))
    print("\nSend back this file: %s" % os.path.abspath(zip_path))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
