"""Normative record schema for the vRSI log format, version ``vrsi/0.1``.

The single source of truth is the ``RECORD_TYPES`` table below. From it we

* validate records strictly (unknown fields are errors), and
* generate the published JSON Schema (draft 2020-12).

Semantic rules that JSON Schema cannot express (e.g. ``len(items) == n``) are
checked by :func:`validate_record` and listed in ``docs/data-format.md``.
"""

from __future__ import annotations

import base64
import binascii
import math
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .canonical import MAX_SAFE_INT

FORMAT_VERSION = "vrsi/0.1"
SCHEMA_ID = "https://vrsi.dev/schema/vrsi-0.1.schema.json"

__all__ = ["FORMAT_VERSION", "RECORD_TYPES", "validate_record", "validate_enc_line",
           "json_schema", "ValidationError"]


class ValidationError(ValueError):
    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = list(errors)
        super().__init__("; ".join(self.errors[:5]) + (" ..." if len(self.errors) > 5 else ""))


# ----------------------------------------------------------------- type DSL

class T:
    description = ""

    def check(self, v: Any, path: str, errs: List[str]) -> None:  # pragma: no cover
        raise NotImplementedError

    def schema(self) -> Dict[str, Any]:  # pragma: no cover
        raise NotImplementedError


class Str(T):
    def __init__(self, pattern: Optional[str] = None, max_len: int = 4096,
                 min_len: int = 0, description: str = "") -> None:
        self.pattern = re.compile(pattern) if pattern else None
        self.pattern_src = pattern
        self.max_len, self.min_len = max_len, min_len
        self.description = description

    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if not isinstance(v, str):
            errs.append("%s: expected string" % path)
            return
        if not self.min_len <= len(v) <= self.max_len:
            errs.append("%s: length %d outside [%d, %d]" % (path, len(v), self.min_len, self.max_len))
        if self.pattern and not self.pattern.fullmatch(v):
            errs.append("%s: %r does not match %s" % (path, v[:80], self.pattern_src))

    def schema(self) -> Dict[str, Any]:
        s: Dict[str, Any] = {"type": "string", "maxLength": self.max_len}
        if self.min_len:
            s["minLength"] = self.min_len
        if self.pattern_src:
            s["pattern"] = "^(?:" + self.pattern_src + ")$"
        return s


class Int(T):
    def __init__(self, minimum: int = -MAX_SAFE_INT, maximum: int = MAX_SAFE_INT,
                 description: str = "") -> None:
        self.minimum, self.maximum = minimum, maximum
        self.description = description

    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if isinstance(v, bool) or not isinstance(v, int):
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            else:
                errs.append("%s: expected integer" % path)
                return
        if not self.minimum <= v <= self.maximum:
            errs.append("%s: %d outside [%d, %d]" % (path, v, self.minimum, self.maximum))

    def schema(self) -> Dict[str, Any]:
        return {"type": "integer", "minimum": self.minimum, "maximum": self.maximum}


class Num(T):
    def __init__(self, minimum: Optional[float] = None, maximum: Optional[float] = None,
                 description: str = "") -> None:
        self.minimum, self.maximum = minimum, maximum
        self.description = description

    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            errs.append("%s: expected number" % path)
            return
        if isinstance(v, float) and not math.isfinite(v):
            errs.append("%s: non-finite number" % path)
            return
        if isinstance(v, int) and abs(v) > MAX_SAFE_INT:
            errs.append("%s: integer beyond 2^53-1" % path)
        if self.minimum is not None and v < self.minimum:
            errs.append("%s: %r < %r" % (path, v, self.minimum))
        if self.maximum is not None and v > self.maximum:
            errs.append("%s: %r > %r" % (path, v, self.maximum))

    def schema(self) -> Dict[str, Any]:
        s: Dict[str, Any] = {"type": "number"}
        if self.minimum is not None:
            s["minimum"] = self.minimum
        if self.maximum is not None:
            s["maximum"] = self.maximum
        return s


class Bool(T):
    def __init__(self, description: str = "") -> None:
        self.description = description

    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if not isinstance(v, bool):
            errs.append("%s: expected boolean" % path)

    def schema(self) -> Dict[str, Any]:
        return {"type": "boolean"}


class Enum(T):
    def __init__(self, values: Sequence[str], description: str = "") -> None:
        self.values = list(values)
        self.description = description

    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if v not in self.values or not isinstance(v, str):
            errs.append("%s: %r not one of %s" % (path, v, self.values))

    def schema(self) -> Dict[str, Any]:
        return {"enum": list(self.values)}


class Const(Enum):
    def __init__(self, value: str, description: str = "") -> None:
        super().__init__([value], description)

    def schema(self) -> Dict[str, Any]:
        return {"const": self.values[0]}


class B64(T):
    """Standard base64 with padding (RFC 4648 section 4)."""

    PATTERN = r"(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?"

    def __init__(self, max_len: int = 16 * 1024 * 1024, description: str = "") -> None:
        self.max_len = max_len
        self.description = description

    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if not isinstance(v, str) or len(v) > self.max_len:
            errs.append("%s: expected base64 string" % path)
            return
        try:
            base64.b64decode(v.encode("ascii"), validate=True)
        except (binascii.Error, UnicodeEncodeError, ValueError):
            errs.append("%s: invalid base64" % path)

    def schema(self) -> Dict[str, Any]:
        return {"type": "string", "contentEncoding": "base64", "maxLength": self.max_len,
                "pattern": "^" + self.PATTERN + "$"}


