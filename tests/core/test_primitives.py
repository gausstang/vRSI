import random
import re

import pytest

from vrsi.core.bitset import Bitset, discordant, popcount
from vrsi.core.ids import (
    Pseudonymizer,
    UUID7Generator,
    content_hash,
    format_ts,
    is_content_hash,
    is_pseudonym,
    parse_ts,
    split_uuid7,
    uuid7,
)
from vrsi.core.stats import (
    BettingEProcess,
    PairedStats,
    binom_tail_ge,
    e_bh,
    mcnemar_exact,
    pass_at_k,
    sign_test,
    t_ppf,
    t_sf,
    wilson_interval,
)

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


# ---------------------------------------------------------------- ids
def test_uuid7_format_and_monotonic():
    ids = [uuid7() for _ in range(5000)]
    assert all(UUID_RE.match(u) for u in ids)
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)


def test_uuid7_same_ms_and_clock_backwards():
    times = iter([5_000_000, 5_000_000, 5_000_000, 1_000_000, 1_000_000] + [9_000_000] * 10)
    g = UUID7Generator(clock_ns=lambda: next(times))
    out = [g() for _ in range(6)]
    assert out == sorted(out) and len(set(out)) == 6
    assert split_uuid7(out[0])[0] == 5


def test_uuid7_counter_overflow():
    g = UUID7Generator(clock_ns=lambda: 7_000_000, randbits=lambda k: (1 << k) - 1)
    out = [g() for _ in range(5000)]
    assert out == sorted(out) and len(set(out)) == len(out)


def test_content_hash_and_pseudonym():
    h = content_hash("abc")
    assert h == "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert is_content_hash(h) and not is_pseudonym(h)
    p = Pseudonymizer(b"k" * 32)
    assert is_pseudonym(p("alice")) and p("alice") == p(b"alice") != p("bob")
    assert Pseudonymizer(b"j" * 32)("alice") != p("alice")
    assert p.fingerprint.startswith("sha256:")
    with pytest.raises(ValueError):
        Pseudonymizer(b"short")


def test_pseudonymizer_key_file(tmp_path):
    import os
    path = str(tmp_path / "keys" / "k.key")
    a = Pseudonymizer.load_or_create(path)
    b = Pseudonymizer.load_or_create(path)
    assert a("x") == b("x")
    if os.name != "nt":
        assert (os.stat(path).st_mode & 0o777) == 0o600


@pytest.mark.parametrize("ns", [0, 1, 1767225600_123456789, 4102444800_000000001])
def test_ts_roundtrip(ns):
    s = format_ts(ns)
    assert len(s) == 30 and s.endswith("Z")
    assert parse_ts(s) == ns


def test_parse_ts_rejects():
    for bad in ["2026-01-01T00:00:00Z", "2026-01-01T00:00:00.123Z", "2026-01-01 00:00:00.000000000Z"]:
        with pytest.raises(ValueError):
            parse_ts(bad)


# ---------------------------------------------------------------- bitset
def test_bitset_lsb_first_vector():
    # items 0, 3, 8 set over n=10 -> bytes 0b00001001, 0b00000001 -> b64 "CQE="
    b = Bitset.from_indices(10, [0, 3, 8])
    assert b.encode() == "CQE="
    assert Bitset.decode("CQE=", 10) == b
    assert b.to_bools() == [True, False, False, True, False, False, False, False, True, False]
    assert b.indices() == [0, 3, 8]


def test_bitset_roundtrip_random():
    rng = random.Random(3)
    for n in [0, 1, 7, 8, 9, 63, 64, 65, 1000]:
        bools = [rng.random() < 0.4 for _ in range(n)]
        b = Bitset.from_bools(bools)
        assert Bitset.decode(b.encode(), n).to_bools() == bools
        assert b.count() == sum(bools)


def test_bitset_rejects():
    with pytest.raises(ValueError):
        Bitset.decode("CQI=", 9)  # bit 9 set: padding beyond n must be zero
    with pytest.raises(ValueError):
        Bitset.decode("CQ==", 16)  # wrong length
    with pytest.raises(ValueError):
        Bitset.decode("!!!!", 8)
    with pytest.raises(ValueError):
        Bitset.from_bools([1, 2])


