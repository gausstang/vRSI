"""RFC 8785 JSON Canonicalization Scheme (JCS), pure standard library.

Every vRSI log line is written in its canonical form, so the bytes on disk are
exactly the bytes that are hashed. Any language with SHA-256 can verify a log
by hashing raw lines; no re-serialisation is needed.

Restrictions beyond plain JSON (I-JSON, RFC 7493, which JCS requires):

* integers must satisfy ``|n| <= 2**53 - 1``; larger values must be strings
  (this includes integral floats in ``(2**53-1, 1e21)``, which serialise as
  plain digit strings);
* floats must be finite (no NaN / Infinity);
* strings must be valid Unicode (no lone surrogates);
* object keys must be strings and unique (guaranteed by ``dict``).
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Tuple

__all__ = ["canonicalize", "canonical_bytes", "CanonicalizationError", "MAX_SAFE_INT"]

MAX_SAFE_INT = 2**53 - 1


class CanonicalizationError(ValueError):
    """Raised when a value cannot be represented in canonical I-JSON."""


_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


# Characters that cannot be copied into a JSON string as they are: the quote, the
# backslash, control characters and surrogates (which are invalid on their own).
_NEEDS_WORK = re.compile(r'["\\\x00-\x1f\ud800-\udfff]')


def _encode_str(s: str) -> str:
    if _NEEDS_WORK.search(s) is None:  # the common case, checked at C speed
        return '"' + s + '"'
    out = ['"']
    for ch in s:
        esc = _ESCAPES.get(ch)
        if esc is not None:
            out.append(esc)
            continue
        o = ord(ch)
        if o < 0x20:
            out.append("\\u%04x" % o)
        elif 0xD800 <= o <= 0xDFFF:
            raise CanonicalizationError("lone surrogate U+%04X in string" % o)
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _encode_float(x: float) -> str:
    """Serialise a finite float exactly like ECMAScript Number.prototype.toString."""
    if not math.isfinite(x):
        raise CanonicalizationError("non-finite number %r is not allowed" % x)
    if x == 0.0:
        return "0"  # also covers -0.0
    sign = "-" if x < 0 else ""
    r = repr(abs(x))  # shortest round-trip digits (PEP 3101 / David Gay)
    if "e" in r or "E" in r:
        mant, exp_s = r.lower().split("e")
        exp = int(exp_s)
    else:
        mant, exp = r, 0
    if "." in mant:
        int_part, frac_part = mant.split(".")
    else:
        int_part, frac_part = mant, ""
    digits = (int_part + frac_part).lstrip("0")
    # value = 0.digits * 10**n  (ECMAScript notation: s * 10**(n-k))
    lead_zeros = len(int_part + frac_part) - len((int_part + frac_part).lstrip("0"))
    n = len(int_part) + exp - lead_zeros
    digits = digits.rstrip("0")
    k = len(digits)
    if k <= n <= 21:
        res = digits + "0" * (n - k)
    elif 0 < n <= 21:
        res = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        res = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        es = ("+" if e >= 0 else "-") + str(abs(e))
        if k == 1:
            res = digits + "e" + es
        else:
            res = digits[0] + "." + digits[1:] + "e" + es
    return sign + res


def _sort_key(s: str) -> bytes:
    # RFC 8785 sorts keys by UTF-16 code units; big-endian UTF-16 byte order
    # compares identically.
    try:
        return s.encode("utf-16-be")
    except UnicodeEncodeError as exc:
        raise CanonicalizationError("invalid key %r" % s) from exc


def _encode(value: Any, out: List[str]) -> None:
    if value is None:
        out.append("null")
    elif value is True:
        out.append("true")
    elif value is False:
        out.append("false")
    elif isinstance(value, int):
        if abs(value) > MAX_SAFE_INT:
            raise CanonicalizationError(
                "integer %d exceeds 2**53-1; encode it as a string" % value
            )
        out.append(str(int(value)))
    elif isinstance(value, float):
        if value.is_integer() and MAX_SAFE_INT < abs(value) < 1e21:
            # would be written as a plain digit string that parsers read as an
            # unsafe integer; I-JSON (RFC 7493) forbids such integers
            raise CanonicalizationError(
                "integral number %r exceeds 2**53-1; encode it as a string" % value)
        out.append(_encode_float(value))
    elif isinstance(value, str):
        out.append(_encode_str(value))
    elif isinstance(value, (list, tuple)):
        out.append("[")
        first = True
        for item in value:
            if not first:
                out.append(",")
            first = False
            _encode(item, out)
        out.append("]")
    elif isinstance(value, dict):
        out.append("{")
        first = True
        for key in sorted(value.keys(), key=_check_key):
            if not first:
                out.append(",")
            first = False
            out.append(_encode_str(key))
            out.append(":")
            _encode(value[key], out)
        out.append("}")
    else:
        raise CanonicalizationError("type %s is not JSON-serialisable" % type(value).__name__)


def _check_key(k: Any) -> bytes:
    if not isinstance(k, str):
        raise CanonicalizationError("object keys must be strings, got %r" % (k,))
    return _sort_key(k)


def canonicalize(value: Any) -> str:
    """Return the RFC 8785 canonical JSON text of *value*."""
    out: List[str] = []
    _encode(value, out)
    return "".join(out)


def canonical_bytes(value: Any) -> bytes:
    """Return the canonical UTF-8 bytes of *value*."""
    return canonicalize(value).encode("utf-8")


def parse_strict(text: str) -> Any:
    """Parse JSON rejecting duplicate keys, NaN/Infinity literals and numbers too large for a double."""

    def _pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        d: Dict[str, Any] = {}
        for k, v in pairs:
            if k in d:
                raise CanonicalizationError("duplicate key %r" % k)
            d[k] = v
        return d

    def _bad_const(name: str) -> Any:
        raise CanonicalizationError("%s is not valid JSON" % name)

    def _float(text: str) -> float:
        x = float(text)
        if not math.isfinite(x):  # e.g. 1e400 would silently become infinity
            raise CanonicalizationError("number %s is out of range" % text)
        return x

    return json.loads(text, object_pairs_hook=_pairs, parse_constant=_bad_const, parse_float=_float)
