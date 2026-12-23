# vRSI installieren

[English](../installation.md) · [简体中文](../zh-CN/installation.md) · [日本語](../ja/installation.md) · [한국어](../ko/installation.md) · [Español](../es/installation.md) · **Deutsch** · [Français](../fr/installation.md)

vRSI hat **keine Pflichtabhängigkeiten**. Der Kern läuft allein mit der Python-Standardbibliothek und wird deshalb auf
einem Laptop, einem CI-Runner, einem vom Netz getrennten Server oder einem ARM-Edge-Board auf dieselbe Weise installiert.

## 1. Voraussetzungen

| | Minimum | Hinweise |
|---|---|---|
| Python | **3.8** | getestet von 3.8 bis 3.14; Kern auf 3.15 (Vorabversion) getestet. Siehe „Warum 3.8“ unten. |
| Modul `sqlite3` | optional | nur für `vrsi export --format sqlite`. Manche minimalen Python-Builds lassen es weg. |
| Betriebssystem | Linux, macOS, Windows | die Dateisperre nutzt `fcntl` (POSIX) oder `msvcrt` (Windows). |
| CPU | beliebig | reines Python, kein kompilierter Code. Getestet auf x86-64 und ARM64 (aarch64); 32-Bit-ARM, RISC-V und PyPy sind **nicht getestet** (siehe [Produktkarte](spec-card.md)). |
| Node.js | 18 | nur für das optionale npm-Paket. |

Optionale Extras:

| Extra | installiert | bringt Ihnen | Plattformhinweis |
|---|---|---|---|
| `vrsi[crypto]` | `cryptography>=49` (`>=47` unter Python 3.8) | Verschlüsselung ruhender Daten (AES-256-GCM / ChaCha20-Poly1305, Argon2id oder scrypt) | Wheels für x86-64 und aarch64 unter Linux (glibc und musl), macOS und Windows |
| `vrsi[parquet]` | `pyarrow>=14.0.1` | Hive-partitionierten Parquet-Export für Spark/Hive/Trino | aktuelles pyarrow braucht Python ≥ 3.10 (pyarrow 26 braucht ≥ 3.11); aarch64-Wheels sind vorhanden |
| `vrsi[yaml]` | `pyyaml>=6.0.1` | Lesen eines PenguinHarness-`scoreboard.yaml` (`vrsi import-penguin`) | reiner Python-Rückfall, wo es kein Wheel gibt |
| `vrsi[all]` | alle drei | | |

Der Zentralknoten und der Befehl, mit dem ein Unterknoten seine Metriken sendet, sind ein eigenes Paket, `vrsi-center`
(`python -m pip install vrsi-center`, [Zentralknoten](center.md)). `vrsi` ohne dieses Paket hat keinen Code, der sich
mit einem anderen Rechner verbindet.

### Warum 3.8 und nicht „jedes Python 3“

Python 3.0 bis 3.7 werden nicht mehr gepflegt (3.7 seit Juni 2023), aktuelle Versionen von `pip`, `setuptools`,
`hatchling` und der PyPI-Upload-Werkzeuge laufen darauf nicht mehr, und die von GitHub gehostete CI stellt sie nicht mehr
bereit. Ein Paket, das Unterstützung für 3.0 behauptet, ließe sich dort weder bauen noch mit einem modernen pip
installieren noch testen; die Behauptung wäre also falsch. 3.8 ist die älteste Version, die wir durchgängig installieren
und testen können, und der Code vermeidet jede neuere Syntax, damit das so bleibt. `requires-python = ">=3.8"` sorgt
dafür, dass pip auf einem älteren Interpreter sauber ablehnt, statt erst beim Import zu scheitern.

## 2. Von PyPI (sobald veröffentlicht)

> vRSI ist als Alpha auf PyPI und npm veröffentlicht. pip installiert eine Vorabversion nur auf Wunsch: Ergänzen Sie die
> Befehle unten um `--pre` oder nennen Sie die Version (`vrsi==0.1.0a6`).

```bash
python -m pip install vrsi              # core
python -m pip install "vrsi[crypto]"    # + encryption
python -m pip install "vrsi[parquet]"   # + Parquet
python -m pip install "vrsi[yaml]"      # + reading YAML files
vrsi doctor                             # check the environment
```

Isolierte CLI-Installationen:

```bash
pipx install vrsi
uv tool install vrsi
```

In einem mit uv oder Poetry verwalteten Projekt: `uv add vrsi` / `poetry add vrsi`.
Conda: Es gibt noch kein conda-forge-Paket; verwenden Sie in einer conda-Umgebung `python -m pip install vrsi` (kein
kompilierter Code, daher unbedenklich).

## 3. Aus dem Git-Repository

Das Repository ist öffentlich; Sie brauchen weder ein GitHub-Konto noch eine Anmeldung.

```bash
python -m pip install "git+https://github.com/gausstang/vRSI.git"
python -m pip install "vrsi[crypto] @ git+https://github.com/gausstang/vRSI.git@main"
```

Editierbare Installation für die Entwicklung:

