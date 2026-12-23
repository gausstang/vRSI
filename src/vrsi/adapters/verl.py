"""Per-sample validation files of a verl training as ``artifact`` and ``eval`` records.

With ``trainer.validation_data_dir`` set, verl writes ``<global step>.jsonl`` into
that directory at every validation: one line per generated sample with ``input``
(the prompt text), ``output``, ``gts``, ``score`` (the reward of the sample),
``step`` and the extra numbers the reward function returned.

The lines carry no id that stays with a sample over the steps (the ``uid`` of verl
0.11.0.dev is a new value at every validation), so a sample is known by its prompt:
the item id is the SHA-256 of the ``input`` text, and the text itself is never stored. What is
written, all marked as imported:

* One ``artifact`` of kind ``weights`` per step. The files hold no weights, so the
  artifact id is the hash of a name (run name and step), and the label says so.
  The parent is the step before it in the directory; the files do not state it, so
  ``parents`` is marked as inferred.
* One item index per distinct set of prompts (normally one for the whole run).
* Per step one ``eval`` with the number of every sample. Where a prompt occurs
  several times in a step (``val_kwargs.n`` above 1, or a prompt that is in the
  data twice), each further occurrence goes into a further ``eval``; ``seed``
  holds the position of the occurrence (1, 2, ...).

That is the path of each validation sample over the training steps:
``vrsi items STORE --metric score``. No decision is written (verl makes none) and
no loss or reward curve is read.

Not read: the generated output, the ground truth and every field but the one
chosen.

Nothing here imports or runs verl. Written against the source of verl 0.9.0
(``RayPPOTrainer._write_generations``).
"""

from __future__ import annotations

import json
import math
import os
import re
from typing import Any, Dict, List

from ..core.ids import content_hash
from ..core.schema import NAME

__all__ = ["read_verl", "record_verl", "ADAPTER_NAME", "OBSERVES", "DEFAULT_METRIC"]

#: Name and reach this importer declares in the ``adapter`` record.
ADAPTER_NAME = "verl-validation"
OBSERVES = ("artifact", "eval")
DEFAULT_METRIC = "score"
_STEP_FILE = re.compile(r"(\d+)\.jsonl")


def _replicates(path: str, metric: str) -> Dict[str, Any]:
    """The samples of one file: per occurrence of a prompt, prompt hash -> number."""
    out: List[Dict[str, float]] = []
    seen: Dict[str, int] = {}
    skipped = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                entry = None
            text = entry.get("input") if isinstance(entry, dict) else None
            value = entry.get(metric) if isinstance(entry, dict) else None
            if (not isinstance(text, str) or isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value)):
                skipped += 1
                continue
            item = content_hash(text.encode("utf-8"))
            occurrence = seen.get(item, 0)
            seen[item] = occurrence + 1
            if occurrence == len(out):
                out.append({})
            out[occurrence][item] = float(value)
    return {"replicates": out, "skipped": skipped}


def read_verl(directory: str, *, metric: str = DEFAULT_METRIC, lower_is_better: bool = False) -> Dict[str, Any]:
    """Read every ``<step>.jsonl`` of a validation directory. Nothing is written.

    Returns ``steps`` (in step order, each with ``step`` and ``replicates``, a list
    of maps from prompt hash to number), ``metrics``, ``skipped`` (lines without a
    text ``input`` or without a number in the field *metric*) and ``samples`` (the
    number of distinct prompts).
    """
    if not re.fullmatch(NAME, metric):
        raise ValueError("%r cannot be a metric name in the store" % metric)
    if not os.path.isdir(directory):
        raise ValueError("%s is not a directory" % directory)
    names = sorted((int(m.group(1)), n) for n in os.listdir(directory) for m in [_STEP_FILE.fullmatch(n)] if m)
    steps = []
    skipped = 0
    samples: Dict[str, None] = {}
    for step, name in names:
        got = _replicates(os.path.join(directory, name), metric)
        skipped += got["skipped"]
        if got["replicates"]:
            steps.append({"step": step, "replicates": got["replicates"]})
            samples.update(dict.fromkeys(got["replicates"][0]))
    if not steps:
        raise ValueError("%s holds no <step>.jsonl file with a text input and a number in the field %r"
                         % (directory, metric))
    return {"steps": steps, "skipped": skipped, "samples": len(samples),
            "metrics": [{"name": metric, "lower_is_better": lower_is_better, "score_type": "continuous"}]}


def record_verl(rec: Any, got: Dict[str, Any]) -> Dict[str, int]:
    """Write what :func:`read_verl` returned into the store of recorder *rec*.

    The run of *rec* must declare ``got["metrics"]``. Returns the counts written.
    """
    rec.declare_adapter(ADAPTER_NAME, via="files", observes=OBSERVES)
    metric = got["metrics"][0]["name"]
    out = {"steps": len(got["steps"]), "artifacts": 0, "evals": 0, "scores": 0}
    before: List[str] = []
    for s in got["steps"]:
        art: str = rec.artifact(
            "verl/%s/step %d" % (rec.run, s["step"]), kind="weights", parents=before, src="imp",
            inferred=["parents"] if before else [],
            label="step %d (hash of this name; the validation files hold no weights)" % s["step"])
        before = [art]
        out["artifacts"] += 1
        # sorted: the set of prompts is one index whatever order a step's file lists them in
        index = rec.item_index("dev", sorted(s["replicates"][0]), src="imp")
        for position, scores in enumerate(s["replicates"]):
            rec.eval(art, index, scores, metric=metric, evaluator="verl-validation", seed=position + 1, src="imp")
            out["evals"] += 1
            out["scores"] += len(scores)
    return out
