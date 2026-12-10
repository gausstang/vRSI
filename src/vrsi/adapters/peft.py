"""PEFT adapter directories (LoRA, QLoRA and relatives) as recorded facts.

A PEFT adapter is a directory with ``adapter_config.json`` and one weight file
(``adapter_model.safetensors`` or ``adapter_model.bin``). Hugging Face PEFT
writes it, and so do the tools built on it or compatible with it (LLaMA-Factory,
Axolotl, Unsloth ...), so reading the directory covers all of them without
importing any of them.

What a directory can and cannot tell:

* The adapter settings (method, rank, alpha, target modules ...) and the base
  model name are in ``adapter_config.json``.
* The quantisation of the base model during training is **not** in the
  directory. An adapter trained with QLoRA looks the same as one trained with
  LoRA. Quantisation is recorded only when it is observed live (see
  :mod:`vrsi.adapters.hf`) or given by the caller.
* ``trainer_state.json``, when the training tool left one, holds the logged
  loss curve. ``training_args.bin`` is a pickle and is never opened.

Nothing here imports ``peft``, ``transformers`` or ``torch``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

__all__ = ["config_dict", "peft_facts", "quant_facts", "model_name", "metric_key", "weights_file", "hash_file",
           "load_json", "state_facts",
           "read_adapter_dir", "record_adapter_dir", "CONFIG_NAME", "STATE_NAME", "ADAPTER_NAME", "OBSERVES"]

CONFIG_NAME = "adapter_config.json"
STATE_NAME = "trainer_state.json"
#: Name and reach this importer declares in the ``adapter`` record. It reads a finished
#: directory, so it cannot see how the training ended (no ``train_end``).
ADAPTER_NAME = "peft-dir"
OBSERVES = ("train", "train_log", "artifact")
#: Weight files in the order they are looked for, with the artifact kind each one means.
WEIGHT_FILES = (("adapter_model.safetensors", "adapter"), ("adapter_model.bin", "adapter"),
                ("model.safetensors", "weights"), ("pytorch_model.bin", "weights"))
_KEY_OK = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_HUB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)?")


def _plain(v: Any) -> Any:
    """An enum member as its value (``PeftType.LORA`` -> ``"LORA"``), anything else unchanged."""
    return getattr(v, "value", v)


def config_dict(obj: Any) -> Dict[str, Any]:
    """A config as a dict: a mapping as it is, an object through its ``to_dict()``,
    anything else as an empty dict."""
    if isinstance(obj, Mapping):
        return dict(obj)
    to_dict = getattr(obj, "to_dict", None)
    if callable(to_dict):
        d = to_dict()
        if isinstance(d, Mapping):
            return dict(d)
    return {}


def _names(v: Any) -> Optional[List[str]]:
    """``target_modules`` and ``modules_to_save``: a list or set of names, or one pattern."""
    if isinstance(v, str):
        return [v[:256]]
    if isinstance(v, (list, tuple, set, frozenset)):
        return sorted(str(x)[:256] for x in v)[:1024]
    return None


def _finite(v: float) -> bool:
    return not isinstance(v, bool) and v == v and abs(v) != float("inf")


def model_name(name: Any) -> Optional[str]:
    """The base model name as it may be stored: a hub id (``org/name``) unchanged, of
    anything else (a local path) only the last component, so that no directory with a
    user name in it enters the log."""
    if not isinstance(name, str) or not name.strip():
        return None
    name = name.strip()
    if _HUB_ID.fullmatch(name):
        return str(name[:256])
    last = [p for p in re.split(r"[\\/]+", name) if p]
    return last[-1][:256] if last else None


def peft_facts(config: Any) -> Optional[Dict[str, Any]]:
    """The ``peft`` object of a ``train`` record, from an adapter config (a dict as in
    ``adapter_config.json``, or a live PEFT config object). ``None`` when it names no
    PEFT method. Fields the config does not have are left out."""
    c = config_dict(config)
    ptype = _plain(c.get("peft_type"))
    if not isinstance(ptype, str) or not ptype:
        return None
    out: Dict[str, Any] = {"type": ptype[:32]}
    r = c.get("r")
    if isinstance(r, int) and not isinstance(r, bool) and r >= 0:
        out["r"] = r
    alpha, dropout = c.get("lora_alpha"), c.get("lora_dropout")
    if isinstance(alpha, (int, float)) and _finite(alpha):
        out["alpha"] = alpha
    if isinstance(dropout, (int, float)) and _finite(dropout) and 0 <= dropout <= 1:
        out["dropout"] = dropout
    for key, src in (("targets", "target_modules"), ("save", "modules_to_save")):
        names = _names(c.get(src))
        if names is not None:
            out[key] = names
    for key, src, cap in (("bias", "bias", 32), ("task", "task_type", 64)):
        v = _plain(c.get(src))
        if isinstance(v, str) and v:
            out[key] = v[:cap]
    for key, src in (("dora", "use_dora"), ("rslora", "use_rslora")):
        if isinstance(c.get(src), bool):
            out[key] = c[src]
    return out


def quant_facts(config: Any) -> Optional[Dict[str, Any]]:
    """The ``quant`` object of a ``train`` record, from a quantisation config (a dict or
    an object such as ``BitsAndBytesConfig``). ``None`` when it does not say how many
    bits the base model was loaded in."""
    c = config_dict(config)
    out: Dict[str, Any] = {}
    if c.get("load_in_4bit") is True:
        out["bits"] = 4
        for key, src in (("type", "bnb_4bit_quant_type"), ("compute", "bnb_4bit_compute_dtype")):
            v = c.get(src)
            if v is not None:
                out[key] = str(_plain(v)).replace("torch.", "")[:32]
        if isinstance(c.get("bnb_4bit_use_double_quant"), bool):
            out["double"] = c["bnb_4bit_use_double_quant"]
    elif c.get("load_in_8bit") is True:
        out["bits"] = 8
    elif isinstance(c.get("bits"), int) and not isinstance(c.get("bits"), bool) and 1 <= c["bits"] <= 64:
        out["bits"] = c["bits"]  # GPTQ, AWQ and similar configs name the bit width directly
    else:
        return None
    lib = _plain(c.get("quant_method"))
    if isinstance(lib, str) and lib:
        out["lib"] = lib[:64]
    return out


def weights_file(path: str) -> Optional[Tuple[str, str]]:
    """``(file name, artifact kind)`` of the single weight file in directory *path*, or
    ``None`` (no weight file, or weights split over several files, which are not hashed)."""
    for name, kind in WEIGHT_FILES:
        if os.path.isfile(os.path.join(path, name)):
            return name, kind
    return None


def hash_file(path: str, limit: Optional[int] = None) -> Optional[str]:
    """``sha256:<hex>`` of a file's bytes, read in blocks. ``None`` when the file is
    larger than *limit* bytes: hashing blocks the caller, so a training loop sets a limit."""
    if limit is not None and os.path.getsize(path) > limit:
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return "sha256:" + h.hexdigest()


def load_json(path: str) -> Dict[str, Any]:
    """A JSON file that holds an object, as a dict. ``ValueError`` when it holds anything else."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("%s does not hold a JSON object" % os.path.basename(path))
    return data


