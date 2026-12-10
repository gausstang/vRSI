"""Process diagram of one run: the stages of the loop and the data that moved between them.

The diagram is built from the records of the run and from nothing else, and it
adapts to the loop that wrote them: which boxes it has depends on which records
exist and on what the run declares, not on a fixed picture.

Stages with a definition (:data:`STAGES`):

===============  ========  ====================================================
stage            always    records
===============  ========  ====================================================
``propose``      no        ``model_call`` with ``role`` ``proposer``
``candidate``    yes       ``artifact``
``evaluate``     yes       ``eval``, and ``model_call`` with ``role`` ``evaluator``/``judge``
``compare``      yes       ``stats``
``decide``       yes       ``decision``
``accepted``     yes       no records of its own: the ``decision`` records with verdict ``accept``
``reuse``        no        ``read``
``model_other``  no        ``model_call`` with ``role`` ``other`` or without a role
===============  ========  ====================================================

* The stages marked *always* are the records every kind of loop shares
  (artifacts, evaluations, comparisons, decisions). They are always in the
  diagram; one without records has ``records == 0`` and the viewer draws it as
  *not recorded*. vRSI cannot tell whether the loop skipped that stage or ran it
  without reporting it, and the diagram does not say either.
* The other stages are in the diagram when they have records, or when the run
  declares them (``declared``): a run in ``reuse`` mode declares ``reuse``, and
  an ``adapter`` record declares the record types the adapter reports.
  Otherwise they are named in ``absent`` instead of getting an empty box, since
  nothing says the loop has such a stage at all.
* With an ``adapter`` declaration, an empty stage means one of two things and
  the diagram says which: the adapter reports that record type and reported
  nothing (``declared``), or the type is outside what the adapter can see
  (``unseen``). Without a declaration neither is known.
* A record type that has no stage definition gets a box of its own, named after
  the type (``auto``), as soon as the run has such a record, and an edge from
  every stage its records refer to (by artifact hash or by record id). A new
  record type therefore shows up in the diagram without a change here. Records that
  describe the run itself and not a stage of the loop (:data:`SETUP_TYPES`)
  are counted in ``unplaced``.

An *edge* counts recorded links between two stages as ``n`` of ``of``, for
example how many of the candidates have at least one evaluation. ``of - n`` is
what the log does not connect; it is a fact about the log, not a verdict. Only
edges between stages that are in the diagram are returned. The viewer derives
the layout from ``lane`` and the order of the nodes.

Read-only. Nothing here writes to the store.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from ..core.trace import LogIndex
from ..core.view import View
from ..sdk import declared

__all__ = ["flow", "states_of", "STAGES", "SETUP_TYPES", "RECENT"]

#: (stage, lane, always shown, unit of its main number). ``main`` stages form the loop from
#: left to right in this order; ``side`` stages hang below it.
STAGES: Tuple[Tuple[str, str, bool, str], ...] = (
    ("propose", "main", False, "calls"),
    ("candidate", "main", True, "artifacts"),
    ("evaluate", "main", True, "evals"),
    ("compare", "main", True, "stats"),
    ("decide", "main", True, "decisions"),
    ("accepted", "main", True, "artifacts"),
    ("reuse", "side", False, "reads"),
    ("model_other", "side", False, "calls"),
)
#: Record types that describe the run or the store, not a stage of the loop.
SETUP_TYPES = ("run", "item_index", "env", "adapter", "template", "erase")
#: How many of a stage's latest records are named, so that a viewer can open them.
RECENT = 8

_BY_TYPE = {"artifact": "candidate", "eval": "evaluate", "stats": "compare", "decision": "decide",
            "read": "reuse"}
_BY_ROLE = {"proposer": "propose", "evaluator": "evaluate", "judge": "evaluate"}


def _stage_of(rec: Dict[str, Any]) -> Optional[str]:
    """Stage of a record: a defined one, the record's own type, or ``None`` for setup records."""
    t = str(rec.get("t"))
    if t == "model_call":
        return _BY_ROLE.get(rec.get("role", ""), "model_other")
    if t in SETUP_TYPES:
        return None
    return _BY_TYPE.get(t, t)


