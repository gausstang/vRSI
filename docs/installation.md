# Installing vRSI

**English** · [简体中文](zh-CN/installation.md) · [日本語](ja/installation.md) · [한국어](ko/installation.md) · [Español](es/installation.md) · [Deutsch](de/installation.md) · [Français](fr/installation.md)

vRSI has **no required dependencies**. The core runs on the Python standard library alone, so it installs the same way on
a laptop, a CI runner, an air-gapped server or an ARM edge board.

## 1. Requirements

| | minimum | notes |
|---|---|---|
| Python | **3.8** | tested 3.8 to 3.14; 3.15 (pre-release) core tested. See "Why 3.8" below. |
| `sqlite3` module | optional | only for `vrsi export --format sqlite`. Some minimal Python builds omit it. |
| OS | Linux, macOS, Windows | file locking uses `fcntl` (POSIX) or `msvcrt` (Windows). |
| CPU | any | pure Python, no compiled code. Tested on x86-64 and ARM64 (aarch64); 32-bit ARM, RISC-V and PyPy are **not tested** (see the [product card](spec-card.md)). |
| Node.js | 18 | only for the optional npm package. |

Optional extras:

| extra | installs | gives you | platform note |
|---|---|---|---|
| `vrsi[crypto]` | `cryptography>=49` (`>=47` on Python 3.8) | at-rest encryption (AES-256-GCM / ChaCha20-Poly1305, Argon2id or scrypt) | wheels for x86-64 and aarch64 on Linux (glibc and musl), macOS, Windows |
| `vrsi[parquet]` | `pyarrow>=14.0.1` | Hive-partitioned Parquet export for Spark/Hive/Trino | recent pyarrow needs Python ≥ 3.10 (pyarrow 26 needs ≥ 3.11); aarch64 wheels exist |
| `vrsi[yaml]` | `pyyaml>=6.0.1` | reading a PenguinHarness `scoreboard.yaml` (`vrsi import-penguin`) | pure-Python fallback where no wheel exists |
| `vrsi[all]` | all three | | |

The centre node and the command with which a sub-node sends its metrics are a separate package, `vrsi-center`
(`python -m pip install vrsi-center`, [Centre node](center.md)). `vrsi` without it has no code that connects to another
machine.

### Why 3.8 and not "every Python 3"

Python 3.0 to 3.7 are end-of-life (3.7 since June 2023), current `pip`, `setuptools`, `hatchling` and the PyPI upload
toolchain no longer run on them, and GitHub-hosted CI no longer provides them. A package that claims 3.0 support could not
be built, installed with modern pip or tested there, so the claim would be false. 3.8 is the oldest version we can install
and test end to end, and the code avoids every newer syntax feature to keep it that way. `requires-python = ">=3.8"` makes
pip on an older interpreter refuse cleanly instead of failing at import time.

## 2. From PyPI (once released)

> vRSI is published on PyPI and npm as an alpha. pip installs a pre-release only when asked to: add `--pre` to the
> commands below, or name the version (`vrsi==0.1.0a6`).

```bash
python -m pip install vrsi              # core
python -m pip install "vrsi[crypto]"    # + encryption
python -m pip install "vrsi[parquet]"   # + Parquet
python -m pip install "vrsi[yaml]"      # + reading YAML files
vrsi doctor                             # check the environment
```

Isolated CLI installs:

```bash
pipx install vrsi
uv tool install vrsi
```

In a project managed by uv or Poetry: `uv add vrsi` / `poetry add vrsi`.
Conda: there is no conda-forge package yet; inside a conda env use `python -m pip install vrsi` (no compiled code, so this
is safe).

## 3. From the Git repository

The repository is public, so no GitHub account or credential is needed.

```bash
python -m pip install "git+https://github.com/gausstang/vRSI.git"
python -m pip install "vrsi[crypto] @ git+https://github.com/gausstang/vRSI.git@main"
```

Editable install for development:

```bash
git clone git@github.com:gausstang/vRSI.git && cd vRSI
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m pytest
```

## 4. Offline / air-gapped install