def metric_key(key: Any) -> str:
    """A logged metric name as a ``train_log.metrics`` key: characters the format does
    not allow in a key (such as ``/``) become ``_``; at most 64 characters."""
    k = re.sub(r"[^A-Za-z0-9_.-]", "_", str(key))[:64]
    return k if _KEY_OK.fullmatch(k) else "_"


def read_adapter_dir(path: str, hash_limit: Optional[int] = None) -> Dict[str, Any]:
    """Read what a PEFT adapter directory states. Returns a dict with

    * ``peft``, ``base_model``, ``base_rev``: from ``adapter_config.json``
    * ``file``, ``kind``, ``size``, ``hash``: the weight file (``hash`` is ``None``
      above *hash_limit*; all absent when there is no single weight file)
    * ``state``: ``steps`` planned, ``batch``, ``epochs`` and ``log`` (a list of
      ``(step, epoch, metrics)``), when ``trainer_state.json`` is present

    Raises ``FileNotFoundError`` when *path* has no ``adapter_config.json`` and
    ``ValueError`` when that file is not a PEFT adapter config.
    """
    cfg_path = os.path.join(path, CONFIG_NAME)
    cfg = load_json(cfg_path)
    facts = peft_facts(cfg)
    if facts is None:
        raise ValueError("%s has no peft_type: not a PEFT adapter config" % CONFIG_NAME)
    facts["config"] = hash_file(cfg_path)
    out: Dict[str, Any] = {"peft": facts}
    name = model_name(cfg.get("base_model_name_or_path"))
    if name:
        out["base_model"] = name
    if isinstance(cfg.get("revision"), str) and cfg["revision"]:
        out["base_rev"] = cfg["revision"][:128]
    found = weights_file(path)
    if found:
        full = os.path.join(path, found[0])
        out.update(file=found[0], kind=found[1], size=os.path.getsize(full),
                   hash=hash_file(full, hash_limit))
    state_path = os.path.join(path, STATE_NAME)
    if os.path.isfile(state_path):
        out["state"] = state_facts(load_json(state_path))
    return out


