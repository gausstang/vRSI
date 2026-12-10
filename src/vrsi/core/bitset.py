"""Portable bitsets for per-item binary results.

Encoding (normative): item ``i`` is bit ``i % 8`` (least significant bit first)
of byte ``i // 8``; the byte string is little-endian and padded with zero bits
to a whole byte; on the wire it is standard base64 with ``=`` padding
(RFC 4648 section 4). This never depends on the host byte order, so a log
written on an ARM board verifies byte-for-byte on x86.
"""

from __future__ import annotations

import base64
import binascii
from typing import Iterable, List, Sequence, Tuple, Union

__all__ = ["Bitset", "popcount"]


def popcount(x: int) -> int:
    # int.bit_count() is 3.10+; bin().count works on every supported Python.
    return bin(x).count("1")


class Bitset:
    __slots__ = ("n", "value")

    def __init__(self, n: int, value: int = 0) -> None:
        if n < 0:
            raise ValueError("n must be >= 0")
        if value < 0 or value >> n:
            raise ValueError("value has bits set beyond n=%d" % n)
        self.n = n
        self.value = value

    @classmethod
    def from_bools(cls, bits: Iterable[object]) -> "Bitset":
        digits = []
        for i, b in enumerate(bits):
            if not isinstance(b, (bool, int)) or b not in (0, 1, True, False):
                raise ValueError("item %d is not a boolean/0/1: %r" % (i, b))
            digits.append("1" if b else "0")
        # One linear-time conversion (item 0 is the lowest bit, so the text is reversed);
        # setting bits one by one copies the whole integer each time, which is quadratic.
        digits.reverse()
        return cls(len(digits), int("".join(digits), 2) if digits else 0)

    @classmethod
    def from_indices(cls, n: int, indices: Iterable[int]) -> "Bitset":
        raw = bytearray((n + 7) // 8)
        for i in indices:
            if not 0 <= i < n:
                raise ValueError("index %d out of range for n=%d" % (i, n))
            raw[i >> 3] |= 1 << (i & 7)
        return cls(n, int.from_bytes(raw, "little"))

    @classmethod
    def decode(cls, b64: str, n: int) -> "Bitset":
        try:
            raw = base64.b64decode(b64.encode("ascii"), validate=True)
        except (binascii.Error, UnicodeEncodeError) as exc:
            raise ValueError("invalid base64 bitset") from exc
        if len(raw) != (n + 7) // 8:
            raise ValueError("bitset has %d bytes, expected %d for n=%d"
                             % (len(raw), (n + 7) // 8, n))
        value = int.from_bytes(raw, "little")
        if value >> n:
            raise ValueError("padding bits beyond n=%d must be zero" % n)
        return cls(n, value)

    def encode(self) -> str:
        raw = self.value.to_bytes((self.n + 7) // 8, "little")
        return base64.b64encode(raw).decode("ascii")

    def __len__(self) -> int:
        return self.n

    def __getitem__(self, i: int) -> bool:
        if not 0 <= i < self.n:
            raise IndexError(i)
        return bool((self.value >> i) & 1)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Bitset) and other.n == self.n and other.value == self.value

    def __hash__(self) -> int:
        return hash((self.n, self.value))

    def __repr__(self) -> str:
        return "Bitset(n=%d, ones=%d)" % (self.n, self.count())

    def count(self) -> int:
        return popcount(self.value)

    def _digits(self) -> str:
        """Binary digits, item 0 first, up to the highest set bit ("" when no bit is set)."""
        return bin(self.value)[:1:-1] if self.value else ""

    def to_bools(self) -> List[bool]:
        digits = self._digits()
        return [d == "1" for d in digits] + [False] * (self.n - len(digits))

    def indices(self) -> List[int]:
        return [i for i, d in enumerate(self._digits()) if d == "1"]

    def _check(self, other: "Bitset") -> None:
        if other.n != self.n:
            raise ValueError("bitsets have different lengths %d != %d" % (self.n, other.n))

    def and_not(self, other: "Bitset") -> "Bitset":
        self._check(other)
        return Bitset(self.n, self.value & ~other.value & ((1 << self.n) - 1))

    def __and__(self, other: "Bitset") -> "Bitset":
        self._check(other)
        return Bitset(self.n, self.value & other.value)

    def __or__(self, other: "Bitset") -> "Bitset":
        self._check(other)
        return Bitset(self.n, self.value | other.value)


def discordant(base: Bitset, cand: Bitset,
               mask: Union[Bitset, Sequence[int]] = ()) -> Tuple[int, int, int]:
    """Return ``(n, n10, n01)`` for paired binary results.

    ``n10`` counts items the baseline solved and the candidate failed
    (regressions); ``n01`` counts items the candidate fixed. ``n`` is the number
    of paired items. An optional mask (a bitset, or a sequence of item positions)
    restricts to items both runs evaluated; an empty sequence means all items.
    """
    if base.n != cand.n:
        raise ValueError("bitsets have different lengths")
    if isinstance(mask, Bitset):
        base._check(mask)
        m = mask.value
    elif mask:
        m = Bitset.from_indices(base.n, mask).value
    else:
        m = (1 << base.n) - 1
    n10 = popcount(base.value & ~cand.value & m)
    n01 = popcount(cand.value & ~base.value & m)
    return popcount(m), n10, n01
