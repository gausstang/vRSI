"""Trace a number back to the log lines it was computed from.

Everything the dashboard, the report and the command line show is derived from
records in the log. This module answers, for any record: in which file and on
which line it is stored, what the SHA-256 of that line is and whether it links
to the line before it, which other records it was computed from, where each of
those came from (observed live, inferred by an adapter, imported), and whether
recomputing the derived values from the stored per-item results gives the same
numbers.

It also summarises, per run, the origin of the records and what was *not*
recorded, and lists the recorded run environments (see :mod:`vrsi.core.context`).

Read-only. Nothing here writes to the store or creates keys.
"""

from __future__ import annotations

import hashlib
import math
import os
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .canonical import canonical_bytes
from .ids import content_hash
from .view import EvalResult, View, paired

__all__ = ["LogIndex", "trace", "provenance", "sessions", "COMPUTED_FIELDS", "SRC_NAMES"]

GENESIS = "0" * 64
SRC_NAMES = {"obs": "observed", "inf": "inferred", "imp": "imported"}

#: Fields that vRSI computed itself from other recorded data, per record type.
#: Everything else in a record is what the loop or its adapter reported.
COMPUTED_FIELDS: Dict[str, Tuple[str, ...]] = {
    "eval": ("mean",),
    "stats": ("n", "sum_d", "sum_d2", "n10", "n01", "log_e", "e_n", "evals", "index"),
    "decision": ("stats", "p_adj", "evidence", "holdout_left"),
    "item_index": ("hash", "n", "ver"),
    "artifact": ("size",),
    "read": ("snapshot", "outcome", "result", "latency_ms", "budget_left"),
    "env": ("os", "py", "vrsi", "cpus", "pid", "pkgs", "git", "host", "detail", "level"),
}
_ENVELOPE = ("v", "t", "id", "run", "seq", "ts", "tns", "prev", "pd", "src", "x", "inferred")
_LONG = 8  # arrays longer than this are shortened for display


class LogIndex:
    """Location of every record: segment file, line number, line hash, chain link."""

    def __init__(self, store: Any) -> None:
        from ..security.crypto import DecryptionError
        self.root: str = store.root
        self.loc: Dict[str, Dict[str, Any]] = {}
        self.by_seq: Dict[int, str] = {}
        self.envs: List[Dict[str, Any]] = []
        self.artifact_rec: Dict[Tuple[str, str], str] = {}
        prev = GENESIS
        for seg, line, raw in store.iter_lines():
            if not raw:
                continue
            h = hashlib.sha256(raw).hexdigest()
            try:
                rec = store.decode_line(seg, raw)
            except DecryptionError:
                prev = h
                continue
            except Exception:  # torn or damaged line: `vrsi verify` reports it
                prev = h
                continue
            # A line that is JSON but not a usable record (no id, no sequence number) is
            # skipped like a damaged one; `vrsi verify` reports both.
            if not isinstance(rec, dict) or not isinstance(rec.get("id"), str) \
                    or not isinstance(rec.get("seq"), int):
                prev = h
                continue
            self.loc[rec["id"]] = {"seg": seg, "line": line, "sha256": h,
                                   "chain_ok": rec.get("prev") == prev, "rec": rec}
            self.by_seq[rec["seq"]] = rec["id"]
            if rec.get("t") == "env":
                self.envs.append(rec)
            elif rec.get("t") == "artifact" and isinstance(rec.get("hash"), str):
                self.artifact_rec.setdefault((rec.get("run", ""), rec["hash"]), rec["id"])
            prev = h

    def find(self, ref: str) -> Optional[str]:
        """Record id for a full id, a unique id prefix (8+ characters) or a ``seq`` number."""
        ref = str(ref).strip()
        if ref in self.loc:
            return ref
        if ref.isdigit() and int(ref) in self.by_seq:
            return self.by_seq[int(ref)]
        if len(ref) >= 8:
            hits = [i for i in self.loc if i.startswith(ref)]
            if len(hits) == 1:
                return hits[0]
        return None

    def session_of(self, rec: Dict[str, Any]) -> Optional[str]:
        """The ``env`` record of the recorder session that wrote *rec* (same run, latest before it)."""
        best = None
        for e in self.envs:
            if e.get("run") == rec.get("run") and e["seq"] <= rec.get("seq", -1):
                best = e["id"]
        return best


