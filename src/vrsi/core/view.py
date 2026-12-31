"""In-memory materialised view of a store at a snapshot (read-only)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .bitset import Bitset, discordant
from .stats import PairedStats

__all__ = ["View", "EvalResult"]


class EvalResult:
    """Decoded per-item results of one ``eval`` record."""

    __slots__ = ("rec", "n", "k", "kind", "bits", "values", "mask", "_present")

    def __init__(self, rec: Dict[str, Any]) -> None:
        self.rec = rec
        self.n: int = rec["n"]
        self.k: int = rec.get("k", 1)
        self.bits: Optional[Bitset] = None
        self.values: Optional[List[float]] = None
        if "bits" in rec:
            self.kind = "binary"
            self.bits = Bitset.decode(rec["bits"], self.n)
        elif "counts" in rec:
            self.kind = "counts"
            self.values = [c / self.k for c in rec["counts"]]
        else:
            self.kind = "scores"
            self.values = [float(s) for s in rec["scores"]]
        self.mask: Optional[Bitset] = Bitset.decode(rec["mask"], self.n) if "mask" in rec else None
        self._present: Bitset = self.mask if self.mask is not None else Bitset(self.n, (1 << self.n) - 1)

    @property
    def id(self) -> str:
        return str(self.rec["id"])

    @property
    def seed(self) -> Optional[int]:
        return self.rec.get("seed")

    def present(self) -> Bitset:
        """Items that have a result (all of them unless the record carries a mask)."""
        return self._present

    def solved(self) -> Bitset:
        """Items counted as solved (binary: bit set; counts/scores: value >= 0.5)."""
        if self.bits is not None:
            return self.bits & self._present
        assert self.values is not None
        return Bitset.from_bools(v >= 0.5 and p for v, p in zip(self.values, self._present.to_bools()))

    def as_floats(self) -> List[float]:
        """One number per item (binary results as 1.0 / 0.0)."""
        if self.bits is not None:
            return [1.0 if b else 0.0 for b in self.bits.to_bools()]
        assert self.values is not None
        return self.values


def paired(base: EvalResult, cand: EvalResult, lower_is_better: bool = False) -> PairedStats:
    """Paired statistics of ``cand - base`` on items both evaluated.

    For lower-is-better metrics the difference is negated so that a positive
    mean always means "candidate is better".
    """
    if base.n != cand.n or base.rec["index"] != cand.rec["index"]:
        raise ValueError("evaluations use different item indexes; they cannot be paired")
    both = base.present() & cand.present()
    if base.bits is not None and cand.bits is not None:
        n, n10, n01 = discordant(base.bits, cand.bits, both)
        if lower_is_better:
            n10, n01 = n01, n10
        return PairedStats.from_binary(n, n10, n01)
    idx = both.indices()
    bv, cv = base.as_floats(), cand.as_floats()
    b = [bv[i] for i in idx]
    c = [cv[i] for i in idx]
    if lower_is_better:
        b, c = c, b
    return PairedStats.from_scores(b, c)


class View:
    def __init__(self) -> None:
        self.snapshot = 0
        self._cursor: Tuple[int, int] = (0, 0)  # where update() stopped reading the log
        self.runs: Dict[str, Dict[str, Any]] = {}
        self.indexes: Dict[str, Dict[str, Any]] = {}
        self.artifacts: Dict[Tuple[str, str], Dict[str, Any]] = {}  # (run, hash)
        self.children: Dict[Tuple[str, str], List[str]] = {}
        self.evals: Dict[Tuple[str, str], List[EvalResult]] = {}  # (run, artifact); scored evaluations only
        self.failed: Dict[str, List[Dict[str, Any]]] = {}  # run -> evaluations that failed before a score
        self.decisions: Dict[str, List[Dict[str, Any]]] = {}  # run -> decisions
        self.stats: Dict[str, Dict[str, Any]] = {}
        self.reads: Dict[str, List[Dict[str, Any]]] = {}
        self.model_calls: Dict[str, List[Dict[str, Any]]] = {}
        self.trains: Dict[str, List[Dict[str, Any]]] = {}  # run -> train records
        self.train_logs: Dict[str, List[Dict[str, Any]]] = {}  # train id -> its train_log records
        self.train_ends: Dict[str, Dict[str, Any]] = {}  # train id -> its first train_end record
        self.run_ends: Dict[str, Dict[str, Any]] = {}  # run -> its last run_end record (a resumed run ends again)
        self.train_outputs: Dict[str, List[str]] = {}  # train id -> artifacts it produced
        self.tool_calls: Dict[str, List[Dict[str, Any]]] = {}
        self.adapters: Dict[str, List[Dict[str, Any]]] = {}  # run -> adapter declarations
        self.templates: Dict[str, List[Dict[str, Any]]] = {}  # run -> template declarations, oldest first
        self.order: Dict[str, List[str]] = {}  # run -> artifact hashes in arrival order
        self.counts: Dict[str, int] = {}

    @classmethod
    def load(cls, store: Any, until: Optional[int] = None, run: Optional[str] = None) -> "View":
        v = cls()
        v.update(store, until=until, run=run)
        return v

    def update(self, store: Any, until: Optional[int] = None, run: Optional[str] = None) -> None:
        """Add the records appended to *store* since the last update (``seq < until``).

        Only the new part of the log is read. A record that is readable JSON but
        lacks what its type needs raises :class:`~vrsi.core.store.StoreError`.
        """
        from .store import StoreError
        seen = self.snapshot
        for cursor, rec in store.read_from(self._cursor):
            if rec is None:  # crypto-shredded line
                self._cursor = cursor
                continue
            seq = rec.get("seq", -1)
            if until is not None and seq >= until:
                break
            self._cursor = cursor
            seen = max(seen, seq + 1)
            if seq < self.snapshot or (run is not None and rec.get("run") != run):
                continue
            try:
                self.add(rec)
            except (KeyError, TypeError, ValueError) as exc:
                raise StoreError("record seq %s is damaged (%s: %s); run `vrsi verify`"
                                 % (seq, type(exc).__name__, exc)) from None
        self.snapshot = until if until is not None else max(self.snapshot, seen)

    def add(self, rec: Dict[str, Any]) -> None:
        t = rec["t"]
        self.counts[t] = self.counts.get(t, 0) + 1
        run = rec.get("run", "")
        self.snapshot = max(self.snapshot, rec["seq"] + 1)
        if t == "run":
            self.runs.setdefault(run, rec)
        elif t == "item_index":
            self.indexes[rec["id"]] = rec
        elif t == "artifact":
            key = (run, rec["hash"])
            if key not in self.artifacts:
                self.artifacts[key] = rec
                self.order.setdefault(run, []).append(rec["hash"])
                for p in rec["parents"]:
                    self.children.setdefault((run, p), []).append(rec["hash"])
                if "train" in rec:
                    self.train_outputs.setdefault(rec["train"], []).append(rec["hash"])
        elif t == "eval":
            if rec.get("outcome", "ok") == "ok":
                self.evals.setdefault((run, rec["artifact"]), []).append(EvalResult(rec))
            else:  # failed before a score: kept apart, so every view of scores sees only scored evaluations
                self.failed.setdefault(run, []).append(rec)
        elif t == "decision":
            self.decisions.setdefault(run, []).append(rec)
        elif t == "stats":
            self.stats[rec["id"]] = rec
        elif t == "read":
            self.reads.setdefault(run, []).append(rec)
        elif t == "model_call":
            self.model_calls.setdefault(run, []).append(rec)
        elif t == "train":
            self.trains.setdefault(run, []).append(rec)
        elif t == "train_log":
            self.train_logs.setdefault(rec["train"], []).append(rec)
        elif t == "train_end":
            self.train_ends.setdefault(rec["train"], rec)
        elif t == "run_end":
            self.run_ends[run] = rec
        elif t == "tool_call":
            self.tool_calls.setdefault(run, []).append(rec)
        elif t == "adapter":
            self.adapters.setdefault(run, []).append(rec)
        elif t == "template":
            self.templates.setdefault(run, []).append(rec)

    # -- queries ---------------------------------------------------------------
    def metric_info(self, run: str, metric: str) -> Dict[str, Any]:
        r = self.runs.get(run, {})
        for m in r.get("metrics", []):
            if m["name"] == metric:
                return dict(m)
        return {"name": metric, "lower_is_better": False, "score_type": "binary"}

    def lower_is_better(self, run: str, metric: str) -> bool:
        return bool(self.metric_info(run, metric).get("lower_is_better", False))

    def evals_for(self, run: str, artifact: str, split: Optional[str] = None,
                  metric: Optional[str] = None, index: Optional[str] = None) -> List[EvalResult]:
        out = []
        for e in self.evals.get((run, artifact), []):
            if split is not None and e.rec["split"] != split:
                continue
            if metric is not None and e.rec["metric"] != metric:
                continue
            if index is not None and e.rec["index"] != index:
                continue
            out.append(e)
        return out

    def latest_eval(self, run: str, artifact: str, split: str, metric: str,
                    index: Optional[str] = None) -> Optional[EvalResult]:
        evs = self.evals_for(run, artifact, split, metric, index)
        return evs[-1] if evs else None

    def pair_evals(self, run: str, base: str, cand: str, split: str,
                   metric: str) -> List[Tuple[EvalResult, EvalResult]]:
        """One (base, cand) pair per candidate replicate on a shared item index.

        A candidate eval is paired with the base eval that has the same seed if
        one exists, otherwise with the latest base eval on the same index.
        """
        pairs = []
        for ce in self.evals_for(run, cand, split, metric):
            bes = self.evals_for(run, base, split, metric, ce.rec["index"])
            if not bes:
                continue
            same = [b for b in bes if b.seed is not None and b.seed == ce.seed]
            pairs.append(((same or bes)[-1], ce))
        return pairs

    def ancestors(self, run: str, h: str, max_depth: int = 10000) -> List[str]:
        out: List[str] = []
        seen = {h}
        frontier = [h]
        depth = 0
        while frontier and depth < max_depth:
            nxt = []
            for x in frontier:
                a = self.artifacts.get((run, x))
                if not a:
                    continue
                for p in a["parents"]:
                    if p not in seen:
                        seen.add(p)
                        out.append(p)
                        nxt.append(p)
            frontier = nxt
            depth += 1
        return out

    def accepted(self, run: str) -> List[str]:
        return [d["artifact"] for d in self.decisions.get(run, []) if d["verdict"] == "accept"]

    def holdout_reads(self, run: str) -> int:
        return sum(1 for r in self.reads.get(run, [])
                   if r["query"] == "holdout_gate" and r["outcome"] == "ok")

    def holdout_rank(self, run: str, cand: str, exclude: Optional[str] = None,
                     split: str = "holdout") -> Optional[int]:
        """1-based order in which *cand* was first evaluated on *split*."""
        first: Dict[str, int] = {}
        for (r, h), evs in self.evals.items():
            if r != run or h == exclude:
                continue
            seqs = [e.rec["seq"] for e in evs if e.rec["split"] == split]
            if seqs:
                first[h] = min(seqs)
        if cand not in first:
            return None
        return 1 + sum(1 for h, s in first.items() if s < first[cand])
