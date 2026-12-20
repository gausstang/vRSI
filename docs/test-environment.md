# Test environment requirements

**English** · [简体中文](zh-CN/test-environment.md) · [日本語](ja/test-environment.md) · [한국어](ko/test-environment.md) · [Español](es/test-environment.md) · [Deutsch](de/test-environment.md) · [Français](fr/test-environment.md)

vRSI's core is pure Python with no dependencies, so the test environment is small. **No GPU, no model, no API key and no
network access are needed** for any test; the demo and the tests use simulated data.

## 1. Minimum for a contributor

| component | requirement |
|---|---|
| Python | any of 3.8 – 3.14 (3.12 recommended) |
| pip packages | `pip install -e ".[dev]"` → pytest, pytest-cov, ruff, mypy (+ `jsonschema` optional for schema tests, `gepa` optional for the real GEPA searches in `tests/adapters/test_gepa_live.py`; needs Python 3.10 or later) |
| Node.js | 18, 20 or 22 for the npm package tests (`cd npm && npm test`), no npm dependencies |
| disk / RAM | < 200 MB disk, < 512 MB RAM |
| time | about a minute for the Python suite, a few seconds for the npm suite |
| OS | Linux, macOS or Windows |

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check src tests scripts
mypy src
(cd npm && npm test)
```

## 2. Full release matrix

A release is tested on every cell below. CI (`.github/workflows/ci.yml`) runs the GitHub-hosted part; the rest is run by
hand with `scripts/test-matrix.sh` (uses `uv` to fetch interpreters).

### Python versions × extras

| Python | core | `[crypto]` | `[parquet]` | status of 0.1.0 |
|---|---|---|---|---|
| 3.8 | ✔ | ✔ | – (pyarrow wheels end at older versions; not required) | passed |
| 3.9 | ✔ | ✔ | optional | passed (core, crypto) |
| 3.10 | ✔ | ✔ | ✔ | passed (core, crypto) |
| 3.11 | ✔ | ✔ | ✔ | passed (core, crypto) |
| 3.12 | ✔ | ✔ | ✔ | passed (core, crypto) |
| 3.13 | ✔ | ✔ | ✔ | passed (core, crypto) |
| 3.14 | ✔ | ✔ | ✔ | passed (core, crypto) |
| 3.15 (pre-release) | ✔ | allowed to fail | allowed to fail | core passed; `cryptography` bindings not yet working, crypto tests skip |
| PyPy 3.10 / 3.11 | ✔ | ✔ | – | **not yet tested** |

Parquet tests (`tests/exporters/test_export.py::test_parquet*`) are skipped automatically when `pyarrow` is missing; run them at least
on one Python ≥ 3.11 per release.

### Operating systems × CPU

| platform | runner / device | what to run |
|---|---|---|
| Linux x86-64 (glibc) | `ubuntu-latest` | full matrix |
| Linux ARM64 | `ubuntu-24.04-arm` | 3.8, 3.12, 3.14 with crypto |
| macOS ARM64 | `macos-latest` | 3.10, 3.14 |
| Windows x86-64 | `windows-latest` | 3.8, 3.12, 3.14 (exercises `msvcrt` locking, no POSIX permissions) |
| Linux musl | `python:3.12-alpine` container | core + crypto |
| Edge (manual, before a release) | NVIDIA Jetson AGX Thor (JetPack 7) or GB10/DGX Spark; one RK3588 board (Debian 12) | `pytest -q`, `vrsi demo`, `vrsi verify`, `vrsi serve` reached through `ssh -L` |

### Node.js

| Node | what |
|---|---|
| 18, 20, 22 | `npm test` (conformance suite, JCS vectors, verifier) on Linux; 22 also on Windows |

## 3. What the suites cover

* **Unit and property tests** (`tests/`): canonical JSON (RFC 8785 vectors), UUIDv7 monotonicity, bitsets, mergeable
  statistics, exact tests, e-process, store write / torn-tail repair / rotation / locking, encryption (both AEADs, both KDFs,
  shredding), schema, recorder API, evidence levels E0–E4, reuse leakage rules and fail-open behaviour, exports and DDL,
  GDPR tools, dashboard (login, Host check, CSP, lockout), CLI exit codes, zero-trust policy.
* **Conformance suite** (`conformance/`): a deterministic valid store and six tampered stores with expected verdicts,
  plus canonicalisation and bitset vectors. Both the Python and the JavaScript implementation must produce identical
  results. Regenerate with `python scripts/make_conformance.py` and the diff must be empty.
* **Installed-package mode**: `VRSI_TEST_INSTALLED=1 pytest` runs the tests against the built wheel instead of `src/`
  (used by `scripts/test-matrix.sh`), which catches packaging mistakes.

## 4. Build and packaging checks (before a release)

```bash
python -m build                       # sdist + wheel
python -m twine check dist/*
python -m pip install dist/vrsi-*.whl && vrsi doctor
(cd npm && npm pack --dry-run)        # check the file list: no tests, no keys, no stores
```

## 5. Hardware for research experiments (not for tests)

The test suites need none of this. For the research experiments built on vRSI the project uses one GB10 machine (128 GB
unified memory) and one desktop with an RTX 5070 Ti 16 GB. Users of the library need neither: vRSI runs on a CPU-only
laptop or an ARM board.
