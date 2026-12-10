"""Compare vRSI's own arithmetic with independent implementations.

* Canonical JSON (RFC 8785): 24,000 random values against ECMAScript
  ``JSON.stringify`` with sorted keys in Node.js, and against the npm package.
* Statistics: Student t, binomial tails, sign and McNemar tests, Wilson
  intervals, Benjamini-Hochberg and the paired t-test against SciPy and
  statsmodels.

Needs ``node`` on the PATH and ``pip install scipy statsmodels``.
"""

import json
import math
import os
import random
import struct
import subprocess
import sys
import tempfile

from vrsi.core import stats
from vrsi.core.canonical import canonicalize, parse_strict

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NODE_SCRIPT = r"""
const fs = require("fs");
const jcs = require(process.argv[2]);
const values = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
function reference(v) {
  if (v === null || typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(reference).join(",") + "]";
  return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + reference(v[k])).join(",") + "}";
}
fs.writeFileSync(process.argv[4], JSON.stringify(values.map((v) => [reference(v), jcs.canonicalize(v)])));
"""
STRING_PIECES = ["a", '"', "\\", "\n", "\x00", "\x1f", "\x7f", "é", "€", "𝄞", " ", "﻿", "/", "<",
                 "퟿", "", "😀", "\u0080"]
FIXED_NUMBERS = [0.0, -0.0, 1e21, 1e-7, 5e-324, 1.7976931348623157e308, 0.1 + 0.2, 100.0]


def random_double(rng: random.Random) -> float:
    """A uniformly random bit pattern that is a finite double and allowed by I-JSON."""
    while True:
        x = struct.unpack("<d", struct.pack("<Q", rng.getrandbits(64)))[0]
        unsafe_integer = math.isfinite(x) and x == int(x) and 2 ** 53 <= abs(x) < 1e21
        if math.isfinite(x) and not unsafe_integer:
            return x


def random_string(rng: random.Random) -> str:
    return "".join(rng.choice(STRING_PIECES) for _ in range(rng.randint(0, 6)))


def random_value(rng: random.Random, depth: int = 0):
    kind = rng.random()
    if depth > 3 or kind < 0.3:
        return rng.choice([random_double(rng), rng.randint(-2 ** 53 + 1, 2 ** 53 - 1), random_string(rng),
                           True, False, None, *FIXED_NUMBERS])
    if kind < 0.6:
        return [random_value(rng, depth + 1) for _ in range(rng.randint(0, 4))]
    return {random_string(rng): random_value(rng, depth + 1) for _ in range(rng.randint(0, 4))}


def check_canonical_json() -> int:
    rng = random.Random(3)
    values = [random_value(rng) for _ in range(4000)] + [random_double(rng) for _ in range(20000)]
    ours = [canonicalize(v) for v in values]
    work = tempfile.mkdtemp(prefix="vrsi-jcs-")
    script, data, out = (os.path.join(work, n) for n in ("check.js", "values.json", "node.json"))
    with open(script, "w", encoding="utf-8") as fh:
        fh.write(NODE_SCRIPT)
    with open(data, "w", encoding="utf-8") as fh:
        json.dump(values, fh)  # repr() of a double round-trips exactly, so Node sees the same numbers
    subprocess.check_call(["node", script, os.path.join(REPO, "npm", "lib", "jcs.js"), data, out])
    with open(out, encoding="utf-8") as fh:
        theirs = json.load(fh)
    diff_reference = sum(1 for a, (b, _) in zip(ours, theirs) if a != b)
    diff_npm = sum(1 for a, (_, c) in zip(ours, theirs) if a != c)
    diff_round_trip = sum(1 for a in ours if canonicalize(parse_strict(a)) != a)
    print("canonical JSON: %d values; differ from ECMAScript: %d; from the npm package: %d; "
          "changed by parse + write: %d" % (len(values), diff_reference, diff_npm, diff_round_trip))
    return diff_reference + diff_npm + diff_round_trip


def check_statistics() -> float:
    from scipy import stats as sp
    from statsmodels.stats.multitest import multipletests

    rng = random.Random(5)
    worst: dict = {}

    def note(name: str, ours: float, theirs: float) -> None:
        error = abs(ours - theirs) / abs(theirs) if theirs else abs(ours)
        worst[name] = max(worst.get(name, 0.0), error)

    for _ in range(3000):
        df = rng.choice([1, 2, 3, 5, 10, 30, 100, 1000, 5000])
        t = rng.uniform(-40, 40)
        note("t_sf", stats.t_sf(t, df), sp.t.sf(t, df))
        p = rng.choice([1e-4, 0.025, 0.3, 0.9, 0.975, 0.995])
        note("t_ppf", stats.t_ppf(p, df), sp.t.ppf(p, df))
        n = rng.choice([1, 5, 50, 500, 4000, 6000, 20000])
        k = rng.randint(0, n)
        note("binom_tail_ge p=0.5", stats.binom_tail_ge(k, n), sp.binom.sf(k - 1, n, 0.5))
        q = rng.uniform(0.01, 0.99)
        note("binom_tail_ge other p", stats.binom_tail_ge(k, n, q), sp.binom.sf(k - 1, n, q))
        lost, gained = rng.randint(0, 300), rng.randint(0, 300)
        if lost + gained:
            note("sign_test", stats.sign_test(lost, gained),
                 sp.binomtest(gained, lost + gained, 0.5, alternative="greater").pvalue)
            note("mcnemar_exact", stats.mcnemar_exact(lost, gained), sp.binomtest(gained, lost + gained, 0.5).pvalue)
        successes = rng.randint(0, n)
        lo, hi = stats.wilson_interval(successes, n)
        ref = sp.binomtest(successes, n).proportion_ci(method="wilson")
        note("wilson_interval", lo, ref.low)
        note("wilson_interval", hi, ref.high)
        ps = [rng.random() ** 3 for _ in range(rng.randint(1, 40))]
        for ours, theirs in zip(stats.bh_adjust(ps), multipletests(ps, method="fdr_bh")[1]):
            note("bh_adjust", ours, theirs)
        cand = [rng.gauss(0.1, 1) for _ in range(rng.randint(2, 60))]
        base = [rng.gauss(0, 1) for _ in cand]
        paired = stats.PairedStats.from_scores(base, cand)
        note("paired t p-value", paired.p_greater(), sp.ttest_rel(cand, base, alternative="greater").pvalue)
        ci = sp.ttest_rel(cand, base).confidence_interval(0.95)
        note("paired t interval", paired.ci()[0], ci.low)
        note("paired t interval", paired.ci()[1], ci.high)
    for name, error in sorted(worst.items()):
        print("%-24s largest relative error %.1e" % (name, error))
    return max(worst.values())


def main() -> int:
    differences = check_canonical_json()
    largest = check_statistics()
    failed = differences > 0 or largest > 1e-7
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