class Arr(T):
    def __init__(self, item: T, max_items: int = 10_000_000, min_items: int = 0,
                 description: str = "") -> None:
        self.item, self.max_items, self.min_items = item, max_items, min_items
        self.description = description

    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if not isinstance(v, list):
            errs.append("%s: expected array" % path)
            return
        if not self.min_items <= len(v) <= self.max_items:
            errs.append("%s: %d items outside [%d, %d]" % (path, len(v), self.min_items, self.max_items))
        for i, x in enumerate(v):
            self.item.check(x, "%s/%d" % (path, i), errs)
            if len(errs) > 50:
                return

    def schema(self) -> Dict[str, Any]:
        s: Dict[str, Any] = {"type": "array", "items": self.item.schema(),
                             "maxItems": self.max_items}
        if self.min_items:
            s["minItems"] = self.min_items
        return s


class Obj(T):
    def __init__(self, fields: Dict[str, Tuple[T, bool]], description: str = "") -> None:
        self.fields = fields
        self.description = description

    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if not isinstance(v, dict):
            errs.append("%s: expected object" % path)
            return
        for k in v:
            if k not in self.fields:
                errs.append("%s/%s: unknown field" % (path, k))
        for k, (typ, req) in self.fields.items():
            if k in v:
                typ.check(v[k], "%s/%s" % (path, k), errs)
            elif req:
                errs.append("%s/%s: required field missing" % (path, k))

    def schema(self) -> Dict[str, Any]:
        props = {}
        for k, (typ, _) in self.fields.items():
            s = typ.schema()
            if typ.description:
                s["description"] = typ.description
            props[k] = s
        req = [k for k, (_, r) in self.fields.items() if r]
        s2: Dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
        if req:
            s2["required"] = req
        return s2


class StrMap(T):
    """Object with constrained keys and string values (labels)."""

    def __init__(self, key_pattern: str, max_props: int = 64, value: Optional[T] = None,
                 description: str = "") -> None:
        self.key_re = re.compile(key_pattern)
        self.key_src = key_pattern
        self.max_props = max_props
        self.value = value or Str(max_len=256)
        self.description = description

    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if not isinstance(v, dict):
            errs.append("%s: expected object" % path)
            return
        if len(v) > self.max_props:
            errs.append("%s: more than %d entries" % (path, self.max_props))
        for k, x in v.items():
            if not self.key_re.fullmatch(k):
                errs.append("%s: key %r does not match %s" % (path, k, self.key_src))
            self.value.check(x, "%s/%s" % (path, k), errs)

    def schema(self) -> Dict[str, Any]:
        return {"type": "object", "maxProperties": self.max_props,
                "propertyNames": {"pattern": "^(?:" + self.key_src + ")$"},
                "additionalProperties": self.value.schema()}


class AnyJSON(T):
    def check(self, v: Any, path: str, errs: List[str]) -> None:
        if isinstance(v, float) and not math.isfinite(v):
            errs.append("%s: non-finite number" % path)
        elif isinstance(v, int) and not isinstance(v, bool) and abs(v) > MAX_SAFE_INT:
            errs.append("%s: integer beyond 2^53-1" % path)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                self.check(x, "%s/%d" % (path, i), errs)
        elif isinstance(v, dict):
            for k, x in v.items():
                self.check(x, "%s/%s" % (path, k), errs)

    def schema(self) -> Dict[str, Any]:
        return {}


# ------------------------------------------------------------ shared atoms

HEX64 = r"[0-9a-f]{64}"
CONTENT_HASH = r"sha256:[0-9a-f]{64}"
PSEUDONYM = r"hmac:[0-9a-f]{64}"
UUID7 = r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
NAME = r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}"
TS = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{9}Z"
EXT_KEY = r"[a-z0-9][a-z0-9.-]{0,62}/[A-Za-z0-9_.-]{1,64}"
LABEL_KEY = r"[A-Za-z0-9_.-]{1,64}"
#: Identifiers inside a template file (template, source, stage, icon, label key).
TEMPLATE_ID = r"[a-z][a-z0-9_-]{0,63}"

hash_t = Str(CONTENT_HASH, 71, description="Unkeyed SHA-256 content address, for non-personal content")
pid_t = Str(CONTENT_HASH + "|" + PSEUDONYM, 71,
            description="Artifact id: sha256:<hex> (content hash) or hmac:<hex> (pseudonym)")
item_t = Str(PSEUDONYM + "|" + r"[^\x00-\x1f]{1,256}", 256,
             description="Item id: hmac:<hex> pseudonym (default) or a public id when pd=none")
uuid_t = Str(UUID7, 36, description="UUIDv7 (RFC 9562)")
pseudo_t = Str(PSEUDONYM, 71, description="hmac:<hex> keyed pseudonym; the value itself is not stored")
name_t = Str(NAME, 128)
split_t = Str(r"[a-z][a-z0-9_-]{0,31}", 32,
              description="Split name; search, dev and holdout have defined leakage rules")
nonneg = Int(0)

