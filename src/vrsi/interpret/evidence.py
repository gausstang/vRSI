"""Evidence levels E0-E4 for a claim "candidate is better than base on metric".

========  ==============================================================
Level     Condition (all lower levels must also hold)
========  ==============================================================
E0        The candidate has at least one evaluation (point estimate only).
E1        A paired comparison on a non-holdout split shows a positive mean gain.
          If several non-holdout splits have a paired comparison, the one with
          the most items decides (``dev`` wins a tie); a gain on a smaller split
          that the larger one does not confirm is reported as ``contradicted``.
E2        On the ``dev`` split the latest paired comparison is significant:
          one-sided p < alpha (exact sign test for binary results, paired
          t-test otherwise) and the (1 - alpha) two-sided CI lower bound > 0.
          With a multiplicity family, the adjusted p must be <= alpha.
          For a metric declared ``exact`` (deterministic score, dev items are
          the complete target) a positive gain is enough and E2 is the top level.
E3        At least two ``dev`` replicates with distinct seeds, each with a
          positive gain, and the merged statistics are significant as in E2.
E4        A paired comparison on the ``holdout`` split is significant, the run
          declared a ``holdout_budget``, the candidate is among the first
          ``holdout_budget`` artifacts (other than the base) ever evaluated on
          the holdout split, and metered ``holdout_gate`` reads stayed within
          the budget.
========  ==============================================================
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from ..core.facts import log_e_value, paired_splits
from ..core.stats import PairedStats
from ..core.view import EvalResult, View, paired
from ..i18n import tr as _

__all__ = ["Evidence", "evidence_for", "LEVELS"]

LEVELS = ["E0", "E1", "E2", "E3", "E4"]


class Evidence:
    def __init__(self, cand: str, base: Optional[str], metric: str) -> None:
        self.cand = cand
        self.base = base
        self.metric = metric
        self.level: Optional[str] = None
        self.effect: Optional[float] = None
        self.ci: Optional[List[Optional[float]]] = None
        self.p: Optional[float] = None
        self.n: int = 0
        self.log_e: Optional[float] = None
        self.p_adj: Optional[float] = None
        self.split: Optional[str] = None
        self.stats: Optional[PairedStats] = None
        self.contradicted = False  # a gain on a smaller split is contradicted by a larger one
        self.exact = False  # metric declared exact: E2 without a significance test
        self.reasons: List[str] = []  # why the next level is not reached

    def to_dict(self) -> Dict[str, Any]:
        return {"cand": self.cand, "base": self.base, "metric": self.metric,
                "level": self.level, "split": self.split, "effect": self.effect,
                "ci": self.ci, "p": self.p, "p_adj": self.p_adj, "n": self.n, "log_e": self.log_e,
                "contradicted": self.contradicted, "exact": self.exact, "reasons": self.reasons}

    def __repr__(self) -> str:
        eff = "n/a" if self.effect is None else "%+.4f" % self.effect
        return "Evidence(%s, effect=%s, p=%s, split=%s)" % (
            self.level, eff, "n/a" if self.p is None else "%.3g" % self.p, self.split)


def _finite(x: float) -> Optional[float]:
    return x if math.isfinite(x) else None


def _significant(ps: PairedStats, alpha: float) -> bool:
    if ps.n == 0 or ps.mean <= 0:
        return False
    if ps.p_greater() >= alpha:
        return False
    if not ps.binary:
        lo, _ = ps.ci(alpha)
        return lo > 0
    return True


def _fill(ev: Evidence, ps: PairedStats, split: str, alpha: float,
          pair: Optional[Tuple[EvalResult, EvalResult]] = None, lib: bool = False) -> None:
    ev.split = split
    ev.stats = ps
    ev.n = ps.n
    ev.effect = ps.mean
    lo, hi = ps.ci(alpha)
    ev.ci = [_finite(lo), _finite(hi)] if ps.n >= 2 else None
    ev.p = ps.p_greater()
    if pair is not None:
        ev.log_e = log_e_value(pair, lib)


def evidence_for(view: View, run: str, cand: str, base: Optional[str], metric: str,
                 alpha: float = 0.05, search: str = "search", dev: str = "dev",
                 holdout: str = "holdout", p_adj: Optional[float] = None) -> Evidence:
    """Compute the evidence level of *cand* versus *base* from a snapshot view.

    ``p_adj`` is the multiplicity-adjusted dev p-value of *cand* when it was tested
    together with other candidates (see :meth:`Recorder.decide`, ``family``). E2 then
    needs ``p_adj <= alpha`` instead of the single-test ``p < alpha``.
    """
    ev = Evidence(cand, base, metric)
    lib = view.lower_is_better(run, metric)
    if not view.evals_for(run, cand, metric=metric):
        ev.reasons.append(_("E0: no evaluation of the candidate on metric %r") % metric)
        return ev
    ev.level = "E0"
    if base is None:
        ev.reasons.append(_("E1: no baseline given, nothing to pair with"))
        return ev

    # E1: positive paired gain on a non-holdout split. When several splits have a paired
    # comparison, the one with the most items decides (dev wins a tie), so that a gain on
    # a small minibatch cannot stand against a loss on a larger set.
    found = paired_splits(view, run, cand, base, metric, search, dev, holdout)
    if not found:
        ev.reasons.append(_("E1: no paired comparison with a positive gain on a non-holdout split"))
        return ev
    sp, ps, pr = max(found, key=lambda f: f[1].n)
    _fill(ev, ps, sp, alpha, pr, lib)
    if not ps.mean > 0:
        small = [f for f in found if f[1].mean > 0]
        if small:
            ev.contradicted = True
            ev.reasons.append(_("E1: gain on %r (n=%d, effect %+.4g) is contradicted by %r "
                                "(n=%d, effect %+.4g)") % (small[0][0], small[0][1].n, small[0][1].mean,
                                                           sp, ps.n, ps.mean))
        else:
            ev.reasons.append(_("E1: no paired comparison with a positive gain on a non-holdout split"))
        return ev
    ev.level = "E1"

    # E2: dev significance
    dev_pairs = view.pair_evals(run, base, cand, dev, metric)
    if not dev_pairs:
        ev.reasons.append(_("E2: no paired evaluation on the %r split") % dev)
        return ev
    ps_dev = paired(dev_pairs[-1][0], dev_pairs[-1][1], lib)
    _fill(ev, ps_dev, dev, alpha, dev_pairs[-1], lib)
    if view.metric_info(run, metric).get("exact"):
        # Declared exact: the score is deterministic and the dev items are the complete
        # target, not a sample. A positive gain is then a measured fact; no test applies.
        ev.exact = True
        ev.p = None
        ev.ci = None
        if not ps_dev.mean > 0:
            ev.reasons.append(_("E2: no gain on the %r split (exact metric)") % dev)
            return ev
        ev.level = "E2"
        ev.reasons.append(_("E3: metric is declared exact (deterministic score on the complete "
                            "target); replicates and holdout do not apply"))
        return ev
    if p_adj is not None:
        ev.p_adj = p_adj
        if not (ps_dev.n > 0 and ps_dev.mean > 0 and p_adj <= alpha):
            ev.reasons.append(_("E2: dev gain not significant after multiplicity correction (p=%.3g, p_adj=%.3g, n=%d, alpha=%g)")
                              % (ps_dev.p_greater(), p_adj, ps_dev.n, alpha))
            return ev
    elif not _significant(ps_dev, alpha):
        ev.reasons.append(_("E2: dev gain not significant (p=%.3g, n=%d, alpha=%g)")
                          % (ps_dev.p_greater(), ps_dev.n, alpha))
        return ev
    ev.level = "E2"

    # E3: replicated with distinct seeds
    by_seed: Dict[int, PairedStats] = {}
    for b, c in dev_pairs:
        if c.seed is not None:
            by_seed[c.seed] = paired(b, c, lib)
    if len(by_seed) < 2:
        ev.reasons.append(_("E3: need >= 2 dev replicates with distinct seeds (have %d)") % len(by_seed))
        return ev
    if any(p.mean <= 0 for p in by_seed.values()):
        ev.reasons.append(_("E3: a seed replicate shows no gain"))
        return ev
    merged = PairedStats(binary=all(p.binary for p in by_seed.values()))
    for p in by_seed.values():
        merged = merged.merge(p)
    if not _significant(merged, alpha):
        ev.reasons.append(_("E3: merged replicates not significant"))
        return ev
    log_e = ev.log_e
    _fill(ev, merged, dev, alpha)
    ev.log_e = log_e  # replicates may share items, so e-values are not multiplied
    ev.level = "E3"

    # E4: holdout, metered
    budget = view.runs.get(run, {}).get("holdout_budget")
    if budget is None:
        ev.reasons.append(_("E4: run declares no holdout_budget, holdout use is not metered"))
        return ev
    used = view.holdout_reads(run)
    if used > budget:
        ev.reasons.append(_("E4: holdout budget exhausted (%d gate reads > budget %d)") % (used, budget))
        return ev
    rank = view.holdout_rank(run, cand, exclude=base, split=holdout)
    if rank is not None and rank > budget:
        ev.reasons.append(_("E4: candidate was the %d-th artifact evaluated on holdout, beyond budget %d "
                            "(adaptive reuse of the holdout)") % (rank, budget))
        return ev
    ho = view.pair_evals(run, base, cand, holdout, metric)
    if not ho:
        ev.reasons.append(_("E4: no paired evaluation on the %r split") % holdout)
        return ev
    ps_ho = paired(ho[-1][0], ho[-1][1], lib)
    if not _significant(ps_ho, alpha):
        ev.reasons.append(_("E4: holdout gain not significant (p=%.3g)") % ps_ho.p_greater())
        return ev
    ev.level = "E4"
    return ev
