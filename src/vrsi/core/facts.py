"""Recorded facts about a candidate versus a base, one block per split.

Everything here is a plain restatement of the ``eval`` records in the store:
how many items both artifacts were evaluated on, their scores, how many items
the candidate gained and lost, and the p-value of the standard paired test.
Every split that has a paired evaluation is reported, side by side, and no
split is ranked above another. Nothing is graded: evidence levels (see
:mod:`vrsi.interpret.evidence`) are vRSI's interpretation of these facts and are
computed separately, only on request.

:func:`decision_comparison` names the one paired comparison whose numbers are
written to the ``stats`` record of a decision.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .stats import BettingEProcess, PairedStats
from .view import EvalResult, View, paired

__all__ = ["split_facts", "facts_for", "paired_splits", "decision_comparison", "log_e_value", "INTERPRETATION_NOTE"]

#: One split with a paired comparison: its name, the statistics and the (base, candidate) evaluations.
Comparison = Tuple[str, PairedStats, Tuple[EvalResult, EvalResult]]

#: English wording that accompanies every evidence level vRSI shows or prints.
INTERPRETATION_NOTE = ("vRSI's interpretation: derived from the recorded facts by fixed rules "
                       "(E0-E4); not part of the recorded data")


def _mean(e: EvalResult) -> Optional[float]:
    """The recorded mean, or ``None`` when no item was evaluated (the stored 0 is a placeholder)."""
    m = e.rec.get("mean")
    if not isinstance(m, (int, float)) or e.present().count() == 0:
        return None
    return float(m)


def split_facts(view: View, run: str, cand: str, base: str, split: str, metric: str,
                alpha: float = 0.05) -> Optional[Dict[str, Any]]:
    """Facts of the latest paired comparison of *cand* and *base* on one split.

    ``gained`` / ``lost`` count items where the candidate is better / worse than
    the base (for binary results: solved by one and not by the other). ``p`` is
    the one-sided p-value of that single comparison (exact sign test for binary
    results, paired t-test otherwise); it is not adjusted for the number of
    candidates tried or for selection on this split.

    ``evaluators`` are the ``evaluator`` fields of the base and the candidate
    evaluation, and ``evaluator_differs`` says whether they differ. That is shown
    as a warning wherever the comparison is shown; the numbers stay as computed.
    """
    pairs = view.pair_evals(run, base, cand, split, metric)
    if not pairs:
        return None
    b, c = pairs[-1]
    ps = paired(b, c, view.lower_is_better(run, metric))
    out: Dict[str, Any] = {"split": split, "n": ps.n, "base_mean": _mean(b), "cand_mean": _mean(c),
                           "effect": ps.mean if ps.n else None, "gained": ps.n01, "lost": ps.n10,
                           "p": ps.p_greater() if ps.n else None, "pairs": len(pairs),
                           # the two eval records these numbers are computed from, and their origin
                           "evals": [b.id, c.id],
                           "src": sorted({b.rec.get("src", "obs"), c.rec.get("src", "obs")}),
                           "evaluators": [b.rec["evaluator"], c.rec["evaluator"]],
                           "evaluator_differs": b.rec["evaluator"] != c.rec["evaluator"]}
    if ps.n >= 2:
        lo, hi = ps.ci(alpha)
        out["ci"] = [lo if math.isfinite(lo) else None, hi if math.isfinite(hi) else None]
    return out


def facts_for(view: View, run: str, cand: str, base: str, metric: str,
              alpha: float = 0.05) -> Dict[str, Any]:
    """Per-split facts for *cand* versus *base*, every split that has a pair."""
    splits = sorted({e.rec["split"] for e in view.evals_for(run, cand, metric=metric)})
    rows: List[Dict[str, Any]] = []
    for sp in splits:
        f = split_facts(view, run, cand, base, sp, metric, alpha)
        if f is not None:
            rows.append(f)
    return {"cand": cand, "base": base, "metric": metric, "alpha": alpha, "splits": rows}


def paired_splits(view: View, run: str, cand: str, base: str, metric: str, search: str = "search",
                  dev: str = "dev", holdout: str = "holdout") -> List[Comparison]:
    """The latest paired comparison of *cand* and *base* on every split except the held-out
    one: ``dev`` first, then ``search``, then the others by name."""
    splits = [dev, search] + sorted({e.rec["split"] for e in view.evals_for(run, cand, metric=metric)}
                                     - {search, dev, holdout})
    lib = view.lower_is_better(run, metric)
    found: List[Comparison] = []
    for sp in splits:
        pairs = view.pair_evals(run, base, cand, sp, metric)
        if pairs:
            found.append((sp, paired(pairs[-1][0], pairs[-1][1], lib), pairs[-1]))
    return found


def decision_comparison(view: View, run: str, cand: str, base: str, metric: str) -> Optional[Comparison]:
    """The paired comparison that the ``stats`` record of a decision describes, or ``None``
    when the two artifacts share no evaluation outside the held-out split.

    It is the split with the most compared items (``dev`` wins a tie). When that split
    shows a gain and a ``dev`` comparison exists, the ``dev`` comparison is the one.
    """
    found = paired_splits(view, run, cand, base, metric)
    if not found:
        return None
    largest = max(found, key=lambda f: f[1].n)
    if largest[1].mean > 0 and found[0][0] == "dev":
        return found[0]
    return largest


def log_e_value(pair: Tuple[EvalResult, EvalResult], lower_is_better: bool) -> Optional[float]:
    """log e-value of the betting e-process over the items on which the two evaluations
    differ, in index order; ``None`` when the results are not per-item bits."""
    b, c = pair
    if b.bits is None or c.bits is None:
        return None
    both = b.present() & c.present()
    cand_bits = c.bits.to_bools()
    ep = BettingEProcess(0.5)
    discordant_items = (b.bits.and_not(c.bits) | c.bits.and_not(b.bits)) & both
    for i in discordant_items.indices():
        win = cand_bits[i] if not lower_is_better else not cand_bits[i]
        ep.update(1.0 if win else 0.0)
    return ep.log_wealth
