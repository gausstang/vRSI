#!/usr/bin/env python3
"""Change audit: every file of the project is in a state that a recorded, reviewed change produced.

Standard library only; works without git and without any hosting service.

    audit/baseline.json     the audited starting state: path -> SHA-256 of every file
    audit/changes/*.json    one record per change: what changed (before/after hashes), why, who,
                            the results of the quality checks, and the review

    python tools/change_audit/change_audit.py status            what differs from the recorded state
    python tools/change_audit/change_audit.py record  --id ID --title T --reason R --author A
                                 [--spec-card-unchanged WHY] [--release-notes-unchanged WHY]
    python tools/change_audit/change_audit.py review  ID --reviewer NAME [--notes TEXT]
    python tools/change_audit/change_audit.py check   [--release]
    python tools/change_audit/change_audit.py gates           every quality check, then `check`: run before a PR
    python tools/change_audit/change_audit.py baseline --description TEXT   (once per project)

`check` fails when a file differs from the baseline plus all records, when a record does not
continue the state before it, or when a reviewed record was edited afterwards. `check --release`
also fails when a record has no review by someone other than its author.

`record` refuses a change that leaves the product card or the release notes as they are, unless
it is told why this change does not touch what they say.

The rules and the reasons for them are in docs/engineering.md.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

FORMAT = "vrsi-change-audit/1"
AUDIT_DIR = "audit"
# Not part of the audited state: version-control data and what tools generate on the machine, in any
# directory; and the audit's own files at the top (a record cannot hold its own hash).
SKIP_DIRS = {
    ".git", "__pycache__", "dist", "build", ".venv", "venv", "node_modules", ".matrix",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "htmlcov",
}
SKIP_SUFFIXES = (".pyc", ".pyo", ".egg-info", ".coverage", ".DS_Store", "Thumbs.db")
# A change here can weaken a promise vRSI makes (security, the data format, what is released and
# how it is checked); the record is marked so that the reviewer reads these files first.
HIGH_RISK = (
    "src/vrsi/security/", "src/vrsi/core/", "packages/vrsi-center/src/", "src/vrsi/schema/", "schema/", "conformance/",
    "tools/verify/", "tools/release/", "tools/change_audit/", ".github/workflows/", "pyproject.toml",
    "npm/package.json",
)
# The quality checks a change must pass before it can be recorded. {py} is the running interpreter.
CHECKS = (
    ("tests", ("{py}", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--cov")),
    ("lint", ("{py}", "-m", "ruff", "check", "src", "tests", "scripts", "tools", "examples", "packages")),
    ("types", ("{py}", "-m", "mypy")),
    ("security", ("{py}", "-m", "bandit", "-q", "-r", "src/vrsi", "packages/vrsi-center/src", "-ll")),
)
# What every change keeps true together with the code (rule of the project owner, 2026-12-10): a
# record holds all files of each entry as changed, or the reason why this change leaves them alone.
COMPANIONS = {
    "spec_card": ("docs/spec-card.md", "docs/zh-CN/spec-card.md"),
    "release_notes": ("CHANGELOG.md",),
}
ID_PATTERN = re.compile(r"^[0-9]{8}-[a-z0-9][a-z0-9-]{2,60}$")


class AuditError(Exception):
    """The audit data cannot be used as asked; the message says what to do."""


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def tree_state(root):
    """path -> SHA-256 for every audited file under *root* (paths with `/`, sorted)."""
    state = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.endswith(".egg-info")
                         and not (d == root and x == AUDIT_DIR))
        for name in sorted(files):
            if name.endswith(SKIP_SUFFIXES) or name == ".git":  # a git worktree has a .git file, not a directory
                continue
            full = os.path.join(d, name)
            state[os.path.relpath(full, root).replace(os.sep, "/")] = _sha256(full)
    return state


def state_digest(state):
    """One SHA-256 that names a whole state."""
    text = "".join("%s  %s\n" % (state[p], p) for p in sorted(state))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        raise AuditError("cannot read %s: %s" % (path, e))
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise AuditError("%s is not a %s file" % (path, FORMAT))
    return doc


def _write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


def load_baseline(root):
    path = os.path.join(root, AUDIT_DIR, "baseline.json")
    if not os.path.isfile(path):
        raise AuditError("no %s/baseline.json: run `baseline` once to start the audit" % AUDIT_DIR)
    return _load_json(path)


def load_records(root):
    """All change records, oldest first (by creation time, then id)."""
    folder = os.path.join(root, AUDIT_DIR, "changes")
    names = sorted(n for n in os.listdir(folder) if n.endswith(".json")) if os.path.isdir(folder) else []
    records = []
    for name in names:
        rec = _load_json(os.path.join(folder, name))
        if rec.get("id") != name[:-5]:
            raise AuditError("%s: the id inside is not the file name" % name)
        records.append(rec)
    return sorted(records, key=lambda r: (r["created"], r["id"]))


def record_digest(rec):
    """SHA-256 of a record without its review: what a reviewer signs off."""
    body = {k: v for k, v in rec.items() if k != "review"}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def replay(baseline, records):
    """The state the records lead to, and the problems found on the way."""
    state = dict(baseline["files"])
    problems = []
    for rec in records:
        for path, change in sorted(rec["files"].items()):
            if state.get(path) != change["before"]:
                problems.append("%s: %s was not in the state this record says it changed" % (rec["id"], path))
            if change["after"] is None:
                state.pop(path, None)
            else:
                state[path] = change["after"]
        review = rec.get("review")
        if review and review.get("record_sha256") != record_digest(rec):
            problems.append("%s: edited after its review; review it again" % rec["id"])
    return state, problems


def difference(recorded, actual):
    """path -> {before, after} for every file whose content is not the recorded one."""
    return {
        p: {"before": recorded.get(p), "after": actual.get(p)}
        for p in sorted(set(recorded) | set(actual)) if recorded.get(p) != actual.get(p)
    }


def unreviewed(records):
    """Ids of records without an approval by someone other than the author."""
    out = []
    for rec in records:
        review = rec.get("review") or {}
        if review.get("verdict") != "approved" or review.get("reviewer", "").strip().lower() == rec["author"].strip().lower():
            out.append(rec["id"])
    return out


def check(root, release=False):
    """Problems that make the tree unacceptable; an empty list means the audit holds."""
    records = load_records(root)
    recorded, problems = replay(load_baseline(root), records)
    for path, change in difference(recorded, tree_state(root)).items():
        what = "added" if change["before"] is None else "removed" if change["after"] is None else "changed"
        problems.append("%s: %s without a change record" % (path, what))
    if release:
        problems += ["%s: not approved by a reviewer other than its author" % i for i in unreviewed(records)]
    return problems


def summary(root):
    """What a release manifest states about the audit of the tree it was built from."""
    records = load_records(root)
    baseline = load_baseline(root)
    return {
        "format": FORMAT,
        "baseline_sha256": state_digest(baseline["files"]),
        "state_sha256": state_digest(tree_state(root)),
        "records": len(records),
        "unreviewed": unreviewed(records),
        "problems": len(check(root, release=True)),
    }


def run_checks(root, runner=subprocess.run):
    """Run the quality checks; one result per check with the exit status and the last output line."""
    results = []
    for name, command in CHECKS:
        argv = [part.format(py=sys.executable) for part in command]
        done = runner(argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        lines = done.stdout.decode("utf-8", "replace").strip().splitlines()
        results.append({"name": name, "command": " ".join(command).replace("{py}", "python"),
                        "exit": done.returncode, "summary": lines[-1].strip() if lines else ""})
    return results


def run_gates(root, out, runner=subprocess.run):
    """Run every quality check with its full output, then `check`; the one command to run before a change is handed over."""
    failed = []
    for name, command in CHECKS:
        argv = [part.format(py=sys.executable) for part in command]
        out.write("== %s: %s\n" % (name, " ".join(command).replace("{py}", "python")))
        out.flush()
        if runner(argv, cwd=root, check=False).returncode != 0:
            failed.append(name)
    problems = check(root)
    for line in problems:
        out.write(line + "\n")
    if problems:
        failed.append("change audit")
    out.write("gates: %s\n" % ("FAILED: " + ", ".join(failed) if failed else "ok"))
    return 1 if failed else 0


def _git_commit(root):
    """The commit the change was made on, when the tree is a git checkout; else None."""
    try:
        done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, check=False)
    except OSError:
        return None
    return done.stdout.decode("ascii", "replace").strip() or None if done.returncode == 0 else None


def _today():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_baseline(root, description, now=_today):
    path = os.path.join(root, AUDIT_DIR, "baseline.json")
    if os.path.exists(path):
        raise AuditError("%s exists; a project has one baseline" % path)
    doc = {"format": FORMAT, "created": now(), "description": description, "commit": _git_commit(root),
           "files": tree_state(root)}
    _write_json(path, doc)
    return doc


def companions(files, unchanged):
    """name -> "updated", or the reason given for leaving it alone; AuditError when neither holds."""
    out = {}
    for name, paths in COMPANIONS.items():
        why = (unchanged.get(name) or "").strip()
        if all(files.get(p, {}).get("after") for p in paths):
            out[name] = "updated"
        elif why:
            out[name] = "unchanged: " + why
        else:
            raise AuditError("not recorded: this change does not update %s; update it, or give the reason with --%s-unchanged"
                             % (" and ".join(paths), name.replace("_", "-")))
    return out


def make_record(root, change_id, title, reason, author, kind="change", unchanged=None, runner=subprocess.run, now=_today):
    """Record the difference between the recorded state and the tree as one change, after the checks pass.

    *unchanged* maps a name of COMPANIONS to the reason why this change leaves those files as they are.
    """
    if not ID_PATTERN.match(change_id):
        raise AuditError("id must look like 20261208-short-name (date, then lower-case words)")
    path = os.path.join(root, AUDIT_DIR, "changes", change_id + ".json")
    earlier = [r for r in load_records(root) if r["id"] != change_id]
    if os.path.exists(path) and _load_json(path).get("review"):
        raise AuditError("%s is reviewed; record further work as a new change" % change_id)
    recorded, problems = replay(load_baseline(root), earlier)
    if problems:
        raise AuditError("the earlier records have problems; run `check`:\n  " + "\n  ".join(problems))
    files = difference(recorded, tree_state(root))
    if not files:
        raise AuditError("nothing differs from the recorded state")
    kept_true = companions(files, unchanged or {})
    checks = run_checks(root, runner)
    failed = [c["name"] for c in checks if c["exit"] != 0]
    if failed:
        raise AuditError("not recorded, these checks fail: %s" % ", ".join(failed))
    rec = {
        "format": FORMAT, "id": change_id, "created": now(), "title": title, "reason": reason, "kind": kind,
        "author": author, "commit": _git_commit(root), "files": files, "companions": kept_true,
        "high_risk": sorted(p for p in files if p.startswith(HIGH_RISK)), "checks": checks, "review": None,
    }
    _write_json(path, rec)
    return rec


def make_review(root, change_id, reviewer, notes="", now=_today):
    path = os.path.join(root, AUDIT_DIR, "changes", change_id + ".json")
    if not os.path.isfile(path):
        raise AuditError("no record %s" % change_id)
    rec = _load_json(path)
    if reviewer.strip().lower() == rec["author"].strip().lower():
        raise AuditError("the author of a change cannot be its reviewer")
    rec["review"] = {"reviewer": reviewer, "date": now(), "verdict": "approved", "notes": notes,
                     "record_sha256": record_digest(rec)}
    _write_json(path, rec)
    return rec


def _parser():
    p = argparse.ArgumentParser(prog="change_audit.py", description=__doc__.split("\n")[0])
    p.add_argument("--root", default=os.getcwd(), help="project directory (default: the current one)")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="show what differs from the recorded state and which records wait for review")
    s = sub.add_parser("record", help="run the checks and record the current difference as one change")
    s.add_argument("--id", required=True, help="date and short name, e.g. 20261208-login-lock")
    s.add_argument("--title", required=True)
    s.add_argument("--reason", required=True, help="why the change is made: the requirement, finding or decision")
    s.add_argument("--author", required=True)
    s.add_argument("--kind", default="change", choices=["change", "fix", "security", "format", "docs", "release"])
    for name, paths in COMPANIONS.items():
        s.add_argument("--%s-unchanged" % name.replace("_", "-"), dest=name, metavar="WHY",
                       help="why this change leaves %s as it is" % " and ".join(paths))
    s = sub.add_parser("review", help="approve a record as its reviewer")
    s.add_argument("id")
    s.add_argument("--reviewer", required=True)
    s.add_argument("--notes", default="")
    s = sub.add_parser("check", help="fail unless every file is in a recorded state")
    s.add_argument("--release", action="store_true", help="also require every record to be reviewed")
    sub.add_parser("gates", help="run every quality check and then `check`, as CI does; run it before a pull request")
    s = sub.add_parser("baseline", help="start the audit from the current state (once)")
    s.add_argument("--description", required=True, help="what audit this state went through")
    return p


def main(argv=None, out=None):
    out = out or sys.stdout
    args = _parser().parse_args(argv)
    root = os.path.abspath(args.root)
    try:
        if args.command == "baseline":
            doc = make_baseline(root, args.description)
            out.write("baseline written: %d files, state %s\n" % (len(doc["files"]), state_digest(doc["files"])))
        elif args.command == "record":
            rec = make_record(root, args.id, args.title, args.reason, args.author, args.kind,
                              unchanged={name: getattr(args, name) for name in COMPANIONS})
            out.write("recorded %s: %d files (%d high risk); waits for review\n"
                      % (rec["id"], len(rec["files"]), len(rec["high_risk"])))
        elif args.command == "review":
            make_review(root, args.id, args.reviewer, args.notes)
            out.write("approved %s\n" % args.id)
        elif args.command == "status":
            records = load_records(root)
            recorded, problems = replay(load_baseline(root), records)
            diff = difference(recorded, tree_state(root))
            out.write("%d records, %d wait for review, %d files differ from the recorded state\n"
                      % (len(records), len(unreviewed(records)), len(diff)))
            for line in problems + ["unrecorded: " + p for p in diff] + ["waits for review: " + i for i in unreviewed(records)]:
                out.write("  " + line + "\n")
        elif args.command == "gates":
            return run_gates(root, out)
        else:
            problems = check(root, release=args.release)
            for line in problems:
                out.write(line + "\n")
            out.write("change audit: %s\n" % ("FAILED, %d problems" % len(problems) if problems else "ok"))
            return 1 if problems else 0
    except AuditError as e:
        out.write("error: %s\n" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