def state_facts(state: Dict[str, Any]) -> Dict[str, Any]:
    """What a ``trainer_state.json`` states: ``steps`` planned, ``batch``, ``epochs`` (each only
    when present) and ``log``, a list of ``(step, epoch, metrics)``."""
    out: Dict[str, Any] = {"log": []}
    for key, src, typ in (("steps", "max_steps", int), ("batch", "train_batch_size", int),
                          ("epochs", "num_train_epochs", (int, float))):
        v = state.get(src)
        if isinstance(v, typ) and not isinstance(v, bool) and v >= (1 if key == "batch" else 0):
            out[key] = v
    history = state.get("log_history")
    for entry in history if isinstance(history, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("step"), int) or entry["step"] < 0:
            continue
        epoch = entry.get("epoch")
        metrics = {metric_key(k): v for k, v in entry.items() if k not in ("step", "epoch")}
        out["log"].append((entry["step"], epoch if isinstance(epoch, (int, float)) else None, metrics))
    return out


def record_adapter_dir(rec: Any, path: str, *, base: Optional[str] = None,
                       quant: Optional[Dict[str, Any]] = None, label: Optional[str] = None,
                       gen: Optional[int] = None, hash_limit: Optional[int] = None) -> Dict[str, Any]:
    """Import a finished PEFT adapter directory into the store of recorder *rec*.

    Writes, all marked as imported (``src="imp"``): one ``train`` record with the
    adapter settings and base model name, one ``train_log`` record per entry of
    ``trainer_state.json`` if there is one, and one ``artifact`` record for the
    weight file, linked to the training. No ``train_end`` record is written: the
    directory does not say how the training ended.

    ``base`` is the artifact id of the base weights if it is recorded; ``quant``
    the quantisation used, which the directory cannot tell. Returns ``{"train":
    id, "artifact": id or None, "logs": count}``; the artifact is ``None`` when
    there is no single weight file or it is larger than *hash_limit*.
    """
    facts = read_adapter_dir(path, hash_limit)
    rec.declare_adapter(ADAPTER_NAME, via="files", observes=OBSERVES)
    state = facts.get("state", {})
    hp = {k: state[k] for k in ("batch", "epochs") if k in state}
    train = rec.train(base=base, base_model=facts.get("base_model"), base_rev=facts.get("base_rev"),
                      peft=facts["peft"], quant=quant, hp=hp or None, steps=state.get("steps"),
                      label=label, src="imp")
    out: Dict[str, Any] = {"train": train, "artifact": None, "logs": 0}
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
