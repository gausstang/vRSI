"""Starting point for a new adapter: ``vrsi adapter new NAME`` writes two files.

``NAME_adapter.py`` holds the adapter class and ``test_NAME_adapter.py`` holds a
small stand-in loop plus the contract test. The test passes as written, so the
work that is left is to replace the stand-in loop with the real one and to fill
the hooks with what the real loop reports.
"""

from __future__ import annotations

import os
import re
from typing import List

from ..core.schema import ADAPTER_VIA, NAME, Str

__all__ = ["write_adapter", "module_name"]

_ADAPTER = '''"""vRSI adapter for {name}: reports what the loop did, beside the loop."""

from vrsi.sdk import Adapter


class {cls}(Adapter):
    name = "{name}"
    version = "0.1"
    via = "{via}"            # callback | files | protocol | api
    # Record types this adapter reports. Whatever is not listed here is shown by
    # the dashboard as outside the adapter's reach, not as "nothing happened".
    observes = ("artifact", "eval", "decision")

    # Hooks: methods named on_... are what the loop (or its callback) calls.
    # They return nothing to the loop, and an error inside one never reaches it.

    def on_start(self, item_ids):
        """The loop is about to start; item_ids are the ids of its evaluation items."""
        self.dev = self.rec.item_index("dev", item_ids)

    def on_candidate(self, text, parent_text, results, accepted):
        """The loop made a candidate from a parent, scored it per item and decided."""
        parent = self.rec.artifact(parent_text, kind="prompt")
        cand = self.rec.artifact(text, kind="prompt", parents=[parent])
        self.rec.eval(cand, self.dev, results, metric="acc")
        self.rec.decide(cand, "accept" if accepted else "reject", base=parent, metric="acc")
'''

_TEST = '''"""Contract test of {cls}. Run with pytest, or directly: python {test_file}"""

import random

from vrsi.sdk.testing import check_adapter

from {module} import {cls}


def stand_in_loop(adapter=None, seed=0, rounds=6):
    """A stand-in for your loop. Replace it with a call of the real loop: same seed,
    with and without the adapter. Return what the loop itself produced, as plain data."""
    rng = random.Random(seed)
    items = ["item-%d" % i for i in range(20)]
    if adapter is not None:
        adapter.on_start(items)
    best, best_score, history = "prompt 0", 0.0, []
    for r in range(1, rounds + 1):
        text = "prompt %d" % r
        results = [rng.random() < 0.3 + 0.08 * r for _ in items]
        score = sum(results) / len(results)
        accepted = score > best_score
        if adapter is not None:
            adapter.on_candidate(text, best, results, accepted)
        history.append((text, best, score, accepted))
        if accepted:
            best, best_score = text, score
    return history


def expected(history):
    """What the log must hold, taken from the loop's own outcome."""
    accepts = sum(1 for _text, _parent, _score, accepted in history if accepted)
    return {{
        "records": {{"eval": len(history), "decision": len(history)}},
        "verdicts": {{"accept": accepts, "reject": len(history) - accepts}},
        "means": [score for _text, _parent, score, _accepted in history],
    }}


def test_{ident}_adapter_keeps_the_contract():
    check_adapter({cls}, stand_in_loop, expect=expected).assert_ok()


if __name__ == "__main__":
    print(check_adapter({cls}, stand_in_loop, expect=expected))
'''


def module_name(name: str) -> str:
    """Python identifier for adapter *name* (``my-loop`` gives ``my_loop``)."""
    ident = re.sub(r"[^0-9a-zA-Z]+", "_", name).strip("_").lower()
    if not ident or ident[0].isdigit():
        raise ValueError("adapter name %r must contain a letter first, e.g. my-loop" % name)
    return ident


def write_adapter(name: str, directory: str = ".", via: str = "callback") -> List[str]:
    """Write the two starting files for adapter *name* into *directory* and return
    their paths. Existing files are never overwritten (``FileExistsError``)."""
    if via not in ADAPTER_VIA:
        raise ValueError("via must be one of %s" % ADAPTER_VIA)
    errs: List[str] = []
    Str(NAME, 128).check(name, "name", errs)  # the name goes into the log as it is
    if errs:
        raise ValueError("adapter %s; use letters, digits and . _ - , e.g. my-loop" % errs[0])
    ident = module_name(name)
    cls = "".join(p.capitalize() for p in ident.split("_")) + "Adapter"
    module, test_file = ident + "_adapter", "test_%s_adapter.py" % ident
    files = [(os.path.join(directory, module + ".py"), _ADAPTER),
             (os.path.join(directory, test_file), _TEST)]
    for path, _text in files:
        if os.path.exists(path):
            raise FileExistsError("%s already exists; nothing was written" % path)
    os.makedirs(directory, exist_ok=True)
    for path, text in files:
        with open(path, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(text.format(name=name, cls=cls, via=via, ident=ident, module=module,
                                 test_file=test_file))
    return [path for path, _text in files]