SCORE_TYPES = ["binary", "continuous", "levels"]
ARTIFACT_KINDS = ["prompt", "memory", "skill", "config", "code", "weights", "adapter",
                  "workflow", "data", "other"]
EVIDENCE = ["E0", "E1", "E2", "E3", "E4"]
REUSE_FEATURES = ["eval_cache", "parent_select", "contrast", "regression_guard",
                  "holdout_gate", "advise"]
READ_QUERIES = REUSE_FEATURES + ["evidence", "snapshot"]
MODEL_ROLES = ["proposer", "evaluator", "judge", "other"]
#: What the evaluated system was shown about its previous attempt before it tried again
#: (``eval.feedback.kind``): nothing; only whether it was right; an error message or the
#: checker's output; a hint; the reference answer; a critique by a model or a person.
FEEDBACK_KINDS = ["none", "verdict", "error", "hint", "reference", "critique", "other"]
EVAL_OUTCOMES = ["ok", "error", "timeout", "invalid", "infra"]
"""How an evaluation ended. Every value but ``ok`` means the candidate got no score: ``error`` (it raised or
exited with an error), ``timeout`` (it ran out of time), ``invalid`` (a check refused it before it was scored,
for example it did not compile or a guard rejected it), ``infra`` (the machine or a service failed, not the
candidate)."""
#: Record types that describe work of the loop and that an adapter reports itself.
#: (``stats`` is computed by vRSI and ``read`` is written by reuse queries.)
OBSERVABLE_TYPES = ["artifact", "eval", "decision", "model_call", "latent",
                    "train", "train_log", "train_end", "tool_call", "run_end"]
RUN_END_OUTCOMES = ["done", "budget", "stopped", "error"]
"""How a run ended: ``done`` (by the loop's own stop rule), ``budget`` (the loop says a budget ran out),
``stopped`` (from outside: a person or a signal), ``error`` (an error ended it)."""
#: Where an adapter attaches to the loop: a callback of the framework, files the loop
#: writes, a protocol between the loop and a service, or calls the loop makes itself.
ADAPTER_VIA = ["callback", "files", "protocol", "api"]

budget_t = Obj({
    "usd": (Num(0), False),
    "tokens": (nonneg, False),
    "evals": (nonneg, False),
    "secs": (Num(0), False),
    "iterations": (nonneg, False),
}, "Amounts of money (USD), model tokens, evaluations, wall-clock seconds and loop iterations; "
   "omit what is not known")

cost_t = Obj({
    "usd": (Num(0), False),
    "secs": (Num(0), False),
    "tok_in": (nonneg, False),
    "tok_out": (nonneg, False),
}, "Resource cost; omit unknown fields instead of writing 0")

ENVELOPE: Dict[str, Tuple[T, bool]] = {
    "v": (Const(FORMAT_VERSION, "Format version"), True),
    "t": (Enum([]), True),  # replaced per type
    "id": (uuid_t, True),
    "run": (name_t, True),
    "seq": (Int(0, MAX_SAFE_INT, "Global, gap-free record sequence number of the store"), True),
    "ts": (Str(TS, 30, description="UTC RFC 3339 time with nanoseconds"), True),
    "tns": (Str(r"[0-9]{1,20}", 20, description="Unix time in ns as a decimal string"), True),
    "prev": (Str(HEX64, 64, description="SHA-256 (hex) of the previous line's bytes"), True),
    "pd": (Enum(["none", "pseudo", "ref"], "Personal-data class of this record"), True),
    "src": (Enum(["obs", "inf", "imp"], "Provenance: observed, inferred, imported"), True),
    "inferred": (Arr(Str(r"[a-z][a-z0-9_]{0,31}", 32), 64,
                     description="Names of this record's fields that the adapter inferred "
                                 "instead of observing them"), False),
    "x": (StrMap(EXT_KEY, 32, AnyJSON(), "Namespaced extension fields (facets)"), False),
}