def states_of(rec: Dict[str, Any]) -> List[str]:
    """The stages one record puts the loop in, in order: its own stage, and for a
    ``decision`` with verdict ``accept`` also ``accepted``, which has no records of its
    own. Empty for a record that describes the run itself."""
    stage = _stage_of(rec)
    if stage is None:
        return []
    if stage == "decide" and rec.get("verdict") == "accept":
        return ["decide", "accepted"]
    return [stage]


def _node(key: str, lane: str, unit: str) -> Dict[str, Any]:
    return {"key": key, "lane": lane, "unit": unit, "records": 0, "main": 0,
            "src": {"obs": 0, "inf": 0, "imp": 0}, "first": None, "last": None, "recent": [],
            "facts": {}}


def _count(nd: Dict[str, Any], rec: Dict[str, Any]) -> None:
    nd["records"] += 1
    src = rec.get("src", "obs")
    if src in nd["src"]:
        nd["src"][src] += 1
    mark = {"id": rec["id"], "seq": rec["seq"], "ts": rec.get("ts")}
    if nd["first"] is None:
        nd["first"] = mark
    nd["last"] = mark
    nd["recent"] = [rec["id"]] + nd["recent"][:RECENT - 1]


def _add_call(facts: Dict[str, Any], rec: Dict[str, Any]) -> None:
    """Add one model call to a stage's facts. Token and cost sums cover only the calls
    that recorded them; ``calls_tok`` says how many did."""
    facts["calls"] = facts.get("calls", 0) + 1
    tok = rec.get("tok")
    if tok:
        facts["calls_tok"] = facts.get("calls_tok", 0) + 1
        facts["tok_in"] = facts.get("tok_in", 0) + tok.get("in", 0)
        facts["tok_out"] = facts.get("tok_out", 0) + tok.get("out", 0)
    usd = (rec.get("cost") or {}).get("usd")
    if usd is not None:
        facts["usd"] = facts.get("usd", 0.0) + usd


def _apply_reach(nodes: Dict[str, Dict[str, Any]], reach: Dict[str, Any]) -> None:
    """Mark each stage with what the run's adapters declared (:func:`vrsi.sdk.declared`).

    ``declared``: the adapters report the stage's record type, so a stage without
    records reported nothing. ``unseen``: they do not, so the stage is outside
    what vRSI can see of this loop. ``compare`` and ``reuse`` get neither mark:
    vRSI writes their records itself. A declared record type without a stage
    definition gets its box even before the first such record.
    """
    observes = set(reach["observes"])
    roles = reach["roles"]  # None: model calls are reported without naming roles

    def mark(key: str, seen: bool) -> None:
        nodes[key]["declared" if seen else "unseen"] = True

    calls = "model_call" in observes
    mark("propose", calls and (roles is None or "proposer" in roles))
    mark("model_other", calls and (roles is None or "other" in roles))
    mark("candidate", "artifact" in observes)
    mark("evaluate", "eval" in observes)
    mark("decide", "decision" in observes)
    mark("accepted", "decision" in observes)
    for t in sorted(observes - set(_BY_TYPE) - {"model_call"}):
        if t not in nodes:
            nodes[t] = dict(_node(t, "side", "records"), auto=True)
        nodes[t]["declared"] = True
    for nd in nodes.values():
        if nd.get("auto") and not nd.get("declared"):
            nd["unseen"] = True


