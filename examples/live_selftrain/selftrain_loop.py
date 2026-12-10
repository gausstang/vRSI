"""A small, complete self-improvement loop that updates model weights.

A tiny transformer starts from random weights and teaches itself a puzzle
(fill the empty cells of a 4x4 sudoku grid). Nobody gives it answers.
Each step a child of an archived model

1. samples several answers for fresh puzzles,
2. keeps the answers an exact checker confirms,
3. fine-tunes on its own confirmed answers (weights change),
4. is compared with its parent, puzzle by puzzle, on a fixed dev set.

The self-training recipe (sampling temperature, samples per puzzle, puzzle
size, learning rate, steps) is part of every candidate and is inherited and
mutated, so the loop also searches over how it improves itself. Parents are
drawn from an archive of all accepted candidates, not only from the best one.

The loop knows nothing about vRSI. It reports what happens to an observer
object; :class:`Observer` ignores everything. The loop never reads anything
back from the observer.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import torch
import torch.nn.functional as F
from torch import nn

CELLS = 16                     # a 4x4 grid
SEP, VOCAB = 5, 6              # 0 = empty cell, 1-4 = digits, 5 = separator
PREFIX = CELLS + 1
SEQ = PREFIX + CELLS
MAX_BLANKS = 14

DEFAULTS: Dict[str, Any] = {
    "seed": 1, "generations": 30, "children": 3, "sample_budget": 2048,
    "n_dev": 400, "n_holdout": 1000, "holdout_every": 5, "eval_k": 4,
    "d_model": 64, "layers": 2, "heads": 4, "batch": 64, "buffer_cap": 20000,
    "select_temp": 0.05, "device": "cpu",
}

Puzzle = Tuple[int, ...]       # 16 cells, row by row, 0 = empty


class Observer:
    """Receives loop events. The base class does nothing."""

    seconds = 0.0

    def start(self, cfg: Dict[str, Any], dev: Sequence[str], holdout: Sequence[str]) -> None: ...
    def candidate(self, cand: Dict[str, Any]) -> None: ...
    def evaluated(self, cand: Dict[str, Any], split: str, pass1: List[bool], passk: List[bool],
                  secs: float) -> None: ...
    def step(self, gen: int, parent: Dict[str, Any], children: List[Dict[str, Any]],
             accepted: List[bool]) -> None: ...
    def finish(self, summary: Dict[str, Any]) -> None: ...


# -- puzzles ------------------------------------------------------------------
_BASE = ((1, 2, 3, 4), (3, 4, 1, 2), (2, 1, 4, 3), (4, 3, 2, 1))
_GROUPS = [[r * 4 + c for c in range(4)] for r in range(4)] \
    + [[r * 4 + c for r in range(4)] for c in range(4)] \
    + [[(br + r) * 4 + bc + c for r in range(2) for c in range(2)] for br in (0, 2) for bc in (0, 2)]


def puzzle_id(p: Puzzle) -> str:
    return "".join(map(str, p))


def make_puzzle(rng: random.Random, blanks: int) -> Puzzle:
    """A random valid 4x4 grid with *blanks* cells removed (several fillings may be valid)."""
    digits = [1, 2, 3, 4]
    rng.shuffle(digits)
    rows = [0, 1] if rng.random() < 0.5 else [1, 0]
    rows += [2, 3] if rng.random() < 0.5 else [3, 2]
    cols = [0, 1] if rng.random() < 0.5 else [1, 0]
    cols += [2, 3] if rng.random() < 0.5 else [3, 2]
    if rng.random() < 0.5:
        rows = rows[2:] + rows[:2]
    if rng.random() < 0.5:
        cols = cols[2:] + cols[:2]
    grid = [[digits[_BASE[r][c] - 1] for c in cols] for r in rows]
    if rng.random() < 0.5:
        grid = [list(t) for t in zip(*grid)]
    flat = [v for row in grid for v in row]
    for i in rng.sample(range(CELLS), blanks):
        flat[i] = 0
    return tuple(flat)


def fixed_set(rng: random.Random, count: int, taken: set) -> List[Puzzle]:
    out: List[Puzzle] = []
    while len(out) < count:
        p = make_puzzle(rng, 1 + len(out) % MAX_BLANKS)
        if puzzle_id(p) not in taken:
            taken.add(puzzle_id(p))
            out.append(p)
    return out


def encode(puzzles: Sequence[Puzzle]) -> torch.Tensor:
    return torch.tensor([list(p) + [SEP] for p in puzzles], dtype=torch.long)


def check(prefix: torch.Tensor, grid: torch.Tensor) -> torch.Tensor:
    """Exact checker: every row, column and 2x2 box holds 1, 2, 3, 4 and the given cells are kept."""
    given = prefix[:, :CELLS]
    ok = ((given == 0) | (given == grid)).all(1)
    onehot = F.one_hot(grid, 5)[:, :, 1:]                      # cells x digits
    for g in _GROUPS:
        ok &= (onehot[:, g].sum(1) == 1).all(1)
    return ok


# -- model --------------------------------------------------------------------
class Block(nn.Module):
    def __init__(self, d: int, heads: int) -> None:
        super().__init__()
        self.heads = heads
        self.n1, self.n2 = nn.LayerNorm(d), nn.LayerNorm(d)
        self.qkv, self.proj = nn.Linear(d, 3 * d), nn.Linear(d, d)
        self.mlp = nn.Sequential(nn.Linear(d, 4 * d), nn.GELU(), nn.Linear(4 * d, d))

    def forward(self, x: torch.Tensor, cache: Optional[Dict[str, torch.Tensor]] = None) -> torch.Tensor:
        """x holds the new positions only; *cache* keeps keys and values of earlier ones."""
        b, t, d = x.shape
        q, k, v = (z.view(b, t, self.heads, d // self.heads).transpose(1, 2)
                   for z in self.qkv(self.n1(x)).chunk(3, -1))
        if cache is not None:
            if "k" in cache:
                k, v = torch.cat([cache["k"], k], 2), torch.cat([cache["v"], v], 2)
            cache["k"], cache["v"] = k, v
        total = k.shape[2]
        att = (q @ k.transpose(-1, -2)) / math.sqrt(d // self.heads)
        if t > 1:                                  # new position i may see positions <= i
            future = torch.triu(torch.ones(t, total, dtype=torch.bool, device=x.device), total - t + 1)
            att = att.masked_fill(future, float("-inf"))
        y = (F.softmax(att, -1) @ v).transpose(1, 2).reshape(b, t, d)
        x = x + self.proj(y)
        return x + self.mlp(self.n2(x))


class Solver(nn.Module):
    def __init__(self, d: int, layers: int, heads: int) -> None:
        super().__init__()
        self.tok, self.pos = nn.Embedding(VOCAB, d), nn.Embedding(SEQ, d)
        self.blocks = nn.ModuleList(Block(d, heads) for _ in range(layers))
        self.norm, self.out = nn.LayerNorm(d), nn.Linear(d, 4)

    def forward(self, seq: torch.Tensor, caches: Optional[List[Dict[str, torch.Tensor]]] = None,
                offset: int = 0) -> torch.Tensor:
        t = seq.shape[1]
        x = self.tok(seq) + self.pos(torch.arange(offset, offset + t, device=seq.device))
        for i, blk in enumerate(self.blocks):
            x = blk(x, caches[i] if caches is not None else None)
        return self.out(self.norm(x))            # logits for digits 1-4 in the next cell

    @torch.no_grad()
    def solve(self, prefix: torch.Tensor, temp: float, gen: Optional[torch.Generator]) -> torch.Tensor:
        """Fill the grid cell by cell; given cells are copied. temp == 0 means greedy."""
        caches: List[Dict[str, torch.Tensor]] = [{} for _ in self.blocks]
        new, cells = prefix, []
        for i in range(CELLS):
            logits = self(new, caches, PREFIX + i - new.shape[1])[:, -1]
            if temp <= 0:
                nxt = logits.argmax(-1)
            else:
                probs = F.softmax(logits / temp, -1).cpu()
                nxt = torch.multinomial(probs, 1, generator=gen).squeeze(1).to(prefix.device)
            given = prefix[:, i]
            new = torch.where(given > 0, given, nxt + 1).unsqueeze(1)
            cells.append(new)
        return torch.cat(cells, 1)


def weights_hash(state: Dict[str, torch.Tensor], recipe: Dict[str, float]) -> str:
    h = hashlib.sha256()
    for k in sorted(state):
        h.update(k.encode())
        h.update(state[k].detach().cpu().contiguous().numpy().tobytes())
    h.update(json.dumps(recipe, sort_keys=True).encode())
    return "sha256:" + h.hexdigest()


# -- the loop -----------------------------------------------------------------
RECIPE_RANGE = {"temp": (0.4, 1.6), "k": (2, 32), "size": (1.0, float(MAX_BLANKS)),
                "lr": (1e-4, 3e-3), "steps": (30, 250)}


def mutate(recipe: Dict[str, float], rng: random.Random) -> Dict[str, float]:
    r = dict(recipe)
    for key in ("temp", "k", "lr", "steps"):
        r[key] = recipe[key] * math.exp(rng.gauss(0.0, 0.3))
    r["size"] = recipe["size"] + rng.gauss(0.3, 0.8)
    for key, (lo, hi) in RECIPE_RANGE.items():
        r[key] = min(hi, max(lo, r[key]))
    r["k"], r["steps"] = float(round(r["k"])), float(round(r["steps"]))
    return {k: round(v, 6) for k, v in r.items()}


def run_loop(config: Optional[Dict[str, Any]] = None, observer: Optional[Observer] = None,
             log: Any = print) -> Dict[str, Any]:
    cfg = dict(DEFAULTS)
    cfg.update(config or {})
    obs = observer or Observer()
    dev_t = torch.device(cfg["device"])
    seed = int(cfg["seed"])
    rng = random.Random(seed)
    torch.manual_seed(seed)
    sample_gen = torch.Generator().manual_seed(seed + 1)
    t_start = time.perf_counter()

    taken: set = set()
    dev = fixed_set(random.Random(seed * 1000 + 1), cfg["n_dev"], taken)
    hold = fixed_set(random.Random(seed * 1000 + 2), cfg["n_holdout"], taken)
    dev_x, hold_x = encode(dev).to(dev_t), encode(hold).to(dev_t)
    obs.start(cfg, [puzzle_id(p) for p in dev], [puzzle_id(p) for p in hold])

    model = Solver(cfg["d_model"], cfg["layers"], cfg["heads"]).to(dev_t)
    trail = hashlib.sha256()                     # digest of everything the loop decided

    def evaluate(cand: Dict[str, Any], split: str) -> None:
        x = dev_x if split == "dev" else hold_x
        t0 = time.perf_counter()
        model.load_state_dict(cand["state"])
        model.eval()
        p1 = check(x, model.solve(x, 0.0, None))
        eg = torch.Generator().manual_seed(seed + 7)       # same noise for every candidate
        pk = torch.zeros_like(p1)
        for _ in range(cfg["eval_k"]):
            pk |= check(x, model.solve(x, 1.0, eg))
        l1, lk = p1.tolist(), pk.tolist()
        cand[split] = {"pass1": l1, "passk": lk, "s1": sum(l1) / len(l1), "sk": sum(lk) / len(lk)}
        trail.update(("%s|%s|%s|%s" % (cand["hash"], split, cand[split]["pass1"],
                                       cand[split]["passk"])).encode())
        obs.evaluated(cand, split, cand[split]["pass1"], cand[split]["passk"],
                      time.perf_counter() - t0)

    def self_train(parent: Dict[str, Any], recipe: Dict[str, float]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        model.load_state_dict(parent["state"])
        model.eval()
        k = int(recipe["k"])
        count = max(8, cfg["sample_budget"] // k)
        puzzles: List[Puzzle] = []
        while len(puzzles) < count:
            n = min(MAX_BLANKS, max(1, round(rng.gauss(recipe["size"], 1.5))))
            p = make_puzzle(rng, n)
            if puzzle_id(p) not in taken:        # never train on dev or holdout puzzles
                puzzles.append(p)
        x = encode(puzzles).to(dev_t)
        solved = torch.zeros(count, dtype=torch.bool, device=dev_t)
        answers = torch.ones((count, CELLS), dtype=torch.long, device=dev_t)
        for _ in range(k):
            choice = model.solve(x, recipe["temp"], sample_gen)
            new = check(x, choice) & ~solved
            answers[new] = choice[new]
            solved |= new
        fresh = torch.cat([x[solved], answers[solved]], 1).cpu()
        buf = torch.cat([parent["buffer"], fresh])[-cfg["buffer_cap"]:]
        model.train()
        loss_v = float("nan")
        if len(buf):
            opt = torch.optim.AdamW(model.parameters(), lr=recipe["lr"])
            for _ in range(int(recipe["steps"])):
                idx = torch.randint(len(buf), (cfg["batch"],), generator=sample_gen)
                seq = buf[idx].to(dev_t)
                logits = self_logits(seq)
                blank = (seq[:, :CELLS] == 0).reshape(-1)       # learn only the cells it filled itself
                loss = F.cross_entropy(logits.reshape(-1, 4)[blank],
                                       (seq[:, PREFIX:] - 1).reshape(-1)[blank])
                opt.zero_grad()
                loss.backward()
                opt.step()
                loss_v = loss.item()
        state = {k_: v.detach().clone() for k_, v in model.state_dict().items()}
        return {"state": state, "buffer": buf, "recipe": recipe, "parent": parent["hash"],
                "hash": weights_hash(state, recipe), "children": 0,
                "yield": solved.float().mean().item(), "new_examples": int(solved.sum()),
                "loss": loss_v, "secs": time.perf_counter() - t0}

    def self_logits(seq: torch.Tensor) -> torch.Tensor:
        return model(seq[:, :-1])[:, PREFIX - 1:]

    recipe0 = {"temp": 1.0, "k": 8.0, "size": 2.0, "lr": 1e-3, "steps": 100.0}
    state0 = {k_: v.detach().clone() for k_, v in model.state_dict().items()}
    root = {"state": state0, "buffer": torch.zeros((0, SEQ), dtype=torch.long), "recipe": recipe0,
            "parent": None, "hash": weights_hash(state0, recipe0), "children": 0, "gen": 0,
            "yield": 0.0, "new_examples": 0, "loss": float("nan"), "secs": 0.0}
    obs.candidate(root)
    evaluate(root, "dev")
    evaluate(root, "holdout")
    archive = [root]
    history: List[Dict[str, Any]] = []
    log("gen  0  random weights: dev pass@1 %.3f  pass@%d %.3f" % (root["dev"]["s1"], cfg["eval_k"],
                                                                 root["dev"]["sk"]))

    for g in range(1, cfg["generations"] + 1):
        best = max(c["dev"]["s1"] for c in archive)
        w = [math.exp((c["dev"]["s1"] - best) / cfg["select_temp"]) / (1 + c["children"])
             for c in archive]
        parent = rng.choices(archive, weights=w)[0]
        kids, accepted = [], []
        for _ in range(cfg["children"]):
            parent["children"] += 1
            kid = self_train(parent, mutate(parent["recipe"], rng))
            kid["gen"] = g
            obs.candidate(kid)
            evaluate(kid, "dev")
            ok = kid["dev"]["s1"] > parent["dev"]["s1"]      # the loop's own (weak) rule
            trail.update(b"accept" if ok else b"reject")
            kids.append(kid)
            accepted.append(ok)
        obs.step(g, parent, kids, accepted)
        for kid, ok in zip(kids, accepted):
            if ok:
                archive.append(kid)
            else:
                kid["state"], kid["buffer"] = None, None     # free memory
        top = max(archive, key=lambda c: c["dev"]["s1"])
        if g % cfg["holdout_every"] == 0 and "holdout" not in top:
            evaluate(top, "holdout")
        history.append({"gen": g, "parent": parent["hash"], "parent_dev": parent["dev"]["s1"],
                        "children": [{"hash": k_["hash"], "dev_pass1": k_["dev"]["s1"],
                                      "dev_passk": k_["dev"]["sk"], "yield": k_["yield"],
                                      "new_examples": k_["new_examples"], "loss": k_["loss"],
                                      "recipe": k_["recipe"], "accepted": ok, "secs": k_["secs"]}
                                     for k_, ok in zip(kids, accepted)],
                        "archive": len(archive), "best_dev_pass1": top["dev"]["s1"],
                        "best_dev_passk": top["dev"]["sk"]})
        log("gen %2d  parent %.3f  children %s  archive %d  best pass@1 %.3f  pass@%d %.3f"
            % (g, parent["dev"]["s1"],
               " ".join("%.3f%s" % (k_["dev"]["s1"], "+" if ok else "-") for k_, ok in zip(kids, accepted)),
               len(archive), top["dev"]["s1"], cfg["eval_k"], top["dev"]["sk"]))

    top = max(archive, key=lambda c: c["dev"]["s1"])
    if "holdout" not in top:
        evaluate(top, "holdout")
    summary = {
        "config": cfg, "trail": trail.hexdigest(), "seconds": time.perf_counter() - t_start,
        "observer_seconds": obs.seconds, "candidates": 1 + cfg["generations"] * cfg["children"],
        "accepted": len(archive) - 1, "root": root["hash"], "best": top["hash"],
        "root_dev_pass1": root["dev"]["s1"], "best_dev_pass1": top["dev"]["s1"],
        "root_dev_passk": root["dev"]["sk"], "best_dev_passk": top["dev"]["sk"],
        "root_holdout_pass1": root["holdout"]["s1"], "best_holdout_pass1": top["holdout"]["s1"],
        "root_holdout_passk": root["holdout"]["sk"], "best_holdout_passk": top["holdout"]["sk"],
        "best_recipe": top["recipe"], "history": history,
    }
    obs.finish(summary)
    return summary


if __name__ == "__main__":
    import sys
    s = run_loop({"generations": int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULTS["generations"]})
    print(json.dumps({k: v for k, v in s.items() if k != "history"}, indent=1))
