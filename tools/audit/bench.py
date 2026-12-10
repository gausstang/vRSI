"""Speed of recording, verifying and reading.

``write``  the recording loop (artifact + evaluation + decision per candidate) in
           each writer mode, and whether the cost per candidate grows with the run
``read``   verification, iteration, view, trace index and dashboard summary of a
           run with 16,000 candidates
``big``    single evaluations of 10,000 to 1,000,000 items

Reference numbers are in tools/audit/README.md.
"""

import argparse
import logging
import os
import random
import shutil
import sys
import tempfile
import time
from typing import Any, Callable, List

from vrsi import Recorder
from vrsi.core.store import Store
from vrsi.core.trace import LogIndex
from vrsi.core.view import View
from vrsi.dashboard.summary import overview, summarize


def timed(label: str, fn: Callable[[], Any], count: int = 0) -> Any:
    start = time.perf_counter()
    result = fn()
    seconds = time.perf_counter() - start
    rate = "  %9.0f records/s" % (count / seconds) if count else ""
    print("%-44s %8.3f s%s" % (label, seconds, rate), flush=True)
    return result


def record_run(path: str, candidates: int, items: int, **recorder_options: Any) -> float:
    """Record one run and return the seconds spent in the loop (store creation excluded)."""
    rng = random.Random(1)
    rec = Recorder(path, run="r", metrics=[{"name": "acc"}], context="off", **recorder_options)
    index = rec.item_index("dev", ["i%d" % i for i in range(items)], public=True)
    base = rec.artifact("base", kind="prompt")
    rec.eval(base, index, [rng.random() < 0.5 for _ in range(items)], metric="acc")
    results = [[rng.random() < 0.55 for _ in range(items)] for _ in range(50)]
    start = time.perf_counter()
    for j in range(candidates):
        cand = rec.artifact("c%d" % j, kind="prompt", parents=[base])
        rec.eval(cand, index, results[j % 50], metric="acc")
        rec.decide(cand, "accept" if j % 40 == 0 else "reject", base=base, metric="acc", family="s%d" % (j // 8))
        if j % 40 == 0:
            base = cand
            rec.eval(base, index, results[j % 50], metric="acc")
    seconds = time.perf_counter() - start
    rec.close()
    return seconds


def bench_write(work: str) -> None:
    modes = [("direct, fsync=segment", {}), ("direct, fsync=never", {"fsync": "never"}),
             ("background", {"background": True})]
    try:
        import cryptography  # noqa: F401
        modes.append(("encrypted", {"encrypt": True, "passphrase": "bench"}))
    except ImportError:
        print("(encrypted mode skipped: cryptography is not installed)")
    for label, options in modes:
        seconds = record_run(tempfile.mkdtemp(dir=work), 2000, 200, **options)
        print("recording loop, %-24s %6.2f ms per candidate" % (label, seconds / 2000 * 1e3), flush=True)
    for candidates in (500, 2000, 8000):
        seconds = record_run(tempfile.mkdtemp(dir=work), candidates, 200)
        print("%5d candidates: %6.2f ms per candidate" % (candidates, seconds / candidates * 1e3), flush=True)


def bench_read(work: str) -> None:
    path = tempfile.mkdtemp(dir=work)
    record_run(path, 16000, 200)
    store = Store(path)
    count = store.snapshot()
    size = sum(os.path.getsize(os.path.join(store.log_dir, f)) for f in os.listdir(store.log_dir))
    print("store: %d records, %.1f MB" % (count, size / 1e6))
    timed("verify, deep", store.verify, count)
    timed("verify, shallow", lambda: store.verify(deep=False), count)
    timed("iterate records", lambda: sum(1 for _ in store.records()), count)
    view = timed("View.load", lambda: View.load(store), count)
    index = timed("LogIndex", lambda: LogIndex(store), count)
    timed("summarize, from the files", lambda: summarize(store))
    timed("summarize, view and index given", lambda: summarize(store, view=view, index=index, verify=False))
    timed("overview, view given", lambda: overview(store, view=view, verify=False))
    timed("snapshot() x 100", lambda: [store.snapshot() for _ in range(100)])
    timed("View.update() with nothing new x 100", lambda: [view.update(store) for _ in range(100)])
    try:
        import resource  # not available on Windows
    except ImportError:
        return
    scale = 1024 * 1024 if sys.platform == "darwin" else 1024  # macOS reports bytes, Linux kilobytes
    print("peak memory: %.0f MB" % (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / scale))


def bench_big(work: str) -> None:
    rng = random.Random(1)
    for n in (10_000, 100_000, 1_000_000):
        bench_one_size(work, rng, n)


def bench_one_size(work: str, rng: random.Random, n: int) -> None:
    path = tempfile.mkdtemp(dir=work)
    rec = Recorder(path, run="r", context="off")
    ids = ["i%d" % i for i in range(n)]
    index = timed("item_index, n=%d (pseudonymised)" % n, lambda: rec.item_index("dev", ids))
    a, b = rec.artifact("a", kind="prompt"), rec.artifact("b", kind="prompt")
    bools: List[bool] = [rng.random() < 0.5 for _ in range(n)]
    scores: List[float] = [rng.random() for _ in range(n)]
    timed("eval, n=%d true/false" % n, lambda: rec.eval(a, index, bools, metric="acc"))
    rec.eval(b, index, bools[::-1], metric="acc")
    timed("decide, n=%d true/false" % n, lambda: rec.decide(b, "accept", base=a, metric="acc"))
    timed("eval, n=%d scores" % n, lambda: rec.eval(a, index, scores, metric="f"))
    rec.eval(b, index, scores[::-1], metric="f")
    timed("decide, n=%d scores" % n, lambda: rec.decide(b, "accept", base=a, metric="f"))
    half = {"i%d" % i: True for i in range(0, n, 2)}
    timed("eval, n=%d half of the items" % n, lambda: rec.eval(b, index, half, metric="acc"))
    timed("decide, n=%d half of the items" % n, lambda: rec.decide(b, "accept", base=a, metric="acc"))
    rec.close()
    timed("summarize, n=%d" % n, lambda: summarize(Store(path)))


def main() -> int:
    parts = {"write": bench_write, "read": bench_read, "big": bench_big}
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("parts", nargs="*", help="any of: %s (default: all)" % ", ".join(parts))
    args = ap.parse_args()
    unknown = [name for name in args.parts if name not in parts]
    if unknown:
        ap.error("unknown part %s" % ", ".join(unknown))
    logging.disable(logging.CRITICAL)
    work = tempfile.mkdtemp(prefix="vrsi-bench-")
    try:
        for name in args.parts or list(parts):
            print("== %s" % name)
            parts[name](work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