def flow(view: View, index: LogIndex, run: str) -> Dict[str, Any]:
    """Stages and links of *run* as recorded up to the view's snapshot.

    Returns ``{"run", "snapshot", "nodes", "edges", "latest", "absent", "unseen",
    "adapters", "unplaced"}``.
    Each node has ``key``, ``lane`` (``main`` or ``side``), ``records``, ``main``
    and ``unit`` (its headline count and what it counts), ``src`` (records by
    origin), ``first`` and ``last`` (id, sequence number and time of its first
    and latest record), ``recent`` (ids of its latest records, newest first) and
    ``facts`` (counts and sums read from its records). A node may carry
    ``declared`` (the run or its adapters say the stage is reported), ``unseen``
    (the adapters do not report it), ``derived`` (it has no records of its own), ``computed`` (vRSI writes its records itself) or
    ``auto`` (a record type without a stage definition).
    ``latest`` is the stage that wrote the most recent record. ``absent`` names
    the defined stages left out because they have no records and nothing is
    stated about them; ``unseen`` names those left out because the adapters do
    not report them. ``adapters`` is what the run's adapters declared, or
    ``None`` when the run has no declaration. ``unplaced`` counts the run's setup records, so that the node
    counts plus ``unplaced`` add up to every record of the run.
    """
    nodes: Dict[str, Dict[str, Any]] = {key: _node(key, lane, unit) for key, lane, _, unit in STAGES}
    unplaced: Dict[str, int] = {}
    latest: Optional[str] = None
    arts = view.order.get(run, [])
    art_set = set(arts)
    proposed: Set[str] = set()       # artifacts named by a proposer call
    stats_inputs: Set[str] = set()   # eval records that a stats record lists as its input
    stage_by_id: Dict[str, str] = {}             # record id -> stage
    auto_recs: List[Tuple[str, Dict[str, Any]]] = []  # records of stages without a definition
    for loc in index.loc.values():  # log order
        rec = loc["rec"]
        if rec.get("run") != run or rec["seq"] >= view.snapshot:
            continue
        stage = _stage_of(rec)
        t = str(rec.get("t"))
        if stage is None:
            unplaced[t] = unplaced.get(t, 0) + 1
            continue
        latest = stage
        if stage not in nodes:
            nodes[stage] = dict(_node(stage, "side", "records"), auto=True)
        nd = nodes[stage]
        _count(nd, rec)
        stage_by_id[rec["id"]] = stage
        facts = nd["facts"]
        if nd.get("auto"):
            auto_recs.append((stage, rec))
        elif t == "model_call":
            _add_call(facts, rec)
            if stage == "propose" and rec.get("artifact"):
                proposed.add(rec["artifact"])
        elif t == "eval":
            facts["evals"] = facts.get("evals", 0) + 1
            sp = facts.setdefault("splits", {})
            sp[rec["split"]] = sp.get(rec["split"], 0) + 1
            secs = (rec.get("cost") or {}).get("secs")
            if secs is not None:
                facts["secs"] = facts.get("secs", 0.0) + secs
        elif t == "stats":
            stats_inputs.update(rec.get("evals", ()))
        elif t == "decision":
            facts[rec["verdict"]] = facts.get(rec["verdict"], 0) + 1
            by = facts.setdefault("by", {})
            by[rec["by"]] = by.get(rec["by"], 0) + 1
            if rec["verdict"] == "accept":
                _count(nodes["accepted"], rec)
        elif t == "read":
            out = facts.setdefault("outcomes", {})
            out[rec["outcome"]] = out.get(rec["outcome"], 0) + 1

    decs = view.decisions.get(run, [])
    decided = {d["artifact"] for d in decs}
    accepted = list(dict.fromkeys(view.accepted(run)))
    kinds: Dict[str, int] = {}
    for h in arts:
        k = view.artifacts[(run, h)]["kind"]
        kinds[k] = kinds.get(k, 0) + 1
    nodes["candidate"]["facts"].update({"artifacts": len(arts), "kinds": kinds})
    run_evals = [e for (r, _), evs in view.evals.items() if r == run for e in evs]
    if run_evals:
        nodes["evaluate"]["facts"]["item_results"] = sum(e.present().count() for e in run_evals)
    if decs:
        for v in ("accept", "reject", "hold"):  # with decisions recorded, a missing verdict is a 0
            nodes["decide"]["facts"].setdefault(v, 0)
        nodes["accepted"]["facts"]["artifacts"] = len(accepted)
        nodes["accepted"]["derived"] = "decision"
    if accepted:
        nodes["accepted"]["facts"]["latest"] = accepted[-1]
    nodes["compare"]["computed"] = True  # stats records are written by vRSI, not reported by the loop
    if view.runs.get(run, {}).get("mode") == "reuse":
        nodes["reuse"]["declared"] = True  # the run record says the loop may query the store
    reach = declared(view, run)
    if reach is not None:
        _apply_reach(nodes, reach)
    for key, nd in nodes.items():  # the headline count of each box
        f = nd["facts"]
        nd["main"] = (f.get("artifacts", 0) if key in ("candidate", "accepted")
                      else f.get("evals", 0) if key == "evaluate"
                      else f.get("calls", 0) if key in ("propose", "model_other")
                      else nd["records"])

    # What a record of an undefined stage refers to is read from its fields: a value that is an
    # artifact of this run links it to the candidates, a value that is the id of a record of
    # another stage links it to that stage.
    about: Dict[Tuple[str, str], int] = {}
    for stage, rec in auto_recs:
        refs = set()
        for k, v in rec.items():
            if k == "id" or not isinstance(v, str):
                continue
            if v in art_set:
                refs.add("candidate")
            elif stage_by_id.get(v, stage) != stage:
                refs.add(stage_by_id[v])
        for other in refs:
            about[(other, stage)] = about.get((other, stage), 0) + 1

    always = {key for key, _, core, _ in STAGES if core}
    shown = [nd for key, nd in nodes.items() if key in always or nd["records"] or nd.get("declared")]
    present = {nd["key"] for nd in shown}

    def edge(src: str, dst: str, key: str, n: int, of: int) -> Dict[str, Any]:
        return {"from": src, "to": dst, "key": key, "n": n, "of": of}

    edges: List[Dict[str, Any]] = [
        edge("propose", "candidate", "named", len(proposed & art_set), len(arts)),
        edge("candidate", "evaluate", "evaluated",
             sum(1 for h in arts if view.evals.get((run, h))), len(arts)),
        edge("evaluate", "compare", "compared",
             sum(1 for e in run_evals if e.id in stats_inputs), len(run_evals)),
        edge("compare", "decide", "with_stats",
             sum(1 for d in decs if d.get("stats") in view.stats), len(decs)),
        edge("candidate", "decide", "decided", len(decided & art_set), len(arts)),
        edge("decide", "accepted", "accepted", nodes["accepted"]["records"], len(decs)),
        # the first artifact of a run is its starting point and has no parent to record
        edge("accepted", "candidate", "parent",
             sum(1 for h in arts[1:] if view.artifacts[(run, h)]["parents"]), max(0, len(arts) - 1)),
        # query results go back to the start of the loop: its first stage in the diagram
        edge("reuse", shown[0]["key"], "read_ok",
             nodes["reuse"]["facts"].get("outcomes", {}).get("ok", 0), nodes["reuse"]["records"]),
    ]
    edges += [edge(other, stage, "about", n, nodes[stage]["records"])
              for (other, stage), n in about.items()]
    return {"run": run, "snapshot": view.snapshot, "nodes": shown,
            "edges": [e for e in edges if e["from"] in present and e["to"] in present],
            "latest": latest,
            "absent": [k for k, nd in nodes.items() if k not in present and not nd.get("unseen")],
            "unseen": [k for k, nd in nodes.items() if k not in present and nd.get("unseen")],
            "adapters": reach and {"names": [a["name"] for a in reach["adapters"]],
                                   "observes": reach["observes"], "roles": reach["roles"]},
            "unplaced": unplaced}
