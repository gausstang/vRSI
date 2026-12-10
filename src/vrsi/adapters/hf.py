"""Record a Hugging Face ``Trainer`` run (full fine-tuning, LoRA, QLoRA) as it happens.

Usage::

    from vrsi.adapters.hf import trainer_callback
    cb = trainer_callback(rec, base=base_id)
    trainer = Trainer(model=model, args=args, train_dataset=ds, callbacks=[cb])
    trainer.train()
    model.save_pretrained("out/adapter")
    cb.record_output("out/adapter")        # the trained adapter as an artifact

``SFTTrainer`` (TRL) and the tools that drive a ``Trainer`` take the same callback.

What is recorded: one ``train`` record when training begins (adapter settings read
from ``model.peft_config``, quantisation read from ``model.config.quantization_config``,
hyperparameters, example count, parameter counts), one ``train_log`` record each
time the trainer logs (loss, learning rate, eval metrics), one ``artifact`` record
per saved checkpoint that is a single weight file, and one ``train_end`` record
when training finishes. A training that raises writes no ``train_end``.

The callback only reads. It never changes the trainer's control flow, and a
recording problem is logged and counted in ``rec.errors``, never raised, whatever
``strict`` says. ``transformers`` is imported only when the callback is created,
by which time the caller has imported it anyway.
"""

from __future__ import annotations

import functools
import logging
import os
import sys
import time
from typing import Any, Callable, Dict, Optional

from . import peft as _peft

__all__ = ["trainer_callback", "DEFAULT_HASH_LIMIT", "ADAPTER_NAME", "OBSERVES"]

log = logging.getLogger("vrsi")

#: Weight files larger than this are not hashed while training runs (1 GiB): hashing
#: blocks the training loop. Such a checkpoint gets no artifact record.
DEFAULT_HASH_LIMIT = 1 << 30
#: What this adapter declares in the log (see ``vrsi.sdk``): its name and the record types it reports.
ADAPTER_NAME = "hf-trainer"
OBSERVES = ("train", "train_log", "train_end", "artifact")


def _quiet(fn: Callable[..., None]) -> Callable[..., None]:
    """Run an event handler so that it can never disturb the trainer: it returns
    ``None`` (the trainer keeps its own control object) and never raises."""
    @functools.wraps(fn)
    def inner(self: "_Hooks", *args: Any, **kwargs: Any) -> None:
        before = self.rec.errors
        try:
            fn(self, *args, **kwargs)
        except Exception:  # bypass rule: training continues whatever recording does; counted and logged
            self.rec.count_error(before)
            log.exception("vrsi: trainer callback failed to record (training continues)")
    return inner


def _number(v: Any, lo: float) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and lo <= v < float("inf")


def _hyperparameters(args: Any) -> Dict[str, Any]:
    """The ``hp`` object from ``TrainingArguments``; an attribute that is missing or
    has no usable value is left out."""
    hp: Dict[str, Any] = {}
    for key, attr, lo, whole in (("lr", "learning_rate", 0, False), ("epochs", "num_train_epochs", 0, False),
                                 ("max_steps", "max_steps", 1, True),  # -1 means "not set"
                                 ("batch", "per_device_train_batch_size", 1, True),
                                 ("grad_accum", "gradient_accumulation_steps", 1, True),
                                 ("weight_decay", "weight_decay", 0, False),
                                 ("warmup", "warmup_steps", 0, False),
                                 ("max_grad_norm", "max_grad_norm", 0, False)):
        v = getattr(args, attr, None)
        if _number(v, lo) and (not whole or isinstance(v, int)):
            hp[key] = v
    for key, attr in (("optimizer", "optim"), ("scheduler", "lr_scheduler_type")):
        v = getattr(getattr(args, attr, None), "value", getattr(args, attr, None))
        if isinstance(v, str) and v:
            hp[key] = v[:64]
    for flag in ("bf16", "fp16"):
        if getattr(args, flag, False) is True:
            hp["precision"] = flag
            break
    seed = getattr(args, "seed", None)
    if isinstance(seed, int) and not isinstance(seed, bool):
        hp["seed"] = seed
    return hp


def _active_peft_config(model: Any) -> Any:
    """The config of the adapter being trained, or ``None`` for a model without PEFT."""
    configs = getattr(model, "peft_config", None)
    if not isinstance(configs, dict) or not configs:
        return None
    active = getattr(model, "active_adapter", None)
    if isinstance(active, str) and active in configs:
        return configs[active]
    return configs[sorted(configs)[0]]


def _param_counts(model: Any) -> Optional[Dict[str, int]]:
    total = trainable = 0
    for p in model.parameters():
        n = int(p.numel())
        total += n
        if p.requires_grad:
            trainable += n
    return {"total": total, "trainable": trainable} if total else None


