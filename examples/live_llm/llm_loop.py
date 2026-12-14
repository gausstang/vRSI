"""A self-improvement loop around a real local language model.

The model plays the 24 game (make 24 from four numbers). It carries a
"playbook": notes on how to play, placed in its own system prompt. In every
generation the same model reads the playbook of an archived candidate together
with puzzles that candidate failed, and writes a better playbook. A child is
tried on a small search set first; only if it beats its parent there is it
evaluated on the dev set, and it enters the archive when it beats the parent
on dev too. A holdout set is evaluated for the first and the final best
candidate only and never used for decisions.

The loop talks to an OpenAI-compatible endpoint on this machine (Ollama,
llama.cpp, vLLM, LM Studio ...). It refuses any address that is not loopback.
Every model reply is stored in a local cache file, so a run can be resumed and
replayed exactly.

The loop knows nothing about vRSI. It reports events to an observer object and
never reads anything back from it.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

import game24
import tasks

DEFAULTS: Dict[str, Any] = {
    "seed": 1, "generations": 10, "children": 2, "n_search": 24, "n_dev": 100, "n_holdout": 150,
    "parallel": 4, "solver_temperature": 0.0, "proposer_temperature": 0.8,
    "solver_max_tokens": 1024, "proposer_max_tokens": 2048, "playbook_chars": 1500,
    "select_temp": 0.05, "model": "mock", "retry": False,
}
ROOT_PLAYBOOK = "No notes yet."
SOLVER_SYSTEM = (
    "You play the 24 game. Combine the four given numbers into an expression that equals 24. "
    "Use every number exactly once. Only + - * / and parentheses are allowed. "
    "Keep your reasoning short. The last line of your reply must be:\nANSWER: <expression>\n\n"
    "Your playbook (notes you wrote for yourself):\n%s")
PROPOSER_SYSTEM = (
    "You are improving your own playbook for the 24 game (make 24 from four numbers, each used "
    "exactly once, with + - * / and parentheses). The playbook is put in your system prompt when you "
    "play. Write general strategies and checks, not answers to particular puzzles. At most %d "
    "characters. Reply with the new playbook between <playbook> and </playbook>.")


class Observer:
    """Receives loop events. The base class does nothing."""

    seconds = 0.0

    def start(self, cfg: Dict[str, Any], splits: Dict[str, List[str]]) -> None: ...
    def candidate(self, cand: Dict[str, Any]) -> None: ...
    def model_calls(self, role: str, artifact: Optional[str], calls: List[Dict[str, Any]]) -> None: ...
    def evaluated(self, cand: Dict[str, Any], split: str, results: List[bool], secs: float,
                  tokens: Dict[str, int]) -> None: ...
    def step(self, gen: int, parent: Dict[str, Any], children: List[Dict[str, Any]],
             proposals: int) -> None: ...
    def retried(self, cand: Dict[str, Any], split: str, results: Dict[str, bool], hints: Dict[str, str],
                secs: float, tokens: Dict[str, int]) -> None: ...
    def finish(self, summary: Dict[str, Any]) -> None: ...


class ReplayMiss(RuntimeError):
    """The replayed loop asked for a model call the recorded run never made."""


# -- model access -------------------------------------------------------------
def require_loopback(base_url: str) -> None:
    host = urllib.parse.urlparse(base_url).hostname or ""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("refusing %r: the endpoint must be on this machine (127.0.0.1 / localhost)"
                         % base_url)


def short_model_name(name: str) -> str:
    """A model served from a local folder is named by the folder only, never by its full path."""
    if name.startswith(("/", "~", ".")) or (len(name) > 2 and name[1] == ":"):
        return os.path.basename(name.rstrip("/\\")) or name
    return name


class HttpModel:
    """OpenAI-compatible chat completions on localhost. Standard library only."""

    def __init__(self, base_url: str, model: str, timeout: float = 600.0,
                 extra: Optional[Dict[str, Any]] = None) -> None:
        require_loopback(base_url)
        self.url, self.model, self.timeout = base_url.rstrip("/") + "/chat/completions", model, timeout
        self.extra = dict(extra or {})   # more request fields, e.g. to switch thinking off
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never via a proxy

    def __call__(self, messages: List[Dict[str, str]], temperature: float, max_tokens: int,
                 seed: int) -> Dict[str, Any]:
        fields = {"model": self.model, "messages": messages, "temperature": temperature,
                  "max_tokens": max_tokens, "seed": seed, "stream": False}
        fields.update(self.extra)
        body = json.dumps(fields).encode()
        req = urllib.request.Request(self.url, body, {"Content-Type": "application/json"})
        last: Optional[Exception] = None
        for attempt in range(3):
            try:
                t0 = time.perf_counter()
                with self.opener.open(req, timeout=self.timeout) as fh:
                    resp = json.loads(fh.read().decode("utf-8"))
                msg = resp["choices"][0]["message"]
                return {"content": msg.get("content") or "", "usage": resp.get("usage") or {},
                        "finish": resp["choices"][0].get("finish_reason") or "",
                        "model": short_model_name(str(resp.get("model") or self.model)),
                        "latency_ms": 1000.0 * (time.perf_counter() - t0)}
            except (urllib.error.URLError, OSError, KeyError, IndexError, ValueError) as e:
                last = e
                time.sleep(2.0 * (attempt + 1))
        raise RuntimeError("model endpoint failed three times: %r" % (last,))


class MockModel:
    """A fake model for testing the plumbing without a GPU. Not a language model."""

    HINTS = ["factor", "fraction", "target 24", "check", "pairs", "subtract"]
    model = "mock"

    def __init__(self, answers: Optional[Dict[str, str]] = None) -> None:
        self.answers = answers or {}      # question -> correct answer, for word-problem tasks

    def __call__(self, messages: List[Dict[str, str]], temperature: float, max_tokens: int,
                 seed: int) -> Dict[str, Any]:
        system, user = messages[0]["content"], messages[-1]["content"]
        key = system + "|" + user + ("|%s" % messages[1]["content"] if len(messages) > 2 else "")
        h = int(hashlib.sha256((key + "|%d" % seed).encode()).hexdigest(), 16)
        u = (h % 10 ** 6) / 10 ** 6
        if system.startswith("You are improving"):
            m = re.search(r"<current>\n(.*?)\n</current>", user, re.S)
            old = m.group(1) if m else ""
            new = "%s\nRemember: %s." % (old, self.HINTS[h % len(self.HINTS)])
            text = new if u < 0.15 else "<playbook>%s</playbook>" % new
        elif self.answers:
            question = messages[1]["content"]
            skill = 0.3 + 0.09 * sum(1 for k in self.HINTS if k in system) + 0.3 * (len(messages) > 2)
            text = "Short reasoning.\nANSWER: %s" % (self.answers.get(question, "0") if u < skill else "-1")
        else:
            nums = [int(x) for x in re.findall(r"\d+", user)][:4]
            skill = 0.2 + 0.09 * sum(1 for k in self.HINTS if k in system)
            sol = game24.solve(nums)
            text = "Short reasoning.\nANSWER: %s" % (sol if u < skill else "%d+%d+%d+%d" % tuple(nums))
        return {"content": text, "usage": {"prompt_tokens": len(system + user) // 4,
                                           "completion_tokens": len(text) // 4},
                "finish": "stop", "model": "mock", "latency_ms": 1.0}


class CachedModel:
    """Stores every reply in a JSONL file. In replay mode the model is never called."""

    def __init__(self, model: Any, path: str, replay: bool = False) -> None:
        self.model, self.path, self.replay = model, path, replay
        self.lock = threading.Lock()
        self.data: Dict[str, Dict[str, Any]] = {}
        self.live_calls = 0
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        rec = json.loads(line)
                        self.data[rec["key"]] = rec["reply"]

    def __call__(self, messages: List[Dict[str, str]], temperature: float, max_tokens: int,
                 seed: int) -> Dict[str, Any]:
        key = hashlib.sha256(json.dumps([getattr(self.model, "model", "?"), messages, temperature,
                                         max_tokens, seed], sort_keys=True).encode()).hexdigest()
        with self.lock:
            hit = self.data.get(key)
        if hit is not None:
            return hit
        if self.replay:
            raise ReplayMiss("replay asked for a model call that the recorded run did not make")
        reply = self.model(messages, temperature, max_tokens, seed)
        with self.lock:
            self.data[key] = reply
            self.live_calls += 1
            with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"key": key, "reply": reply}, sort_keys=True) + "\n")
        return reply


# -- the loop -----------------------------------------------------------------
def text_hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_loop(config: Dict[str, Any], model: Any, observer: Optional[Observer] = None,
             log: Any = print, task: Any = None) -> Dict[str, Any]:
    cfg = dict(DEFAULTS)
    cfg.update(config)
    obs = observer or Observer()
    task = task or tasks.Game24()
    seed = int(cfg["seed"])
    rng = random.Random(seed)
    t_start = time.perf_counter()
    puzzles = task.splits(seed, {name: cfg["n_" + name] for name in ("search", "dev", "holdout")})
    obs.start(cfg, {k: [task.item_id(p) for p in v] for k, v in puzzles.items()})
    trail = hashlib.sha256()
    pool = ThreadPoolExecutor(max_workers=int(cfg["parallel"]))
    totals = {"calls": 0, "in": 0, "out": 0}

    def count(calls: List[Dict[str, Any]]) -> Dict[str, int]:
        tok = {"in": sum(int(c["usage"].get("prompt_tokens") or 0) for c in calls),
               "out": sum(int(c["usage"].get("completion_tokens") or 0) for c in calls)}
        totals["calls"] += len(calls)
        totals["in"] += tok["in"]
        totals["out"] += tok["out"]
        return tok

    def evaluate(cand: Dict[str, Any], split: str) -> None:
        t0 = time.perf_counter()
        system = task.solver_system % cand["playbook"]

        def one(p: Any) -> Dict[str, Any]:
            return model([{"role": "system", "content": system},
                          {"role": "user", "content": task.user_message(p)}],
                         cfg["solver_temperature"], cfg["solver_max_tokens"], seed)
        replies = list(pool.map(one, puzzles[split]))          # order is the puzzle order
        results, notes = [], []
        for p, r in zip(puzzles[split], replies):
            ok, shown, why = task.grade(p, r["content"])
            results.append(ok)
            notes.append((task.item_id(p), shown, why))
        cand[split] = {"results": results, "score": sum(results) / len(results), "notes": notes,
                       "replies": [r["content"] for r in replies]}
        trail.update(("%s|%s|%s" % (cand["hash"], split, results)).encode())
        tok = count(replies)
        obs.model_calls("evaluator", cand["hash"], replies)
        obs.evaluated(cand, split, results, time.perf_counter() - t0, tok)

    def retry(cand: Dict[str, Any], split: str) -> None:
        """Second attempt at the items the candidate got wrong, told only that its answer was wrong."""
        t0 = time.perf_counter()
        system = task.solver_system % cand["playbook"]
        first = cand[split]
        todo = [(p, first["replies"][i], first["notes"][i][1]) for i, p in enumerate(puzzles[split])
                if not first["results"][i]]

        def one(job: Any) -> Dict[str, Any]:
            p, reply, shown = job
            return model([{"role": "system", "content": system},
                          {"role": "user", "content": task.user_message(p)},
                          {"role": "assistant", "content": reply},
                          {"role": "user", "content": task.retry_hint % shown}],
                         cfg["solver_temperature"], cfg["solver_max_tokens"], seed)
        replies = list(pool.map(one, todo))
        results, hints = {}, {}
        for (p, _reply, shown), r in zip(todo, replies):
            results[task.item_id(p)] = task.grade(p, r["content"])[0]
            hints[task.item_id(p)] = task.retry_hint % shown
        cand[split + "_retry"] = {"tried": len(todo), "fixed": sum(results.values())}
        trail.update(("%s|%s-retry|%s" % (cand["hash"], split, sorted(results.items()))).encode())
        tok = count(replies)
        obs.model_calls("evaluator", cand["hash"], replies)
        obs.retried(cand, split, results, hints, time.perf_counter() - t0, tok)

    def propose(parent: Dict[str, Any], gen: int, slot: int) -> Optional[Dict[str, Any]]:
        notes = parent["search"]["notes"]
        wrong = [n for n in notes if n[2] != "correct"]
        right = [n for n in notes if n[2] == "correct"]
        rng.shuffle(wrong)
        rng.shuffle(right)
        lines = ["Current playbook:", "<current>", parent["playbook"], "</current>", "",
                 "It solved %d of %d practice %s. Some it got wrong:" % (len(right), len(notes), task.item_word)]
        lines += [task.wrong_line(n) for n in wrong[:6]]
        if right:
            lines += ["", "Some it got right:"] + [task.right_line(n) for n in right[:3]]
        lines += ["", "Write a better playbook."]
        reply = model([{"role": "system", "content": task.proposer_system % cfg["playbook_chars"]},
                       {"role": "user", "content": "\n".join(lines)}],
                      cfg["proposer_temperature"], cfg["proposer_max_tokens"],
                      seed * 100000 + gen * 100 + slot)
        count([reply])
        text = re.sub(r"<think>.*?</think>", " ", reply["content"], flags=re.S)
        m = re.search(r"<playbook>(.*?)</playbook>", text, re.S)
        book = m.group(1).strip()[:cfg["playbook_chars"]] if m else ""
        if not book or text_hash(book) in known:
            obs.model_calls("proposer", None, [reply])
            trail.update(b"no-candidate")
            return None
        cand = {"playbook": book, "hash": text_hash(book), "parent": parent["hash"], "gen": gen,
                "children": 0, "verdict": None, "gate": None}
        known.add(cand["hash"])
        obs.candidate(cand)
        obs.model_calls("proposer", cand["hash"], [reply])
        return cand

    root = {"playbook": task.root_playbook, "hash": text_hash(task.root_playbook), "parent": None, "gen": 0,
            "children": 0, "verdict": "accept", "gate": None}
    known = {root["hash"]}
    obs.candidate(root)
    for split in ("search", "dev", "holdout"):
        evaluate(root, split)
    archive = [root]
    history: List[Dict[str, Any]] = []
    log("gen  0  no playbook: search %.3f  dev %.3f  holdout %.3f"
        % (root["search"]["score"], root["dev"]["score"], root["holdout"]["score"]))

    for g in range(1, cfg["generations"] + 1):
        best = max(c["dev"]["score"] for c in archive)
        w = [math.exp((c["dev"]["score"] - best) / cfg["select_temp"]) / (1 + c["children"])
             for c in archive]
        parent = rng.choices(archive, weights=w)[0]
        kids: List[Dict[str, Any]] = []
        for slot in range(cfg["children"]):
            parent["children"] += 1
            kid = propose(parent, g, slot)
            if kid is None:
                continue
            evaluate(kid, "search")
            if kid["search"]["score"] <= parent["search"]["score"]:
                kid["verdict"], kid["gate"] = "reject", "search-gain"
            else:
                evaluate(kid, "dev")
                kid["gate"] = "dev-gain"
                kid["verdict"] = "accept" if kid["dev"]["score"] > parent["dev"]["score"] else "reject"
            trail.update(("%s|%s" % (kid["hash"], kid["verdict"])).encode())
            kids.append(kid)
        obs.step(g, parent, kids, cfg["children"])
        archive += [k for k in kids if k["verdict"] == "accept"]
        top = max(archive, key=lambda c: c["dev"]["score"])
        history.append({"gen": g, "parent": parent["hash"], "proposals": cfg["children"],
                        "children": [{"hash": k["hash"], "verdict": k["verdict"], "gate": k["gate"],
                                      "search": k["search"]["score"],
                                      "dev": k["dev"]["score"] if "dev" in k else None,
                                      "chars": len(k["playbook"])} for k in kids],
                        "archive": len(archive), "best_dev": top["dev"]["score"]})
        log("gen %2d  parent dev %.3f  children %s  archive %d  best dev %.3f  (%d model calls so far)"
            % (g, parent["dev"]["score"],
               " ".join("s%.2f%s" % (k["search"]["score"], "/d%.2f%s" % (k["dev"]["score"], "+" if
                        k["verdict"] == "accept" else "-") if "dev" in k else "-") for k in kids)
               or "(no valid proposal)", len(archive), top["dev"]["score"], totals["calls"]))

    top = max(archive, key=lambda c: c["dev"]["score"])
    if "holdout" not in top:
        evaluate(top, "holdout")
    if cfg.get("retry") and getattr(task, "retry_hint", None):
        for c in ([root, top] if top is not root else [root]):   # reported only, never used to decide
            retry(c, "holdout")
            log("retry on holdout, %s: %d wrong answers asked again, %d now correct"
                % ("start" if c is root else "best", c["holdout_retry"]["tried"], c["holdout_retry"]["fixed"]))
    pool.shutdown()
    summary = {
        "config": cfg, "trail": trail.hexdigest(), "seconds": time.perf_counter() - t_start,
        "observer_seconds": obs.seconds, "model_calls": totals["calls"], "tokens_in": totals["in"],
        "tokens_out": totals["out"], "candidates": len(known), "accepted": len(archive) - 1,
        "root": root["hash"], "best": top["hash"], "best_playbook": top["playbook"],
        "root_dev": root["dev"]["score"], "best_dev": top["dev"]["score"],
        "root_holdout": root["holdout"]["score"], "best_holdout": top["holdout"]["score"],
        "history": history,
        "task": tasks.describe(task, {n: cfg["n_" + n] for n in ("search", "dev", "holdout")}),
        "retry": {("start" if c is root else "best"): c.get("holdout_retry") for c in (root, top)
                  if c.get("holdout_retry")},
    }
    obs.finish(summary)
    return summary
