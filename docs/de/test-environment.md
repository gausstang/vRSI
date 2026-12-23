# Anforderungen an die Testumgebung

[English](../test-environment.md) · [简体中文](../zh-CN/test-environment.md) · [日本語](../ja/test-environment.md) · [한국어](../ko/test-environment.md) · [Español](../es/test-environment.md) · **Deutsch** · [Français](../fr/test-environment.md)

Der Kern von vRSI ist reines Python ohne Abhängigkeiten, die Testumgebung ist also klein. Für keinen Test werden **GPU,
Modell, API-Schlüssel oder Netzwerkzugang benötigt**; die Demo und die Tests verwenden simulierte Daten.

## 1. Minimum für Mitwirkende

| Komponente | Anforderung |
|---|---|
| Python | eine der Versionen 3.8 – 3.14 (empfohlen 3.12) |
| pip-Pakete | `pip install -e ".[dev]"` → pytest, pytest-cov, ruff, mypy (+ `jsonschema`, optional, für Schema-Tests; `gepa`, optional, für die echten GEPA-Suchen in `tests/adapters/test_gepa_live.py`; braucht Python 3.10 oder neuer) |
| Node.js | 18, 20 oder 22 für die Tests des npm-Pakets (`cd npm && npm test`), keine npm-Abhängigkeiten |
| Platte / RAM | < 200 MB Platte, < 512 MB RAM |
| Zeit | etwa eine Minute für die Python-Suite, wenige Sekunden für die npm-Suite |
| Betriebssystem | Linux, macOS oder Windows |

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check src tests scripts
mypy src
(cd npm && npm test)
```

## 2. Vollständige Release-Matrix

Ein Release wird auf jeder der folgenden Zellen getestet. Die CI (`.github/workflows/ci.yml`) führt den von GitHub
gehosteten Teil aus; der Rest wird von Hand mit `scripts/test-matrix.sh` ausgeführt (nutzt `uv`, um Interpreter zu holen).

### Python-Versionen × Extras

| Python | Kern | `[crypto]` | `[parquet]` | Stand von 0.1.0 |
|---|---|---|---|---|
| 3.8 | ✔ | ✔ | – (pyarrow-Wheels enden bei älteren Versionen; nicht erforderlich) | bestanden |
| 3.9 | ✔ | ✔ | optional | bestanden (Kern, crypto) |
| 3.10 | ✔ | ✔ | ✔ | bestanden (Kern, crypto) |
| 3.11 | ✔ | ✔ | ✔ | bestanden (Kern, crypto) |
| 3.12 | ✔ | ✔ | ✔ | bestanden (Kern, crypto) |
| 3.13 | ✔ | ✔ | ✔ | bestanden (Kern, crypto) |
| 3.14 | ✔ | ✔ | ✔ | bestanden (Kern, crypto) |
| 3.15 (Vorabversion) | ✔ | darf fehlschlagen | darf fehlschlagen | Kern bestanden; die Bindungen von `cryptography` funktionieren noch nicht, crypto-Tests werden übersprungen |
| PyPy 3.10 / 3.11 | ✔ | ✔ | – | **noch nicht getestet** |

Parquet-Tests (`tests/exporters/test_export.py::test_parquet*`) werden automatisch übersprungen, wenn `pyarrow` fehlt; führen Sie sie
pro Release mindestens auf einem Python ≥ 3.11 aus.

### Betriebssysteme × CPU

| Plattform | Runner / Gerät | was auszuführen ist |
|---|---|---|
| Linux x86-64 (glibc) | `ubuntu-latest` | vollständige Matrix |
| Linux ARM64 | `ubuntu-24.04-arm` | 3.8, 3.12, 3.14 mit crypto |
| macOS ARM64 | `macos-latest` | 3.10, 3.14 |
| Windows x86-64 | `windows-latest` | 3.8, 3.12, 3.14 (prüft die Sperre mit `msvcrt`, keine POSIX-Berechtigungen) |
| Linux musl | Container `python:3.12-alpine` | Kern + crypto |
| Edge (von Hand, vor einem Release) | NVIDIA Jetson AGX Thor (JetPack 7) oder GB10/DGX Spark; ein RK3588-Board (Debian 12) | `pytest -q`, `vrsi demo`, `vrsi verify`, `vrsi serve` erreicht über `ssh -L` |

### Node.js

| Node | was |
|---|---|
| 18, 20, 22 | `npm test` (Konformitätssuite, JCS-Vektoren, Verifizierer) unter Linux; 22 auch unter Windows |

## 3. Was die Suiten abdecken

* **Unit- und Property-Tests** (`tests/`): kanonisches JSON (Vektoren aus RFC 8785), Monotonie von UUIDv7, Bitsets,
  zusammenführbare Statistiken, exakte Tests, E-Prozess, Schreiben in den Store / Reparatur abgerissener Enden /
  Rotation / Sperren, Verschlüsselung (beide AEADs, beide KDFs, Shredding), Schema, Recorder-API, Evidenzstufen E0–E4,
  Leckage-Regeln der Wiederverwendung und Fail-open-Verhalten, Exporte und DDL, DSGVO-Werkzeuge, Dashboard (Anmeldung,
  Host-Prüfung, CSP, Sperre), CLI-Exit-Codes, Zero-Trust-Richtlinie.
* **Konformitätssuite** (`conformance/`): ein deterministischer gültiger Store und sechs manipulierte Stores mit
  erwarteten Urteilen sowie Vektoren für Kanonisierung und Bitsets. Die Python- und die JavaScript-Implementierung müssen
  identische Ergebnisse liefern. Neu erzeugen mit `python scripts/make_conformance.py`; der Diff muss leer sein.
* **Modus „installiertes Paket“**: `VRSI_TEST_INSTALLED=1 pytest` führt die Tests gegen das gebaute Wheel statt gegen
  `src/` aus (verwendet von `scripts/test-matrix.sh`), was Paketierungsfehler aufdeckt.

## 4. Build- und Paketierungsprüfungen (vor einem Release)

```bash
python -m build                       # sdist + wheel
python -m twine check dist/*
python -m pip install dist/vrsi-*.whl && vrsi doctor
(cd npm && npm pack --dry-run)        # check the file list: no tests, no keys, no stores
```

## 5. Hardware für Forschungsexperimente (nicht für Tests)

Die Testsuiten brauchen nichts davon. Für die auf vRSI aufbauenden Forschungsexperimente nutzt das Projekt einen
GB10-Rechner (128 GB gemeinsamer Speicher) und einen Desktop mit einer RTX 5070 Ti mit 16 GB. Nutzer der Bibliothek
brauchen keines von beiden: vRSI läuft auf einem Laptop nur mit CPU oder auf einem ARM-Board.
