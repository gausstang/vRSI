"""Numerical cross-checks and linear-time guarantees from the 0.1.0 audit.

Reference values were printed by SciPy (``scipy.stats``) and statsmodels on
2026-12-08; they are stored here so that the tests need no extra dependency.
"""

import json
import math
import random
import time

import pytest

from vrsi import Recorder
from vrsi.core.bitset import Bitset, discordant
from vrsi.core.canonical import CanonicalizationError, canonicalize, parse_strict
from vrsi.core.stats import (
    EXACT_BINOM_MAX_N,
    PairedStats,
    bh_adjust,
    binom_tail_ge,
    mcnemar_exact,
    sign_test,
    t_ppf,
    t_sf,
    wilson_interval,
)
from vrsi.core.store import Store
from vrsi.core.view import EvalResult, View
from vrsi.dashboard.summary import summarize


def close(a, b, rel=1e-9):
    return math.isclose(a, b, rel_tol=rel, abs_tol=1e-300)


# scipy.stats.t.sf(t, df)
T_SF = [(2.0, 1, 0.14758361765043326), (2.0, 10, 0.03669401738537018), (-1.5, 5, 0.9030481598787634),
        (0.0, 3, 0.5), (4.5, 30, 4.759679696056222e-05), (12.0, 100, 2.1975438578021966e-21),
        (1.0, 5000, 0.15867944979401497)]
# scipy.stats.t.ppf(p, df)
T_PPF = [(0.975, 1, 12.706204736174694), (0.975, 10, 2.228138851986274), (0.95, 5, 2.0150483733330233),
         (0.995, 30, 2.7499956535672254), (0.025, 10, -2.2281388519862753), (0.975, 1000, 1.9623390808264083)]
# scipy.stats.binom.sf(k - 1, n, 0.5)
BINOM = [(3, 5, 0.5), (8, 10, 0.0546875), (60, 100, 0.028443966820490444), (0, 7, 1.0), (8, 7, 0.0),
         (2600, 5000, 0.002441824868758747), (5100, 10000, 0.023292763852473225)]


def test_t_distribution_matches_scipy():
    for t, df, want in T_SF:
        assert close(t_sf(t, df), want, 1e-10), (t, df)
    for p, df, want in T_PPF:
        assert close(t_ppf(p, df), want, 1e-9), (p, df)


def test_binomial_tail_matches_scipy_on_both_code_paths():
    assert EXACT_BINOM_MAX_N == 5000  # one reference case on each side of the switch
    for k, n, want in BINOM:
        assert close(binom_tail_ge(k, n), want, 1e-10), (k, n)


def test_exact_binomial_tail_equals_the_plain_sum():
    rng = random.Random(1)
    for _ in range(200):
        n = rng.randint(1, 400)
        k = rng.randint(0, n + 1)
        plain = sum(math.comb(n, i) for i in range(max(k, 0), n + 1)) / (1 << n)
        assert binom_tail_ge(k, n) == min(1.0, plain)


def test_binomial_tail_edge_probabilities():
    assert binom_tail_ge(1, 2, 0.0) == 0.0
    assert binom_tail_ge(1, 2, 1.0) == 1.0
    assert binom_tail_ge(0, 2, 0.0) == 1.0
    with pytest.raises(ValueError):
        binom_tail_ge(1, 2, 1.5)


def test_exact_binomial_tail_is_fast_at_the_largest_exact_size():
    t0 = time.perf_counter()
    for _ in range(20):
        binom_tail_ge(2500, EXACT_BINOM_MAX_N)
    assert time.perf_counter() - t0 < 2.0  # was 0.6 s per call before the audit


def test_sign_and_mcnemar_reference_values():
    # scipy.stats.binomtest(n01, n10 + n01, 0.5, alternative="greater") and two-sided
    assert close(sign_test(3, 9), 0.072998046875)
    assert close(mcnemar_exact(3, 9), 0.14599609375)
    assert sign_test(0, 0) == 1.0 and mcnemar_exact(0, 0) == 1.0


def test_wilson_and_bh_reference_values():
    lo, hi = wilson_interval(7, 20)  # statsmodels proportion_confint(7, 20, method="wilson")
    assert close(lo, 0.18119182410108203) and close(hi, 0.5671457233147638)
    # statsmodels multipletests([0.01, 0.04, 0.03, 0.5], method="fdr_bh")
    adj = bh_adjust([0.01, 0.04, 0.03, 0.5])
    assert [round(x, 12) for x in adj] == [0.04, 0.053333333333, 0.053333333333, 0.5]


def test_paired_t_matches_scipy():
    cand = [0.9, 0.4, 0.7, 0.65, 0.3, 0.8]
    base = [0.5, 0.45, 0.6, 0.5, 0.35, 0.6]
    st = PairedStats.from_scores(base, cand)
    # scipy.stats.ttest_rel(cand, base, alternative="greater").pvalue and two-sided 95 % interval
    assert close(st.p_greater(), 0.06538976910192364, 1e-9)
    lo, hi = st.ci(0.05)
    assert close(lo, -0.05294047014566966, 1e-8) and close(hi, 0.3029404701456697, 1e-8)


# ---------------------------------------------------------------- canonical JSON