Build once on a connected machine, copy the files, install without an index:

```bash
# connected machine
python -m pip install build
python -m build                      # -> dist/vrsi-0.1.0a6-py3-none-any.whl and dist/vrsi-0.1.0a6.tar.gz
# optional extras for the TARGET platform, e.g. an aarch64 board with Python 3.12:
python -m pip download "cryptography>=49" -d wheelhouse \
    --only-binary=:all: --platform manylinux_2_28_aarch64 --python-version 3.12
# target machine
python -m pip install --no-index --find-links ./dist --find-links ./wheelhouse "vrsi[crypto]"
```

The core wheel is `py3-none-any`: one file for every OS, CPU and Python ≥ 3.8.

## 5. ARM edge devices

The core needs nothing beyond Python and has no compiled code. ARM64 Linux is tested by the hosted test run; the boards below were **not** tested themselves (see the [product card](spec-card.md)). Notes for the boards we target:

| device | typical OS | Python | notes |
|---|---|---|---|
| NVIDIA Jetson AGX Thor | JetPack 7 (Ubuntu 24.04, aarch64) | 3.12 | core, crypto and parquet wheels all available |
| NVIDIA Jetson Orin | JetPack 6 (Ubuntu 22.04) | 3.10 | as above |
| NVIDIA DGX Spark / GB10 | DGX OS (Ubuntu 24.04, aarch64) | 3.12 | as above |
| Rockchip RK3588 boards | vendor Debian 12 / Ubuntu 22.04, aarch64 | 3.11 / 3.10 | as above; on 32-bit userlands use the core only |
| Raspberry Pi 4/5 | Raspberry Pi OS 64-bit (Debian 12) | 3.11 | as above |
| Alpine / musl images | | | `cryptography` and `pyarrow` ship musllinux wheels |

Recommendations for edge use:

* Write the store to local flash, not a network share. The default `fsync="segment"` flushes every record to the OS and
  fsyncs on rotation and close; on boards that lose power abruptly use `Recorder(..., fsync="always")`. A torn last line is
  repaired and recorded (`seg.torn`) on the next open.
* On very slow storage use `Recorder(..., background=True)` so logging never blocks the loop, and `on_full="drop"` if you
  prefer losing records over stalling (drops are counted).
* Run the dashboard on the device and reach it through an SSH tunnel (`ssh -L 8765:127.0.0.1:8765 board`), never by
  binding to a public interface (vRSI refuses that anyway).
* Use `vrsi export --incremental` and copy the files with your own tooling; vRSI sends nothing over the network
  except the metrics table of `vrsi-center uplink`, when you start it ([Centre node](center.md)).

## 6. Node.js / npm package

The npm package `@vrsi/vrsi` is a small, dependency-free JavaScript companion. It **does not install Python** and has **no install
scripts**.

```bash
npm install @vrsi/vrsi            # library: JCS, store reader, chain verifier, bitsets
npm install -g @vrsi/vrsi         # CLI
```

* `vrsi verify|cat|info` run natively in Node (unencrypted stores; encrypted stores are verified at the ciphertext level).
* Every other command is forwarded to `python -m vrsi`. Set `VRSI_PYTHON=/path/to/python` if `python3`/`python` on `PATH`
  is not the one with vRSI installed.
* Requires Node.js 18 or newer. Both packages read the same files and pass the same conformance suite.

## 7. Verify the install

```bash
vrsi --version
vrsi doctor             # Python, platform, optional modules, Argon2id support
vrsi demo /tmp/vrsi-demo && vrsi verify /tmp/vrsi-demo
python -c "import vrsi; print(vrsi.__version__)"
```

`vrsi doctor` reports `cryptography: BROKEN` when the package is installed but its compiled bindings do not load (seen on
pre-release Pythons); encryption is then disabled and everything else keeps working.

## 8. Uninstall

```bash
python -m pip uninstall vrsi
```

Stores are plain directories; delete them yourself. Remember that the zero-trust anchor key lives outside the store at
`~/.config/vrsi/anchor.key` (or `VRSI_ANCHOR_KEY`).
