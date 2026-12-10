# Produktkarte

[English](../spec-card.md) · [简体中文](../zh-CN/spec-card.md) · [日本語](../ja/spec-card.md) · [한국어](../ko/spec-card.md) · [Español](../es/spec-card.md) · **Deutsch** · [Français](../fr/spec-card.md)

**vRSI 0.1.0a1** (Alpha, nicht veröffentlicht) · Karte vom 2026-12-10 · wird mit jeder Änderung aktualisiert
([engineering.md](engineering.md), R14) · was sich geändert hat: [CHANGELOG](../../CHANGELOG.md)

„Gemessen“ bedeutet unten: `python tools/audit/footprint.py` auf einem Cloud-Rechner (4 virtuelle Kerne Intel Xeon 2.30 GHz,
16 GB, Ubuntu 24.04, Python 3.13.18, lokale Platte). Andere Rechner liefern andere Zahlen; führen Sie das Skript auf Ihrem aus.

## 1. Systeme und Prozessoren

| | Stand |
|---|---|
| Linux x86-64, CPython 3.8 bis 3.14 | **getestet**: ganze Testsuite am 2026-12-10 (3.13 bei jeder Änderung) |
| CPython 3.15 (Vorabversion) | Kern am 2026-12-10 getestet; Verschlüsselung **nicht** (ihre Tests werden dort übersprungen: `cryptography` lässt sich unter 3.15 nicht laden) |
| Linux ARM64, macOS (Apple Silicon), Windows, Alpine (musl) | nur durch den gehosteten Testlauf vom 2026-12-08 getestet; die Änderungen seitdem liefen dort **nicht** |
| Windows 11 (ein PC) | am 2026-12-09 installiert und `vrsi skill install` verwendet; Testsuite nicht ausgeführt |
| 32-Bit-ARM, RISC-V, andere Prozessoren, PyPy | **nicht getestet**. `vrsi` enthält keinen kompilierten Code, daher ist nichts bekannt, das es verhindert |
| Edge- und Robotergeräte | nicht getestet; nur reservierte Schnittstellen |

## 2. Mindestkonfiguration

| | |
|---|---|
| Python | CPython 3.8 oder neuer |
| Erforderliche Pakete | keine (nur Standardbibliothek) |
| Optional | `cryptography` (Verschlüsselung ruhender Daten), `pyarrow` (Parquet-Export), `vrsi-center` (Zentralknoten), Node.js 18 (npm-Leser) |
| Prozessor | kein Minimum angegeben; ein Kern genügt für die Zahlen in Abschnitt 5 |
| Arbeitsspeicher | etwa 25 MiB für einen aufzeichnenden Prozess (Abschnitt 4); das Dashboard braucht mehr, wenn der Store wächst |
| Platte | 1.3 MB installiert, dazu der Store (Abschnitt 6) |
| Netzwerk, GPU | nicht nötig |

## 3. Sicherheit

| | |
|---|---|
| Netzwerk | `vrsi` verbindet sich mit keinem anderen Rechner und hat keine Telemetrie; das Dashboard lauscht nur auf `127.0.0.1` / `::1` |
| Dashboard | Anmeldung erforderlich (Passwort als gesalzener scrypt-Hash gespeichert); zeigt Daten, ändert keine; anfängliche Anmeldung `admin` / `admin`, **bis Sie sie ändern** |
| Integrität | Protokoll mit Hash-Kette; `vrsi verify` findet jede Bearbeitung, Löschung, Einfügung und Umsortierung von Protokollzeilen |
| Personenbezogene Daten (DSGVO) | standardmäßig keine Rohinhalte (Hashes und Pseudonyme); Befehle für Löschung und Aufbewahrung; Rechner- und Benutzernamen in einer löschbaren lokalen Datei, nicht im Protokoll |
| Verschlüsselung ruhender Daten | optional, standardmäßig aus (AES-256-GCM oder ChaCha20-Poly1305) |
| Strenger Zero-Trust-Modus | optional, standardmäßig aus |
| Zentralknoten (`vrsi-center`) | eigenes Paket; TLS 1.3 mit angehefteten Zertifikaten; empfängt nur die Metriktabelle, nie das Rohprotokoll |
| Audit | Sicherheitsaudit vom 2026-12-08: alle Befunde behoben außer zwei, die offen bleiben: die Standardanmeldung (Entscheidung des Projektverantwortlichen) und Build-Actions, die per Tag statt per Hash festgelegt sind |
| Bekannte Grenzen | den Signaturschlüssel für Veröffentlichungen gibt es seit dem 2026-12-10, aber es wurde noch kein Paket damit signiert; bis dahin lässt sich ein Paket auf Integrität, aber nicht auf Herkunft prüfen; außerhalb des strengen Modus wird ein Neuschreiben des ganzen Stores nicht erkannt; das Manifest `vrsi.json` liegt außerhalb der Hash-Kette |

