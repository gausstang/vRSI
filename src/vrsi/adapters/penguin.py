"""A PenguinHarness ``scoreboard.yaml`` as ``artifact`` and ``eval`` records.

PenguinHarness keeps one ``scoreboard.yaml`` per Benchmark. Its evaluation Skills
append one entry per evaluation of an Agent State version: the version, the model
it ran on, and per Case the score of every Run (0 to 100) next to averages that the
model wrote. PenguinHarness shows those averages as written; its reader says that
nothing recomputes them.

What is written, all marked as imported:

* One ``artifact`` of kind ``other`` per Agent State version. The scoreboard holds
  no content of a version, so the artifact id is the hash of a name (agent id and
  version), and the label says so. The parent is the different version evaluated
  last before the version's first evaluation; the file does not state it, so
  ``parents`` is marked as inferred.
* One item index per distinct list of Case ids.
* Per evaluation, one ``eval`` per Run position: the score of that Run for every
  Case that has one. ``seed`` holds the Run's position in the Case's list (1, 2,
  ...), so the Runs of an evaluation are its replicates. ``evaluator`` holds the
  model the version ran on, as ``penguinharness <provider>/<model_id>@<thinking>``.

No average of the file is stored: every mean in the store is computed from the Run
scores. :func:`read_scoreboard` counts the averages of the file that differ from
the average of the numbers they stand for by more than the rounding PenguinHarness
prescribes (two decimals).

No ``decision`` is written. The file holds evaluations, not decisions: whether a
version was accepted is not in it, and a candidate that was rejected is not in it
either.

Not read: cost, duration, session ids, summaries and the time of an evaluation.
An entry that PenguinHarness's own reader drops as out of shape is skipped here by
the same rules, and so is an entry that lists a Case twice.

Nothing here imports or runs PenguinHarness. Written against the scoreboard format
of ``@penguinharness/rsi-workbench`` 0.2.0. Reading YAML needs the optional PyYAML.
"""

from __future__ import annotations

import datetime
import math
from typing import Any, Dict, List, Optional

__all__ = ["read_scoreboard", "record_scoreboard", "ADAPTER_NAME", "OBSERVES", "METRIC", "METRICS"]

#: Name and reach this importer declares in the ``adapter`` record.
ADAPTER_NAME = "penguinharness-scoreboard"
OBSERVES = ("artifact", "eval")
METRIC = "score"
#: Every Run and Case score of a scoreboard is on the fixed scale 0..100.
METRICS = [{"name": METRIC, "lower_is_better": False, "score_type": "continuous", "min": 0, "max": 100}]
#: PenguinHarness rounds a score average to two decimals; a larger gap is not rounding.
_ROUNDING = 0.005 + 1e-9


