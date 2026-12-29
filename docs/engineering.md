# Engineering handbook

**English** · [简体中文](zh-CN/engineering.md) · [日本語](ja/engineering.md) · [한국어](ko/engineering.md) · [Español](es/engineering.md) · [Deutsch](de/engineering.md) · [Français](fr/engineering.md)

vRSI is engineered top-down. Each level below exists because of the level above it and is checked against it. A
change that cannot name the level above it that asks for it is not made.

## 1. The levels

| # | level | what it fixes | where it is written | who decides |
|---|---|---|---|---|
| 1 | Mission | a safe RSI monitoring and general RSI data-flow community; vRSI records and shows faithfully, it does not judge and does not take part in the loop | [README](../README.md) | project owner |
| 2 | Requirements | what must always hold (section 2) | this file | project owner |
| 3 | Architecture | packages and which may import which; the data format | [CONTRIBUTING](../CONTRIBUTING.md), [data-format.md](data-format.md) | maintainers; the owner for the format |
| 4 | Change | the reason, the files, the user-visible effect | a change record in `audit/changes/`, `CHANGELOG.md` | author |
| 5 | Code and tests | the implementation and the proof that it works | `src/`, `tests/` | author |
| 6 | Verification | the quality gates (section 4) | results inside the change record | tools |
| 7 | Review | a second person accepts the change | the review inside the change record | reviewer |
| 8 | Release | which package files are the release | signed manifest ([releasing.md](releasing.md)) | project owner |
| 9 | Customer | the package received is the package released | [verify-package.md](verify-package.md) | customer |

## 2. Requirements

| id | requirement | checked by |
|---|---|---|
| R1 | Compliance first (GDPR): no raw content by default; personal data stays local and can be erased | `tests/dashboard/test_gdpr_dashboard_cli.py`, `docs/gdpr.md` |
| R2 | Faithful, tamper-evident record: every change to a log is detected | `tests/core/test_store.py`, `tests/core/test_conformance.py` |
| R3 | No telemetry; `vrsi` has no code that reaches another machine; sending metrics is the separate package `vrsi-center`, only when the user starts it, then TLS 1.3 with pinned certificates | `tests/test_layout.py`, `packages/vrsi-center/tests/test_center.py` |
| R4 | Both dashboards need a login; passwords are stored as salted scrypt hashes | `tests/security/test_accounts.py` |
| R5 | The core has no third-party dependency and runs on Python 3.8 and later, including ARM | `pyproject.toml`, `scripts/test-matrix.sh` |
| R6 | The data format is strict and versioned: unknown types are rejected | `tests/core/test_schema.py`, `docs/data-format.md` |
| R7 | Every number shown can be traced to the raw records | `tests/core/test_trace.py` |
| R8 | Source layout by responsibility; a package imports only what its rule allows | `tests/test_layout.py` |
| R9 | User interface, command line and documentation in seven languages | `tests/test_i18n.py` |
| R10 | No code that is dead, invalid or cannot be explained | `pyproject.toml` (lint rules), review checklist in section 3 |
| R11 | Every change is recorded, checked and reviewed | `tools/change_audit/change_audit.py`, `tests/tools/test_change_audit.py` |
| R12 | A customer can check that a package is complete, unchanged and from the maintainers | `tools/verify/vrsi_verify.py`, `tests/tools/test_verify_package.py` |
| R13 | Nothing is published without the project owner's decision | `docs/releasing.md`, `.github/workflows/release.yml` |
| R14 | Every change updates the product card and the release notes, or its record says why it leaves them as they are | `tools/change_audit/change_audit.py`, `docs/spec-card.md` |
| R15 | One output rule: a command prints its result on standard output and its errors on standard error; all other output goes through `logging.getLogger(__name__)` in one format (`docs/debugging.md`, "The log") | ruff rules `T20`, `TID251`, `LOG`, `G` (`pyproject.toml`), `tests/test_logging.py` |

A new requirement gets the next id and a check. A requirement whose check is weak is listed in section 7.

## 3. The life of a change

1. **Reason.** A requirement above, a finding (for example an id from an audit report) or a decision of the project
   owner. It goes into the change record.
2. **One logical change.** Small enough for a reviewer to read completely.
3. **Tests with the change.** A fix comes with a test that fails without it.
4. **Documentation** in English and Simplified Chinese and an entry in `CHANGELOG.md`, when users can see the
   change. The pages in the other five languages are brought up to date together before a release
   ([releasing.md](releasing.md)); between releases they may be behind. User-interface and command-line texts are
   still added in all seven languages with the change.