RECORD_TYPES: Dict[str, Dict[str, Tuple[T, bool]]] = {
    "seg": {
        "seg": (Int(1), True),
        "store": (uuid_t, True),
        "writer": (Str(max_len=128), True),
        "enc": (Obj({
            "alg": (Enum(["AES-256-GCM", "ChaCha20-Poly1305"]), True),
            "kid": (Str(r"[A-Za-z0-9._-]{1,64}", 64), True),
            "dek": (hash_t, True),
        }), False),
        "anchored": (Bool("Zero-trust: this segment's checkpoint carries an anchor MAC"), False),
        "torn": (Obj({
            "seg": (Int(1), True),
            "bytes": (Int(1), True),
            "sha256": (hash_t, True),
        }), False),
    },
    "run": {
        "name": (Str(max_len=256), False),
        "mode": (Enum(["observe", "reuse"]), True),
        "framework": (Obj({"name": (name_t, True), "version": (Str(max_len=64), False)}), False),
        "reuse": (Arr(Enum(REUSE_FEATURES), 16), False),
        "retention_days": (Int(1, 36500), False),
        "holdout_budget": (Int(0, 1_000_000), False),
        "budget": (budget_t, False),
        "metrics": (Arr(Obj({
            "name": (name_t, True),
            "lower_is_better": (Bool(), True),
            "score_type": (Enum(SCORE_TYPES), True),
            "min": (Num(), False),
            "max": (Num(), False),
            "exact": (Bool(), False),
        }), 256), False),
        "pkey": (hash_t, False),
        "seed": (Int(), False),
        "config": (hash_t, False),
        "labels": (StrMap(LABEL_KEY, 64), False),
        "latents": (Arr(Obj({
            "space": (hash_t, True),
            "dtype": (Enum(["f16", "bf16", "f32", "f64", "i8", "u8"]), True),
            "shape": (Arr(Int(1), 8, 1), True),
            "encoder": (Str(max_len=256), True),
            "layer": (Int(), False),
            "pooling": (Str(max_len=64), False),
        }), 64), False),
    },
    "item_index": {
        "split": (split_t, True),
        "ver": (Int(1), True),
        "n": (Int(0, 50_000_000), True),
        "items": (Arr(item_t), True),
        "hash": (hash_t, True),
    },
    "artifact": {
        "hash": (pid_t, True),
        "kind": (Enum(ARTIFACT_KINDS), True),
        "parents": (Arr(pid_t, 64), True),
        "shown": (Arr(pid_t, 64, description="Other artifacts the proposer was shown when it made this one, "
                      "besides its parents (inspirations, examples from an archive)"), False),
        "op": (name_t, False),
        "gen": (Int(0), False),
        "ctx": (hash_t, False),
        "label": (Str(max_len=200), False),
        "size": (Int(0), False),
        "train": (uuid_t, False),
    },
    "model_call": {
        "provider": (name_t, True),
        "model": (Str(max_len=256), True),
        "model_resp": (Str(max_len=256), False),
        "weights_hash": (hash_t, False),
        "engine": (Str(max_len=128), False),
        "role": (Enum(MODEL_ROLES), False),
        "artifact": (pid_t, False),
        "tok": (Obj({
            "in": (nonneg, False), "out": (nonneg, False), "cache_r": (nonneg, False),
            "cache_w": (nonneg, False), "reason": (nonneg, False),
        }), False),
        "params": (Obj({
            "temperature": (Num(0), False), "top_p": (Num(0, 1), False),
            "top_k": (Int(0), False), "max_tokens": (Int(0), False),
            "seed": (Int(), False), "reasoning_effort": (Str(max_len=32), False),
        }), False),
        "msgs_ref": (Str(max_len=128), False),
        "latency_ms": (Num(0), False),
        "finish": (Str(max_len=64), False),
        "cost": (cost_t, False),
    },
    "eval": {
        "artifact": (pid_t, True),
        "evaluator": (Str(max_len=256), True),
        "split": (split_t, True),
        "index": (uuid_t, True),
        "metric": (name_t, True),
        "n": (Int(0, 50_000_000), True),
        "k": (Int(1, 1_000_000), True),
        "seed": (Int(), False),
        "bits": (B64(), False),
        "counts": (Arr(nonneg), False),
        "scores": (Arr(Num()), False),
        "mask": (B64(), False),
        "mean": (Num(), False),
        "cost": (cost_t, False),
        "outcome": (Enum(EVAL_OUTCOMES, description="How the evaluation ended; absent = ok. Every other value "
                                                    "means no score: the results and mean are then absent"), False),
        "error": (Str(r"[A-Za-z_][A-Za-z0-9_.]{0,127}", 128,
                      description="Class or kind of the error that ended a failed evaluation; never the message"),
                  False),
        "attempt": (Int(1, 1_000_000, description="Which attempt at these items this evaluation records; 1 = the first"), False),
        "after": (uuid_t, False),
        "feedback": (Obj({
            "kind": (Enum(FEEDBACK_KINDS), True),
            "items": (B64(), False),
            "hints": (Arr(pid_t), False),
        }, description="What the system was shown between the previous attempt and this one"), False),
    },
    "stats": {
        "base": (pid_t, True),
        "cand": (pid_t, True),
        "split": (split_t, True),
        "metric": (name_t, True),
        "index": (uuid_t, True),
        "n": (nonneg, True),
        "sum_d": (Num(), True),
        "sum_d2": (Num(0), True),
        "n10": (nonneg, True),
        "n01": (nonneg, True),
        "log_e": (Num(), False),
        "e_n": (nonneg, False),
        "evals": (Arr(uuid_t, 1024), False),
    },
    "decision": {
        "artifact": (pid_t, True),
        "verdict": (Enum(["accept", "reject", "hold"]), True),
        "base": (pid_t, False),
        "by": (Enum(["rsi", "human", "gate"]), True),
        "gate": (name_t, False),
        "evidence": (Enum(EVIDENCE), False),
        "stats": (uuid_t, False),
        "reason": (Str(max_len=500), False),
        "holdout_left": (nonneg, False),
        "family": (name_t, False),
        "family_size": (Int(1), False),
        "p_adj": (Num(0, 1), False),
    },
    "train": {
        "base": (pid_t, False),
        "base_model": (Str(max_len=256, description="Name of the base model as the training "
                           "tool gave it; of a local path only the last component"), False),
        "base_rev": (Str(max_len=128), False),
        "trainer": (Obj({"name": (name_t, True), "version": (Str(max_len=64), False)}), False),
        "peft": (Obj({
            "type": (Str(max_len=32, min_len=1, description="PEFT method as the adapter config "
                         "names it, e.g. LORA"), True),
            "r": (Int(0), False),
            "alpha": (Num(), False),
            "dropout": (Num(0, 1), False),
            "targets": (Arr(Str(max_len=256), 1024), False),
            "bias": (Str(max_len=32), False),
            "task": (Str(max_len=64), False),
            "dora": (Bool(), False),
            "rslora": (Bool(), False),
            "save": (Arr(Str(max_len=256), 1024, description="modules_to_save"), False),
            "config": (hash_t, False),
        }, "Parameter-efficient fine-tuning settings (LoRA and relatives)"), False),
        "quant": (Obj({
            "bits": (Int(1, 64), True),
            "type": (Str(max_len=32), False),
            "double": (Bool(), False),
            "compute": (Str(max_len=32), False),
            "lib": (Str(max_len=64), False),
        }, "Quantisation of the base model during training; with peft.type LORA this is QLoRA"), False),
        "hp": (Obj({
            "lr": (Num(0), False),
            "epochs": (Num(0), False),
            "max_steps": (Int(0), False),
            "batch": (Int(1), False),
            "grad_accum": (Int(1), False),
            "weight_decay": (Num(0), False),
            "warmup": (Num(0), False),
            "optimizer": (Str(max_len=64), False),
            "scheduler": (Str(max_len=64), False),
            "max_grad_norm": (Num(0), False),
            "precision": (Str(max_len=16), False),
            "seed": (Int(), False),
        }, "Hyperparameters; omit what was not observed"), False),
        "data": (Obj({
            "n": (Int(0), False),
            "fingerprint": (Str(max_len=128), False),
            "artifact": (pid_t, False),
        }, "Training data: example count and identity, never the examples"), False),
        "params": (Obj({"total": (Int(0), True), "trainable": (Int(0), True)}), False),
        "steps": (Int(0, description="Optimisation steps planned"), False),
        "device": (Str(max_len=64), False),
        "label": (Str(max_len=200), False),
    },
    "train_log": {
        "train": (uuid_t, True),
        "step": (Int(0), True),
        "epoch": (Num(0), False),
        "metrics": (StrMap(LABEL_KEY, 64, Num(), "Logged numbers by name, e.g. loss, learning_rate, "
                           "eval_loss"), False),
        "nonfinite": (Arr(Str(LABEL_KEY, 64), 64,
                          description="Names of logged numbers that were NaN or infinite"), False),
    },
    "train_end": {
        "train": (uuid_t, True),
        "outcome": (Enum(["ok", "error"]), True),
        "steps": (Int(0, description="Optimisation steps done"), False),
        "epoch": (Num(0), False),
        "secs": (Num(0), False),
        "error": (Str(max_len=128, description="Exception class name; never the message"), False),
    },
    "run_end": {
        "outcome": (Enum(RUN_END_OUTCOMES), True),
        "error": (Str(r"[A-Za-z_][A-Za-z0-9_.]{0,127}", 128,
                      description="Class or kind of the error that ended the run; never the message"), False),
        "best": (pid_t, False),
        "used": (budget_t, False),
        "budget": (budget_t, False),
    },
    "tool_call": {
        "harness": (name_t, True),
        "tool": (Str(r"[^\x00-\x1f]{1,256}", 256), True),
        "server": (Str(max_len=128, min_len=1, description="MCP server that provides the tool"), False),
        "agent": (Str(max_len=128, min_len=1, description="Agent or sub-agent type that made the call"), False),
        "outcome": (Enum(["ok", "error", "denied"]), True),
        "interrupt": (Bool("The failure was an abort, not an error the tool reported"), False),
        "session": (pseudo_t, False),
        "call": (pseudo_t, False),
        "args": (pseudo_t, False),
        "args_size": (Int(0, description="Bytes of the serialised arguments"), False),
        "result": (pseudo_t, False),
        "result_size": (Int(0, description="Bytes of the serialised result"), False),
        "latency_ms": (Num(0), False),
        "artifact": (pid_t, False),
        "via": (Enum(["direct", "code"], "How the call was made: direct = the model asked for it; "
                     "code = a program the model wrote made it (programmatic tool calling) and the "
                     "result went to that program, not into the model's context"), False),
        "parent": (pseudo_t, False),
        "at": (Str(r"[0-9]{1,20}", 20, description="Unix time in ns, as a decimal string, at which "
                   "the harness reported the call, when the record was written later than that"), False),
    },
    "latent": {
        "hash": (hash_t, True),
        "space": (hash_t, True),
        "dtype": (Enum(["f16", "bf16", "f32", "f64", "i8", "u8"]), True),
        "shape": (Arr(Int(1), 8, 1), True),
        "store": (Str(max_len=128), False),
        "artifact": (pid_t, False),
        "item": (item_t, False),
    },
    "read": {
        "query": (Enum(READ_QUERIES), True),
        "snapshot": (nonneg, True),
        "split": (split_t, False),
        "outcome": (Enum(["ok", "timeout", "error", "denied", "budget_exhausted"]), True),
        "result": (hash_t, False),
        "latency_ms": (Num(0), True),
        "budget_left": (nonneg, False),
    },
    "env": {
        "level": (Enum(["basic", "host"],
                       "basic: runtime facts only; host: a local context file holds host details"), True),
        "host": (Str(PSEUDONYM, 71, description="Pseudonym of the host name"), False),
        "os": (Obj({"system": (Str(max_len=64), False), "release": (Str(max_len=128), False),
                    "machine": (Str(max_len=64), False)}), False),
        "py": (Obj({"impl": (Str(max_len=64), False), "version": (Str(max_len=64), False)}), False),
        "vrsi": (Str(max_len=64), False),
        "cpus": (Int(1), False),
        "pid": (Int(0), False),
        "pkgs": (StrMap(LABEL_KEY, 64, Str(max_len=64),
                        "Versions of known ML packages the process had already imported"), False),
        "git": (Str(r"[0-9a-f]{40}|[0-9a-f]{64}", 64,
                    description="Commit checked out in the working directory"), False),
        "detail": (Str(PSEUDONYM, 71,
                       description="Keyed hash of the local context file context/<hex>.json"), False),
    },
    "adapter": {
        "name": (name_t, True),
        "version": (Str(max_len=64), False),
        "via": (Enum(ADAPTER_VIA, "Where the adapter attaches to the loop"), True),
        "observes": (Arr(Enum(OBSERVABLE_TYPES), len(OBSERVABLE_TYPES),
                         description="Record types this adapter reports. A type that is not "
                                     "listed is outside what the adapter can see."), True),
        "roles": (Arr(Enum(MODEL_ROLES), len(MODEL_ROLES),
                      description="For model_call: the roles whose calls the adapter reports"), False),
    },
    "template": {
        "template": (Str(TEMPLATE_ID, 64, description="Identifier of the template the run was set up with"), True),
        "hash": (Str(HEX64, 64, description="SHA-256 of the template's canonical text: which version it was"), True),
    },
    "erase": {
        "target": (Enum(["payload", "subject", "segment_key", "context"]), True),
        "ref": (Str(max_len=128), True),
        "reason": (Enum(["retention", "request", "other"]), True),
        "key_destroyed": (Bool(), True),
    },
    "checkpoint": {
        "count": (Int(1), True),
        "last": (Str(HEX64, 64), True),
        "mac": (Str(HEX64, 64, description="Zero-trust anchor: HMAC-SHA256 of the head with an external key"), False),
    },
}