def _shorten(rec: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    out: Dict[str, Any] = {}
    cut = False
    for k, v in rec.items():
        if isinstance(v, list) and len(v) > _LONG:
            out[k] = v[:_LONG]
            out[k + "…"] = "%d more" % (len(v) - _LONG)
            cut = True
        elif isinstance(v, str) and len(v) > 400:
            out[k] = v[:400]
            out[k + "…"] = "%d more characters" % (len(v) - 400)
            cut = True
        else:
            out[k] = v
    return out, cut


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12)
    return bool(a == b)


def _check_eval(rec: Dict[str, Any]) -> Dict[str, Any]:
    e = EvalResult(rec)
    present = e.present()
    m = present.count()
    if e.bits is not None:
        num: float = (e.bits & present).count()
        den: float = m
    elif "counts" in rec:
        num = sum(c for i, c in enumerate(rec["counts"]) if present[i])
        den = e.k * m
    else:
        num = math.fsum(float(s) for i, s in enumerate(rec["scores"]) if present[i])
        den = m
    re = (num / den) if den else 0.0
    return {"what": "eval_mean", "kind": e.kind, "num": num, "den": den, "items": e.n,
            "evaluated": m, "recomputed": re, "recorded": rec.get("mean"),
            "ok": _close(re, rec.get("mean"))}


def _stats_evals(view: View, idx: LogIndex, rec: Dict[str, Any]) -> Tuple[Optional[str], Optional[str], bool]:
    """(base eval id, candidate eval id, listed): the evaluations behind a ``stats`` record.

    Records written before both ids were stored list the candidate evaluation
    only; the base evaluation is then found the way vRSI pairs evaluations, and
    ``listed`` is false to say so.
    """
    ids = [i for i in rec.get("evals", []) if i in idx.loc]
    by_art = {idx.loc[i]["rec"].get("artifact"): i for i in ids}
    base, cand = by_art.get(rec["base"]), by_art.get(rec["cand"])
    if base and cand:
        return base, cand, True
    run = rec.get("run", "")
    for b, c in reversed(view.pair_evals(run, rec["base"], rec["cand"], rec["split"], rec["metric"])):
        if cand in (None, c.id) and c.rec.get("index") == rec.get("index"):
            return b.id, c.id, False
    return base, cand, False


