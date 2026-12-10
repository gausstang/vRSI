import json
import math
import random
import shutil
import subprocess

import pytest

from vrsi.core.canonical import CanonicalizationError, canonicalize, parse_strict

# RFC 8785 Appendix B: IEEE 754 bit patterns -> ECMAScript serialisation
RFC8785_NUMBERS = [
    ("0000000000000000", "0"),
    ("8000000000000000", "0"),
    ("0000000000000001", "5e-324"),
    ("8000000000000001", "-5e-324"),
    ("7fefffffffffffff", "1.7976931348623157e+308"),
    ("ffefffffffffffff", "-1.7976931348623157e+308"),
    # 2**53 and 2**68 are valid JCS but rejected by vRSI's I-JSON integer rule:
    # see test_rejects
    ("44b52d02c7e14af5", "9.999999999999997e+22"),
    ("44b52d02c7e14af6", "1e+23"),
    ("44b52d02c7e14af7", "1.0000000000000001e+23"),
    ("444b1ae4d6e2ef50", "1e+21"),
    ("3eb0c6f7a0b5ed8c", "9.999999999999997e-7"),
    ("3eb0c6f7a0b5ed8d", "0.000001"),
    ("41b3de4355555553", "333333333.3333332"),
    ("41b3de4355555554", "333333333.33333325"),
    ("41b3de4355555555", "333333333.3333333"),
    ("41b3de4355555556", "333333333.3333334"),
    ("41b3de4355555557", "333333333.33333343"),
    ("becbf647612f3696", "-0.0000033333333333333333"),
    ("43143ff3c1cb0959", "1424953923781206.2"),
]


def _f(hexbits):
    import struct
    return struct.unpack(">d", bytes.fromhex(hexbits))[0]


@pytest.mark.parametrize("bits,expected", RFC8785_NUMBERS)
def test_rfc8785_numbers(bits, expected):
    assert canonicalize(_f(bits)) == expected


def test_rfc8785_example_object():
    # RFC 8785 section 3.2.3 sorting example
    obj = {"€": "Euro Sign", "\r": "Carriage Return", "דּ": "Hebrew Letter Dalet With Dagesh",
           "1": "One", "\U0001f600": "Emoji: Grinning Face", "\u0080": "Control", "ö": "Latin Small Letter O With Diaeresis"}
    keys = [k for k in json.loads(canonicalize(obj))]
    assert keys == ["\r", "1", "\u0080", "ö", "€", "\U0001f600", "דּ"]


def test_string_escapes():
    s = "a\"b\\c\b\f\n\r\t\x00\x1f\x7f/ é😀"
    out = canonicalize(s)
    assert out == '"a\\"b\\\\c\\b\\f\\n\\r\\t\\u0000\\u001f\x7f/ é😀"'
    assert json.loads(out) == s


def test_structure_and_literals():
    assert canonicalize({"b": [1, 2.5, None, True, False], "a": {}}) == '{"a":{},"b":[1,2.5,null,true,false]}'
    assert canonicalize(1.0) == "1"
    assert canonicalize(-0.0) == "0"
    assert canonicalize(1e21) == "1e+21"
    assert canonicalize(1e-7) == "1e-7"
    assert canonicalize(123e-20) == "1.23e-18"
    assert canonicalize(0.1) == "0.1"


@pytest.mark.parametrize("bad", [9007199254740992.0, 1e20, float("nan"), float("inf"), -float("inf"), 2 ** 53, -(2 ** 53),
                                 "\ud800", {1: "x"}, object(), b"bytes"])
def test_rejects(bad):
    with pytest.raises(CanonicalizationError):
        canonicalize(bad)


def test_safe_int_boundary():
    assert canonicalize(2 ** 53 - 1) == "9007199254740991"


def test_parse_strict():
    with pytest.raises(ValueError):
        parse_strict('{"a":1,"a":2}')
    with pytest.raises(ValueError):
        parse_strict("[NaN]")
    assert parse_strict('{"a":[1,2]}') == {"a": [1, 2]}


def _random_floats(n, seed=1):
    import struct
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        x = struct.unpack(">d", rng.getrandbits(64).to_bytes(8, "big"))[0]
        if math.isfinite(x):
            out.append(x)
    out += [rng.uniform(-1e6, 1e6) for _ in range(n)] + [rng.random() for _ in range(n)]
    return out


def _ok(x):
    return not (x.is_integer() and 2 ** 53 - 1 < abs(x) < 1e21)


def test_roundtrip_exact():
    for x in _random_floats(3000):
        if _ok(x):
            assert float(canonicalize(x)) == x


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_matches_ecmascript():
    xs = [x for x in _random_floats(3000, seed=2) if _ok(x)]
    payload = json.dumps([repr(x) for x in xs])  # repr round-trips exactly
    js = ("const xs=JSON.parse(require('fs').readFileSync(0,'utf8'));"
          "process.stdout.write(JSON.stringify(xs.map(Number).map(String)))")
    out = subprocess.run(["node", "-e", js], input=payload, capture_output=True, text=True, check=True).stdout
    for x, s in zip(xs, json.loads(out)):
        assert canonicalize(x) == s, (x, s)
