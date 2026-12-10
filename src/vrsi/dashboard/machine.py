"""The run as a state machine: which stage each record put the loop in, and every move
between two stages that the log shows.

Everything here is read from the log of one run, in log order, and from nothing else.

* A *state* is a stage. With the run's template it is a stage of that template: a
  record is in every stage whose record type and ``where`` it matches, and one that
  matches several (a ``decision`` with verdict ``accept`` in the built-in templates)
  passes through them in the order the template lists them. A record that no stage of
  the template holds puts the run in a state named after its record type, marked
  ``outside``. Without a template the states are the stages of the process diagram
  (:func:`vrsi.dashboard.flow.states_of`).
* A *transition* from A to B is counted each time a record in B follows a record in A
  with no record of the run between them. It says what the log holds next to what; it
  does not say that A caused B. Two writers that log at the same time (a trainer and
  an evaluator) therefore show up as moves back and forth between their stages.
* A record in the state the run is already in is a *stay* and no transition, unless
  the template draws an arrow from that stage to itself: then the stays are counted on
  that arrow.
* Records that describe the run itself (:data:`vrsi.dashboard.flow.SETUP_TYPES`) and
  that no template stage holds are in no state.

With a template every transition carries ``defined``: whether the template has an arrow
from A to B. The arrows of the template that never happened are listed with ``n == 0``.
Both are facts about the log and the template; neither is called right or wrong.

Two kinds of marks go on top of that, and they are kept apart:

* *Recorded facts*: how many decisions of a state had each verdict, how many records
  carry an outcome other than ``ok`` (``error``, ``denied``, ``timeout``, ...), and how
  many seconds passed between the latest record and the moment of reading. They are
  what the records say; no threshold is applied to them.
* *The rules of the template's author* (``[alerts]``, :mod:`vrsi.templates.alerts`):
  each with the number it read and whether its comparison holds. vRSI has no rule of
  its own, and a rule that holds is only shown: nothing here acts on the loop.

The log has no field that says which round of the loop a record belongs to, so there
is no view by round. *upto* gives the machine as it stood after the first *upto*
records of the run instead.

Read-only. Nothing here writes to the store.
"""

from __future__ import annotations

from typing import Any, Dict, Iterator, List, Optional, Tuple

from ..core.ids import parse_ts
from ..core.view import View
from ..templates import Template, evaluate_alerts, stages_of
from .flow import SETUP_TYPES, states_of

__all__ = ["state_machine", "run_records", "RECENT"]

#: How many of the latest records of a state or behind a transition are named, so that a viewer can open them.
RECENT = 5


def run_records(view: View, index: Any, run: str, upto: Optional[int] = None) -> Iterator[Dict[str, Any]]:
    """The records of *run* below the view's snapshot in log order; with *upto*, only
    the first *upto* of them."""
    left = upto
    for loc in index.loc.values():
        rec = loc["rec"]
        if rec.get("run") != run or rec["seq"] >= view.snapshot:
            continue
        if left is not None:
            if left <= 0:
                return
            left -= 1
        yield rec