```bash
git clone git@github.com:gausstang/vRSI.git && cd vRSI
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m pytest
```

## 4. Offline-Installation / vom Netz getrennte Systeme

Einmal auf einem verbundenen Rechner bauen, die Dateien kopieren und ohne Index installieren:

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

Das Kern-Wheel ist `py3-none-any`: eine Datei für jedes Betriebssystem, jede CPU und jedes Python ≥ 3.8.

## 5. ARM-Edge-Geräte

Der Kern braucht nichts außer Python und enthält keinen kompilierten Code. ARM64-Linux wird durch den gehosteten Testlauf geprüft; die Boards unten wurden selbst **nicht** getestet (siehe [Produktkarte](spec-card.md)). Hinweise zu den Boards, die wir im Blick haben:

| Gerät | typisches Betriebssystem | Python | Hinweise |
|---|---|---|---|
| NVIDIA Jetson AGX Thor | JetPack 7 (Ubuntu 24.04, aarch64) | 3.12 | Wheels für Kern, crypto und parquet alle verfügbar |
| NVIDIA Jetson Orin | JetPack 6 (Ubuntu 22.04) | 3.10 | wie oben |
| NVIDIA DGX Spark / GB10 | DGX OS (Ubuntu 24.04, aarch64) | 3.12 | wie oben |
| Rockchip-RK3588-Boards | Hersteller-Debian 12 / Ubuntu 22.04, aarch64 | 3.11 / 3.10 | wie oben; auf 32-Bit-Userlands nur den Kern verwenden |
| Raspberry Pi 4/5 | Raspberry Pi OS 64-Bit (Debian 12) | 3.11 | wie oben |
| Alpine-/musl-Images | | | `cryptography` und `pyarrow` liefern musllinux-Wheels |

Empfehlungen für den Edge-Einsatz:

* Schreiben Sie den Store auf lokalen Flash-Speicher, nicht auf eine Netzwerkfreigabe. Der Standard `fsync="segment"`
  übergibt jeden Datensatz an das Betriebssystem und führt fsync bei Rotation und beim Schließen aus; auf Boards, die
  abrupt den Strom verlieren, verwenden Sie `Recorder(..., fsync="always")`. Eine abgerissene letzte Zeile wird beim
  nächsten Öffnen repariert und vermerkt (`seg.torn`).
* Auf sehr langsamem Speicher verwenden Sie `Recorder(..., background=True)`, damit das Protokollieren die Schleife nie
  blockiert, und `on_full="drop"`, wenn Sie lieber Datensätze verlieren als anhalten (verworfene Datensätze werden gezählt).
* Lassen Sie das Dashboard auf dem Gerät laufen und erreichen Sie es über einen SSH-Tunnel
  (`ssh -L 8765:127.0.0.1:8765 board`), nie durch Binden an eine öffentliche Schnittstelle (vRSI verweigert das ohnehin).
* Verwenden Sie `vrsi export --incremental` und kopieren Sie die Dateien mit Ihren eigenen Werkzeugen; vRSI sendet
  nichts über das Netzwerk außer der Kennzahlentabelle von `vrsi-center uplink`, wenn Sie es starten
  ([Zentralknoten](center.md)).

## 6. Node.js-/npm-Paket

Das npm-Paket `@vrsi/vrsi` ist ein kleiner, abhängigkeitsfreier JavaScript-Begleiter. Es **installiert kein Python** und hat
**keine Installationsskripte**.

```bash
npm install @vrsi/vrsi            # library: JCS, store reader, chain verifier, bitsets
npm install -g @vrsi/vrsi         # CLI
```

* `vrsi verify|cat|info` laufen nativ in Node (unverschlüsselte Stores; verschlüsselte Stores werden auf
  Chiffretext-Ebene geprüft).
* Jeder andere Befehl wird an `python -m vrsi` weitergereicht. Setzen Sie `VRSI_PYTHON=/path/to/python`, wenn
  `python3`/`python` im `PATH` nicht das Python ist, in dem vRSI installiert ist.
* Erfordert Node.js 18 oder neuer. Beide Pakete lesen dieselben Dateien und bestehen dieselbe Konformitätssuite.

## 7. Installation prüfen

```bash
vrsi --version
vrsi doctor             # Python, platform, optional modules, Argon2id support
vrsi demo /tmp/vrsi-demo && vrsi verify /tmp/vrsi-demo
python -c "import vrsi; print(vrsi.__version__)"
```

`vrsi doctor` meldet `cryptography: BROKEN`, wenn das Paket installiert ist, seine kompilierten Bindungen aber nicht
laden (bei Python-Vorabversionen beobachtet); die Verschlüsselung ist dann deaktiviert, alles andere funktioniert weiter.

## 8. Deinstallieren

```bash
python -m pip uninstall vrsi
```

Stores sind gewöhnliche Verzeichnisse; löschen Sie sie selbst. Denken Sie daran, dass der Zero-Trust-Ankerschlüssel
außerhalb des Stores liegt, unter `~/.config/vrsi/anchor.key` (oder `VRSI_ANCHOR_KEY`).