STORE_LEVEL_TYPES = ("seg", "checkpoint")
ENC_LINE: Dict[str, Tuple[T, bool]] = {
    "v": (Const(FORMAT_VERSION), True),
    "t": (Const("enc"), True),
    "seq": (Int(0), True),
    "prev": (Str(HEX64, 64), True),
    "kid": (Str(r"[A-Za-z0-9._-]{1,64}", 64), True),
    "ct": (B64(), True),
}


def _fields_for(t: str) -> Dict[str, Tuple[T, bool]]:
    fields = dict(ENVELOPE)
    fields["t"] = (Const(t), True)
    if t in STORE_LEVEL_TYPES:
        fields["run"] = (name_t, False)
    for k, spec in RECORD_TYPES[t].items():
        if k in fields:
            raise RuntimeError("field %r of type %r collides with envelope" % (k, t))
        fields[k] = spec
    return fields


_OBJ_CACHE = {t: Obj(_fields_for(t)) for t in RECORD_TYPES}


def _rules_item_index(rec: Dict[str, Any], errs: List[str]) -> None:
    items = rec.get("items")
    if isinstance(items, list) and rec.get("n") != len(items):
        errs.append("/n: must equal len(items)")
    if rec.get("pd") == "none" and isinstance(items, list) and \
            any(isinstance(i, str) and i.startswith("hmac:") for i in items):
        errs.append("/pd: items contain pseudonyms, pd must be 'pseudo'")