def _number(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


def _score(v: Any) -> Optional[float]:
    n = _number(v)
    return n if n is not None and 0 <= n <= 100 else None


def _cost_ok(v: Any) -> bool:
    n = _number(v)
    return v is None or (n is not None and n >= 0)


def _whole(v: Any) -> bool:
    """A whole number from 0, as a duration in ms and a build number are."""
    n = _number(v)
    return n is not None and n >= 0 and n == int(n)


def _text(v: Any) -> Optional[str]:
    return v if isinstance(v, str) and v != "" else None


def _version(v: Any) -> Optional[str]:
    """A build number from 1, or a label; both as the text PenguinHarness shows."""
    if _whole(v):
        return str(int(v)) if v >= 1 else None
    return _text(v)


def _case(v: Any) -> Optional[Dict[str, Any]]:
    """One Case with the scores of its Runs, or ``None`` where PenguinHarness's reader drops it."""
    if not isinstance(v, dict):
        return None
    runs = v.get("runs")
    name, stored = _text(v.get("case")), _score(v.get("score"))
    if (name is None or stored is None or not _cost_ok(v.get("cost")) or not _whole(v.get("duration_ms"))
            or "max_score" in v or not isinstance(runs, list) or not runs):
        return None
    scores = []
    for r in runs:
        r = r if isinstance(r, dict) else {}
        s = _score(r.get("score"))
        if (s is None or not _cost_ok(r.get("cost")) or not _whole(r.get("duration_ms"))
                or _text(r.get("session_id")) is None):
            return None
        scores.append(s)
    return {"case": name, "stored": stored, "runs": scores}


def _evaluation(v: Any) -> Optional[Dict[str, Any]]:
    """One evaluation, or ``None`` where PenguinHarness's reader drops it as out of shape."""
    if not isinstance(v, dict):
        return None
    time = v.get("time")
    stored, version = _score(v.get("score")), _version(v.get("version"))
    setting = [_text(v.get(k)) for k in ("provider", "model_id", "thinking_level")]
    cases = v.get("cases")
    if (not (isinstance(time, (datetime.datetime, datetime.date)) or _text(time)) or stored is None
            or version is None or None in setting or not _cost_ok(v.get("cost"))
            or not _whole(v.get("duration_ms")) or not isinstance(cases, list) or not cases):
        return None
    parsed = [_case(c) for c in cases]
    if None in parsed or len({c["case"] for c in parsed if c}) != len(parsed):
        return None  # a Case listed twice has no single place in an item index
    agent = v.get("agent_id")
    return {"agent": agent.strip() if isinstance(agent, str) and agent.strip() else None,
            "version": version, "model": "%s/%s@%s" % tuple(setting), "stored": stored, "cases": parsed}


def _load(path: str) -> Any:
    try:
        import yaml
    except ImportError:
        raise RuntimeError("reading a scoreboard needs PyYAML: pip install 'vrsi[yaml]'") from None
    with open(path, encoding="utf-8") as f:
        text = f.read()
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ValueError("%s is not YAML: %s" % (path, str(e).splitlines()[0])) from None


def _choice(what: str, option: str, found: List[str], asked: Optional[str]) -> str:
    """The one value to import: the one asked for, or the only one the file holds."""
    if asked is not None:
        if asked not in found:
            raise ValueError("%s %r is not in the scoreboard; it holds: %s" % (what, asked, ", ".join(found)))
        return asked
    if len(found) > 1:
        raise ValueError("the scoreboard holds several %ss; choose one with %s: %s" % (what, option, ", ".join(found)))
    return found[0]


def read_scoreboard(path: str, *, agent: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
    """Read a ``scoreboard.yaml``. Nothing is written.

    One store run takes the evaluations of one agent on one model setting
    (``provider/model_id@thinking_level``), because scores of different agents or
    models are not measurements of the same thing. *agent* and *model* choose
    where the file holds several; an entry without ``agent_id`` is named ``-``.

    Returns ``evaluations`` (in file order, each with ``agent``, ``version``,
    ``model`` and ``cases``), ``skipped`` (entries out of shape), ``other`` (well
    formed entries of another agent or model) and ``differ``: how many stored
    averages are not the average of the numbers they stand for, per level
    (``cases``: a Case's score against its Runs; ``evaluations``: an evaluation's
    score against its Case scores as stored).
    """
    doc = _load(path)
    entries = doc.get("evaluations") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        raise ValueError("%s has no list named evaluations" % path)
    parsed = [_evaluation(e) for e in entries]
    good = [e for e in parsed if e is not None]
    if not good:
        raise ValueError("%s holds no usable evaluation (%d entries)" % (path, len(entries)))
    agents = sorted({e["agent"] or "-" for e in good})
    agent = _choice("agent", "--agent", agents, agent)
    mine = [e for e in good if (e["agent"] or "-") == agent]
    model = _choice("model setting", "--model", sorted({e["model"] for e in mine}), model)
    mine = [e for e in mine if e["model"] == model]
    differ = {"cases": 0, "evaluations": 0}
    for e in mine:
        for c in e["cases"]:
            differ["cases"] += abs(c["stored"] - sum(c["runs"]) / len(c["runs"])) > _ROUNDING
        of_cases = sum(c["stored"] for c in e["cases"]) / len(e["cases"])
        differ["evaluations"] += abs(e["stored"] - of_cases) > _ROUNDING
    return {"evaluations": mine, "agent": agent, "model": model, "skipped": len(parsed) - len(good),
            "other": len(good) - len(mine), "differ": differ}


def record_scoreboard(rec: Any, got: Dict[str, Any], *, split: str = "dev") -> Dict[str, Any]:
    """Write what :func:`read_scoreboard` returned into the store of recorder *rec*.

    The run of *rec* must declare :data:`METRICS`. Returns the counts written.
    """
    rec.declare_adapter(ADAPTER_NAME, via="files", observes=OBSERVES)
    out = {"evaluations": len(got["evaluations"]), "artifacts": 0, "evals": 0, "runs": 0}
    seen: Dict[str, str] = {}
    last: Optional[str] = None  # the version evaluated last, whatever version comes next
    for e in got["evaluations"]:
        version = e["version"]
        if version not in seen:
            name = "penguinharness/%s/version %s" % (got["agent"], version)
            parents = [last] if last is not None else []
            seen[version] = rec.artifact(
                name, kind="other", parents=parents, src="imp", inferred=["parents"] if parents else [],
                label=("%s version %s (hash of this name; the scoreboard holds no content)"
                       % (got["agent"], version))[:200])
            out["artifacts"] += 1
        art = last = seen[version]
        index = rec.item_index(split, [c["case"] for c in e["cases"]], public=True, src="imp")
        for position in range(max(len(c["runs"]) for c in e["cases"])):
            scores = {c["case"]: c["runs"][position] for c in e["cases"] if position < len(c["runs"])}
            rec.eval(art, index, scores, metric=METRIC, evaluator="penguinharness " + e["model"],
                     seed=position + 1, src="imp")
            out["evals"] += 1
            out["runs"] += len(scores)
    return out
