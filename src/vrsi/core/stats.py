"""Mergeable statistics, paired tests, pass@k and e-processes (stdlib only).

Every summary here is a *commutative monoid*: merging two summaries is
component-wise addition, so results do not depend on order and can be computed
with ``GROUP BY ... SUM()`` in SQL or Spark. The one exception is the
e-process wealth, which is sequential (see :class:`BettingEProcess`).
"""

from __future__ import annotations

import functools
import math
from typing import Dict, Iterable, Optional, Sequence, Tuple

__all__ = [
    "PairedStats",
    "binom_tail_ge",
    "sign_test",
    "mcnemar_exact",
    "wilson_interval",
    "pass_at_k",
    "t_ppf",
    "t_sf",
    "BettingEProcess",
]


class PairedStats:
    """Sufficient statistics of paired differences ``d_i = cand_i - base_i``.

    Fields map one-to-one to the ``stats`` record: ``n``, ``sum_d``,
    ``sum_d2``, and for binary metrics ``n10`` (base right, candidate wrong)
    and ``n01`` (candidate right, base wrong).
    """

    __slots__ = ("n", "sum_d", "sum_d2", "n10", "n01", "binary")

    def __init__(self, n: int = 0, sum_d: float = 0.0, sum_d2: float = 0.0,
                 n10: int = 0, n01: int = 0, binary: bool = False) -> None:
        if n < 0 or n10 < 0 or n01 < 0 or n10 + n01 > n:
            raise ValueError("invalid counts")
        if sum_d2 < 0:
            raise ValueError("sum_d2 must be >= 0")
        self.n = n
        self.sum_d = float(sum_d)
        self.sum_d2 = float(sum_d2)
        self.n10 = n10
        self.n01 = n01
        self.binary = binary

    @classmethod
    def from_binary(cls, n: int, n10: int, n01: int) -> "PairedStats":
        d = n01 - n10
        return cls(n, float(d), float(n10 + n01), n10, n01, binary=True)

    @classmethod
    def from_scores(cls, base: Sequence[float], cand: Sequence[float]) -> "PairedStats":
        if len(base) != len(cand):
            raise ValueError("paired score lists differ in length")
        ds = [float(c) - float(b) for b, c in zip(base, cand)]
        for v in ds:
            if not math.isfinite(v):
                raise ValueError("non-finite score")
        return cls(len(ds), math.fsum(ds), math.fsum(v * v for v in ds),
                   sum(1 for v in ds if v < 0), sum(1 for v in ds if v > 0))

    def merge(self, other: "PairedStats") -> "PairedStats":
        return PairedStats(self.n + other.n, self.sum_d + other.sum_d,
                           self.sum_d2 + other.sum_d2, self.n10 + other.n10,
                           self.n01 + other.n01, self.binary and other.binary)

    __add__ = merge

    @property
    def mean(self) -> float:
        return self.sum_d / self.n if self.n else 0.0

    @property
    def variance(self) -> float:
        """Unbiased sample variance of d (0 when n < 2)."""
        if self.n < 2:
            return 0.0
        ss = self.sum_d2 - self.sum_d * self.sum_d / self.n
        return max(ss, 0.0) / (self.n - 1)

    @property
    def stderr(self) -> float:
        return math.sqrt(self.variance / self.n) if self.n >= 2 else float("inf")

    def ci(self, alpha: float = 0.05) -> Tuple[float, float]:
        """Two-sided (1-alpha) Student-t interval for the mean difference."""
        if self.n < 2:
            return (-math.inf, math.inf)
        se = self.stderr
        if se == 0.0:
            return (self.mean, self.mean)
        q = t_ppf(1 - alpha / 2, self.n - 1)
        return (self.mean - q * se, self.mean + q * se)

    def p_greater(self) -> float:
        """One-sided p-value for H0: mean difference <= 0.

        Binary metrics use the exact sign (McNemar) test on discordant pairs;
        continuous metrics use the paired t-test.
        """
        if self.binary:
            return sign_test(self.n10, self.n01)
        if self.n < 2:
            return 1.0
        se = self.stderr
        if se == 0.0:
            return 0.0 if self.mean > 0 else 1.0
        return t_sf(self.mean / se, self.n - 1)

    def to_dict(self) -> Dict[str, object]:
        return {"n": self.n, "sum_d": self.sum_d, "sum_d2": self.sum_d2,
                "n10": self.n10, "n01": self.n01}

    def __repr__(self) -> str:
        return ("PairedStats(n=%d, mean=%.6g, n10=%d, n01=%d)"
                % (self.n, self.mean, self.n10, self.n01))