def _rules_eval(rec: Dict[str, Any], errs: List[str]) -> bool:
    """False when the results or their count are missing or ambiguous: no later rule is then applied."""
    present = [f for f in ("bits", "counts", "scores") if f in rec]
    if rec.get("outcome", "ok") != "ok":  # failed before a score: nothing was scored, so nothing to check against n
        extra = present + [f for f in ("mean", "mask") if f in rec]
        if extra:
            errs.append("/%s: a failed evaluation (outcome %r) has no results" % (extra[0], rec["outcome"]))
        _rules_attempt(rec, rec["n"], errs)
        return True
    if "error" in rec:
        errs.append("/error: only with an outcome other than 'ok'")
    if "mean" not in rec:
        errs.append("/: mean is required unless the evaluation failed (outcome other than 'ok')")
    if len(present) != 1:
        errs.append("/: exactly one of bits, counts, scores is required")
        return False
    n = rec.get("n")
    if not isinstance(n, int):
        return False
    if "bits" in rec:
        if rec.get("k") != 1:
            errs.append("/k: bits require k == 1")
        _check_bitset_len(rec["bits"], n, "/bits", errs)
    elif "counts" in rec:
        counts = rec["counts"]
        if isinstance(counts, list):
            if len(counts) != n:
                errs.append("/counts: length must equal n")
            k = rec.get("k")
            if isinstance(k, int) and any(isinstance(c, int) and c > k for c in counts):
                errs.append("/counts: a count exceeds k")
    elif "scores" in rec:
        if isinstance(rec["scores"], list) and len(rec["scores"]) != n:
            errs.append("/scores: length must equal n")
    if "mask" in rec:
        _check_bitset_len(rec["mask"], n, "/mask", errs)
    _rules_attempt(rec, n, errs)
    return True


