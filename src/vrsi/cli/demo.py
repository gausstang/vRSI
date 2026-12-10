"""A simulated RSI loop for trying vRSI without a GPU, a model or an API key.

All data is synthetic (a logistic item-response model); the run is labelled
``simulated=true``. Deterministic for a given seed.
"""

from __future__ import annotations

import math
import random
from typing import Any, List, Optional

from ..core.recorder import Recorder

__all__ = ["run_demo"]


def run_demo(path: str, *, generations: int = 30, seed: int = 7, mode: str = "reuse",
             passphrase: Optional[str] = None, encrypt: bool = False, zero_trust: object = None) -> str:
    rng = random.Random(seed)
    n_search, n_dev, n_hold = 60, 300, 200
    items = ["item-%04d" % i for i in range(n_search + n_dev + n_hold)]
    diff = [rng.gauss(0.0, 1.0) for _ in items]
    reuse = ["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"] \
        if mode == "reuse" else []
    rec = Recorder(path, run=None, mode=mode, reuse=reuse, name="demo (simulated prompt optimisation)",
                   framework={"name": "vrsi-demo", "version": "1"},
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}],
                   holdout_budget=5, seed=seed, labels={"simulated": "true"},
                   encrypt=encrypt, passphrase=passphrase, zero_trust=zero_trust)
    with rec:
        search = rec.item_index("search", items[:n_search])
        dev = rec.item_index("dev", items[n_search:n_search + n_dev])
        hold = rec.item_index("holdout", items[n_search + n_dev:])
        offs = {"search": 0, "dev": n_search, "holdout": n_search + n_dev}

        def evaluate(skill: float, idx: Any, split: str, s: int) -> List[bool]:
            r = random.Random("%.6f|%s|%d|%d" % (skill, split, s, seed))
            o = offs[split]
            return [r.random() < 1 / (1 + math.exp(-(skill - diff[o + i]))) for i in range(idx.n)]

        skills = {}
        root = rec.artifact("You are a careful solver. v0", kind="prompt", gen=0, label="seed prompt")
        skills[root] = -0.3
        for sp, idx in (("search", search), ("dev", dev)):
            rec.eval(root, idx, evaluate(skills[root], idx, sp, 1), metric="acc", evaluator="sim-irt",
                     seed=1 if sp == "dev" else None)
        rec.eval(root, hold, evaluate(skills[root], hold, "holdout", 1), metric="acc", evaluator="sim-irt")
        rec.decide(root, "accept", by="rsi", reason="initial seed")
        best = root
        accepted = [root]
        for g in range(1, generations + 1):
            parent = best
            if mode == "reuse":
                adv = rec.reuse.parent_select(split="search", metric="acc", seed=g,
                                              candidates=accepted)
                if adv.ok and adv.value["parent"]:
                    parent = adv.value["parent"]
            op = rng.choice(["rewrite", "add-example", "shorten", "reflect"])
            child = rec.artifact("prompt gen %d from %s via %s" % (g, parent[-8:], op), kind="prompt",
                                 parents=[parent], op=op, gen=g)
            skills[child] = skills[parent] + rng.gauss(0.2 if op == "reflect" else 0.06, 0.25)
            rec.model_call("local", "qwen3-8b-instruct", role="proposer", artifact=child,
                           tok={"in": rng.randint(800, 1600), "out": rng.randint(100, 400)},
                           params={"temperature": 0.7}, engine="llama.cpp", latency_ms=rng.uniform(400, 2500))
            rec.eval(child, search, evaluate(skills[child], search, "search", 1), metric="acc",
                     evaluator="sim-irt")
            if mode == "reuse":
                rec.reuse.contrast(parent, child, split="search", metric="acc")
            gain = rec.compare(child, parent, split="search", metric="acc")
            if gain is None or gain.mean <= 0:
                rec.decide(child, "reject", base=parent, metric="acc", gate="search-gain",
                           reason="no gain on search split")
                continue
            for s in (1, 2):
                rec.eval(child, dev, evaluate(skills[child], dev, "dev", s), metric="acc",
                         evaluator="sim-irt", seed=s)
            # The loop's own gate: latest dev comparison against the current best, p < 0.05.
            dev_gain = rec.compare(child, best, split="dev", metric="acc")
            p = dev_gain.p_greater() if dev_gain is not None else 1.0
            if dev_gain is not None and dev_gain.mean > 0 and p < 0.05:
                rec.eval(child, hold, evaluate(skills[child], hold, "holdout", 1), metric="acc",
                         evaluator="sim-irt")
                if mode == "reuse":
                    rec.reuse.holdout_gate(child, base=best, metric="acc")
                    rec.reuse.regression_guard(child, split="dev", metric="acc")
                rec.decide(child, "accept", base=best, metric="acc", gate="dev-p",
                           reason="dev p=%.3g" % p)
                best = child
                accepted.append(child)
            else:
                rec.decide(child, "reject", base=best, metric="acc", gate="dev-p",
                           reason="dev p=%.3g" % p)
        return rec.run