def test_discordant():
    a = Bitset.from_bools([1, 1, 0, 0, 1])
    b = Bitset.from_bools([1, 0, 1, 0, 0])
    assert discordant(a, b) == (5, 2, 1)
    assert discordant(a, b, mask=[0, 1, 2]) == (3, 1, 1)
    assert popcount(0b1011) == 3


# ---------------------------------------------------------------- stats
def test_binomial_and_sign_tests():
    assert binom_tail_ge(9, 10) == pytest.approx(11 / 1024)
    assert sign_test(1, 9) == pytest.approx(11 / 1024)
    assert mcnemar_exact(1, 9) == pytest.approx(22 / 1024)
    assert sign_test(0, 0) == 1.0
    assert binom_tail_ge(3, 10, 0.3) == pytest.approx(0.6172172, abs=1e-6)


@pytest.mark.parametrize("p,df,q", [(0.975, 10, 2.228138852), (0.975, 1, 12.70620474),
                                    (0.95, 30, 1.697260887), (0.995, 5, 4.032142984),
                                    (0.975, 1000, 1.962339081)])
def test_t_quantiles(p, df, q):
    assert t_ppf(p, df) == pytest.approx(q, rel=1e-8)
    assert t_sf(q, df) == pytest.approx(1 - p, rel=1e-7)
    assert t_ppf(1 - p, df) == pytest.approx(-q, rel=1e-8)


def test_wilson():
    lo, hi = wilson_interval(81, 263)
    assert lo == pytest.approx(0.2553, abs=1e-4) and hi == pytest.approx(0.3662, abs=1e-4)
    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_pass_at_k_matches_bruteforce():
    from itertools import combinations
    for n, c, k in [(5, 2, 1), (5, 2, 2), (6, 3, 3), (4, 0, 2), (4, 4, 1), (7, 1, 3)]:
        samples = [1] * c + [0] * (n - c)
        subs = list(combinations(samples, k))
        brute = sum(1 for s in subs if any(s)) / len(subs)
        assert pass_at_k(n, c, k) == pytest.approx(brute)


def test_paired_stats_merge_equals_concat():
    rng = random.Random(5)
    base = [rng.random() for _ in range(300)]
    cand = [b + rng.gauss(0.05, 0.2) for b in base]
    whole = PairedStats.from_scores(base, cand)
    parts = PairedStats.from_scores(base[:100], cand[:100]) + PairedStats.from_scores(base[100:], cand[100:])
    assert parts.n == whole.n
    assert parts.mean == pytest.approx(whole.mean)
    assert parts.variance == pytest.approx(whole.variance)
    lo, hi = whole.ci()
    assert lo < whole.mean < hi
    assert 0 <= whole.p_greater() <= 1


def test_paired_binary():
    ps = PairedStats.from_binary(100, 3, 15)
    assert ps.mean == pytest.approx(0.12)
    assert ps.p_greater() == pytest.approx(sign_test(3, 15))
    with pytest.raises(ValueError):
        PairedStats.from_binary(10, 6, 6)


def test_eprocess_type1_error_under_null():
    alpha, trials, rejections = 0.05, 400, 0
    rng = random.Random(11)
    for _ in range(trials):
        ep = BettingEProcess(0.5)
        for _ in range(300):
            ep.update(1.0 if rng.random() < 0.5 else 0.0)
            if ep.rejects(alpha):
                rejections += 1
                break
    assert rejections / trials <= alpha + 0.03  # Ville bound, with Monte Carlo slack


def test_eprocess_power():
    rng = random.Random(12)
    ep = BettingEProcess(0.5)
    ep.extend(1.0 if rng.random() < 0.75 else 0.0 for _ in range(200))
    assert ep.rejects(0.05)
    assert ep.e_value > 20


def test_e_bh():
    assert e_bh([100.0, 1.0, 50.0, 0.5], alpha=0.1) == [0, 2]
    assert e_bh([1.0, 1.0]) == []