def _check_stats(view: View, idx: LogIndex, rec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    b, c, _listed = _stats_evals(view, idx, rec)
    if not b or not c:
        return None
    try:
        ps = paired(EvalResult(idx.loc[b]["rec"]), EvalResult(idx.loc[c]["rec"]),
                    view.lower_is_better(rec.get("run", ""), rec["metric"]))
    except ValueError:
        return None
    got = ps.to_dict()
    keys = ("n", "n01", "n10", "sum_d")
    return {"what": "stats_pair", "recorded": {k: rec.get(k) for k in keys},
            "recomputed": {k: got[k] for k in keys},
            "ok": all(_close(rec.get(k), got[k]) for k in keys)}


def _check_index(rec: Dict[str, Any]) -> Dict[str, Any]:
    h = content_hash(canonical_bytes(rec.get("items", [])))
    return {"what": "index_hash", "items": len(rec.get("items", [])),
            "ok": h == rec.get("hash") and rec.get("n") == len(rec.get("items", []))}


def _inputs(view: View, idx: LogIndex, rec: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Records this record was computed from or refers to, and references that are not recorded."""
    t, run = rec.get("t"), rec.get("run", "")
    ins: List[Dict[str, Any]] = []
    missing: List[str] = []

    def art(role: str, h: Optional[str]) -> None:
        if not h:
            return
        rid = idx.artifact_rec.get((run, h))
        if rid:
            ins.append({"role": role, "id": rid})
        else:
            missing.append(role)

    def ref(role: str, rid: Optional[str]) -> None:
        if rid in idx.loc:
            ins.append({"role": role, "id": rid})
        else:
            missing.append(role)

    if t == "decision":
        if rec.get("stats") in idx.loc:
            ins.append({"role": "stats", "id": rec["stats"]})
        else:
            missing.append("stats")
        art("candidate", rec.get("artifact"))
        if rec.get("base"):
            art("base", rec["base"])
        else:
            missing.append("base")
    elif t == "stats":
        b, c, listed = _stats_evals(view, idx, rec)
        for role, i in (("base_eval", b), ("cand_eval", c)):
            if i:
                ins.append({"role": role, "id": i, "listed": listed} if not listed and role == "base_eval"
                           else {"role": role, "id": i})
            else:
                missing.append(role)
    elif t == "eval":
        art("artifact", rec.get("artifact"))
        if rec.get("index") in idx.loc:
            ins.append({"role": "item_index", "id": rec["index"]})
        else:
            missing.append("item_index")
        if "after" in rec:
            ref("previous_attempt", rec["after"])
    elif t == "artifact":
        for p in rec.get("parents", []):
            art("parent", p)
        if "train" in rec:
            ref("train", rec["train"])
    elif t in ("model_call", "latent", "tool_call"):
        art("artifact", rec.get("artifact"))
    elif t == "train":
        art("base", rec.get("base"))
        art("data", rec.get("data", {}).get("artifact"))
    elif t in ("train_log", "train_end"):
        ref("train", rec.get("train"))
    elif t == "run_end" and "best" in rec:
        art("best", rec["best"])
    return ins, missing


def node(view: View, idx: LogIndex, rid: str) -> Dict[str, Any]:
    loc = idx.loc[rid]
    rec = loc["rec"]
    shown, cut = _shorten(rec)
    ins, missing = _inputs(view, idx, rec)
    t = rec.get("t", "")
    out: Dict[str, Any] = {
        "id": rid, "t": t, "seq": rec.get("seq"), "ts": rec.get("ts"), "run": rec.get("run"),
        "src": rec.get("src"), "pd": rec.get("pd"), "inferred": list(rec.get("inferred", [])),
        "computed": [f for f in COMPUTED_FIELDS.get(t, ()) if f in rec],
        "file": "log/%06d.jsonl" % loc["seg"], "line": loc["line"], "sha256": loc["sha256"],
        "chain_ok": loc["chain_ok"], "record": shown, "shortened": cut,
        "inputs": ins, "not_recorded": missing,
    }
    if t == "artifact" and str(rec.get("hash", "")).startswith("sha256:") and "size" not in rec:
        out["computed"] = [f for f in out["computed"] if f != "size"]
    sess = idx.session_of(rec)
    if sess and sess != rid:
        out["session"] = sess
    try:
        if t == "eval" and rec.get("outcome", "ok") == "ok":  # a failed evaluation has no mean to recompute
            out["check"] = _check_eval(rec)
        elif t == "stats":
            chk = _check_stats(view, idx, rec)
            if chk:
                out["check"] = chk
        elif t == "item_index":
            out["check"] = _check_index(rec)
    except Exception:  # noqa: S110 - a record that cannot be recomputed is shown without a check
        pass
    return out


def trace(view: View, idx: LogIndex, ids: Iterable[str], depth: int = 3,
          max_nodes: int = 400) -> Dict[str, Any]:
    """Nodes for *ids* and, up to *depth* steps, the records they were computed from.

    Returns ``{"roots": [...], "nodes": {id: node}, "unknown": [...], "truncated": bool}``.
    """
    nodes: Dict[str, Dict[str, Any]] = {}
    roots: List[str] = []
    unknown: List[str] = []
    frontier: List[str] = []
    for ref in ids:
        rid = idx.find(ref)
        if rid is None:
            unknown.append(str(ref))
        elif rid not in roots:
            roots.append(rid)
            frontier.append(rid)
    truncated = False
    level = 0
    while frontier and level <= depth:
        nxt: List[str] = []
        for rid in frontier:
            if rid in nodes:
                continue
            if len(nodes) >= max_nodes:
                truncated = True
                break
            n = nodes[rid] = node(view, idx, rid)
            for i in n["inputs"]:
                # ancestors of an artifact are one step away each; do not walk the whole lineage
                if i["id"] not in nodes and not (n["t"] == "artifact" and level >= 1):
                    nxt.append(i["id"])
            if n.get("session") and n["session"] not in nodes:
                nxt.append(n["session"])
        frontier = nxt
        level += 1
    for n in nodes.values():  # references that were not followed are still named
        n["inputs"] = [dict(i, loaded=i["id"] in nodes) for i in n["inputs"]]
    return {"roots": roots, "nodes": nodes, "unknown": unknown, "truncated": truncated}


def provenance(view: View, idx: LogIndex, run: str, metric: Optional[str] = None) -> Dict[str, Any]:
    """Origin of the records of one run, and what the run did not record.

    ``by_type[t]`` counts records by ``src`` (``obs``, ``inf``, ``imp``) and how
    many of them carry inferred fields. ``not_recorded`` lists gaps as
    ``{"key", "n", "of"}``: *n* of *of* things lack something. A gap is a fact
    about the log, not a verdict: vRSI shows "not recorded" and never fills in
    a value.
    """
    by_type: Dict[str, Dict[str, int]] = {}
    totals = {"obs": 0, "inf": 0, "imp": 0, "with_inferred": 0}
    fields: Dict[str, int] = {}
    for loc in idx.loc.values():
        rec = loc["rec"]
        if rec.get("run") != run:
            continue
        row = by_type.setdefault(rec["t"], {"obs": 0, "inf": 0, "imp": 0, "with_inferred": 0})
        s = rec.get("src", "obs")
        if s in row:
            row[s] += 1
            totals[s] += 1
        if rec.get("inferred"):
            row["with_inferred"] += 1
            totals["with_inferred"] += 1
            for f in rec["inferred"]:
                key = "%s.%s" % (rec["t"], f)
                fields[key] = fields.get(key, 0) + 1
    arts = view.order.get(run, [])
    decs = view.decisions.get(run, [])
    decided = {d["artifact"] for d in decs}
    evals: List[EvalResult] = [e for (r, _), evs in view.evals.items() if r == run for e in evs]
    calls = view.model_calls.get(run, [])
    r = view.runs.get(run, {})
    gaps: List[Dict[str, Any]] = []

    def gap(key: str, n: int, of: int) -> None:
        if n:
            gaps.append({"key": key, "n": n, "of": of})

    gap("cand_no_eval", sum(1 for h in arts if not view.evals_for(run, h, metric=metric)), len(arts))
    gap("cand_no_decision", sum(1 for h in arts if h not in decided), len(arts))
    # the first artifact of a run is its starting point; a later one without a parent is a gap
    gap("cand_no_parent", sum(1 for h in arts[1:] if not view.artifacts[(run, h)]["parents"]),
        max(0, len(arts) - 1))
    gap("dec_no_base", sum(1 for d in decs if not d.get("base")), len(decs))
    gap("dec_no_stats", sum(1 for d in decs if d.get("stats") not in view.stats), len(decs))
    gap("dec_no_family", sum(1 for d in decs if not d.get("family")), len(decs))
    gap("dec_no_reason", sum(1 for d in decs if not d.get("reason") and not d.get("gate")), len(decs))
    gap("eval_no_seed", sum(1 for e in evals if e.seed is None), len(evals))
    gap("eval_no_evaluator", sum(1 for e in evals if e.rec.get("evaluator") in (None, "", "unspecified")),
        len(evals))
    gap("eval_partial", sum(1 for e in evals if e.mask is not None), len(evals))
    gap("call_no_tokens", sum(1 for c in calls if not c.get("tok")), len(calls))
    trains = view.trains.get(run, [])
    gap("train_no_end", sum(1 for tr in trains if tr["id"] not in view.train_ends), len(trains))
    gap("train_no_output", sum(1 for tr in trains if tr["id"] not in view.train_outputs), len(trains))
    gap("train_no_log", sum(1 for tr in trains if tr["id"] not in view.train_logs), len(trains))
    tools = view.tool_calls.get(run, [])
    gap("tool_no_latency", sum(1 for c in tools if "latency_ms" not in c), len(tools))
    splits = {e.rec["split"] for e in evals}
    flags = []
    if evals and "holdout" not in splits:
        flags.append("no_holdout")
    if not calls:
        flags.append("no_model_calls")
    if "seed" not in r:
        flags.append("no_run_seed")
    if "framework" not in r:
        flags.append("no_framework")
    if "config" not in r:
        flags.append("no_config")
    if not any(e.get("run") == run for e in idx.envs):
        flags.append("no_env")
    return {"run": run, "by_type": by_type, "totals": totals, "inferred_fields": fields,
            "not_recorded": gaps, "flags": flags}


def _key_hmac(store: Any) -> Any:
    """The store's keyed hash, or ``None`` when the key is not here (never creates one)."""
    path = os.path.join(store.keys_dir, "pseudonym.key")
    if not os.path.exists(path):
        return None
    try:
        return store.pseudonymizer()
    except Exception:  # a key that cannot be opened here means no keyed check, not a failed trace
        return None


def sessions(store: Any, idx: LogIndex, run: Optional[str] = None,
             include_host: bool = False) -> List[Dict[str, Any]]:
    """Recorded environments, one per recorder session, oldest first.

    Each entry carries the ``env`` record's facts, the range of records written
    in that session, and the state of its local context file (``present``,
    ``erased``, ``mismatch`` or ``none``). The content of that file (host name,
    directories, command line) is returned only with ``include_host``.
    """
    from . import context as ctx
    envs = [e for e in idx.envs if run is None or e.get("run") == run]
    key = _key_hmac(store) if any("detail" in e for e in envs) else None
    seqs = sorted((loc["rec"]["seq"], loc["rec"].get("run"), loc["seg"]) for loc in idx.loc.values())
    out = []
    for i, e in enumerate(envs):
        later = [x["seq"] for x in idx.envs if x["seq"] > e["seq"] and x.get("run") == e.get("run")]
        end = min(later) if later else None
        mine = [(s, sg) for s, r, sg in seqs if r == e.get("run") and s >= e["seq"]
                and (end is None or s < end)]
        row: Dict[str, Any] = {"id": e["id"], "run": e.get("run"), "ts": e["ts"], "seq": e["seq"],
                               "level": e.get("level"), "records": len(mine),
                               "seq_first": mine[0][0] if mine else e["seq"],
                               "seq_last": mine[-1][0] if mine else e["seq"],
                               "files": sorted({"log/%06d.jsonl" % sg for _, sg in mine})}
        for k in ("os", "py", "vrsi", "cpus", "pid", "pkgs", "git", "host"):
            if k in e:
                row[k] = e[k]
        det = ctx.read_detail(store.root, e.get("detail"), key)
        row["detail"] = det["state"]
        if det["state"] == "present" and key is None:
            row["detail_checked"] = False
        if include_host and det["state"] == "present":
            row["local"] = det["data"]
        out.append(row)
    return out
