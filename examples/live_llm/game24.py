"""The 24 game: puzzles, an exact checker and a brute-force solver. Standard library only."""

from __future__ import annotations

import ast
import random
import re
from fractions import Fraction
from typing import List, Optional, Sequence, Tuple

Puzzle = Tuple[int, int, int, int]
_OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b}


def puzzle_id(p: Sequence[int]) -> str:
    return " ".join(map(str, p))


def solve(nums: Sequence[int]) -> Optional[str]:
    """Return one expression that makes 24, or None."""
    def rec(items: List[Tuple[Fraction, str]]) -> Optional[str]:
        if len(items) == 1:
            return items[0][1] if items[0][0] == 24 else None
        for i in range(len(items)):
            for j in range(len(items)):
                if i == j:
                    continue
                (a, ea), (b, eb) = items[i], items[j]
                rest = [items[k] for k in range(len(items)) if k not in (i, j)]
                cands = [(a - b, "(%s - %s)" % (ea, eb))]
                if i < j:
                    cands += [(a + b, "(%s + %s)" % (ea, eb)), (a * b, "(%s * %s)" % (ea, eb))]
                if b != 0:
                    cands.append((a / b, "(%s / %s)" % (ea, eb)))
                for val, expr in cands:
                    out = rec(rest + [(val, expr)])
                    if out:
                        return out
        return None
    return rec([(Fraction(n), str(n)) for n in nums])


def make_puzzles(rng: random.Random, count: int, taken: set) -> List[Puzzle]:
    out: List[Puzzle] = []
    while len(out) < count:
        p = tuple(sorted(rng.randint(1, 13) for _ in range(4)))
        if puzzle_id(p) in taken or solve(p) is None:
            continue
        taken.add(puzzle_id(p))
        out.append(p)  # type: ignore[arg-type]
    return out


def extract_answer(text: str) -> Optional[str]:
    """The expression after the last 'ANSWER:' marker, cleaned of decoration."""
    text = re.sub(r"<think>.*?</think>", " ", text, flags=re.S)
    found = re.findall(r"ANSWER\s*[:：]\s*([^\n]+)", text, flags=re.I)
    if not found:
        return None
    expr = found[-1].strip().strip("`$*. ")
    expr = expr.replace("×", "*").replace("x", "*").replace("X", "*").replace("÷", "/").replace("−", "-")
    expr = expr.replace("[", "(").replace("]", ")").replace("\\times", "*").replace("\\div", "/")
    expr = re.sub(r"=\s*24\s*$", "", expr).strip()
    return expr[:200] or None


def check(nums: Sequence[int], expr: Optional[str]) -> Tuple[bool, str]:
    """Exact checker: each number used exactly once, only + - * / and parentheses, value 24."""
    if not expr:
        return False, "no ANSWER line"
    try:
        tree = ast.parse(expr, mode="eval")
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return False, "not a valid expression"
    leaves: List[int] = []

    def ev(node: ast.AST) -> Fraction:
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.Constant) and type(node.value) is int:
            leaves.append(node.value)
            return Fraction(node.value)
        raise ValueError("only numbers, + - * / and parentheses are allowed")
    try:
        value = ev(tree.body)
    except ZeroDivisionError:
        return False, "division by zero"
    except (ValueError, RecursionError) as e:
        return False, str(e)[:80]
    if sorted(leaves) != sorted(nums):
        return False, "must use exactly the numbers %s once each" % puzzle_id(nums)
    if value != 24:
        return False, "evaluates to %s, not 24" % value
    return True, "correct"