class _Hooks:
    """The event handlers. :func:`trainer_callback` combines them with
    ``transformers.TrainerCallback``, which supplies the events not handled here."""

    def __init__(self, rec: Any, base: Optional[str], data: Optional[str], label: Optional[str],
                 hash_limit: Optional[int]) -> None:
        self.rec = rec
        self.base = base
        self.data = data
        self.label = label
        self.hash_limit = hash_limit
        #: id of the ``train`` record of the training in progress (``None`` before the
        #: first training and when that record could not be written)
        self.train_id: Optional[str] = None
        self._t0 = 0.0

    @_quiet
    def on_train_begin(self, args: Any, state: Any, control: Any, model: Any = None,
                       train_dataloader: Any = None, **kwargs: Any) -> None:
        self.train_id = None
        self._t0 = time.perf_counter()
        if not getattr(state, "is_world_process_zero", True):
            return  # distributed training: one record, from the main process
        cfg = _active_peft_config(model)
        model_cfg = getattr(model, "config", None)
        body: Dict[str, Any] = {
            "base": self.base, "label": self.label, "hp": _hyperparameters(args),
            "peft": _peft.peft_facts(cfg) if cfg is not None else None,
            "quant": _peft.quant_facts(getattr(model_cfg, "quantization_config", None)),
            "base_model": _peft.model_name(_peft.config_dict(cfg).get("base_model_name_or_path")
                                           or getattr(model_cfg, "_name_or_path", None)),
        }
        if model is not None:
            body["params"] = _param_counts(model)
            device = getattr(model, "device", None)
            if device is not None:
                body["device"] = str(device)[:64]
        data: Dict[str, Any] = {}
        dataset = getattr(train_dataloader, "dataset", None)
        if dataset is not None and hasattr(dataset, "__len__"):
            data["n"] = len(dataset)
        fingerprint = getattr(dataset, "_fingerprint", None)  # set by the `datasets` library
        if isinstance(fingerprint, str) and fingerprint:
            data["fingerprint"] = fingerprint[:128]
        if self.data:
            data["artifact"] = self.data
        body["data"] = data
        steps = getattr(state, "max_steps", None)
        if isinstance(steps, int) and steps > 0:
            body["steps"] = steps
        tf = sys.modules.get("transformers")
        if tf is not None:
            body["trainer"] = {"name": "transformers", "version": str(getattr(tf, "__version__", ""))[:64]}
        self.train_id = self.rec.train(**body)

    @_quiet
    def on_log(self, args: Any, state: Any, control: Any, logs: Any = None, **kwargs: Any) -> None:
        if self.train_id is None or not isinstance(logs, dict):
            return
        metrics = {_peft.metric_key(k): v for k, v in logs.items() if k not in ("epoch", "step")}
        epoch = getattr(state, "epoch", None)
        self.rec.train_log(self.train_id, int(getattr(state, "global_step", 0)), metrics,
                           epoch=epoch if _number(epoch, 0) else None)

    @_quiet
    def on_save(self, args: Any, state: Any, control: Any, **kwargs: Any) -> None:
        if self.train_id is None:
            return
        step = int(getattr(state, "global_step", 0))
        self._record_dir(os.path.join(str(args.output_dir), "checkpoint-%d" % step),
                         "checkpoint-%d" % step)

    @_quiet
    def on_train_end(self, args: Any, state: Any, control: Any, **kwargs: Any) -> None:
        if self.train_id is None:
            return
        epoch = getattr(state, "epoch", None)
        self.rec.train_end(self.train_id, outcome="ok", steps=int(getattr(state, "global_step", 0)),
                           epoch=epoch if _number(epoch, 0) else None,
                           secs=time.perf_counter() - self._t0)

    def _record_dir(self, path: str, label: Optional[str]) -> Optional[str]:
        found = _peft.weights_file(path) if os.path.isdir(path) else None
        if not found:
            return None
        digest = _peft.hash_file(os.path.join(path, found[0]), self.hash_limit)
        if digest is None:
            return None
        recorded: str = self.rec.artifact(hash=digest, kind=found[1],
                                          parents=[self.base] if self.base else [],
                                          op="train", label=label, train=self.train_id)
        return recorded

    def record_output(self, path: str, label: Optional[str] = None) -> Optional[str]:
        """Record the weight file saved in directory *path* (for example by
        ``model.save_pretrained``) as the artifact this training produced, and return
        its id. ``None`` when there is no single weight file there, it is larger than
        the hash limit, or no training was recorded. Never raises."""
        if self.train_id is None:
            return None
        before = self.rec.errors
        try:
            return self._record_dir(path, label or self.label)
        except Exception:  # bypass rule: training continues whatever recording does; counted and logged
            self.rec.count_error(before)
            log.exception("vrsi: could not record the training output (nothing else is affected)")
            return None


def trainer_callback(rec: Any, *, base: Optional[str] = None, data: Optional[str] = None,
                     label: Optional[str] = None,
                     hash_limit: Optional[int] = DEFAULT_HASH_LIMIT) -> Any:
    """A ``transformers.TrainerCallback`` that records training into recorder *rec*.

    ``base`` is the artifact id of the weights trained from and ``data`` the
    artifact id of the training data, if they are recorded. ``hash_limit`` is the
    largest weight file, in bytes, that is hashed during training (``None``: no
    limit). The returned object also has ``train_id`` and ``record_output(path)``.
    """
    from transformers import TrainerCallback

    class VrsiTrainerCallback(_Hooks, TrainerCallback):  # type: ignore[misc]
        pass

    before = rec.errors
    try:
        rec.declare_adapter(ADAPTER_NAME, via="callback", observes=OBSERVES)
    except Exception:  # bypass rule: training continues whatever recording does; counted and logged
        rec.count_error(before)
        log.exception("vrsi: could not record what the trainer callback observes (training continues)")
    return VrsiTrainerCallback(rec, base, data, label, hash_limit)
