# Produktkarte

[English](../spec-card.md) · [简体中文](../zh-CN/spec-card.md) · [日本語](../ja/spec-card.md) · [한국어](../ko/spec-card.md) · [Español](../es/spec-card.md) · **Deutsch** · [Français](../fr/spec-card.md)

**vRSI 0.1.0a7** (Alpha, veröffentlicht am 2027-01-02) · Karte vom 2027-01-02 · wird mit jeder Änderung aktualisiert
([engineering.md](engineering.md), R14) · was sich geändert hat: [CHANGELOG](../../CHANGELOG.md)

„Gemessen“ bedeutet unten: `python tools/audit/footprint.py` auf einem Cloud-Rechner (4 virtuelle Kerne Intel Xeon 2.30 GHz,
16 GB, Ubuntu 24.04, Python 3.13.18, lokale Platte). Andere Rechner liefern andere Zahlen; führen Sie das Skript auf Ihrem aus.

## 1. Systeme und Prozessoren

| | Stand |
|---|---|
| Linux x86-64, CPython 3.8 bis 3.14 | **getestet**: ganze Testsuite am 2026-12-10 (3.13 bei jeder Änderung) |
| CPython 3.15 (Vorabversion) | Kern am 2026-12-10 getestet; Verschlüsselung **nicht** (ihre Tests werden dort übersprungen: `cryptography` lässt sich unter 3.15 nicht laden) |
| Linux ARM64, macOS (Apple Silicon), Windows, Alpine (musl) | **getestet**: gesamte Testsuite im gehosteten Testlauf vom 2026-12-10 |
| Windows 11 (ein PC) | am 2026-12-09 installiert und `vrsi skill install` verwendet; Testsuite nicht ausgeführt |
| 32-Bit-ARM, RISC-V, andere Prozessoren, PyPy | **nicht getestet**. `vrsi` enthält keinen kompilierten Code, daher ist nichts bekannt, das es verhindert |
| Edge- und Robotergeräte | nicht getestet; nur reservierte Schnittstellen |

## 2. Mindestkonfiguration

| | |
|---|---|
| Python | CPython 3.8 oder neuer |
| Erforderliche Pakete | keine (nur Standardbibliothek) |
| Optional | `cryptography` (Verschlüsselung ruhender Daten), `pyarrow` (Parquet-Export), `pyyaml` (Lesen eines PenguinHarness-Scoreboards), `vrsi-center` (Zentralknoten), Node.js 18 (npm-Leser) |
| Prozessor | kein Minimum angegeben; ein Kern genügt für die Zahlen in Abschnitt 5 |
| Arbeitsspeicher | etwa 25 MiB für einen aufzeichnenden Prozess (Abschnitt 4); das Dashboard braucht mehr, wenn der Store wächst |
| Platte | 1.5 MB installiert, dazu der Store (Abschnitt 6) |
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
| Log | ein Format für das ganze Paket: Die Befehle schreiben es auf die Standardfehlerausgabe (UTC-Zeit, Stufe, Logger, Meldung; `VRSI_LOG_FORMAT=json` für ein JSON-Objekt pro Zeile); keine Nutzdaten, Prompts, Schlüssel, Passwörter oder Client-Adressen ([debugging.md](debugging.md), „Das Log“) |
| Absturzberichte | optional, standardmäßig aus; eine lokale JSON-Datei pro unerwartetem Fehler, nur für den Eigentümer lesbar, ohne Hostname, Benutzernamen, Pfade, Protokolldatensätze oder Geheimnisse; die neuesten 20 bleiben erhalten; nie gesendet ([debugging.md](debugging.md), Abschnitt 8) |
| Zentralknoten (`vrsi-center`) | eigenes Paket; TLS 1.3 mit angehefteten Zertifikaten; empfängt nur die Metriktabelle, nie das Rohprotokoll |
| Audit | Sicherheitsaudit vom 2026-12-08: alle Befunde behoben außer zwei, die offen bleiben: die Standardanmeldung (Entscheidung des Projektverantwortlichen) und Build-Actions, die per Tag statt per Hash festgelegt sind |
| Bekannte Grenzen | die Herkunft eines Pakets lässt sich nur mit dem signierten Manifest seiner Veröffentlichung prüfen, das nicht im Paket liegt (an der Veröffentlichung auf GitHub angehängt); außerhalb des strengen Modus wird ein Neuschreiben des ganzen Stores nicht erkannt; das Manifest `vrsi.json` liegt außerhalb der Hash-Kette |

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
| Installiertes `vrsi` | 1.51 MB, 120 Dateien (Wheel: 0.51 MB) |
| Installiertes `vrsi-center` | 0.07 MB, 23 Dateien |
| Store | 2.2 KB pro Kandidat wie in Abschnitt 4 definiert (etwa 0.55 KB pro Datensatz): 2.2 MB, 22 MB und 221 MB für die drei Größen |
| Wachstum | nur anhängende JSON-Zeilen in Segmenten von 64 MB; nicht komprimiert; nichts wird gelöscht, außer Sie führen die Befehle für Löschung oder Aufbewahrung aus |

## 7. Nicht gemessen