def _mark(rec: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": rec["id"], "seq": rec["seq"], "ts": rec.get("ts")}


def _states(rec: Dict[str, Any], template: Optional[Template]) -> Tuple[List[str], bool]:
    """The states *rec* passes through, in order, and whether they lie outside the template."""
    if template is None:
        return states_of(rec), False
    held = stages_of(template, rec)
    if held or rec.get("t") in SETUP_TYPES:
        return held, False
    return [str(rec.get("t"))], True


def _state(key: str, outside: bool) -> Dict[str, Any]:
    return {"key": key, "visits": 0, "entries": 0, "first": None, "last": None, "recent": [],
            "outside": outside, "verdicts": {}, "outcomes": {}}


def _facts(st: Dict[str, Any], rec: Dict[str, Any]) -> None:
    """Count what the record itself says: a decision's verdict, an outcome other than ``ok``."""
    if rec.get("t") == "decision":
        st["verdicts"][rec["verdict"]] = st["verdicts"].get(rec["verdict"], 0) + 1
    outcome = rec.get("outcome")
    if isinstance(outcome, str) and outcome != "ok":
        st["outcomes"][outcome] = st["outcomes"].get(outcome, 0) + 1


def state_machine(view: View, index: Any, run: str, template: Optional[Template] = None,
                  upto: Optional[int] = None, now_ns: Optional[int] = None, lang: str = "en") -> Dict[str, Any]:
    """State machine of *run*, by *template* when given and by the stages of the process
    diagram otherwise.

    Returns ``{"run", "snapshot", "by", "total", "at", "cursor", "states",
    "transitions", "start", "current", "age_secs", "alerts"}``. ``by`` is ``template`` or ``records``.
    ``total`` is the number of records of the run and ``at`` how many of them were read
    (``total`` unless *upto* is smaller); ``cursor`` marks the last one read (id,
    sequence number, time). A state has ``key``, ``visits`` (records in it), ``entries``
    (times the run came into it; ``visits - entries`` are stays), ``first`` and ``last``
    (marks of its first and latest record), ``recent`` (ids of its latest records, newest
    first), ``outside`` (true for a record type no stage of the template holds),
    ``verdicts`` (its decisions by verdict) and ``outcomes`` (its records by outcome,
    those with ``ok`` left out). With a
    template every stage is a state, also one
    without visits; without one only the visited stages are. A transition has ``from``,
    ``to``, ``n``, ``first`` and ``last`` (marks of the records that arrived), ``recent``
    (ids of the latest arriving records, newest first) and ``defined`` (``True`` or
    ``False`` with a template, ``None`` without). ``start`` and ``current`` are the keys
    of the first and the latest state, ``None`` while the run has no record in a state.
    ``age_secs`` is the time from the latest record read to *now_ns*, ``None`` without
    *now_ns*. ``alerts`` are the rules of the template's author with what they read
    (:func:`vrsi.templates.alerts.evaluate`) and ``text``, the rule's label in *lang*;
    empty without a template. A rule on quiet
    time is evaluated only with *now_ns* and never when looking back.
    """
    states: Dict[str, Dict[str, Any]] = {}
    if template is not None:
        for row in template.stages:
            states[row["stage"]] = _state(row["stage"], False)
    drawn = {(e["from"], e["to"]) for e in template.edges} if template is not None else set()
    moves: Dict[Tuple[str, str], Dict[str, Any]] = {}
    start: Optional[str] = None
    current: Optional[str] = None
    cursor: Optional[Dict[str, Any]] = None
    records = list(run_records(view, index, run, upto))
    for rec in records:
        cursor = _mark(rec)
        keys, outside = _states(rec, template)
        for key in keys:
            st = states.setdefault(key, _state(key, outside))
            _facts(st, rec)
            st["recent"] = [rec["id"]] + st["recent"][:RECENT - 1]
            st["visits"] += 1
            st["first"] = st["first"] or cursor
            st["last"] = cursor
            stay = key == current
            if not stay:
                st["entries"] += 1
            if current is None:
                start = key
            elif not stay or (key, key) in drawn:
                mv = moves.setdefault((current, key), {"from": current, "to": key, "n": 0,
                                                       "first": cursor, "last": None, "recent": []})
                mv["n"] += 1
                mv["last"] = cursor
                mv["recent"] = [rec["id"]] + mv["recent"][:RECENT - 1]
            current = key
    at = len(records)
    total = at if upto is None else sum(1 for _ in run_records(view, index, run))
    live = now_ns if upto is None or at == total else None  # looking back, "now" says nothing
    alerts = (evaluate_alerts(template, records, {pair: mv["n"] for pair, mv in moves.items()}, live)
              if template is not None else [])
    for rule in alerts:
        rule["text"] = template.label(rule["label"], lang)  # type: ignore[union-attr]  # alerts need a template
    for pair in sorted(drawn - set(moves)):  # arrows of the template that the log never showed
        moves[pair] = {"from": pair[0], "to": pair[1], "n": 0, "first": None, "last": None, "recent": []}
    for pair, mv in moves.items():
        mv["defined"] = (pair in drawn) if template is not None else None
    return {"run": run, "snapshot": view.snapshot, "by": "template" if template is not None else "records",
            "total": total, "at": at, "cursor": cursor, "states": list(states.values()),
            "transitions": list(moves.values()), "start": start, "current": current,
            "age_secs": (max(0.0, (live - parse_ts(cursor["ts"])) / 1e9)
                         if live is not None and cursor is not None else None),
            "alerts": alerts}
