"""GDPR helpers: Art. 30 record of processing, erasure, retention.

These tools help the *controller* (the organisation running vRSI) document and
operate its processing. They are not legal advice. vRSI itself never sends data
anywhere, so the vendor of vRSI is not a processor.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional

from . import context as _ctx
from .ids import split_uuid7
from .store import LogWriter, Store

__all__ = ["processing_record", "render_record_md", "erase_subject", "erase_ref", "erase_context",
           "shred_segment", "apply_retention"]

FIELDS = [
    ("item ids", "item_index.items", "HMAC-SHA256 pseudonyms by default (pd=pseudo)",
     "pair results across candidates"),
    ("artifact ids", "artifact.hash", "SHA-256 of content, or HMAC if private=True",
     "deduplicate and trace lineage"),
    ("per-item results", "eval.bits/counts/scores", "numbers only, no text",
     "paired statistics and evidence"),
    ("model call metadata", "model_call.*", "provider, model, token counts; no messages",
     "cost accounting"),
    ("training metadata", "train.*, train_log.*, train_end.*",
     "adapter settings, hyperparameters, example count, logged numbers; no training examples; "
     "of a local model path only the last component", "show how weights were produced"),
    ("run end", "run_end.*, run.budget",
     "how the run ended, the error's class name, the best artifact's id, amounts of budget given and used; "
     "no messages", "tell a finished run from one that crashed, and compare runs under the same budget"),
    ("tool call metadata", "tool_call.*",
     "tool, server and agent names, outcome, duration, sizes; input, result, session id and call id "
     "as HMAC-SHA256 pseudonyms only (pd=pseudo); no arguments, no results, no directories",
     "show what an agent harness did"),
    ("adapter declarations", "adapter.*",
     "adapter name, version, where it attaches and the record types it reports; no personal data",
     "tell what an adapter could not observe from what did not happen"),
    ("payload references", "*.msgs_ref, latent.store", "opaque ids into the payload store",
     "only if the payload store is enabled"),
    ("run environment", "env.*", "OS, architecture, Python and package versions, process id, git commit; "
     "host name as HMAC pseudonym only", "tell which machine and software wrote each part of the log"),
    ("local debugging context", "context/<hex>.json (outside the log)",
     "host name, user name, directories, masked command line, in clear; never exported; "
     "erasable with `vrsi env STORE --erase`; off with VRSI_CONTEXT=basic or off",
     "let an engineer find the machine, directory and command of a run"),
]


def processing_record(store: Store) -> Dict[str, Any]:
    runs = store.runs() if store.unlocked else []
    payload = store.manifest.get("payload") or {}
    retention = sorted({int(r["retention_days"]) for r in runs if r.get("retention_days")})
    return {
        "controller": "<your organisation> (fill in)",
        "dpo_contact": "<contact> (fill in)",
        "system": "vRSI %s local event store" % store.manifest.get("writer", ""),
        "store_id": store.store_id,
        "location": store.root,
        "purposes": ["evaluate and audit iterative self-improvement of AI systems"],
        "legal_basis": "<Art. 6(1) basis> (fill in)",
        "data_subjects": "<who may appear in evaluation items or prompts> (fill in)",
        "categories": [{"name": n, "field": f, "form": form, "why": why} for n, f, form, why in FIELDS],
        "special_categories": "none expected; do not log Art. 9 data",
        "pseudonymisation": "HMAC-SHA256, 256-bit key in keys/pseudonym.key; key never exported",
        "payload_store": {"enabled": bool(payload.get("enabled")),
                          "encrypted": bool(payload.get("encrypted"))},
        "encryption_at_rest": (store.enc_cfg or {}).get("alg", "off"),
        "retention_days": retention or "not set (configure retention_days per run)",
        "recipients": "none unless `vrsi-center uplink` (a separately installed package) is started: then the "
                      "centre node named there receives the metrics table (numbers, names of runs and stages); "
                      "the store dashboard binds only 127.0.0.1",
        "transfers_outside_eea": "none by vRSI; exports copied elsewhere are the controller's transfer",
        "erasure": "per subject/payload key destruction; per segment key destruction when encrypted; "
                   "local context files are deleted with `vrsi env STORE --erase`",
        "local_context_files": len(_ctx.list_details(store.root)),
        "security_measures": ["hash-chained append-only log", "localhost-only dashboard with login",
                              "owner-only permissions on keys/", "optional AEAD encryption"],
        "runs": len(runs),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def render_record_md(rec: Dict[str, Any]) -> str:
    lines = ["# Record of processing activities (GDPR Art. 30) - vRSI store", "",
             "_Generated by vRSI. Review and complete the fields marked (fill in). Not legal advice._", ""]
    for k, v in rec.items():
        if k == "categories":
            lines.append("## Categories of personal data")
            lines.append("")
            lines.append("| name | field | form | purpose |")
            lines.append("|---|---|---|---|")
            for c in v:
                lines.append("| %s | `%s` | %s | %s |" % (c["name"], c["field"], c["form"], c["why"]))
            lines.append("")
        else:
            lines.append("- **%s**: %s" % (k.replace("_", " "), v))
    return "\n".join(lines) + "\n"


def _writer_append(writer: Optional[LogWriter], store: Store, body: Dict[str, Any], run: str) -> None:
    if writer is not None:
        writer.append("erase", body, run=run)
        return
    with LogWriter(store) as w:
        w.append("erase", body, run=run)


def erase_subject(store: Store, subject: str, *, run: str = "gdpr", reason: str = "request",
                  writer: Optional[LogWriter] = None) -> List[str]:
    from ..core.payload import PayloadStore
    refs = PayloadStore(store).erase_subject(subject)
    pseudo = store.pseudonymizer()(subject)
    _writer_append(writer, store, {"target": "subject", "ref": pseudo, "reason": reason,
                                   "key_destroyed": True}, run)
    return refs


def erase_ref(store: Store, ref: str, *, run: str = "gdpr", reason: str = "request",
              writer: Optional[LogWriter] = None) -> List[str]:
    from ..core.payload import PayloadStore
    ps = PayloadStore(store)
    sdir = ps._locate(ref)
    refs = ps.erase_ref(ref)
    # a per-payload key is destroyed; a subject key is shared, so only the file is removed
    _writer_append(writer, store, {"target": "payload", "ref": ref, "reason": reason,
                                   "key_destroyed": bool(refs) and sdir is not None and sdir.startswith("item_")},
                   run)
    return refs


def erase_context(store: Store, *, reason: str = "request",
                  writer: Optional[LogWriter] = None) -> List[str]:
    """Delete the local context files (host name, user, directories, command line).

    The log keeps the ``env`` records, which hold runtime facts and a pseudonym
    of the host name only. One ``erase`` record per deleted file is appended.
    """
    from ..core import context as ctx
    owner: Dict[str, str] = {}
    for rec in store.records(types=("env",)):
        if rec.get("detail"):
            owner[rec["detail"]] = rec.get("run", "gdpr")
    gone = ctx.erase_details(store.root)
    if gone:
        own = writer is None
        w = writer if writer is not None else LogWriter(store)
        try:
            for ref in gone:
                w.append("erase", {"target": "context", "ref": ref, "reason": reason,
                                   "key_destroyed": False}, run=owner.get(ref, "gdpr"), pd="pseudo")
        finally:
            if own:
                w.close()
    return gone


def shred_segment(store: Store, seg: int, *, run: str = "gdpr", reason: str = "request",
                  writer: Optional[LogWriter] = None) -> bool:
    """Destroy the data key of an encrypted segment. Irreversible."""
    if not store.encrypted:
        raise ValueError("segment shredding needs an encrypted store")
    segs = store.segments()
    if seg not in segs:
        raise ValueError("no segment %d" % seg)
    destroyed = store.keys.destroy_dek(seg)
    _writer_append(writer, store, {"target": "segment_key", "ref": "segment:%06d" % seg,
                                   "reason": reason, "key_destroyed": destroyed}, run)
    return bool(destroyed)


def apply_retention(store: Store, *, now_ms: Optional[int] = None,
                    writer: Optional[LogWriter] = None) -> List[str]:
    """Erase payloads older than the shortest ``retention_days`` of any run."""
    from ..core.payload import PayloadStore
    days = [r["retention_days"] for r in store.runs() if r.get("retention_days")]
    if not days or not (store.manifest.get("payload") or {}).get("enabled"):
        return []
    limit_ms = min(days) * 86400 * 1000
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    ps = PayloadStore(store)
    erased: List[str] = []
    root = ps.root
    for sdir in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        for f in sorted(os.listdir(os.path.join(root, sdir))):
            if not f.endswith(".bin"):
                continue
            ms, _ = split_uuid7(f[:-4])
            if now_ms - ms > limit_ms:
                ref = "payload:" + f[:-4]
                erased.extend(ps.erase_ref(ref))
                _writer_append(writer, store, {"target": "payload", "ref": ref,
                                               "reason": "retention",
                                               "key_destroyed": sdir.startswith("item_")}, "gdpr")
    return erased
