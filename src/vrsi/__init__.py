"""vRSI: Visible and Verifiable Recursive Self-Improvement.

A local-only, zero-dependency library that records the data flow of a
recursive self-improvement (RSI) loop as a tamper-evident event log, computes
the paired per-item facts behind every decision, and lets the loop reuse that
data without leaking held-out information.

Quick start::

    import vrsi
    with vrsi.Recorder("./vrsi-store", run="exp-1") as rec:
        dev = rec.item_index("dev", ["q1", "q2", "q3"])
        a = rec.artifact("prompt v1", kind="prompt")
        rec.eval(a, dev, [True, False, False], metric="acc")
        b = rec.artifact("prompt v2", kind="prompt", parents=[a], op="rewrite")
        rec.eval(b, dev, [True, True, False], metric="acc")
        print(rec.facts(b, base=a, metric="acc"))   # per split: n, scores, gained, lost, p
"""

from ._version import __version__
from .core.bitset import Bitset
from .core.canonical import canonical_bytes, canonicalize
from .core.ids import content_hash, uuid7
from .core.recorder import ItemIndex, Recorder
from .core.schema import FORMAT_VERSION, ValidationError, validate_record
from .core.stats import BettingEProcess, PairedStats, pass_at_k
from .core.store import LogWriter, Store, StoreError
from .templates import attach

__all__ = [
    "__version__", "FORMAT_VERSION", "Recorder", "ItemIndex", "Store", "LogWriter",
    "StoreError", "ValidationError", "validate_record", "canonicalize", "canonical_bytes",
    "Bitset", "PairedStats", "BettingEProcess", "pass_at_k", "content_hash", "uuid7",
    "attach",
]
