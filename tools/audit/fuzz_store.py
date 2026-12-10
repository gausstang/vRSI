"""Damage a store at random and check that the damage is reported and nothing crashes.

Pass condition: every change to a ``log/*.jsonl`` file makes ``verify`` fail, and
no reader raises anything but ``StoreError``. Changes to the manifest and to
whitespace in a sidecar can go unnoticed (they are outside the hash chain); the
script counts them separately.
"""

import argparse
import collections
import logging
import os
import random
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _sample import write_sample_store  # noqa: E402

from vrsi.core.store import Store, StoreError  # noqa: E402
from vrsi.core.trace import LogIndex  # noqa: E402
from vrsi.core.view import View  # noqa: E402
from vrsi.dashboard.summary import overview, summarize  # noqa: E402

KINDS = ["flip", "delete", "insert", "truncate", "duplicate-line", "swap-lines", "drop-line"]


def mutate(rng: random.Random, data: bytes) -> bytes:
    kind = rng.choice(KINDS)
    buf = bytearray(data)
    if kind == "flip":
        buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
    elif kind == "delete":
        i = rng.randrange(len(buf))
        del buf[i:i + rng.randint(1, 20)]
    elif kind == "insert":
        i = rng.randrange(len(buf))
        buf[i:i] = bytes(rng.randrange(256) for _ in range(rng.randint(1, 8)))
    elif kind == "truncate":
        buf = buf[:rng.randrange(len(buf))]
    else:
        lines = data.split(b"\n")
        i = rng.randrange(max(1, len(lines) - 2))
        if kind == "duplicate-line":
            lines.insert(i, lines[i])
        elif kind == "swap-lines" and i + 1 < len(lines):
            lines[i], lines[i + 1] = lines[i + 1], lines[i]
        elif kind == "drop-line":
            del lines[i]
        buf = bytearray(b"\n".join(lines))
    return bytes(buf)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mutations", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    logging.disable(logging.CRITICAL)
    rng = random.Random(args.seed)
    work = tempfile.mkdtemp(prefix="vrsi-fuzz-")
    src = os.path.join(work, "src")
    write_sample_store(src)
    files = ["vrsi.json"] + sorted("log/" + f for f in os.listdir(os.path.join(src, "log")))
    readers = {"records": lambda st: list(st.records()), "View": View.load, "summarize": summarize,
               "overview": overview, "LogIndex": LogIndex, "head": lambda st: st.head()}
    done = 0
    undetected: collections.Counter = collections.Counter()
    crashes: collections.Counter = collections.Counter()
    for _ in range(args.mutations):
        dst = os.path.join(work, "m")
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src, dst)
        name = rng.choice(files)
        target = os.path.join(dst, *name.split("/"))
        with open(target, "rb") as fh:
            before = fh.read()
        after = mutate(rng, before)
        if after == before:
            continue
        with open(target, "wb") as fh:
            fh.write(after)
        done += 1
        group = name if name == "vrsi.json" else name.rsplit(".", 1)[1]
        try:
            st = Store(dst)
        except StoreError:
            continue  # a damaged manifest is refused: that is the report
        except Exception as exc:
            crashes[("Store", group, type(exc).__name__)] += 1
            continue
        try:
            if st.verify().ok:
                undetected[group] += 1
        except Exception as exc:
            crashes[("verify", group, type(exc).__name__)] += 1
        for label, reader in readers.items():
            try:
                reader(st)
            except StoreError:
                pass
            except Exception as exc:
                crashes[(label, group, type(exc).__name__)] += 1
    shutil.rmtree(work, ignore_errors=True)
    print("mutations applied: %d" % done)
    print("not reported by verify, by file type: %s" % dict(undetected))
    print("exceptions other than StoreError: %s" % dict(crashes))
    failed = bool(crashes) or undetected["jsonl"] > 0
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
