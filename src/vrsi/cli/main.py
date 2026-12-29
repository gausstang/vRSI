"""Command line interface: ``vrsi <command>`` or ``python -m vrsi <command>``.

Exit codes: 0 success, 1 verification or validation failure, 2 usage error,
3 runtime error (missing store, wrong key, missing optional dependency).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import struct
import sys
from typing import Any, Dict, List, Optional, Set

from .._version import __version__
from ..core.canonical import canonicalize, parse_strict
from ..core.schema import ADAPTER_VIA, FORMAT_VERSION, json_schema, validate_enc_line, validate_record
from ..core.store import Store, StoreError
from ..i18n import tr as _
from . import crash, imports, skill, template, watch
from .common import (
    EXIT_ERROR,
    EXIT_FAIL,
    EXIT_OK,
    EXIT_USAGE,
    key_options,
    open_store,
    print_json,
    read_policy,
    read_secret,
    start_language,
    start_logging,
)

# ---------------------------------------------------------------- commands

def cmd_init(a: argparse.Namespace) -> int:
    secret = read_secret(a, confirm=True) if a.encrypt else None
    if a.encrypt and not secret:
        print(_("error: --encrypt needs a passphrase (VRSI_PASSPHRASE, --passphrase-file or --key-file)"),
              file=sys.stderr)
        return EXIT_USAGE
    st = Store.create(a.store, encrypt=a.encrypt, secret=secret, alg=a.alg, kdf=a.kdf,
                      raw_key=bool(a.key_file), exist_ok=False, policy=read_policy(a))
    print(_("created vRSI store %s at %s%s") % (st.store_id, st.root,
                                                _(" (encrypted, %s)") % a.alg if a.encrypt else ""))
    if a.encrypt:
        print(_("WARNING: if the passphrase or key file is lost, the data cannot be recovered."))
    return EXIT_OK


def cmd_info(a: argparse.Namespace) -> int:
    st = open_store(a, need_key=False)
    segs = st.segments()
    size = sum(os.path.getsize(st.segment_path(s)) for s in segs)
    info = {"store": st.store_id, "root": st.root, "format": st.manifest["format"],
            "created": st.manifest.get("created"), "encrypted": st.encrypted,
            "algorithm": (st.enc_cfg or {}).get("alg"),
            "kdf": ((st.enc_cfg or {}).get("kdf") or {}).get("name"),
            "segments": len(segs), "bytes": size, "next_seq": st.head()[0],
            "payload": st.manifest.get("payload")}
    if st.unlocked:
        info["runs"] = [{"run": r["run"], "name": r.get("name"), "mode": r["mode"]} for r in st.runs()]
    print_json(info)
    return EXIT_OK


def cmd_verify(a: argparse.Namespace) -> int:
    st = Store(a.store, policy=read_policy(a))
    if st.encrypted:
        sec = read_secret(a, None)
        if sec:
            st.unlock(sec)
    rep = st.verify(deep=not a.shallow)
    if a.json:
        print_json(rep.to_dict())
    else:
        status = _("OK") if rep.ok else _("FAILED")
        print(_("%s: %d records in %d segments, head %s") % (status, rep.records, rep.segments, rep.head))
        if st.encrypted and not st.unlocked:
            print(_("note: encrypted store checked without key (chain and structure only)"))
        for s in rep.shredded_segments:
            print(_("info: segment %06d is crypto-shredded") % s)
        for w in rep.warnings:
            print(_("warning: ") + w)
        for e in rep.errors:
            print(_("error: ") + e)
    return EXIT_OK if rep.ok else EXIT_FAIL


def cmd_validate(a: argparse.Namespace) -> int:
    bad = 0
    total = 0
    fh = sys.stdin if a.file == "-" else open(a.file, encoding="utf-8")
    try:
        for i, line in enumerate(fh, start=1):
            line = line.rstrip("\n")
            if not line:
                continue
            total += 1
            try:
                rec = parse_strict(line)
            except ValueError as exc:
                print(_("line %d: invalid JSON: %s") % (i, exc))
                bad += 1
                continue
            errs = validate_enc_line(rec) if isinstance(rec, dict) and rec.get("t") == "enc" \
                else validate_record(rec)
            if not errs and a.canonical and canonicalize(rec) != line:
                errs = [_("/: not in RFC 8785 canonical form")]
            for e in errs:
                print(_("line %d: %s") % (i, e))
            bad += bool(errs)
    finally:
        if fh is not sys.stdin:
            fh.close()
    print(_("%d of %d records valid") % (total - bad, total))
    return EXIT_OK if bad == 0 else EXIT_FAIL


def cmd_cat(a: argparse.Namespace) -> int:
    st = open_store(a)
    types = tuple(a.type) if a.type else None
    for rec in st.records(since=a.since, until=a.until, types=types, run=a.run):
        sys.stdout.write(canonicalize(rec) + "\n")
    return EXIT_OK


def _compare(a: argparse.Namespace, interpret: bool) -> int:
    from ..core.facts import facts_for
    from ..core.view import View
    st = open_store(a)
    v = View.load(st)
    run = a.run or (sorted(v.runs.values(), key=lambda r: r["seq"])[-1]["run"] if v.runs else None)
    if run is None:
        print(_("no runs in store"), file=sys.stderr)
        return EXIT_ERROR
    for given in (a.cand, a.base):
        if (run, given) not in v.artifacts:  # a shortened id would otherwise give an empty answer that looks like "no data"
            print(_("error: %s") % (_(NOT_AN_ARTIFACT) % (given, run)), file=sys.stderr)
            return EXIT_ERROR
    out = facts_for(v, run, a.cand, a.base, a.metric, alpha=a.alpha)
    if interpret:
        from ..interpret.evidence import evidence_for
        ev = evidence_for(v, run, a.cand, a.base, a.metric, alpha=a.alpha)
        out["interpretation"] = {"by": "vrsi", "note": _(INTERP_NOTE), "level": ev.level,
                                 "split": ev.split, "reasons": ev.reasons}
    print_json(out)
    for f in out["splits"]:  # on stderr, so that standard output stays one JSON document
        if f["evaluator_differs"]:
            print(_(EVALUATOR_WARNING) % (f["split"], f["evaluators"][0], f["evaluators"][1]), file=sys.stderr)
    return EXIT_OK


def cmd_compare(a: argparse.Namespace) -> int:
    return _compare(a, False)


def cmd_evidence(a: argparse.Namespace) -> int:
    return _compare(a, True)


def cmd_export(a: argparse.Namespace) -> int:
    from ..exporters.tabular import export
    st = open_store(a, need_key=a.format != "grafana")
    counts = export(st, a.format, a.out, since=a.since, until=a.until, run=a.run,
                    incremental=a.incremental, allow_plaintext=a.allow_plaintext)
    print(_("exported %s to %s: %s") % (a.format, a.out, json.dumps(counts, sort_keys=True)))
    return EXIT_OK


def cmd_metrics(a: argparse.Namespace) -> int:
    from ..metrics import to_csv
    from ..metrics.snapshot import snapshot
    if a.out and os.path.exists(a.out):
        print(_("error: %s") % (_("%s exists; choose another file name") % a.out), file=sys.stderr)
        return EXIT_ERROR
    rows = snapshot(open_store(a))["rows"]
    if not a.out:  # the table as a sub-node sends it
        sys.stdout.write(to_csv(rows))
        return EXIT_OK
    text = to_csv(rows, spreadsheet=True)  # a file for people: names cannot act as formulas
    with open(a.out, "xb") as fh:  # with a byte order mark: spreadsheets need it to read UTF-8
        fh.write(b"\xef\xbb\xbf" + text.encode("utf-8"))
    print(_("wrote %s") % a.out)
    return EXIT_OK


def cmd_ddl(a: argparse.Namespace) -> int:
    from ..exporters.tabular import sql_ddl
    sys.stdout.write(sql_ddl(a.dialect, a.prefix))
    return EXIT_OK


def cmd_serve(a: argparse.Namespace) -> int:
    from ..dashboard.server import serve
    if a.insecure_debug_no_auth and getattr(a, "zero_trust", False):
        print(_("error: --insecure-debug-no-auth cannot be combined with --zero-trust"), file=sys.stderr)
        return EXIT_USAGE
    st = open_store(a)
    try:
        serve(st, a.host, a.port, insecure_debug_no_auth=a.insecure_debug_no_auth, lang=a.lang,
              interpret=a.interpretation)
    except ValueError as exc:
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_USAGE
    return EXIT_OK


def cmd_report(a: argparse.Namespace) -> int:
    from ..dashboard.server import render_report
    st = open_store(a)
    try:
        html = render_report(st, a.run, a.split, a.metric, aggregate_only=a.aggregate_only,
                             group_by=a.group_by, lang=a.lang, interpret=a.interpretation,
                             include_host=a.include_host)
    except ValueError as exc:
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_USAGE
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(html)
    print(_("wrote %s (self-contained, opens offline)") % a.out)
    if a.include_host:
        print(_("WARNING: the report contains host names, user names and directories (--include-host)."))
    if st.encrypted:
        print(_("WARNING: the report contains decrypted summary data in clear."))
    return EXIT_OK


def _kv(rec: Any, skip: Any = ()) -> str:
    return " ".join("%s=%s" % (k, json.dumps(v, ensure_ascii=False, separators=(",", ":")))
                    for k, v in rec.items() if k not in skip)


def cmd_trace(a: argparse.Namespace) -> int:
    from ..core.trace import _ENVELOPE, LogIndex, trace
    from ..core.view import View
    st = open_store(a)
    out = trace(View.load(st), LogIndex(st), a.ref, depth=a.depth)
    if a.json:
        print_json(out)
        return EXIT_OK if out["roots"] else EXIT_FAIL
    for ref in out["unknown"]:
        print(_("no record matches %r (give a record id, a unique id prefix or a seq number)") % ref,
              file=sys.stderr)
    nodes = out["nodes"]
    src_names = {"obs": _("observed"), "inf": _("inferred"), "imp": _("imported")}
    done: Set[str] = set()

    def show(rid: str, role: str, depth: int) -> None:
        n = nodes[rid]
        pad = "  " * depth
        head = "%s%s%s  seq %d  %s:%d  %s" % (pad, (role + ": ") if role else "", n["t"], n["seq"],
                                              os.path.join(st.root, *n["file"].split("/")), n["line"],
                                              src_names.get(n["src"], n["src"]))
        if rid in done:
            print(head + "  " + _("(shown above)"))
            return
        done.add(rid)
        print(head)
        print("%s  id %s  %s" % (pad, rid, n["ts"]))
        print("%s  sha256 %s  %s" % (pad, n["sha256"], _("chain link: ok") if n["chain_ok"]
                                     else _("chain link: BROKEN (run vrsi verify)")))
        print("%s  %s" % (pad, _kv(n["record"], _ENVELOPE)))
        if n["inferred"]:
            print("%s  %s %s" % (pad, _("inferred by the adapter:"), ", ".join(n["inferred"])))
        if n["computed"]:
            print("%s  %s %s" % (pad, _("computed by vRSI:"), ", ".join(n["computed"])))
        if n["not_recorded"]:
            print("%s  %s %s" % (pad, _("not recorded:"), ", ".join(n["not_recorded"])))
        chk = n.get("check")
        if chk:
            verdict = _("matches") if chk["ok"] else _("DOES NOT MATCH")
            if chk["what"] == "eval_mean":
                print("%s  %s %s / %s = %s; %s %s: %s" % (
                    pad, _("recomputed from the stored per-item results:"), _num(chk["num"]), _num(chk["den"]),
                    _num(chk["recomputed"]), _("recorded"), _num(chk["recorded"]), verdict))
            elif chk["what"] == "stats_pair":
                print("%s  %s %s; %s %s: %s" % (
                    pad, _("recomputed from the two evaluations:"), _kv(chk["recomputed"]),
                    _("recorded"), _kv(chk["recorded"]), verdict))
            else:
                print("%s  %s %s" % (pad, _("hash of the item list recomputed:"), verdict))
        for i in n["inputs"]:
            if i["id"] in nodes:
                show(i["id"], i["role"], depth + 1)
            else:
                print("%s  %s: %s %s" % (pad, i["role"], i["id"], _("(not expanded; trace it by id)")))

    for rid in out["roots"]:
        show(rid, "", 0)
        sess = nodes[rid].get("session")
        if sess and sess in nodes:
            print(_("written in the recorder session of:"))
            show(sess, "", 1)
    if out["truncated"]:
        print(_("note: the trace was cut; trace the remaining ids separately"))
    return EXIT_OK if out["roots"] else EXIT_FAIL


def cmd_items(a: argparse.Namespace) -> int:
    from ..core.items import PATHS, item_tracks
    from ..core.view import View
    st = open_store(a)
    v = View.load(st)
    run = a.run or (sorted(v.runs.values(), key=lambda r: r["seq"])[-1]["run"] if v.runs else None)
    if run is None:
        print(_("no runs in store"), file=sys.stderr)
        return EXIT_ERROR
    if a.lineage is not None and (run, a.lineage) not in v.artifacts:
        print(_("error: %s") % (_(NOT_AN_ARTIFACT) % (a.lineage, run)), file=sys.stderr)
        return EXIT_ERROR
    try:  # a negative --evals or --limit
        out = item_tracks(v, run, a.split, a.metric, lineage=a.lineage, path=a.path, item=a.item,
                          max_evals=a.evals, max_items=a.limit)
    except ValueError as exc:
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_ERROR
    if a.json:
        print_json(out)
        return EXIT_OK
    evals = out["evals"]
    print(_("run %s  split %s  metric %s") % (run, a.split, a.metric))
    if not evals:
        print(_("no evaluation recorded for this split and metric"))
        return EXIT_OK
    print(_("evaluations, oldest first (%d of %d recorded):") % (len(evals), out["evals_total"]))
    for i, e in enumerate(evals):
        step = out["steps"][i - 1] if i else None
        since = e.get("since")
        print("  #%d  seq %d  %s  %s %s  %s %d%s%s%s%s%s%s" % (
            i + 1, e["seq"], e["artifact"], _("mean"), _num(e["mean"]), _("evaluated"), e["evaluated"],
            ("  " + _("decision: %s") % e["verdict"]) if "verdict" in e else "",
            ("  " + _("attempt %d") % e["attempt"]) if "attempt" in e else "",
            ("  " + _("shown before it: %s") % e["feedback"]) if "feedback" in e else "",
            ("  " + _("since the attempt it follows, #%d: %d up, %d down, of %d in both")
             % (since["col"] + 1, since["up"], since["down"], since["both"])) if since else "",
            ("  " + _("same candidate as the evaluation before")) if e["again"] else "",
            ("  " + _("against #%d: %d up, %d down, of %d in both") % (i, step["up"], step["down"], step["both"]))
            if step and not (since and since["col"] == i - 1) else ""))  # not the same comparison twice
        print("      id %s  %s %s" % (e["id"], _("evaluator"), e["evaluator"]))
        compared = [since] if since else []  # the comparisons printed for this column, as above
        if step and not (since and since["col"] == i - 1):
            compared.append(dict(step, col=i - 1))
        for c in compared:
            if c["evaluator_differs"]:
                print("      " + _(ITEMS_EVALUATOR_WARNING) % (c["col"] + 1, evals[c["col"]]["evaluator"]))
    names = {"wrong_right": _("wrong first, right last"), "right_wrong": _("right first, wrong last"),
             "right_back": _("right first and last, wrong in between"),
             "wrong_back": _("wrong first and last, right in between"),
             "right": _("right every time"), "wrong": _("wrong every time"),
             "none": _("no result in these evaluations")}
    if out["paths"] is not None:
        print(_("items by first and last recorded result (%d items):") % out["items_total"])
        for p in PATHS:
            print("  %6d  %s  [%s]" % (out["paths"][p], names[p], p))
    print(_("items (%d listed of %d matching); one result per evaluation, . = no result, * = shown something before it:")
          % (len(out["items"]), out["items_matching"]))
    for row in out["items"]:
        marked = {col for col, _hint in row.get("shown", [])}
        cells = " ".join(("." if r is None else _num(r)) + ("*" if i in marked else "")
                         for i, r in enumerate(row["results"]))
        print("  %5d  %s  %s%s" % (row["pos"], row["item"], cells,
                                   ("  " + names[row["path"]]) if "path" in row else ""))
    if out["no_index"]:
        print(_("note: %d evaluations left out, their item index is not in the log") % out["no_index"])
    print(_("to see the log line behind a column: vrsi trace %s <id>") % a.store)
    return EXIT_OK


def _num(x: Any) -> str:
    if isinstance(x, float) and x == int(x) and abs(x) < 1e15:
        return str(int(x))
    return "%.6g" % x if isinstance(x, float) else str(x)


def cmd_env(a: argparse.Namespace) -> int:
    from ..core.trace import LogIndex, sessions
    st = open_store(a)
    if a.erase:
        from ..core import gdpr
        gone = gdpr.erase_context(st)
        print(_("deleted %d local context file(s); the log keeps runtime facts and a host pseudonym only")
              % len(gone))
        return EXIT_OK
    rows = sessions(st, LogIndex(st), a.run, include_host=not a.no_host)
    if a.json:
        print_json({"store": st.store_id, "root": st.root, "sessions": rows})
        return EXIT_OK
    print("%-12s %s" % (_("store"), st.root))
    if not rows:
        print(_("no run environment recorded (the run was written with context off, or by an older vRSI)"))
    for r in rows:
        loc = r.get("local") or {}
        print("")
        print("%-12s %s  %s" % (_("session"), r["ts"], r["run"]))
        print("%-12s seq %d-%d (%d)  %s" % (_("records"), r["seq_first"], r["seq_last"], r["records"],
                                            ", ".join(os.path.join(st.root, *f.split("/")) for f in r["files"])))
        host = loc.get("hostname") or (r.get("host", "")[:17] + "…" if r.get("host") else "-")
        print("%-12s %s%s" % (_("host"), host, ("  user " + loc["user"]) if loc.get("user") else ""))
        osd, py = r.get("os") or {}, r.get("py") or {}
        print("%-12s %s %s %s, %s CPU" % ("os", osd.get("system", "?"), osd.get("release", ""),
                                          osd.get("machine", ""), r.get("cpus", "?")))
        print("%-12s %s %s, vrsi %s, pid %s" % ("python", py.get("impl", "?"), py.get("version", ""),
                                                r.get("vrsi", "?"), r.get("pid", "?")))
        if r.get("pkgs"):
            print("%-12s %s" % (_("packages"), ", ".join("%s %s" % kv for kv in sorted(r["pkgs"].items()))))
        if r.get("git"):
            print("%-12s %s" % ("git", r["git"]))
        for k in ("cwd", "script", "executable"):
            if loc.get(k):
                print("%-12s %s" % (k, loc[k]))
        if loc.get("argv"):
            print("%-12s %s" % ("argv", " ".join(loc["argv"])))
        for k, v in sorted((loc.get("env") or {}).items()):
            print("%-12s %s=%s" % ("env", k, v))
        if r["detail"] == "erased":
            print(_("(local context file erased: host name and directories are no longer available)"))
        elif r["detail"] == "mismatch":
            print(_("(local context file was changed after it was written: not shown)"))
        elif r["detail"] == "none":
            print(_("(no local context file: recorded at level basic, or the store is encrypted)"))
    return EXIT_OK


def cmd_gdpr(a: argparse.Namespace) -> int:
    from ..core import gdpr
    st = open_store(a)
    if a.gdpr_cmd == "record":
        rec = gdpr.processing_record(st)
        if a.json:
            print_json(rec)
        else:
            sys.stdout.write(gdpr.render_record_md(rec))
    elif a.gdpr_cmd == "erase":
        if bool(a.subject) == bool(a.ref):
            print(_("give exactly one of --subject or --ref"), file=sys.stderr)
            return EXIT_USAGE
        refs = gdpr.erase_subject(st, a.subject) if a.subject else gdpr.erase_ref(st, a.ref)
        print(_("erased %d payload(s); an erase record was appended to the log") % len(refs))
        print(_("Remember to erase copies you exported to other systems."))
    elif a.gdpr_cmd == "retention":
        refs = gdpr.apply_retention(st)
        print(_("erased %d expired payload(s)") % len(refs))
    elif a.gdpr_cmd == "shred-segment":
        if not a.yes:
            print(_("refusing without --yes: this irreversibly destroys segment %d") % a.segment,
                  file=sys.stderr)
            return EXIT_USAGE
        ok = gdpr.shred_segment(st, a.segment)
        print((_("segment %06d: key destroyed") if ok else _("segment %06d: key was already absent")) % a.segment)
    return EXIT_OK


def cmd_payload(a: argparse.Namespace) -> int:
    from ..core.payload import PayloadStore
    from ..security import crypto
    st = open_store(a, need_key=False)
    if a.payload_cmd == "enable":
        PayloadStore.enable(st)
        print(_("payload store enabled (%s). Review docs/gdpr.md: raw content may be personal data.")
              % (_("AES-256-GCM per subject") if crypto.available() else
                 _("NOT encrypted; install vrsi[crypto] for crypto-shredding")))
    return EXIT_OK


def cmd_hook(a: argparse.Namespace) -> int:
    from ..hooks import claude_code
    if a.settings:
        claude_code.setup(a.store)
        print(json.dumps(claude_code.settings(a.store, a.run), indent=2))
        return EXIT_OK
    if a.flush:
        got = claude_code.flush(a.store, a.run)
        print(_("%d tool calls written to the log, %d already there, %d unusable entries skipped")
              % (got["written"], got["duplicate"], got["skipped"]))
        return EXIT_OK
    return claude_code.main(a.store, a.run)


def cmd_adapter(a: argparse.Namespace) -> int:
    from .. import sdk
    if a.adapter_cmd == "new":
        from ..sdk.scaffold import write_adapter
        try:
            paths = write_adapter(a.name, a.dir, a.via)
        except FileExistsError as exc:
            print(_("error: %s") % exc, file=sys.stderr)
            return EXIT_ERROR
        for path in paths:
            print(_("wrote %s") % path)
        print(_("next: run the test file; it passes with the stand-in loop. Then replace the "
                "stand-in loop with yours."))
        return EXIT_OK
    found = sdk.installed()
    if a.json:
        print(json.dumps(found, indent=2))
        return EXIT_OK
    if not found:
        print(_("no separately installed adapters (packages register them under the entry "
                "point group %s)") % sdk.ENTRY_POINT_GROUP)
    for e in found:
        print("%-24s %s  (%s %s)" % (e["name"], e["target"], e["package"], e["package_version"]))
    return EXIT_OK


def cmd_schema(a: argparse.Namespace) -> int:
    text = json.dumps(json_schema(), indent=2, sort_keys=True) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return EXIT_OK


def doctor_info() -> Dict[str, Any]:
    from ..security import crypto
    info = {
        "vrsi": __version__,
        "format": FORMAT_VERSION,
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "byteorder": sys.byteorder,
        "pointer_bits": struct.calcsize("P") * 8,
        "sqlite3": None,
        "cryptography": None,
        "argon2id": False,
        "pyarrow": None,
    }
    try:
        import sqlite3
        info["sqlite3"] = sqlite3.sqlite_version
    except ImportError:
        pass
    try:
        import cryptography
        info["cryptography"] = cryptography.__version__ + ("" if crypto.available() else " (BROKEN: primitives fail to load)")
        info["argon2id"] = crypto.argon2_available()
    except ImportError:
        pass
    try:
        import pyarrow
        info["pyarrow"] = pyarrow.__version__
    except ImportError:
        pass
    return info


def cmd_doctor(a: argparse.Namespace) -> int:
    info = doctor_info()
    if a.json:
        print_json(info)
        return EXIT_OK
    for k, v in info.items():
        print("%-14s %s" % (k, v))
    if sys.version_info < (3, 8):
        print(_("problem: Python 3.8+ required"))
        return EXIT_FAIL
    if info["sqlite3"] is None:
        print(_("note: sqlite3 missing; `export --format sqlite` unavailable (core logging works)"))
    if info["cryptography"] is None:
        print(_('note: encryption unavailable; pip install "vrsi[crypto]"'))
    elif not info["argon2id"]:
        print(_("note: Argon2id not supported by this OpenSSL; scrypt is used instead"))
    if info["pyarrow"] is None:
        print(_('note: Parquet export unavailable; pip install "vrsi[parquet]" (needs a pyarrow wheel for this platform)'))
    print(_("ok"))
    return EXIT_OK


def cmd_zerotrust(a: argparse.Namespace) -> int:
    from ..security.zerotrust import BASELINE, Policy, check_permissions, default_anchor_path, harden
    if a.zt_cmd == "harden":
        harden(a.store)
        print(_("set owner-only permissions on %s") % a.store)
        return EXIT_OK
    active = read_policy(a)
    out: Dict[str, Any] = {"baseline_always_on": list(BASELINE),
                 "strict_mode_active": active.enabled,
                 "strict_mode_policy": (active if active.enabled else Policy.strict()).to_dict(),
                 "anchor_key_path": default_anchor_path(),
                 "anchor_key_exists": os.path.exists(default_anchor_path())}
    if a.store:
        out["permission_problems"] = check_permissions(a.store)
        st = Store(a.store, policy=Policy(anchor=True))
        rep = st.verify()
        out["anchored_segments"] = rep.anchored_segments
        out["anchor_errors"] = [e for e in rep.errors if "anchor" in e]
    print_json(out)
    return EXIT_OK


def cmd_demo(a: argparse.Namespace) -> int:
    from .demo import run_demo
    secret = read_secret(a, confirm=a.encrypt) if a.encrypt else None
    run = run_demo(a.store, generations=a.generations, seed=a.seed,
                   mode="observe" if a.observe else "reuse",
                   passphrase=secret.decode("utf-8") if secret else None, encrypt=a.encrypt,
                   zero_trust=read_policy(a))
    print(_("simulated run %s written to %s") % (run, a.store))
    print(_("next: vrsi verify %s && vrsi serve %s") % (a.store, a.store))
    return EXIT_OK


# ---------------------------------------------------------------- parser

INTERP_HELP = ("also show vRSI's interpretation (evidence levels E0-E4), labelled as such; "
               "off by default, the page then holds recorded facts only")
NOT_AN_ARTIFACT = "%s is not an artifact of run %s; give the full id (sha256: and 64 hexadecimal digits)"
EXIT_PIPE = 141  # 128 + SIGPIPE, what a shell reports for a command stopped by a closed pipe
EVALUATOR_WARNING = ("warning: split %s: the base and the candidate were scored by different evaluators "
                     "(base: %s, candidate: %s); the numbers are computed from the records as they are")
ITEMS_EVALUATOR_WARNING = ("warning: scored by a different evaluator than #%d (%s); "
                           "the comparison is shown as recorded")
INTERP_NOTE = ("vRSI's interpretation: derived from the recorded facts by fixed rules "
               "(E0-E4); not part of the recorded data")  # same text as facts.INTERPRETATION_NOTE
LANG_HELP = ("default interface language of the page: en, zh-CN, ja, ko, es, de or fr (else the VRSI_LANG "
             "environment variable, else the browser language; readers can always switch in the page)")


class _Formatter(argparse.HelpFormatter):
    def add_usage(self, usage: Any, actions: Any, groups: Any, prefix: Optional[str] = None) -> None:
        super().add_usage(usage, actions, groups, _("usage: ") if prefix is None else prefix)


def _localize(parser: argparse.ArgumentParser) -> None:
    """Translate the parts of the help that argparse writes itself."""
    parser.formatter_class = _Formatter
    parser._positionals.title = _("positional arguments")
    parser._optionals.title = _("options")
    for action in parser._actions:
        if isinstance(action, argparse._HelpAction):
            action.help = _("show this help message and exit")
        elif isinstance(action, argparse._VersionAction):
            action.help = _("show the version and exit")
        elif isinstance(action, argparse._SubParsersAction):
            for sub in set(action.choices.values()):
                _localize(sub)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vrsi", description=_(
        "vRSI: Visible and Verifiable Recursive Self-Improvement. Local only, no network, no telemetry."))
    p.add_argument("--version", action="version", version="vrsi %s (%s)" % (__version__, FORMAT_VERSION))
    p.add_argument("--zero-trust", action="store_true",
                   help=_("enable zero-trust strict mode (also VRSI_ZERO_TRUST=1); off by default"))
    p.add_argument("--require-encryption", action="store_true",
                   help=_("with --zero-trust: refuse unencrypted stores"))
    p.add_argument("--crash-dump", action="store_true",
                   help=_("on an unexpected error, write a local crash dump without host, user or paths "
                          "(also VRSI_CRASH_DUMP=1); off by default, nothing is sent"))
    sub = p.add_subparsers(dest="cmd", metavar="<command>")

    def store_cmd(name: str, help_: str, fn: Any, key: bool = True) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_, description=help_)
        sp.add_argument("store", help=_("path to a vRSI store directory"))
        if key:
            key_options(sp)
        sp.set_defaults(fn=fn)
        return sp

    sp = store_cmd("init", _("create a new store"), cmd_init)
    sp.add_argument("--encrypt", action="store_true", help=_("encrypt records at rest (needs vrsi[crypto])"))
    sp.add_argument("--alg", default="AES-256-GCM", choices=["AES-256-GCM", "ChaCha20-Poly1305"])
    sp.add_argument("--kdf", default=None, choices=["argon2id", "scrypt"])

    store_cmd("info", _("show store metadata"), cmd_info)
    sp = store_cmd("verify", _("verify hash chain, schema, sequence and checkpoints"), cmd_verify)
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--shallow", action="store_true", help=_("chain and structure only, skip schema"))

    sp = sub.add_parser("validate", help=_("validate a JSONL file of records against the schema"))
    sp.add_argument("file", help=_("JSONL file, or - for stdin"))
    sp.add_argument("--canonical", action="store_true", help=_("also require RFC 8785 canonical lines"))
    sp.set_defaults(fn=cmd_validate)

    sp = store_cmd("cat", _("print (decrypted) records as canonical JSONL"), cmd_cat)
    sp.add_argument("--since", type=int, default=0)
    sp.add_argument("--until", type=int, default=None, help=_("snapshot: stop before this seq"))
    sp.add_argument("--type", action="append", help=_("record type filter (repeatable)"))
    sp.add_argument("--run")

    for name, help_, fn in (
            ("compare", _("recorded facts of a candidate versus a base, every split side by side"), cmd_compare),
            ("evidence", _("the same facts plus vRSI's interpretation (evidence level E0-E4)"), cmd_evidence)):
        sp = store_cmd(name, help_, fn)
        sp.add_argument("--cand", required=True)
        sp.add_argument("--base", required=True)
        sp.add_argument("--metric", required=True)
        sp.add_argument("--run")
        sp.add_argument("--alpha", type=float, default=0.05)

    sp = store_cmd("items", _("the same item across evaluations: its recorded result in each, in log order"),
                   cmd_items)
    sp.add_argument("--metric", required=True)
    sp.add_argument("--split", default="dev")
    sp.add_argument("--run")
    sp.add_argument("--lineage", help=_("only evaluations of this artifact and of its ancestors"))
    sp.add_argument("--path", choices=["wrong_right", "right_wrong", "right_back", "wrong_back",
                                       "right", "wrong", "none"],
                    help=_("list only the items with this first and last result"))
    sp.add_argument("--item", help=_("list only the items whose id starts with this"))
    sp.add_argument("--evals", type=int, default=40, help=_("latest evaluations to take (0 = all)"))
    sp.add_argument("--limit", type=int, default=200, help=_("items to list (0 = all)"))
    sp.add_argument("--json", action="store_true")

    sp = store_cmd("export", _("export to JSONL, CSV+DDL, SQLite, Parquet or Grafana JSON"), cmd_export)
    sp.add_argument("--format", required=True, choices=["jsonl", "csv", "sqlite", "parquet", "grafana"])
    sp.add_argument("--out", required=True, help=_("output directory"))
    sp.add_argument("--since", type=int, default=0)
    sp.add_argument("--until", type=int, default=None)
    sp.add_argument("--run")
    sp.add_argument("--incremental", action="store_true", help=_("continue from the last export in --out"))
    sp.add_argument("--allow-plaintext", action="store_true", help=_("allow decrypted export of an encrypted store"))

    sp = store_cmd("metrics", _("print the store's metrics as CSV: numbers only, nothing of a record's content"),
                   cmd_metrics)
    sp.add_argument("--out", help=_("write the CSV to this file instead of printing it"))

    sp = sub.add_parser("ddl", help=_("print CREATE TABLE statements for a SQL dialect"))
    sp.add_argument("--dialect", default="mysql", choices=["mysql", "postgres", "sqlite", "hive"])
    sp.add_argument("--prefix", default="vrsi_")
    sp.set_defaults(fn=cmd_ddl)

    sp = store_cmd("serve", _("start the local read-only dashboard (127.0.0.1 only)"), cmd_serve)
    sp.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1", "::1", "localhost"])
    sp.add_argument("--port", type=int, default=8765)
    sp.add_argument("--lang", metavar="LANG", help=_(LANG_HELP))
    sp.add_argument("--interpretation", action="store_true", help=_(INTERP_HELP))
    sp.add_argument("--insecure-debug-no-auth", action="store_true",
                    help=_("DEBUG ONLY: disable the dashboard login and Host checks (still loopback only)"))

    sp = store_cmd("report", _("write a self-contained offline HTML report"), cmd_report)
    sp.add_argument("--out", default="vrsi-report.html")
    sp.add_argument("--run")
    sp.add_argument("--split", default="dev")
    sp.add_argument("--metric")
    sp.add_argument("--aggregate-only", action="store_true",
                    help=_("cross-run overview only: counts and means, no artifact hashes or per-candidate rows"))
    sp.add_argument("--lang", metavar="LANG", help=_(LANG_HELP))
    sp.add_argument("--interpretation", action="store_true", help=_(INTERP_HELP))
    sp.add_argument("--group-by", default="condition", metavar="LABEL",
                    help=_("run label used to group runs in the overview (default: condition)"))
    sp.add_argument("--include-host", action="store_true",
                    help=_("also embed host names, user names, directories and command lines from the local "
                           "context files (left out by default)"))

    sp = store_cmd("trace", _("show the log lines a record was computed from, with file, line and hash"),
                   cmd_trace)
    sp.add_argument("ref", nargs="+", help=_("record id, unique id prefix (8+ characters) or seq number"))
    sp.add_argument("--depth", type=int, default=3, help=_("how many steps to follow (default 3)"))
    sp.add_argument("--json", action="store_true")

    sp = store_cmd("env", _("show where each part of the log was written: host, directories, runtime"),
                   cmd_env)
    sp.add_argument("--run")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--no-host", action="store_true",
                    help=_("leave out host names, user names and directories"))
    sp.add_argument("--erase", action="store_true",
                    help=_("delete the local context files (host name, user, directories, command line)"))

    gp = sub.add_parser("gdpr", help=_("GDPR tools: processing record, erasure, retention"))
    gsub = gp.add_subparsers(dest="gdpr_cmd", metavar="<action>")
    for name, help_ in (("record", _("print an Art. 30 record of processing")),
                        ("erase", _("erase payloads of a subject or one payload")),
                        ("retention", _("erase payloads past their retention period")),
                        ("shred-segment", _("destroy the key of an encrypted segment"))):
        sp = gsub.add_parser(name, help=help_)
        sp.add_argument("store")
        key_options(sp)
        sp.set_defaults(fn=cmd_gdpr)
        if name == "record":
            sp.add_argument("--json", action="store_true")
        if name == "erase":
            sp.add_argument("--subject")
            sp.add_argument("--ref")
        if name == "shred-segment":
            sp.add_argument("segment", type=int)
            sp.add_argument("--yes", action="store_true")

    pp = sub.add_parser("payload", help=_("manage the optional payload store"))
    psub = pp.add_subparsers(dest="payload_cmd", metavar="<action>")
    sp = psub.add_parser("enable", help=_("enable the payload store (off by default)"))
    sp.add_argument("store")
    sp.set_defaults(fn=cmd_payload)

    zp = sub.add_parser("zerotrust", help=_("zero-trust strict mode: status and hardening"))
    zsub = zp.add_subparsers(dest="zt_cmd", metavar="<action>")
    sp = zsub.add_parser("status", help=_("show baseline, strict-mode policy, anchors and permission problems"))
    sp.add_argument("store", nargs="?")
    sp.set_defaults(fn=cmd_zerotrust)
    sp = zsub.add_parser("harden", help=_("set owner-only permissions on a store"))
    sp.add_argument("store")
    sp.set_defaults(fn=cmd_zerotrust)

    hp = sub.add_parser("hook", help=_("record tool calls of an agent harness through its hooks"))
    hsub = hp.add_subparsers(dest="hook_cmd", metavar="<harness>")
    sp = hsub.add_parser("claude-code", help=_(
        "record one Claude Code hook event read from standard input (prints nothing, always exits 0)"))
    sp.add_argument("store", help=_("path to a vRSI store directory"))
    sp.add_argument("--run", help=_("run to record into (default: claude-code)"))
    sp.add_argument("--settings", action="store_true",
                    help=_("create the store if needed and print the Claude Code settings that register this hook"))
    sp.add_argument("--flush", action="store_true",
                    help=_("write the tool calls waiting in the spool into the log now"))
    sp.set_defaults(fn=cmd_hook)

    imports.register(sub)
    watch.register(sub)

    ap = sub.add_parser("adapter", help=_("adapter SDK: start a new adapter, list installed ones"))
    asub = ap.add_subparsers(dest="adapter_cmd", metavar="<action>")
    sp = asub.add_parser("new", help=_("write a starting adapter and its contract test"))
    sp.add_argument("name", help=_("name of the adapter, for example my-loop"))
    sp.add_argument("--dir", default=".", help=_("directory to write into (default: current directory)"))
    sp.add_argument("--via", default="callback", choices=ADAPTER_VIA,
                    help=_("where the adapter attaches to the loop (default: callback)"))
    sp.set_defaults(fn=cmd_adapter)
    sp = asub.add_parser("list", help=_(
        "list adapters registered by installed packages (reads metadata, runs no adapter code)"))
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_adapter)

    template.register(sub)
    skill.register(sub)
    crash.register(sub)

    sp = sub.add_parser("schema", help=_("print the JSON Schema of a log line"))
    sp.add_argument("--out")
    sp.set_defaults(fn=cmd_schema)

    sp = sub.add_parser("doctor", help=_("check this environment"))
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_doctor)

    sp = store_cmd("demo", _("write a simulated RSI run (no GPU, model or API needed)"), cmd_demo)
    sp.add_argument("--generations", type=int, default=30)
    sp.add_argument("--seed", type=int, default=7)
    sp.add_argument("--observe", action="store_true", help=_("observe mode instead of reuse mode"))
    sp.add_argument("--encrypt", action="store_true")
    _localize(p)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    start_language()
    start_logging()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "fn", None):
        parser.print_help()
        return EXIT_USAGE
    try:
        return int(args.fn(args) or 0)
    except (StoreError, FileNotFoundError, PermissionError, ValueError, RuntimeError) as exc:
        if os.environ.get("VRSI_DEBUG"):
            raise
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_ERROR
    except BrokenPipeError:  # the reader closed the pipe (`vrsi cat STORE | head`): nothing went wrong in vRSI
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())  # the interpreter's last flush stays silent
        return EXIT_PIPE
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - not one of the errors above: a bug; the traceback still follows
        crash.report(exc, args, args.crash_dump)
        raise


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