def _slow_string(s):
    """RFC 8785 string serialisation written out rule by rule (the reference for the fast path)."""
    out = ['"']
    for ch in s:
        o = ord(ch)
        if ch in '"\\':
            out.append("\\" + ch)
        elif ch in "\b\f\n\r\t":
            out.append({"\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}[ch])
        elif o < 0x20:
            out.append("\\u%04x" % o)
        else:
            out.append(ch)
    return "".join(out) + '"'


def test_string_fast_path_equals_the_rule_by_rule_form():
    rng = random.Random(8)
    pool = ['a', '"', '\\', '\n', '\x00', '\x1f', ' ', '\x7f', 'é', '€', '𝄞', ' ', '/', '퟿', '']
    for _ in range(3000):
        s = "".join(rng.choice(pool) for _ in range(rng.randint(0, 8)))
        assert canonicalize(s) == _slow_string(s)
        assert json.loads(canonicalize(s)) == s


@pytest.mark.parametrize("s", ["\ud800", "ok\udfff", "\udc00x"])
def test_lone_surrogates_are_rejected(s):
    with pytest.raises(CanonicalizationError):
        canonicalize(s)
    with pytest.raises(CanonicalizationError):
        canonicalize({s: 1})


@pytest.mark.parametrize("text", ["1e400", "[-1e400]", '{"a":1e999}'])
def test_parse_rejects_numbers_beyond_a_double(text):
    with pytest.raises(ValueError):
        parse_strict(text)


# ---------------------------------------------------------------- bitsets and views

def test_bitset_conversions_equal_the_bit_by_bit_definition():
    rng = random.Random(4)
    for n in [0, 1, 7, 8, 9, 64, 65, 513]:
        bools = [rng.random() < 0.3 for _ in range(n)]
        b = Bitset.from_bools(bools)
        value = sum(1 << i for i, x in enumerate(bools) if x)
        assert (b.n, b.value) == (n, value)
        assert b.to_bools() == bools
        assert b.indices() == [i for i, x in enumerate(bools) if x]
        assert Bitset.from_indices(n, b.indices()) == b
    assert Bitset.from_bools([False] * 5).to_bools() == [False] * 5


def test_discordant_accepts_a_bitset_mask():
    a = Bitset.from_bools([1, 1, 0, 0, 1])
    b = Bitset.from_bools([1, 0, 1, 0, 0])
    assert discordant(a, b, Bitset.from_indices(5, [0, 1, 2])) == discordant(a, b, [0, 1, 2]) == (3, 1, 1)
    assert discordant(a, b, Bitset(5, 0)) == (0, 0, 0)  # an empty bitset mask means "no items"
    with pytest.raises(ValueError):
        discordant(a, b, Bitset(4, 0))


def test_large_evaluations_take_linear_time(store_path):
    """One million items: recording and comparing took 4 s and 36 s before the audit."""
    n = 1_000_000
    rng = random.Random(2)
    r = Recorder(store_path, run="r", context="off")
    idx = r.item_index("dev", ["i%d" % i for i in range(n)], public=True)
    a, b = r.artifact("a", kind="prompt"), r.artifact("b", kind="prompt")
    ra = [rng.random() < 0.5 for _ in range(n)]
    rb = [rng.random() < 0.5 for _ in range(n)]
    t0 = time.perf_counter()
    r.eval(a, idx, ra, metric="acc")
    r.eval(b, idx, rb, metric="acc")
    r.decide(b, "accept", base=a, metric="acc")
    took = time.perf_counter() - t0
    stats = r.view.stats[r.view.decisions["r"][-1]["stats"]]
    r.close()
    assert stats["n01"] == sum(1 for x, y in zip(ra, rb) if y and not x)
    assert stats["n10"] == sum(1 for x, y in zip(ra, rb) if x and not y)
    assert took < 20.0, "recording 2 x 1e6 items and one decision took %.1f s" % took


def test_solved_respects_the_mask_for_scores():
    rec = {"id": "e", "n": 4, "scores": [0.9, 0.9, 0.1, 0.5], "mask": Bitset.from_indices(4, [0, 2, 3]).encode()}
    assert EvalResult(rec).solved().indices() == [0, 3]


def test_an_evaluation_without_results_shows_no_score(store_path):
    """The format requires `mean`; with nothing evaluated the stored 0 must not be shown as a score."""
    r = Recorder(store_path, run="r", context="off")
    idx = r.item_index("dev", ["a", "b"], public=True)
    a = r.artifact("a", kind="prompt")
    r.eval(a, idx, [None, None], metric="acc")
    r.close()
    row = summarize(Store(store_path))["artifacts"][0]
    assert row["n"] == 0 and row["mean"] is None


def test_latent_records_round_trip(store_path):
    r = Recorder(store_path, run="r", context="off")
    r.latent("sha256:" + "a" * 64, space="sha256:" + "b" * 64, dtype="f32", shape=[4, 768], personal=False)
    r.close()
    st = Store(store_path)
    (rec,) = st.records(types=("latent",))
    assert rec["shape"] == [4, 768] and rec["pd"] == "none"
    assert st.verify().errors == [] and View.load(st).counts["latent"] == 1