5. **Product card and release notes.** Every change updates [spec-card.md](spec-card.md) (English and Simplified
   Chinese) and `CHANGELOG.md`, which is the release notes. A change that alters nothing they say (for example a
   refactoring) gives the reason instead: `--spec-card-unchanged WHY`, `--release-notes-unchanged WHY`. Without
   one or the other the change cannot be recorded. Numbers on the card are measured
   (`python tools/audit/footprint.py`), not estimated.
6. **Record.** `python tools/change_audit/change_audit.py record --id 20261208-short-name --title ... --reason ... --author ...`
   runs the quality gates and writes the record. If a gate fails, nothing is recorded.
7. **Review** by someone other than the author, files marked high risk first, then
   `python tools/change_audit/change_audit.py review ID --reviewer NAME --notes ...`.
8. **Hand over** only when `change_audit.py check` passes; **release** only when `check --release` passes.

The reviewer checks:

* the reason holds and the change does no more than the reason asks;
* every added line runs in some case, and its purpose is clear from the code or a comment;
* no new dependency, no new network use, no raw content in records, no personal data in logs;
* errors are handled where they occur, with a message that says what to do;
* tests check behaviour (they would fail if the code were wrong);
* documentation says what the code does.

## 4. Quality gates

| gate | command | runs |
|---|---|---|
| all of the four below, then the change audit | `python tools/change_audit/change_audit.py gates` | before a pull request (the same checks as a record and CI) |
| tests, with a branch-coverage floor (`fail_under` in `pyproject.toml`) | `python -m pytest -q --cov` | on every record; CI on every supported Python and system (coverage in one job) |
| lint, including security rules | `ruff check src tests scripts tools examples packages` | on every record; CI |
| types | `mypy` | on every record; CI |
| security scan | `bandit -q -r src/vrsi packages/vrsi-center/src -ll` | on every record; CI, which also runs `pip-audit` |
| layout | `tests/test_layout.py` | with the tests |
| output rule | ruff rules `T20`, `TID251`, `LOG`, `G` and `tests/test_logging.py` | with lint and the tests |
| format conformance | `python scripts/make_conformance.py` and no difference in `conformance/` | CI; by hand when the store or canonical form changes |
| Python 3.8 to 3.15 | `scripts/test-matrix.sh` | before a release |
| robustness and performance | scripts in `tools/audit/` | before a release |
| change audit | `python tools/change_audit/change_audit.py check` | CI; `tools/hooks/pre-push`; `--release` before a release |

## 5. Change audit

```
audit/baseline.json     the audited starting state: SHA-256 of every file
audit/changes/ID.json   one record per change
```

A record holds: id, title, reason, kind, author, time, the commit it was made on, every changed file with its
SHA-256 before and after, the files marked high risk (security, core, centre node, format, release and audit
tools, CI), whether the product card and the release notes were updated or why not,
the result of each quality gate, and the review (reviewer, time, notes, and the hash of the record as
reviewed).

`check` proves:

* every file is exactly in the state that the baseline and the records lead to, so no file was changed, added or
  removed outside a record;
* the records continue one another without a gap;
* a reviewed record was not edited afterwards;
* with `--release`: every record is approved by someone other than its author.

`check` does not prove that the reviewer read carefully, or who typed a name. Identity comes from the signature on
the release ([verify-package.md](verify-package.md)). It works without git and without a hosting service; with
git, turn on the hook once: `git config core.hooksPath tools/hooks`.

Records hold the names of authors and reviewers. That is personal data which the project keeps to account for its
changes; a contributor may use a handle.

## 6. Release

Steps and the release key: [releasing.md](releasing.md). What customers do with the result:
[verify-package.md](verify-package.md).

## 7. Known gaps (2026-12-29)

* There is one release key (since 2026-12-10, fingerprint in [verify-package.md](verify-package.md)); every release
  since 0.1.0a1 is signed with it. It is on the project owner's machine; there is no second signer and no procedure
  for replacing it.
* Names in change records are typed, not signed.
* `pip-audit` (known advisories in dependencies) needs the network and runs in CI only.
* Two functions are far more complex than the rest (`_semantic`, `verify_store`); R10 is hard to review there.
* Between releases the documentation in Japanese, Korean, Spanish, German and French may be behind the English and
  Chinese pages (decision of the project owner, 2026-12-08). No check compares the content of the translations;
  bringing them up to date is a step of the release checklist.
* Hosted CI runs on every push to the public repository only since 2026-12-10. Before that date the gates ran
  only when a change was recorded.
* GitHub Actions are pinned to a commit (the version is in a comment beside it); Dependabot proposes updates. The
  robustness and performance scripts in `tools/audit/` run by hand before a release, not in CI.