# ---------------------------------------------------------------- binomial

def _log_comb(n: int, k: int) -> float:
    return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)


#: Largest n for which the p = 0.5 tail is summed exactly with integers.
EXACT_BINOM_MAX_N = 5000


def binom_tail_ge(k: int, n: int, p: float = 0.5) -> float:
    """P(X >= k) for X ~ Binomial(n, p).

    For ``p = 0.5`` and ``n <= EXACT_BINOM_MAX_N`` the tail is an exact integer
    sum divided once (correctly rounded); otherwise it is summed in floating
    point from logarithms (relative error about 1e-11).
    """
    if not 0.0 <= p <= 1.0:
        raise ValueError("p must be in [0, 1]")
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    if p in (0.0, 1.0):  # k >= 1 successes are impossible / certain
        return p
    if n <= EXACT_BINOM_MAX_N and p == 0.5:
        # C(n, i+1) = C(n, i) * (n - i) / (i + 1): each term from the one before, exactly
        term = math.comb(n, k)
        total = term
        for i in range(k, n):
            term = term * (n - i) // (i + 1)
            total += term
        return min(1.0, total / (1 << n))  # int / int true division is correctly rounded
    lp, lq = math.log(p), math.log1p(-p)
    terms = [_log_comb(n, i) + i * lp + (n - i) * lq for i in range(k, n + 1)]
    m = max(terms)
    return min(1.0, math.exp(m) * math.fsum(math.exp(t - m) for t in terms))


def sign_test(n10: int, n01: int) -> float:
    """One-sided exact p-value that the candidate wins more discordant pairs."""
    m = n10 + n01
    if m == 0:
        return 1.0
    return binom_tail_ge(n01, m, 0.5)


def mcnemar_exact(n10: int, n01: int) -> float:
    """Two-sided exact McNemar p-value."""
    m = n10 + n01
    if m == 0:
        return 1.0
    k = max(n10, n01)
    return min(1.0, 2.0 * binom_tail_ge(k, m, 0.5))


def wilson_interval(successes: int, n: int, alpha: float = 0.05) -> Tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    if not 0 <= successes <= n:
        raise ValueError("successes out of range")
    z = _norm_ppf(1 - alpha / 2)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased pass@k estimator (Chen et al. 2021): 1 - C(n-c,k)/C(n,k)."""
    if not (0 <= c <= n) or k < 1 or k > n:
        raise ValueError("need 0 <= c <= n and 1 <= k <= n")
    if n - c < k:
        return 1.0
    prod = 1.0
    for i in range(n - c + 1, n + 1):
        prod *= 1.0 - k / i
    return 1.0 - prod


# ------------------------------------------------------- t distribution

def _norm_ppf(p: float) -> float:
    from statistics import NormalDist  # 3.8+
    return NormalDist().inv_cdf(p)


def _betacf(a: float, b: float, x: float) -> float:
    # Continued fraction for the incomplete beta function (Lentz's method).
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbt = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
           + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return math.exp(lbt) * _betacf(a, b, x) / a
    return 1.0 - math.exp(lbt) * _betacf(b, a, 1.0 - x) / b


def t_sf(t: float, df: float) -> float:
    """Survival function P(T > t) of Student's t with *df* degrees of freedom."""
    if df <= 0:
        raise ValueError("df must be > 0")
    x = df / (df + t * t)
    tail = 0.5 * _betainc(df / 2.0, 0.5, x)
    return tail if t > 0 else 1.0 - tail


@functools.lru_cache(maxsize=4096)
def t_ppf(p: float, df: float) -> float:
    """Quantile of Student's t by bisection on :func:`t_sf` (interval narrowed to 1e-12 relative).

    Results are cached: a run asks for the same ``(p, df)`` once per decision,
    and the bisection costs about forty evaluations of the incomplete beta.
    """
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_ppf(1.0 - p, df)
    lo, hi = 0.0, 1.0
    while t_sf(hi, df) > 1.0 - p:
        hi *= 2.0
        if hi > 1e12:
            return math.inf
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if t_sf(mid, df) > 1.0 - p:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12 * max(1.0, hi):
            break
    return (lo + hi) / 2.0


# ------------------------------------------------------------- e-process