Einzelheiten: [security.md](security.md), [gdpr.md](gdpr.md), [verify-package.md](verify-package.md).

## 4. Arbeitsspeicher (gemessen)

Ein Kandidat = ein Artefakt + eine Auswertung von 200 Wahr/Falsch-Aufgaben + eine Entscheidung = 4 Datensätze.

| | 1,000 Kandidaten | 10,000 | 100,000 |
|---|---|---|---|
| `import vrsi` | 17 MiB (der Python-Interpreter allein: 11 MiB) | gleich | gleich |
| Aufzeichnender Prozess, Spitze | 25 MiB | 68 MiB | 507 MiB |
| `vrsi verify`, Spitze | 23 MiB | 68 MiB | 200 MiB |
| Dashboard mit geladener Übersicht, Spitze | 62 MiB | 380 MiB | 3,572 MiB |

Der Speicherbedarf wächst mit dem Lauf: etwa 5 KB pro Kandidat im aufzeichnenden Prozess und etwa 35 KB pro Kandidat im
Dashboard, das jeden Datensatz im Speicher hält. Ein Dashboard für Läufe jenseits einiger zehntausend Kandidaten braucht
einen dafür ausgelegten Rechner. Jede Anmeldeprüfung belegt kurzzeitig etwa 32 MiB (scrypt); höchstens zwei laufen gleichzeitig.

**Grenze dieser Alpha-Version.** Das Dashboard hält den ganzen Store im Speicher und lädt Einzelheiten nicht bei Bedarf: Rechnen Sie mit
etwa 35 KB pro Kandidat, das sind etwa 3.5 GB bei 100,000 Kandidaten. Das Aufzeichnen und `vrsi verify` sind nicht betroffen.
Einzelheiten stattdessen bei Bedarf zu laden ist die erste Verbesserung, die für die nächste Version geplant ist.

## 5. Prozessor (gemessen)

| | 1,000 Kandidaten | 10,000 | 100,000 |
|---|---|---|---|
| Aufzeichnen, pro Kandidat | 0.4 ms | 0.4 ms | 0.4 ms |
| `vrsi verify` | 0.2 s | 2 s | 20 s |
| Dashboard, erste Übersicht | 0.5 s | 4 s | 50 s |
| Dashboard, 30 s im Leerlauf | unter 0.01 s | 0.02 s | 0.15 s |

Das Aufzeichnen läuft im Prozess der Schleife, auf einem Kern, ohne eigenen Thread, außer `background=True` wird
verlangt. `import vrsi` dauert etwa 30 ms.

## 6. Speicherplatz (gemessen)

| | |
|---|---|
| Installiertes `vrsi` | 1.27 MB, 108 Dateien (Wheel: 0.42 MB) |
| Installiertes `vrsi-center` | 0.07 MB, 23 Dateien |
| Store | 2.2 KB pro Kandidat wie in Abschnitt 4 definiert (etwa 0.55 KB pro Datensatz): 2.2 MB, 22 MB und 221 MB für die drei Größen |
| Wachstum | nur anhängende JSON-Zeilen in Segmenten von 64 MB; nicht komprimiert; nichts wird gelöscht, außer Sie führen die Befehle für Löschung oder Aufbewahrung aus |

## 7. Nicht gemessen

Speicher- und Prozessorbedarf von `vrsi-center`, der Verschlüsselung und der Exporte; jeder andere Rechner als der oben
genannte; Zahlen für Windows, macOS und ARM; echte Schleifen mit Modellaufrufen (die gemessene Schleife zeichnet
vorbereitete Ergebnisse auf).
