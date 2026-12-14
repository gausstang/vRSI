"""The tasks the playbook loop can be run on. Standard library only.

A task gives the loop its items, the prompts, and an exact checker:

* ``game24``  the 24 game, puzzles generated here (the original example)
* ``gsm8k``   GSM8K grade-school maths word problems (Cobbe et al. 2021, MIT licence),
              read from a local copy of ``test.jsonl``; the numeric final answer is checked
              exactly. Nothing is downloaded.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple

import game24


class Game24:
    name = "game24"
    label = "24 game, self-written playbook"
    item_word = "puzzles"
    root_playbook = "No notes yet."
    solver_system = (
        "You play the 24 game. Combine the four given numbers into an expression that equals 24. "
        "Use every number exactly once. Only + - * / and parentheses are allowed. "
        "Keep your reasoning short. The last line of your reply must be:\nANSWER: <expression>\n\n"
        "Your playbook (notes you wrote for yourself):\n%s")
    proposer_system = (
        "You are improving your own playbook for the 24 game (make 24 from four numbers, each used "
        "exactly once, with + - * / and parentheses). The playbook is put in your system prompt when you "
        "play. Write general strategies and checks, not answers to particular puzzles. At most %d "
        "characters. Reply with the new playbook between <playbook> and </playbook>.")
    data_hash = ""

    def splits(self, seed: int, sizes: Dict[str, int]) -> Dict[str, List[Any]]:
        taken: set = set()
        return {name: game24.make_puzzles(random.Random(seed * 1000 + i), sizes[name], taken)
                for i, name in enumerate(("search", "dev", "holdout"))}

    def item_id(self, item: Any) -> str:
        return game24.puzzle_id(item)

    def user_message(self, item: Any) -> str:
        return "Numbers: %s" % game24.puzzle_id(item)

    def grade(self, item: Any, reply: str) -> Tuple[bool, str, str]:
        expr = game24.extract_answer(reply)
        ok, why = game24.check(item, expr)
        return ok, expr or "(none)", why

    def wrong_line(self, note: Tuple[str, str, str]) -> str:
        return "- numbers %s, answered %s: %s" % note

    def right_line(self, note: Tuple[str, str, str]) -> str:
        return "- numbers %s, answered %s" % note[:2]


_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?(?:/\d+)?")


def _number(text: str) -> Optional[Fraction]:
    m = _NUM.findall(text.replace("$", "").replace("€", "").replace("%", ""))
    if not m:
        return None
    try:
        return Fraction(m[-1].replace(",", ""))
    except (ValueError, ZeroDivisionError):
        return None


class Gsm8k:
    name = "gsm8k"
    label = "GSM8K maths word problems, self-written playbook"
    item_word = "problems"
    root_playbook = "No notes yet."
    solver_system = (
        "You solve grade-school maths word problems. Work step by step, briefly. "
        "The last line of your reply must be:\nANSWER: <number>\n(only the number, no units).\n\n"
        "Your playbook (notes you wrote for yourself):\n%s")
    proposer_system = (
        "You are improving your own playbook for solving grade-school maths word problems. The playbook "
        "is put in your system prompt when you solve problems. Write general strategies and checks, not "
        "answers to particular problems. At most %d characters. Reply with the new playbook between "
        "<playbook> and </playbook>.")
    retry_hint = ("Your answer %s is not correct. Read the problem again, check each step, and answer again. "
                  "The last line of your reply must be:\nANSWER: <number>")

    def __init__(self, path: str) -> None:
        with open(path, "rb") as fh:
            raw = fh.read()
        self.data_hash = "sha256:" + hashlib.sha256(raw).hexdigest()
        self.items: List[Dict[str, Any]] = []
        for i, line in enumerate(raw.decode("utf-8").splitlines()):
            if line.strip():
                rec = json.loads(line)
                gold = _number(rec["answer"].split("####")[-1])
                if gold is None:
                    raise ValueError("line %d of %s has no #### answer" % (i + 1, path))
                self.items.append({"id": "test-%04d" % i, "q": rec["question"], "gold": gold})

    def splits(self, seed: int, sizes: Dict[str, int]) -> Dict[str, List[Any]]:
        order = list(range(len(self.items)))
        random.Random(seed * 7919 + 13).shuffle(order)      # one fixed, seeded draw without overlap
        need = sum(sizes[k] for k in ("search", "dev", "holdout"))
        if need > len(order):
            raise ValueError("asked for %d problems, the file has %d" % (need, len(order)))
        out, pos = {}, 0
        for name in ("search", "dev", "holdout"):
            out[name] = [self.items[j] for j in order[pos:pos + sizes[name]]]
            pos += sizes[name]
        return out

    def item_id(self, item: Any) -> str:
        return item["id"]

    def user_message(self, item: Any) -> str:
        return item["q"]

    def grade(self, item: Any, reply: str) -> Tuple[bool, str, str]:
        text = re.sub(r"<think>.*?</think>", " ", reply, flags=re.S)
        found = re.findall(r"ANSWER\s*[:：]\s*([^\n]+)", text, flags=re.I)
        if not found:
            return False, "(none)", "no ANSWER line"
        got = _number(found[-1])
        if got is None:
            return False, found[-1].strip()[:40], "no number in the ANSWER line"
        shown = str(got) if got.denominator != 1 else str(got.numerator)
        return (got == item["gold"]), shown, ("correct" if got == item["gold"] else "wrong number")

    def wrong_line(self, note: Tuple[str, str, str]) -> str:
        return "- problem: %s\n  your answer %s was %s" % (self._q(note[0]), note[1], note[2])

    def right_line(self, note: Tuple[str, str, str]) -> str:
        return "- problem: %s\n  your answer %s was correct" % (self._q(note[0]), note[1])

    def _q(self, item_id: str) -> str:
        q = next(it["q"] for it in self.items if it["id"] == item_id)
        return " ".join(q.split())[:400]


def load(name: str, data: str = "") -> Any:
    if name == "game24":
        return Game24()
    if name == "gsm8k":
        if not data:
            raise SystemExit("--task gsm8k needs --data PATH/TO/test.jsonl")
        return Gsm8k(data)
    raise SystemExit("unknown task %r (game24, gsm8k)" % name)


def describe(task: Any, sizes: Dict[str, int]) -> Dict[str, Any]:
    return {"task": task.name, "data_sha256": task.data_hash, "sizes": dict(sizes)}
