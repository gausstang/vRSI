"""Output directories of a full fine-tuning as recorded facts.

A training that updates all weights (no PEFT adapter) leaves a directory with a
weight file (``model.safetensors`` or ``pytorch_model.bin``), the model's
``config.json`` and, when the tool is the Hugging Face ``Trainer`` or built on
it, a ``trainer_state.json`` with the logged loss curve. Reading the directory
needs none of the training libraries.

What a directory can and cannot tell:

* ``trainer_state.json`` holds the logged numbers. The ``Trainer`` writes it into
  each ``checkpoint-<step>`` directory, and into the output directory itself only
  when the training script asks for it. So when the directory given has none, the
  state of its highest-numbered checkpoint is read, and the result says which.
* ``config.json`` may name the path or hub id the model was loaded from
  (``_name_or_path``). That is where the weights came from, which is usually but
  not necessarily the base model, so a name taken from there is marked as inferred.
* How the training ended is not in the directory: no ``train_end`` is written.
* ``training_args.bin`` is a pickle and is never opened.

A directory with ``adapter_config.json`` is a PEFT adapter: :mod:`vrsi.adapters.peft`
reads those.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional

from . import peft as _peft

__all__ = ["read_train_dir", "record_train_dir", "MODEL_CONFIG_NAME", "ADAPTER_NAME", "OBSERVES"]

MODEL_CONFIG_NAME = "config.json"
#: Name and reach this importer declares in the ``adapter`` record.
ADAPTER_NAME = "train-dir"
OBSERVES = ("train", "train_log", "artifact")
_CHECKPOINT = re.compile(r"checkpoint-([0-9]{1,18})")


def _state_file(path: str) -> Optional[str]:
    """Path of the ``trainer_state.json`` to read for *path*, relative to it: its own,
    else the one of its highest-numbered ``checkpoint-<step>`` directory, else ``None``."""
    if os.path.isfile(os.path.join(path, _peft.STATE_NAME)):
        return _peft.STATE_NAME
    steps = []
    for name in os.listdir(path):
        m = _CHECKPOINT.fullmatch(name)
        if m and os.path.isfile(os.path.join(path, name, _peft.STATE_NAME)):
            steps.append((int(m.group(1)), name))
    return os.path.join(max(steps)[1], _peft.STATE_NAME) if steps else None


def read_train_dir(path: str, hash_limit: Optional[int] = None) -> Dict[str, Any]:
    """Read what the output directory of a full fine-tuning states. Returns a dict with

    * ``file``, ``kind``, ``size``, ``hash``: the weight file (``hash`` is ``None``
      above *hash_limit*; all absent when there is no single weight file)
    * ``state`` and ``state_file``: as :func:`vrsi.adapters.peft.state_facts` and the
      file it was read from, relative to *path*, when a ``trainer_state.json`` is found
    * ``loaded_from``: the model name in ``config.json``, when it has one

    Raises ``FileNotFoundError`` when *path* is not a directory and ``ValueError``
    when it is a PEFT adapter directory or has neither a weight file nor a trainer state.
    """
    if not os.path.isdir(path):
        raise FileNotFoundError("%s is not a directory" % path)
    if os.path.isfile(os.path.join(path, _peft.CONFIG_NAME)):
        raise ValueError("%s is a PEFT adapter directory (it has %s): import it with import-adapter"
                         % (path, _peft.CONFIG_NAME))
    out: Dict[str, Any] = {}
    found = _peft.weights_file(path)
    if found:
        full = os.path.join(path, found[0])
        out.update(file=found[0], kind=found[1], size=os.path.getsize(full),
                   hash=_peft.hash_file(full, hash_limit))
    state_file = _state_file(path)
    if state_file:
        out["state"] = _peft.state_facts(_peft.load_json(os.path.join(path, state_file)))
        out["state_file"] = state_file
    if not out:
        raise ValueError("%s has neither a weight file nor %s: nothing to import" % (path, _peft.STATE_NAME))
    cfg_path = os.path.join(path, MODEL_CONFIG_NAME)
    if os.path.isfile(cfg_path):
        name = _peft.model_name(_peft.load_json(cfg_path).get("_name_or_path"))
        if name:
            out["loaded_from"] = name
    return out


def record_train_dir(rec: Any, path: str, *, base: Optional[str] = None, base_model: Optional[str] = None,
                     label: Optional[str] = None, gen: Optional[int] = None,
                     hash_limit: Optional[int] = None) -> Dict[str, Any]:
    """Import the output directory of a full fine-tuning into the store of recorder *rec*.

    Writes, all marked as imported (``src="imp"``): one ``train`` record, one
    ``train_log`` record per entry of the trainer state if one is found, and one
    ``artifact`` record of kind ``weights`` for the weight file, linked to the
    training. ``base`` is the artifact id of the base weights if it is recorded.
    ``base_model`` is the name of the base model (of a local path only the last
    component is stored); without it the name in ``config.json`` is used and marked
    as inferred. Returns ``{"train": id,
    "artifact": id or None, "logs": count, "state_file": name or None}``.
    """
    facts = read_train_dir(path, hash_limit)
    rec.declare_adapter(ADAPTER_NAME, via="files", observes=OBSERVES)
    state = facts.get("state", {})
    hp = {k: state[k] for k in ("batch", "epochs") if k in state}
    given = _peft.model_name(base_model)
    inferred = ["base_model"] if given is None and "loaded_from" in facts else []
    train = rec.train(base=base, base_model=given or facts.get("loaded_from"), hp=hp or None,
                      steps=state.get("steps"), label=label, src="imp", inferred=inferred)
    out: Dict[str, Any] = {"train": train, "artifact": None, "logs": 0, "state_file": facts.get("state_file")}
    if train is None:
        return out
    for step, epoch, metrics in state.get("log", []):
        rec.train_log(train, step, metrics, epoch=epoch, src="imp")
        out["logs"] += 1
    if facts.get("hash"):
        out["artifact"] = rec.artifact(hash=facts["hash"], kind=facts["kind"],
                                       parents=[base] if base else [], op="train", gen=gen,
                                       label=label, train=train, src="imp")
    return out