Speicher- und Prozessorbedarf von `vrsi-center`, der Verschlüsselung und der Exporte; jeder andere Rechner als der oben
genannte; Zahlen für Windows, macOS und ARM; echte Schleifen mit Modellaufrufen (die gemessene Schleife zeichnet
vorbereitete Ergebnisse auf).

## 8. Umfang: was es kann und was nicht

| | Stand in dieser Version |
|---|---|
| Schleifen mit begrenzter Auswertung (feste Menge von Aufgaben, ein Wert) | **unterstützt**; Dashboard, Aufgabenansicht und Vergleiche sind dafür gebaut |
| Über eine API aufgerufene Modelle; Text- und Bild-Sprach-Modelle, die auf Aufgaben ausgewertet werden | **unterstützt**; vRSI ruft selbst kein Modell auf und braucht weder GPU noch lokales Modell noch API-Schlüssel |
| Training (vollständiges Feintuning, LoRA, QLoRA) und Werkzeugaufrufe | **unterstützt**, live aufgezeichnet oder importiert; ein Werkzeugaufruf kann angeben, ob das Modell ihn verlangte oder ein Programm, das das Modell schrieb, ihn ausführte (programmatischer Werkzeugaufruf), und welcher Codelauf das war |
| Kernel-Optimierung (Korrektheit und Latenz jeder Kernel-Version je Testform) | **unterstützt** über die Vorlage `kernel-opt` ([Anleitung](kernel-optimisation.md)); vRSI kompiliert, startet und misst keinen Kernel und braucht keine GPU-Bibliothek |
| Experimentprotokolle von autoresearch-Schleifen (`results.tsv` von karpathy/autoresearch, `.auto/log.jsonl` von pi-autoresearch) | **nachträglich importiert** ([Anleitung](adapters.md), Abschnitt 4): `results.tsv` auf der Datei einer echten Sitzung ausgeführt (karpathy/autoresearch bei Commit `228791fb`, opencode 2.6.7, 2026-12-22); `.auto/log.jsonl` experimentell, noch nicht auf einem Protokoll ausgeführt, das pi-autoresearch geschrieben hat; das Protokoll enthält keinen Code, daher sind Artefakt-IDs Hashes von Commit-IDs oder Laufnummern |
| Eine laufende GEPA-Suche | **live aufgezeichnet** über GEPAs `callbacks` ([Anleitung](adapters.md), Abschnitt 5); ausgeführt gegen GEPA 0.1.4 auf einer Spielaufgabe ohne Sprachmodell, noch nicht mit einem Sprachmodell oder innerhalb von DSPy |
| Auswertungen in einem PenguinHarness-`scoreboard.yaml` | **nachträglich importiert, experimentell** ([Anleitung](adapters.md), Abschnitt 6): der Wert jedes Runs je Case, kein gespeicherter Durchschnitt; getestet mit dem Beispiel-Scoreboard aus `@penguinharness/rsi-workbench` 0.2.0, noch nicht auf einem Scoreboard ausgeführt, das eine echte Auswertung geschrieben hat; keine Entscheidungen (die Datei enthält keine) |
| Programme eines OpenEvolve-Checkpoints (und seines Evolution-Trace) und einer ShinkaEvolve-`programs.sqlite` | **nachträglich importiert** ([Anleitung](adapters.md), Abschnitt 7): Code-Hashes, Abstammung, eine Zahl pro Programm und Metrik, das beste Programm des Frameworks; ausgeführt gegen OpenEvolve 0.4.1 und ShinkaEvolve 0.0.8 auf einer Spielaufgabe mit einem Ersatz für das Sprachmodell, noch nicht mit einem echten Sprachmodell oder einer echten Aufgabe. **Auch verfolgt, während die Suche läuft** (`vrsi watch`, ein eigener Prozess, der dieselben Dateien liest und nichts an der Suche ändert): neben einer laufenden OpenEvolve-0.4.1-Suche auf der Spielaufgabe ausgeführt; ShinkaEvolve nur in Tests |
| Validierungsdateien pro Sample eines verl-Trainings (`validation_data_dir`) | **nachträglich importiert** ([Anleitung](adapters.md), Abschnitt 8): jedes Sample über die Trainingsschritte, keine Kurven; ausgeführt auf den Dateien eines verl-0.11.0.dev-Trainings (Commit `531dd74a`, 2026-12-22), in dem verl jedes Sample mit 0 bewertete, und auf die Paarung von Wert und Sample geprüft auf denselben Dateien, neu bewertet mit verls eigenem Bewerter |
| Offene Schleifen (keine feste Auswertung; von Neuheit oder einem Archiv getrieben) | können aufgezeichnet werden; das Dashboard hat **keine Ansicht** für Neuheit, Archivabdeckung oder Verhaltensvielfalt |
| Roboter, verkörperte Bild-Sprach-Aktions-Modelle, Edge-Geräte | **nur reservierte Schnittstellen**, nichts umgesetzt: kein Adapter; Aktionsverläufe, Sensordaten und Episoden auf echten Robotern werden nicht aufgezeichnet |
| Fertiger Adapter für Aufrufe der SDKs von OpenAI oder Anthropic | keiner; eine Zeile `rec.model_call(...)` nach jedem Aufruf |
| Bewerten, für die Schleife entscheiden, sie steuern | nie, so ist es entworfen |

Erste Schritte: [Schnellstart](quickstart.md).