def _rules_attempt(rec: Dict[str, Any], n: int, errs: List[str]) -> None:
    """A later attempt: ``after`` and ``feedback`` describe what preceded it, so the first attempt has neither."""
    later = isinstance(rec.get("attempt"), int) and rec["attempt"] >= 2
    for f in ("after", "feedback"):
        if f in rec and not later:
            errs.append("/%s: only allowed when attempt is 2 or more" % f)
    if "after" in rec and rec["after"] == rec.get("id"):
        errs.append("/after: an evaluation cannot follow itself")
    fb = rec.get("feedback")
    if not isinstance(fb, dict):
        return
    hints = fb.get("hints")
    if "items" in fb:
        _check_bitset_len(fb["items"], n, "/feedback/items", errs)
    if isinstance(hints, list):
        from .bitset import Bitset
        try:
            shown = Bitset.decode(fb["items"], n).count()
        except (KeyError, TypeError, ValueError):  # no items, or items reported above
            errs.append("/feedback/hints: needs feedback.items, which says whose hints these are")
            return
        if len(hints) != shown:
            errs.append("/feedback/hints: one hint per item of feedback.items, in index order")
        if rec.get("pd") == "none" and any(isinstance(h, str) and h.startswith("hmac:") for h in hints):
            errs.append("/pd: feedback.hints holds a pseudonym, pd must be 'pseudo'")


def _rules_stats(rec: Dict[str, Any], errs: List[str]) -> None:
    n, a, b = rec.get("n"), rec.get("n10"), rec.get("n01")
    if isinstance(n, int) and isinstance(a, int) and isinstance(b, int) and a + b > n:
        errs.append("/n10: n10 + n01 must be <= n")
    if rec.get("base") == rec.get("cand"):
        errs.append("/cand: must differ from base")


def _rules_artifact(rec: Dict[str, Any], errs: List[str]) -> None:
    h = rec.get("hash")
    if isinstance(rec.get("parents"), list) and h in rec["parents"]:
        errs.append("/parents: an artifact cannot be its own parent")
    shown = rec.get("shown")
    if isinstance(shown, list):
        if len(set(shown)) != len(shown):
            errs.append("/shown: ids must be unique")
        if h in shown:
            errs.append("/shown: an artifact cannot be shown to the proposer that made it")
        if isinstance(rec.get("parents"), list) and set(shown) & set(rec["parents"]):
            errs.append("/shown: lists artifacts shown besides the parents; a parent is not repeated here")
        if rec.get("pd") == "none" and any(isinstance(v, str) and v.startswith("hmac:") for v in shown):
            errs.append("/pd: shown holds a pseudonym, pd must be 'pseudo'")


def _rules_decision(rec: Dict[str, Any], errs: List[str]) -> None:
    if rec.get("base") is not None and rec.get("base") == rec.get("artifact"):
        errs.append("/base: must differ from artifact")


def _rules_train_log(rec: Dict[str, Any], errs: List[str]) -> None:
    if not rec.get("metrics") and not rec.get("nonfinite"):
        errs.append("/: metrics or nonfinite is required")
    elif set(rec.get("metrics", ())) & set(rec.get("nonfinite", ())):
        errs.append("/nonfinite: a name cannot also be in metrics")


def _rules_train_end(rec: Dict[str, Any], errs: List[str]) -> None:
    if "error" in rec and rec.get("outcome") != "error":
        errs.append("/error: only with outcome 'error'")


def _rules_budget(b: Any, path: str, errs: List[str]) -> None:
    if isinstance(b, dict) and not b:
        errs.append("%s: name at least one amount" % path)


def _rules_run_end(rec: Dict[str, Any], errs: List[str]) -> None:
    if "error" in rec and rec.get("outcome") != "error":
        errs.append("/error: only with outcome 'error'")
    for f in ("used", "budget"):
        _rules_budget(rec.get(f), "/" + f, errs)


def _rules_train(rec: Dict[str, Any], errs: List[str]) -> None:
    p = rec.get("params")
    if isinstance(p, dict) and isinstance(p.get("total"), int) and \
            isinstance(p.get("trainable"), int) and p["trainable"] > p["total"]:
        errs.append("/params: trainable must be <= total")


def _rules_tool_call(rec: Dict[str, Any], errs: List[str]) -> None:
    if rec.get("pd") == "none" and any(f in rec for f in ("session", "call", "args", "result", "parent")):
        errs.append("/pd: session, call, args, result and parent are pseudonyms, pd must be 'pseudo'")
    if "parent" in rec and rec.get("via") != "code":
        errs.append("/parent: only allowed when via is 'code'")


def _rules_adapter(rec: Dict[str, Any], errs: List[str]) -> None:
    for f in ("observes", "roles"):
        vals = rec.get(f)
        if isinstance(vals, list) and len(set(map(str, vals))) != len(vals):
            errs.append("/%s: entries must be unique" % f)
    if "roles" in rec and isinstance(rec.get("observes"), list) and "model_call" not in rec["observes"]:
        errs.append("/roles: only allowed when observes lists model_call")