class BettingEProcess:
    """Anytime-valid test of H0: mean(x) <= m0 for x in [0, 1].

    Wealth ``W_t = prod (1 + lambda_t (x_t - m0))`` with a predictable bet
    ``lambda_t`` (GRAPA plug-in, clipped to ``[0, c / m0]``; Waudby-Smith &
    Ramdas 2024). Under H0 ``W`` is a non-negative supermartingale, so by
    Ville's inequality ``P(sup W >= 1/alpha) <= alpha``. Only ``log_wealth``,
    ``n``, ``s`` and ``s2`` are stored, so each update is O(1).

    For paired binary results feed one observation per *discordant* pair:
    ``x = 1`` if the candidate is right, ``0`` if the baseline is right, with
    ``m0 = 0.5``.
    """

    __slots__ = ("m0", "clip", "log_wealth", "n", "s", "s2")

    def __init__(self, m0: float = 0.5, clip: float = 0.5,
                 log_wealth: float = 0.0, n: int = 0, s: float = 0.0, s2: float = 0.0) -> None:
        if not 0.0 < m0 < 1.0:
            raise ValueError("m0 must be in (0, 1)")
        if not 0.0 < clip < 1.0:
            raise ValueError("clip must be in (0, 1)")
        self.m0, self.clip = m0, clip
        self.log_wealth, self.n, self.s, self.s2 = log_wealth, n, s, s2

    def _bet(self) -> float:
        # predictable: uses observations strictly before the current one
        mu = (self.s + 0.5) / (self.n + 1.0)
        var = max((self.s2 + 0.25) / (self.n + 1.0) - mu * mu, 1e-4)
        lam = (mu - self.m0) / (var + (mu - self.m0) ** 2)
        return min(max(lam, 0.0), self.clip / self.m0)

    def update(self, x: float) -> float:
        if not 0.0 <= x <= 1.0:
            raise ValueError("x must be in [0, 1]")
        lam = self._bet()
        self.log_wealth += math.log1p(lam * (x - self.m0))
        self.n += 1
        self.s += x
        self.s2 += x * x
        return self.log_wealth

    def extend(self, xs: Iterable[float]) -> float:
        for x in xs:
            self.update(x)
        return self.log_wealth

    @property
    def e_value(self) -> float:
        return math.exp(min(self.log_wealth, 700.0))

    def rejects(self, alpha: float = 0.05) -> bool:
        return self.log_wealth >= math.log(1.0 / alpha)

    def to_dict(self) -> Dict[str, object]:
        return {"log_e": self.log_wealth, "e_n": self.n}


def e_bh(e_values: Sequence[float], alpha: float = 0.05) -> Sequence[int]:
    """e-BH procedure (Wang & Ramdas 2022): indices of rejected hypotheses."""
    m = len(e_values)
    order = sorted(range(m), key=lambda i: -e_values[i])
    k_star = 0
    for rank, i in enumerate(order, start=1):
        if e_values[i] >= m / (alpha * rank):
            k_star = rank
    return sorted(order[:k_star])


def bh(p_values: Sequence[float], q: float = 0.10, family_size: Optional[int] = None) -> Sequence[int]:
    """Benjamini-Hochberg step-up procedure: indices of rejected hypotheses.

    ``family_size`` is the number of hypotheses in the family when some of them
    are not listed (for example proposals that failed to produce a candidate,
    which count as p = 1). It must be at least ``len(p_values)``.
    """
    m = len(p_values) if family_size is None else int(family_size)
    if m < len(p_values):
        raise ValueError("family_size is smaller than the number of p-values")
    order = sorted(range(len(p_values)), key=lambda i: p_values[i])
    k_star = 0
    for rank, i in enumerate(order, start=1):
        if p_values[i] <= rank / m * q:
            k_star = rank
    return sorted(order[:k_star])


def bh_adjust(p_values: Sequence[float], family_size: Optional[int] = None) -> Sequence[float]:
    """Benjamini-Hochberg adjusted p-values, in input order.

    ``p_adj[i] <= q`` exactly when :func:`bh` rejects hypothesis ``i`` at level
    ``q``. ``family_size`` counts hypotheses that are not listed (p = 1).
    """
    m = len(p_values) if family_size is None else int(family_size)
    if m < len(p_values):
        raise ValueError("family_size is smaller than the number of p-values")
    order = sorted(range(len(p_values)), key=lambda i: p_values[i])
    out = [1.0] * len(p_values)
    running = 1.0
    for rank in range(len(order), 0, -1):
        i = order[rank - 1]
        running = min(running, p_values[i] * m / rank)
        out[i] = min(1.0, running)
    return out


def mean_and_n(values: Iterable[Optional[float]]) -> Tuple[float, int]:
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return 0.0, 0
    return math.fsum(vals) / len(vals), len(vals)
