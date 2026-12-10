"""A small store with every common record type, shared by the audit scripts."""

import random

from vrsi import Recorder


def write_sample_store(path: str, candidates: int = 6, items: int = 30, seed: int = 7) -> None:
    """Write one run: two splits, *candidates* evaluated and decided, two segments."""
    rng = random.Random(seed)
    rec = Recorder(path, run="r1", metrics=[{"name": "acc"}], holdout_budget=2, seed=1)
    dev = rec.item_index("dev", ["i%d" % i for i in range(items)])
    holdout = rec.item_index("holdout", ["h%d" % i for i in range(items)], public=True)
    base = rec.artifact("base", kind="prompt")
    rec.eval(base, dev, [i % 2 == 0 for i in range(items)], metric="acc", seed=1)
    for g in range(candidates):
        cand = rec.artifact("cand%d" % g, kind="prompt", parents=[base], gen=g + 1)
        rec.eval(cand, dev, [rng.random() < 0.6 for _ in range(items)], metric="acc", seed=1)
        rec.eval(cand, holdout, [rng.random() for _ in range(items)], metric="acc")
        rec.model_call("openai", "m", tok={"in": 3, "out": 4})
        rec.decide(cand, "accept" if g % 2 else "reject", base=base, metric="acc", family="step%d" % g)
        if g % 2:
            base = cand
    rec._writer.rotate()  # a second segment, so that segment boundaries are fuzzed too
    rec.artifact("tail", kind="code")
    rec.close()
