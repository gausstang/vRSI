"""Server-side summary consumed by the dashboard and the static report.

By default the summary holds recorded facts only: verdicts, counts, scores per
split, items gained and lost, p-values. With ``interpret=True`` it also carries
vRSI's evidence levels (E0-E4), always under keys that are absent otherwise
(``interpretation``, ``evidence``, ``levels``, ``accept_levels``,
``accepts_weak``, ``weak_below``, ``why_not_next``).
"""

from __future__ import annotations

import functools
from typing import Any, Callable, Dict, List, Optional, Tuple

from .. import i18n
from ..core.facts import INTERPRETATION_NOTE, split_facts
from ..core.items import item_tracks
from ..core.stats import wilson_interval
from ..core.store import StoreError
from ..core.view import View
from .diagram import recorded_template, template_diagram
from .flow import flow
from .machine import state_machine

__all__ = ["summarize", "overview", "run_flow", "WEAK_BELOW"]

LEVELS = ["E0", "E1", "E2", "E3", "E4"]
WEAK_BELOW = "E2"  # accepted changes below this level count as weakly supported


def _reads_valid_records(fn: Callable[..., Dict[str, Any]]) -> Callable[..., Dict[str, Any]]:
    """Summaries assume schema-valid records. A record that parses but lacks a field
    (a damaged or hand-edited log) becomes a StoreError that points to ``vrsi verify``,
    not a KeyError from the middle of the summary."""
    @functools.wraps(fn)
    def inner(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        try:
            return fn(*args, **kwargs)
        except (KeyError, TypeError, IndexError) as exc:
            raise StoreError("the store holds a record that does not follow the format (%s: %s); "
                             "run `vrsi verify`" % (type(exc).__name__, exc)) from exc
    return inner


def _short(h: Optional[str]) -> Optional[str]:
    if not h:
        return h
    pre, _, hexpart = h.partition(":")
    return "%s:%s" % (pre, hexpart[:10])


CURVE_POINTS = 200  # a longer loss curve is thinned to this many points for display


def _training(view: View, t: Dict[str, Any]) -> Dict[str, Any]:
    """One recorded training as the dashboard shows it: the ``train`` record's own
    fields, the logged loss curve, the end record and the artifacts it produced."""
    logs = view.train_logs.get(t["id"], [])
    loss = [(lg["step"], lg["metrics"]["loss"], lg["id"]) for lg in logs
            if "loss" in lg.get("metrics", {})]
    every = max(1, -(-len(loss) // CURVE_POINTS))
    curve = loss[::every]
    if loss and curve[-1] is not loss[-1]:
        curve.append(loss[-1])  # thinning never drops the last logged value
    end = view.train_ends.get(t["id"])
    out: Dict[str, Any] = {
        "id": t["id"], "src": t.get("src", "obs"), "logs": len(logs),
        "nonfinite": sum(1 for lg in logs if lg.get("nonfinite")),
        "loss": [[step, value] for step, value, _ in curve],
        "loss_first": {"value": loss[0][1], "id": loss[0][2]} if loss else None,
        "loss_last": {"value": loss[-1][1], "id": loss[-1][2]} if loss else None,
        "end": {k: end[k] for k in ("id", "outcome", "steps", "epoch", "secs", "error") if k in end}
        if end else None,
        "outputs": [{"hash": h, "short": _short(h)} for h in view.train_outputs.get(t["id"], [])],
    }
    for k in ("base", "base_model", "peft", "quant", "hp", "data", "params", "steps", "device",
              "label", "trainer"):
        if k in t:
            out[k] = t[k]
    return out


def _tools(calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Recorded tool calls counted per harness, server and tool. ``code`` counts the calls a
    program the model wrote made (``via`` ``code``); calls without ``via`` are not counted there."""
    rows: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for c in calls:
        key = (c["harness"], c.get("server", ""), c["tool"])
        row = rows.get(key)
        if row is None:
            row = rows[key] = {"harness": key[0], "server": key[1] or None, "tool": key[2],
                               "calls": 0, "ok": 0, "error": 0, "denied": 0, "code": 0, "timed": 0,
                               "latency_ms": 0.0, "args_bytes": 0, "result_bytes": 0, "first": c["id"]}
        row["calls"] += 1
        row[c["outcome"]] += 1
        if c.get("via") == "code":
            row["code"] += 1
        if "latency_ms" in c:
            row["timed"] += 1
            row["latency_ms"] += c["latency_ms"]
        row["args_bytes"] += c.get("args_size", 0)
        row["result_bytes"] += c.get("result_size", 0)
    by_tool = sorted(rows.values(), key=lambda r: (-r["calls"], r["harness"], r["server"] or "", r["tool"]))
    return {"calls": len(calls), "sessions": len({c["session"] for c in calls if "session" in c}),
            "from_code": sum(r["code"] for r in by_tool), "by_tool": by_tool}


def _verify_block(store: Any) -> Dict[str, Any]:
    rep = store.verify()
    return {"ok": rep.ok, "records": rep.records, "errors": rep.errors[:20],
            "warnings": rep.warnings[:20], "head": rep.head}


BUDGET_UNITS = ("usd", "tokens", "evals", "secs", "iterations")


def _ended(run: Dict[str, Any], end: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """How a run ended, as its last ``run_end`` says, and the share of its budget it used.

    The share is given for the first unit (in ``BUDGET_UNITS`` order) that has both a
    budget (from the run record, or else from ``run_end``) and an amount used; ``None``
    when the run did not report its end.
    """
    if end is None:
        return None
    out: Dict[str, Any] = {"outcome": end["outcome"]}
    budget = run.get("budget") or end.get("budget") or {}
    used = end.get("used") or {}
    for unit in BUDGET_UNITS:
        if unit in used and budget.get(unit):
            out.update({"unit": unit, "used": used[unit], "of": budget[unit]})
            break
    return out


def _empty_agg(interpret: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {"runs": 0, "candidates": 0, "decisions": 0, "steps": 0,
                           "steps_accepted": 0, "accepts": 0, "rejects": 0, "holds": 0, "failed": 0}
    if interpret:
        lv = dict((k, 0) for k in LEVELS + ["none"])
        out.update({"accepts_weak": 0, "levels": dict(lv), "accept_levels": dict(lv)})
    return out


def _add_agg(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
    for k in ("candidates", "decisions", "steps", "steps_accepted", "accepts", "rejects", "holds",
              "failed", "accepts_weak"):
        if k in dst:
            dst[k] += src[k]
    for k in ("levels", "accept_levels"):
        if k in dst:
            for lv, n in src[k].items():
                dst[k][lv] += n
    dst["runs"] += 1


def _interpretation() -> Dict[str, Any]:
    return {"by": "vrsi", "levels": LEVELS, "note": INTERPRETATION_NOTE}


def _level(view: View, run: str, d: Dict[str, Any], metric: Optional[str] = None) -> Optional[str]:
    """Evidence level of one decision: the stored one, else computed from the facts now."""
    if d.get("evidence") in LEVELS:
        return str(d["evidence"])
    st = view.stats.get(d.get("stats", ""))
    metric = (st or {}).get("metric") or metric
    if not d.get("base") or not metric:
        return None
    from ..interpret.evidence import evidence_for  # only a page that asks for the interpretation gets here
    return evidence_for(view, run, d["artifact"], d["base"], metric, p_adj=d.get("p_adj")).level


@_reads_valid_records
def overview(store: Any, group_by: str = "condition", verify: bool = True,
             view: Optional[View] = None, verified: Optional[Dict[str, Any]] = None,
             interpret: bool = False) -> Dict[str, Any]:
    """Aggregate statistics over every run in the store.

    The result holds counts and means only: no artifact hashes, no item ids, no
    per-candidate rows. Runs are grouped by the run label ``group_by`` (runs
    without that label form the group ``""``).

    A *step* is one decision family (``decision.family``); decisions without a
    family are counted as decisions but not as steps, and a step in which nothing
    was decided leaves no record and is not counted. For every split other
    than ``dev`` and every metric recorded on it, the first and last recorded
    evaluation mean are reported under the key ``"<split> · <metric>"``;
    ``share`` says whether the means are shares (bits or counts), whose change
    is shown in percentage points.

    With ``interpret`` the result also counts decisions by vRSI's evidence level
    (the level stored with the decision, else computed from the recorded facts);
    ``accepts_weak`` counts accepted changes below ``E2`` or without a level.
    """
    view = view or View.load(store)
    out: Dict[str, Any] = {"store": store.store_id, "encrypted": store.encrypted,
                           "snapshot": view.snapshot, "counts": view.counts, "group_by": group_by}
    if interpret:
        out["interpretation"] = _interpretation()
        out["weak_below"] = WEAK_BELOW
    if verified is not None:
        out["verify"] = verified
    elif verify:
        out["verify"] = _verify_block(store)
    tracks: Dict[str, Dict[str, List[Any]]] = {}
    shares: Dict[str, bool] = {}
    for (rid, _), evs in view.evals.items():
        for e in evs:
            sp = e.rec["split"]
            if sp != "dev" and isinstance(e.rec.get("mean"), (int, float)):
                key = "%s · %s" % (sp, e.rec["metric"])  # one series per metric: means of two metrics never mix
                tracks.setdefault(rid, {}).setdefault(key, []).append((e.rec["seq"], e.rec["mean"]))
                shares[key] = shares.get(key, True) and ("bits" in e.rec or "counts" in e.rec)
    weak_rank = LEVELS.index(WEAK_BELOW)
    rows: List[Dict[str, Any]] = []
    groups: Dict[str, Dict[str, Any]] = {}
    totals = _empty_agg(interpret)
    totals["splits"] = {}
    for rid, r in sorted(view.runs.items(), key=lambda kv: kv[1]["ts"]):
        row = _empty_agg(interpret)
        del row["runs"]
        group = str((r.get("labels") or {}).get(group_by, ""))
        row.update({"run": rid, "name": r.get("name"), "group": group, "mode": r.get("mode"),
                    "candidates": len(view.order.get(rid, [])),
                    "failed": len(view.failed.get(rid, [])),  # evaluations that ended without a score
                    "ended": _ended(r, view.run_ends.get(rid))})
        steps: Dict[str, bool] = {}
        for d in view.decisions.get(rid, []):
            row["decisions"] += 1
            acc = d["verdict"] == "accept"
            lv = "none"
            if interpret:
                lv = _level(view, rid, d) or "none"
                row["levels"][lv] += 1
            if d.get("family"):
                steps[d["family"]] = steps.get(d["family"], False) or acc
            if acc:
                row["accepts"] += 1
                if interpret:
                    row["accept_levels"][lv] += 1
                    if lv == "none" or LEVELS.index(lv) < weak_rank:
                        row["accepts_weak"] += 1
            elif d["verdict"] == "reject":
                row["rejects"] += 1
            else:
                row["holds"] += 1
        row["steps"] = len(steps)
        row["steps_accepted"] = sum(1 for v in steps.values() if v)
        row["splits"] = {}
        for sp, pts in sorted(tracks.get(rid, {}).items()):
            pts.sort()
            row["splits"][sp] = {"evals": len(pts), "first": pts[0][1], "last": pts[-1][1], "share": shares[sp]}
        rows.append(row)
        for agg in (groups.setdefault(group, dict(_empty_agg(interpret), group=group, splits={})), totals):
            _add_agg(agg, row)
            for sp, s in row["splits"].items():
                g = agg["splits"].setdefault(sp, {"runs": 0, "evals": 0, "first": 0.0, "last": 0.0, "share": True})
                g["share"] = g["share"] and s["share"]
                g["runs"] += 1
                g["evals"] += s["evals"]
                g["first"] += s["first"]
                g["last"] += s["last"]
    for agg in list(groups.values()) + [totals]:
        for s in agg["splits"].values():  # mean over the runs that have this split
            s["first"] /= s["runs"]
            s["last"] /= s["runs"]
    out["runs"] = rows
    out["groups"] = [groups[k] for k in sorted(groups)]
    out["totals"] = totals
    return out


@_reads_valid_records
def summarize(store: Any, run: Optional[str] = None, split: str = "dev",
              metric: Optional[str] = None, verify: bool = True,
              view: Optional[View] = None, verified: Optional[Dict[str, Any]] = None,
              interpret: bool = False, index: Any = None,
              include_host: bool = False, library: Optional[str] = None) -> Dict[str, Any]:
    """Detail of one run.

    Every number carries the ids of the records it was computed from (``rec``,
    ``eval``, ``id``, ``stats``, ``evals``), so that a viewer can ask
    :func:`vrsi.core.trace.trace` for the log lines behind it. ``provenance`` counts
    the run's records by origin and lists what was not recorded;
    ``environment`` lists the recorded run environments; ``flow`` is the process
    diagram of the run (:mod:`vrsi.dashboard.flow`) and ``template`` its diagram by
    the template it was set up with (:mod:`vrsi.dashboard.diagram`; ``None`` without
    one; *library* is the directory of the user's templates); ``machine`` is the run
    as a state machine (:mod:`vrsi.dashboard.machine`). Host names and
    directories are included only with ``include_host``. ``adapters`` is what
    the run's adapters declared they can observe (:func:`vrsi.sdk.declared`),
    or ``None`` when the run holds no declaration.

    Every decision row lists the recorded facts of the candidate versus its
    base on each split that has a paired evaluation (``by_split``), and
    ``start_vs_latest`` compares the run's first artifact with the latest
    accepted one on every split, so that the splits used for selection and the
    held-out ones are shown side by side. Evidence levels are added only with
    ``interpret``.
    """
    view = view or View.load(store)
    runs = []
    for rid, r in view.runs.items():
        runs.append({"run": rid, "name": r.get("name"), "mode": r.get("mode"), "ts": r["ts"],
                     "reuse": r.get("reuse", []), "holdout_budget": r.get("holdout_budget"),
                     "artifacts": len(view.order.get(rid, []))})
    runs.sort(key=lambda r: r["ts"])
    out: Dict[str, Any] = {"store": store.store_id, "encrypted": store.encrypted,
                           "snapshot": view.snapshot, "runs": runs, "counts": view.counts}
    if interpret:
        out["interpretation"] = _interpretation()
    if verified is not None:
        out["verify"] = verified
    elif verify:
        out["verify"] = _verify_block(store)
    if not runs:
        return out
    run = run or runs[-1]["run"]
    out["run"] = run
    metrics = sorted({e.rec["metric"] for (r, _), evs in view.evals.items() if r == run for e in evs})
    out["metrics"] = metrics
    splits = sorted({e.rec["split"] for (r, _), evs in view.evals.items() if r == run for e in evs})
    out["splits"] = splits
    metric = metric or (metrics[0] if metrics else None)
    out["metric"] = metric
    if split not in splits and splits:
        split = "dev" if "dev" in splits else splits[0]
    out["split"] = split
    accepted = set(view.accepted(run))
    decided = {d["artifact"]: d for d in view.decisions.get(run, [])}
    levels: Dict[str, Optional[str]] = {}
    if interpret:
        for d in view.decisions.get(run, []):
            levels[d["id"]] = _level(view, run, d, metric)
    arts: List[Dict[str, Any]] = []
    for i, h in enumerate(view.order.get(run, [])):
        a = view.artifacts[(run, h)]
        row: Dict[str, Any] = {"i": i, "hash": h, "short": _short(h), "kind": a["kind"],
                               "rec": a["id"], "src": a.get("src"),
                               "op": a.get("op"), "gen": a.get("gen"), "label": a.get("label"),
                               "parents": a["parents"], "accepted": h in accepted,
                               "verdict": decided.get(h, {}).get("verdict"),
                               "family": decided.get(h, {}).get("family")}
        if interpret:
            row["evidence"] = levels.get(decided.get(h, {}).get("id", ""))
        if metric:
            e = view.latest_eval(run, h, split, metric)
            if e is not None:
                m = e.present().count()
                # the format requires a mean; with no item evaluated it is a placeholder, not a score
                row["mean"] = e.rec["mean"] if m else None
                row["eval"] = e.id
                row["eval_src"] = e.rec.get("src")
                row["n"] = m
                if e.bits is not None:
                    s = (e.bits & e.present()).count()
                    lo, hi = wilson_interval(s, m)
                    row["ci"] = [lo, hi]
        arts.append(row)
    out["artifacts"] = arts
    decs = []
    for d in view.decisions.get(run, []):
        row = {"id": d["id"], "src": d.get("src"), "stats": d.get("stats"),
               "ts": d["ts"], "artifact": d["artifact"], "short": _short(d["artifact"]),
               "base": d.get("base"), "base_short": _short(d.get("base")), "verdict": d["verdict"],
               "by": d["by"], "gate": d.get("gate"),
               "reason": d.get("reason"), "family": d.get("family"),
               "family_size": d.get("family_size"), "p_adj": d.get("p_adj")}
        st = view.stats.get(d.get("stats", ""))
        if st:
            n = st["n"]
            row.update({"n": n, "effect": (st["sum_d"] / n) if n else None, "n01": st["n01"],
                        "n10": st["n10"], "log_e": st.get("log_e"), "split": st["split"]})
        dmetric = (st or {}).get("metric") or metric
        if d.get("base") and dmetric:
            by_split = {}
            for sp in splits:
                f = split_facts(view, run, d["artifact"], d["base"], sp, dmetric)
                if f is not None:
                    by_split[sp] = f
            row["by_split"] = by_split
            f = by_split.get(row.get("split", ""))
            if f:
                row["p"] = f["p"]
                row["ci"] = f.get("ci")
            if interpret:
                from ..interpret.evidence import evidence_for
                ev = evidence_for(view, run, d["artifact"], d["base"], dmetric, p_adj=d.get("p_adj"))
                row["evidence"] = levels.get(d["id"])
                if d.get("evidence") in LEVELS:
                    row["evidence_recorded"] = d["evidence"]
                row["why_not_next"] = ev.reasons[:1]
        decs.append(row)
    out["decisions"] = decs
    order = view.order.get(run, [])
    acc = view.accepted(run)
    if order and metric:
        start, latest = order[0], (acc[-1] if acc else None)
        cmp: Dict[str, Any] = {"start": start, "start_short": _short(start), "latest": latest,
                               "latest_short": _short(latest), "splits": []}
        for sp in splits:
            f = split_facts(view, run, latest, start, sp, metric) if latest and latest != start else None
            if f is None:  # no pair on a shared item index: latest score of each, unpaired
                es = view.latest_eval(run, start, sp, metric)
                el = view.latest_eval(run, latest, sp, metric) if latest and latest != start else None
                if es is None and el is None:
                    continue
                f = {"split": sp, "paired": False,
                     "base_mean": es.rec.get("mean") if es else None,
                     "cand_mean": el.rec.get("mean") if el else None,
                     "n_base": es.present().count() if es else None,
                     "n_cand": el.present().count() if el else None,
                     "evals": [x.id for x in (es, el) if x is not None],
                     "src": sorted({x.rec.get("src", "obs") for x in (es, el) if x is not None})}
            else:
                f["paired"] = True
            cmp["splits"].append(f)
        out["start_vs_latest"] = cmp
    reads: Dict[str, Dict[str, int]] = {}
    for r in view.reads.get(run, []):
        reads.setdefault(r["query"], {}).setdefault(r["outcome"], 0)
        reads[r["query"]][r["outcome"]] += 1
    out["reads"] = reads
    tok_in = tok_out = calls = 0
    usd = 0.0
    for mc in view.model_calls.get(run, []):
        calls += 1
        tok_in += mc.get("tok", {}).get("in", 0)
        tok_out += mc.get("tok", {}).get("out", 0)
        usd += mc.get("cost", {}).get("usd", 0.0)
    out["model"] = {"calls": calls, "tok_in": tok_in, "tok_out": tok_out, "usd": usd}
    out["training"] = [_training(view, t) for t in view.trains.get(run, [])]
    out["tools"] = _tools(view.tool_calls.get(run, []))
    if metric is not None:  # the same item across the evaluations of the chosen split and metric
        out["items"] = item_tracks(view, run, split, metric)
    from ..core.trace import LogIndex, provenance, sessions
    index = index or LogIndex(store)
    out["run_rec"] = view.runs[run]["id"] if run in view.runs else None
    out["provenance"] = provenance(view, index, run, metric)
    out["environment"] = sessions(store, index, run, include_host=include_host)
    from ..sdk import declared
    out["adapters"] = declared(view, run)
    out["flow"] = flow(view, index, run)
    out["template"] = template_diagram(view, index, run, i18n.active(), library)
    out["machine"] = state_machine(view, index, run, recorded_template(view, run, library),
                                   lang=i18n.active())
    if include_host:
        out["store_root"] = store.root
    r = view.runs.get(run, {})
    if r.get("holdout_budget") is not None:
        out["holdout"] = {"budget": r["holdout_budget"], "used": view.holdout_reads(run)}
    return out


@_reads_valid_records
def run_flow(view: View, index: Any, run: Optional[str] = None) -> Dict[str, Any]:
    """Process diagram of one run (:func:`vrsi.dashboard.flow.flow`); the latest run by default.

    Returns ``{"run": None}`` when the store has no such run.
    """
    if run is None and view.runs:
        run = sorted(view.runs.items(), key=lambda kv: kv[1]["ts"])[-1][0]  # as summarize() picks it
    if run not in view.runs:
        return {"run": None, "snapshot": view.snapshot}
    return flow(view, index, run)