_TYPE_RULES: Dict[str, Callable[[Dict[str, Any], List[str]], None]] = {
    "item_index": _rules_item_index,
    "stats": _rules_stats,
    "artifact": _rules_artifact,
    "decision": _rules_decision,
    "train_log": _rules_train_log,
    "train_end": _rules_train_end,
    "run_end": _rules_run_end,
    "train": _rules_train,
    "tool_call": _rules_tool_call,
    "adapter": _rules_adapter,
}


def _rules_any(rec: Dict[str, Any], errs: List[str]) -> None:
    """Rules that do not belong to one record type: inferred fields and pseudonym marking."""
    t = rec.get("t")
    inf = rec.get("inferred")
    if isinstance(inf, list):
        if len(set(inf)) != len(inf):
            errs.append("/inferred: field names must be unique")
        for f in inf:
            if isinstance(f, str) and (f in ENVELOPE or f not in rec):
                errs.append("/inferred: %r is not a field of this record" % f)
                break
    if t == "env" and rec.get("pd") == "none" and ("host" in rec or "detail" in rec):
        errs.append("/pd: host and detail are pseudonyms, pd must be 'pseudo'")
    if rec.get("pd") == "none" and t in ("artifact", "eval", "stats", "decision", "model_call",
                                        "train", "tool_call"):
        for f in ("hash", "artifact", "base", "cand"):
            v = rec.get(f)
            if isinstance(v, str) and v.startswith("hmac:"):
                errs.append("/pd: field %s holds a pseudonym, pd must be 'pseudo'" % f)
                break
    if t == "run_end" and rec.get("pd") == "none" and str(rec.get("best", "")).startswith("hmac:"):
        errs.append("/pd: field best holds a pseudonym, pd must be 'pseudo'")
    if t == "run":
        _rules_budget(rec.get("budget"), "/budget", errs)
    if t == "run" and rec.get("mode") == "observe" and rec.get("reuse"):
        errs.append("/reuse: observe mode cannot enable reuse features")


def _rules_time(rec: Dict[str, Any], errs: List[str]) -> None:
    tns, ts = rec.get("tns"), rec.get("ts")
    if isinstance(tns, str) and isinstance(ts, str) and tns.isdigit():
        try:
            from .ids import parse_ts
            if parse_ts(ts) != int(tns):
                errs.append("/tns: does not match ts")
        except ValueError as exc:
            errs.append("/ts: %s" % exc)


def _semantic(rec: Dict[str, Any], errs: List[str]) -> None:
    """Rules across fields, after the per-field schema: by record type, then for every type."""
    t = rec.get("t")
    if t == "eval":
        if not _rules_eval(rec, errs):
            return
    elif t in _TYPE_RULES:
        _TYPE_RULES[t](rec, errs)
    _rules_any(rec, errs)
    _rules_time(rec, errs)


def _check_bitset_len(b64: Any, n: int, path: str, errs: List[str]) -> None:
    if not isinstance(b64, str):
        return
    from .bitset import Bitset
    try:
        Bitset.decode(b64, n)
    except ValueError as exc:
        errs.append("%s: %s" % (path, exc))


def validate_record(rec: Any) -> List[str]:
    """Return a list of errors (empty when *rec* is a valid plaintext record)."""
    if not isinstance(rec, dict):
        return ["/: record must be a JSON object"]
    t = rec.get("t")
    if not isinstance(t, str) or t not in _OBJ_CACHE:
        return ["/t: unknown record type %r" % (t,)]
    errs: List[str] = []
    _OBJ_CACHE[t].check(rec, "", errs)
    if not errs:
        _semantic(rec, errs)
    return errs


_ENC_OBJ = Obj(ENC_LINE)


def validate_enc_line(rec: Any) -> List[str]:
    errs: List[str] = []
    _ENC_OBJ.check(rec, "", errs)
    return errs


def json_schema() -> Dict[str, Any]:
    """The published JSON Schema (draft 2020-12) for one log line."""
    one_of: List[Dict[str, Any]] = [{"$ref": "#/$defs/" + t} for t in RECORD_TYPES]
    defs: Dict[str, Any] = {}
    for t in RECORD_TYPES:
        s = _OBJ_CACHE[t].schema()
        s["title"] = t
        if t == "eval":
            results = [{"required": ["bits"]}, {"required": ["counts"]}, {"required": ["scores"]}]
            s["oneOf"] = [
                {"properties": {"outcome": {"const": "ok"}}, "not": {"required": ["error"]},
                 "required": ["mean"], "oneOf": results},
                {"required": ["outcome"], "properties": {"outcome": {"enum": [o for o in EVAL_OUTCOMES if o != "ok"]}},
                 "not": {"anyOf": results + [{"required": ["mean"]}, {"required": ["mask"]}]}},
            ]
        defs[t] = s
    enc = _ENC_OBJ.schema()
    enc["title"] = "enc"
    defs["enc"] = enc
    one_of.append({"$ref": "#/$defs/enc"})
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_ID,
        "title": "vRSI log line (" + FORMAT_VERSION + ")",
        "description": ("One line of a vRSI segment file. Lines are RFC 8785 canonical JSON. "
                        "Semantic rules not expressible here are in docs/data-format.md."),
        "oneOf": one_of,
        "$defs": defs,
    }
