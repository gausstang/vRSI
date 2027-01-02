# Contributing to vRSI

Thank you for helping. vRSI is a small, dependency-free library whose main promises are **correctness of the data
format**, **no network access** and **privacy by default**. Contributions are judged against those first.

## Ground rules

1. **No network code.** No HTTP clients, telemetry, update checks or remote logging, in Python or JavaScript. The only
   socket is the loopback dashboard.
2. **No new runtime dependencies in the core.** Optional features go behind an extra (`vrsi[...]`) and must degrade
   gracefully when the extra is missing.
3. **Python 3.8 compatible.** No `match`, no `X | Y` type unions at runtime, no `list[int]` outside `from __future__ import
   annotations`, no walrus-heavy rewrites of stable code. CI runs 3.8.
4. **Format changes follow the spec.** Any change to records must update `docs/data-format.md`,
   `docs/zh-CN/data-format.md`, `src/vrsi/core/schema.py`, the generated JSON Schema and, if relevant, the conformance suite and
   the JavaScript reader. Minor versions may only add optional fields, record types or enumeration values.
5. **Never log raw content by default.** New record fields hold ids, hashes, numbers or references.
6. **Never commit stores, keys or payloads**, even test ones outside `conformance/`.

## Source layout

```
src/vrsi/
  security/    encryption at rest, zero-trust strict mode; imports nothing else from vRSI
  core/        data format, store, recorder, views, statistics, recorded facts, GDPR tools; imports security only
  interpret/   vRSI's interpretation of recorded facts (evidence levels E0-E4); loaded only on request
  reuse/       reuse mode (off by default): queries a loop may ask about its own data; loaded only on request
  sdk/         adapter SDK and its test kit
  adapters/    built-in adapters, one file per environment
  hooks/       code run by agent-harness hooks
  icons/       built-in stage icons (SVG data), reading a user's own image file
  templates/   template file format, the user's template library, built-in templates (CSV data)
  skill/       the Agent Skill that teaches a coding assistant to use vRSI (Markdown data), and the directory
               and plugin layout of each coding tool; imports nothing else from vRSI
  exporters/   exports for customers' own data systems
  dashboard/   the loopback server and its static page
  cli/         the command line
  i18n.py, locale/   message catalogue (seven languages)
tests/         same directories as src/vrsi
packages/vrsi-center/   a separately installed package: the centre node (server, tables), the command with which a
               sub-node sends its metrics (uplink) and the encrypted link; its own pyproject.toml, src/ and tests/.
               It is the only place with code that listens beyond this machine or connects to another one
tools/         single-file tools that are not part of the package: change audit, release manifest and signature,
               the customers' package checker, audit scripts, importers
audit/         the change audit's data: baseline and one record per change (written by tools/change_audit)
```

`tests/test_layout.py` enforces which package may import which, and that `src/vrsi` has no code that reaches another
machine. A new package needs a rule there.

## Setup

```bash
git clone git@github.com:gausstang/vRSI.git && cd vRSI
python -m venv .venv && . .venv/bin/activate
python -m pip install -e ".[dev]" -e packages/vrsi-center
```

## Before you open a pull request

```bash
python tools/change_audit/change_audit.py gates   # tests with coverage floor, ruff, mypy, bandit, change audit
(cd npm && npm test)
# if you touched schema.py:
python -m vrsi schema --out schema/vrsi-0.1.schema.json && cp schema/vrsi-0.1.schema.json src/vrsi/schema/
# if you touched the store, canonical form or bitsets:
python scripts/make_conformance.py && git diff --exit-code conformance/
```

Run `scripts/test-matrix.sh` (needs `uv`) when you touch anything version-sensitive. See
[docs/test-environment.md](docs/test-environment.md).

## Every change is recorded and reviewed

The project is engineered top-down; [docs/engineering.md](docs/engineering.md) has the requirements, the life of a
change and the review checklist. When your change is ready:

```bash
python tools/change_audit/change_audit.py record --id 20261208-short-name --title "..." --reason "..." --author "you"
```

runs the same checks as `gates` and writes `audit/changes/<id>.json` with the hash of every file you changed.
Commit that file with the change. Someone else reviews and approves it with `change_audit.py review`. A tree with a
change that has no record fails `change_audit.py check` (CI, and `tools/hooks/pre-push` once you run
`git config core.hooksPath tools/hooks`).

## Commit and PR style

* One logical change per PR; describe the user-visible effect and how you tested it.
* Update `CHANGELOG.md` under "Unreleased".
* By contributing you agree that your contribution is licensed under the Apache License 2.0 (inbound = outbound).

## Reporting bugs

Use the issue templates. Attach `vrsi doctor --json` and `vrsi verify STORE --json`, never the store itself. Security
issues: see [SECURITY.md](SECURITY.md).
