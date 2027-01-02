# vRSI — Sichtbare und überprüfbare rekursive Selbstverbesserung

**Ein lokaler, abhängigkeitsfreier, manipulationssicherer und visueller Datenfluss für sich selbst verbessernde KI-Schleifen.**

[English](README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · **Deutsch** · [Français](README.fr.md)

[Schnellstart](docs/de/quickstart.md) · [Installation](docs/de/installation.md) · [Datenformat](docs/de/data-format.md) · [Training und Werkzeugaufrufe](docs/de/adapters.md) ·
[Adapter-SDK](docs/de/adapter-sdk.md) ·
[Programmierassistenten](docs/de/coding-tools.md) ·
[Vorlagen](docs/de/templates.md) · [Kernel-Optimierung](docs/de/kernel-optimisation.md) ·
[Zentralknoten](docs/de/center.md) ·
[Fehlersuche](docs/de/debugging.md) · [Sicherheit und Zero Trust](docs/de/security.md) · [DSGVO](docs/de/gdpr.md) ·
[Testumgebung](docs/de/test-environment.md) ·
[Paket prüfen](docs/de/verify-package.md) · [Engineering](docs/de/engineering.md) ·
[Produktkarte](docs/de/spec-card.md) · [FAQ](docs/de/faq.md)

> Status: **0.1.0a7 (Alpha)**. Das Datenformat `vrsi/0.1` ist ein Entwurf; Nebenversionen fügen nur optionale Felder hinzu.

**Inhalt:** [Beschreibung](#beschreibung) · [Was vRSI kann und was nicht](#was-vrsi-kann-und-was-nicht) ·
[Voraussetzungen](#voraussetzungen) · [Installation](#installation) · [Gebrauchsanleitung](#gebrauchsanleitung) ·
[Code-Informationen](#code-informationen) · [Datensatz-Informationen](#datensatz-informationen) · [Methodik](#methodik) ·
[Evidenzstufen](#evidenzstufen) · [CLI](#cli) · [Entwicklung](#entwicklung) · [Zitieren](#zitieren) ·
[Lizenz und Mitwirken](#lizenz-und-mitwirken)

## Beschreibung

Eine Schleife zur rekursiven Selbstverbesserung (RSI) schlägt einen Kandidaten vor (einen Prompt, ein Gedächtnis, einen
Skill, eine Konfiguration, einen Adapter ...), bewertet ihn Element für Element und nimmt ihn an oder lehnt ihn ab. vRSI
zeichnet diese Schleife als nur anfügbares, hash-verkettetes Protokoll auf und beantwortet zwei Fragen, bei denen jede
Schleife früher oder später falschliegt:

1. **Was genau ist passiert?** Jede Auswertung wird Item für Item aufbewahrt, sodass jede Entscheidung mit den Fakten dahinter
   gezeigt wird: Werte auf allen Splits nebeneinander, gewonnene und verlorene Items, p-Werte. vRSI zeichnet diese Fakten
   getreu auf und berichtet sie; es beurteilt nicht, ob sich das Modell verbessert hat. Die Evidenzstufen E0 bis E4 sind eine
   optionale, klar gekennzeichnete Interpretation und standardmäßig ausgeschaltet.
2. **Kann die Schleife ihre eigene Historie wiederverwenden, ohne sich selbst zu täuschen?** Ein Wiederverwendungsmodus,
   der ausdrücklich eingeschaltet werden muss, beantwortet reine Pull-Abfragen, die an einen Snapshot gebunden sind
   (Bewertungs-Cache, unsicherheitsbewusste Elternauswahl, reparierte/kaputte Elemente, Regressionsschutz), unter
   Leckage-Regeln je Split; der Holdout ist nur über ein budgetiertes Bestanden/Nicht-bestanden-Gate erreichbar.

## Was vRSI kann und was nicht

Gilt für 0.1.0a7. Dieselbe Tabelle steht auf der [Produktkarte](docs/de/spec-card.md), Abschnitt 8.

**Es kann heute**

* Eine Selbstverbesserungsschleife beliebiger Länge als überprüfbares Protokoll aufzeichnen: Kandidaten mit ihrer
  Abstammung, Auswertungen Aufgabe für Aufgabe, Entscheidungen, Modellaufrufe (nur Token-Zahlen), Trainingsläufe und
  Werkzeugaufrufe. Das Format legt keine Zahl von Runden und keinen Endpunkt fest.
* Mit jedem Modell arbeiten, das Sie über eine API aufrufen (OpenAI, Anthropic, ein lokaler Server, alles andere). vRSI
  ruft selbst nie ein Modell auf und braucht weder GPU noch lokales Modell noch API-Schlüssel: Ihre Schleife ruft auf
  und übergibt die Ergebnisse.
* Die Schleife zeigen: ein lokales Dashboard und ein Offline-HTML-Bericht mit Werten auf jedem Split, dieselbe Aufgabe
  über die Auswertungen hinweg (zuerst falsch, später richtig), ein Zustandsautomat des Laufs und jede Zahl bis zu
  ihren Protokollzeilen rückverfolgbar.
* Textmodelle und Bild-Sprach-Modelle gleichermaßen aufzeichnen, wenn sie auf einer Menge von Aufgaben ausgewertet
  werden und die Schleife dann einen Prompt, ein Gedächtnis, einen Skill, eine Konfiguration oder die Gewichte ändert.
* Training aufzeichnen (vollständiges Feintuning, LoRA, QLoRA) und fertige Trainingsverzeichnisse, Protokolle mit
  Zahlen pro Schritt und Ergebnisse von lm-evaluation-harness importieren ([Anleitung](docs/de/adapters.md)).
* Eine laufende GEPA-Suche über ihre Callbacks aufzeichnen und das Experimentprotokoll einer autoresearch-Schleife
  importieren ([Anleitung](docs/de/adapters.md), Abschnitte 4 und 5).
* Kernel-Optimierung aufzeichnen: jede Kernel-Version mit Korrektheit und Latenz je Testform, über die Vorlage
  `kernel-opt` ([Anleitung](docs/de/kernel-optimisation.md)). vRSI kompiliert, startet und misst keinen Kernel.
* Einen Store prüfen (`vrsi verify`), exportieren (JSON Lines, CSV, SQLite, Parquet, Grafana) und mit dem separaten
  Paket `vrsi-center` nur Kennzahlen an einen Zentralknoten senden.

**Am besten passt es**

Zu Schleifen mit begrenzter Auswertung: eine feste Menge von Aufgaben und ein Wert. Dashboard, Aufgabenansicht und
Vergleiche sind um „auf einer festen Aufgabenmenge auswerten" herum gebaut.

**Es kann heute nicht**

| | Stand |
|---|---|
| Roboter, verkörperte Bild-Sprach-Aktions-Modelle, Edge-Geräte | **Nur reservierte Schnittstellen, nichts umgesetzt.** Ein solches Modell lässt sich als Art `other` mit eigenen, namensraumbehafteten `x`-Feldern festhalten, aber es gibt keinen Adapter dafür, und Aktionsverläufe, Sensordaten und Episoden auf echten Robotern werden nicht aufgezeichnet |
| Offene Schleifen (keine feste Auswertung; von Neuheit oder einem Archiv getrieben) | Der Ablauf lässt sich aufzeichnen, aber das Dashboard hat **keine Ansicht** für Neuheit, Archivabdeckung oder Verhaltensvielfalt |
| Fertiger Adapter für Aufrufe der SDKs von OpenAI oder Anthropic | Keiner: Sie fügen nach jedem Aufruf eine Zeile hinzu, `rec.model_call(...)` |
| Sehr große Läufe im Dashboard | Das Dashboard hält den ganzen Store im Speicher, etwa 35 KB pro Kandidat (etwa 3.5 GB bei 100,000 Kandidaten). Aufzeichnen und `vrsi verify` sind nicht betroffen |
| Bewerten, entscheiden, steuern | Nie. vRSI beurteilt nicht, ob sich das Modell verbessert hat, nimmt für Ihre Schleife nichts an und lehnt nichts ab, und das Dashboard hat keine Steuerknöpfe. So ist es entworfen, und so bleibt es |
| Gehosteter Dienst, Telemetrie | Keines von beiden. vRSI ist kein gehosteter Dienst, kein Agenten-Framework und kein Optimierer |

vRSI ist keine Rechtsberatung: Sie bleiben der Verantwortliche für Ihre Daten.

## Grundsätze

* **Standardmäßig lokal.** Keine Telemetrie, keine Update-Prüfungen. Das Dashboard des Speichers bindet sich nur an
  `127.0.0.1` / `::1`. Nichts wird irgendwohin gesendet, solange `vrsi-center uplink` nicht gestartet ist; es sendet nur
  Zahlen an den angegebenen Zentralknoten.
* **Nicht invasiv.** Der Beobachtungsmodus (Standard) gibt nie etwas an die Schleife zurück; der Evaluator-Wrapper gibt
  genau das zurück, was Ihr Evaluator zurückgegeben hat; Aufzeichnungsfehler lassen sich als nicht fatal einstellen.
* **Datenminimierung als Standard.** Rohtext wird nie protokolliert. Element-IDs sind standardmäßig HMAC-Pseudonyme.
  Optionaler Payload-Speicher mit Schlüsseln je betroffener Person und Krypto-Shredding für die Löschung. Ein generiertes
  Verzeichnis nach Art. 30 DSGVO.
* **Überprüfbar.** Kanonische JSON-Zeilen nach RFC 8785, SHA-256-Kette über Segmente hinweg, Checkpoints, ein JSON Schema
  und eine Konformitätssuite, die die Python- und die JavaScript-Implementierung beide Byte für Byte bestehen.
* **Portabel.** Reine Python-Standardbibliothek, Python 3.8 bis 3.15 (CPython; PyPy sollte funktionieren, ist aber noch nicht getestet), x86-64 und ARM64 (Raspberry Pi, RK3588,
  Jetson), Linux, macOS und Windows. Optionale Extras: `crypto` (Verschlüsselung), `parquet` (Export für Spark/Hive).
* **Zero Trust, wenn Sie es wollen.** Ein strikter Modus (standardmäßig aus, damit die Fehlersuche einfach bleibt) prüft
  bei jedem Lesen erneut, verankert die Historie mit einem Schlüssel außerhalb des Stores, erzwingt minimale Rechte und
  verweigert im Fehlerfall den Zugriff (fail closed).

## Voraussetzungen

| | |
|---|---|
| Python | CPython 3.8 bis 3.15. PyPy sollte funktionieren, ist aber nicht getestet |
| Erforderliche Python-Pakete | **keine**: der Kern nutzt nur die Standardbibliothek |
| Optionale Python-Pakete | `cryptography>=49` (`>=47` unter Python 3.8) für Verschlüsselung ruhender Daten, Extra `crypto`; `pyarrow>=14.0.1` für den Parquet-Export, Extra `parquet`; `pyyaml>=6.0.1` zum Lesen eines PenguinHarness-Scoreboards, Extra `yaml`; das separate Paket `vrsi-center` für den Zentralknoten |
| Node.js (optional) | 18 oder neuer, nur für das npm-Paket `@vrsi/vrsi` (ein zweiter, unabhängiger Prüfer); es hat keine Abhängigkeiten |
| Betriebssystem | Linux, macOS, Windows; x86-64 und ARM64 |
| Hardware | keine GPU, kein Netzwerk, kein Modell und kein API-Schlüssel; ein CPU-Kern und etwa 25 MiB Speicher für einen aufzeichnenden Prozess; 1.4 MB auf der Festplatte plus der Store (gemessene Zahlen: [Produktkarte](docs/de/spec-card.md)) |
| Entwicklung | `pip install -e ".[dev]"` fügt pytest, pytest-cov, ruff, mypy, build, twine, bandit und pip-audit hinzu |

## Installation

```bash
pip install --pre vrsi                    # core: no dependencies (--pre because the version is an alpha)
uv pip install --prerelease=allow vrsi    # the same with uv
pip install --pre "vrsi[crypto]"          # + optional at-rest encryption (cryptography)
pip install --pre "vrsi[parquet]"         # + Parquet export (pyarrow)
pip install --pre "vrsi[yaml]"            # + reading YAML files such as a PenguinHarness scoreboard (PyYAML)
npm install @vrsi/vrsi                    # Node.js verifier + CLI front-end (forwards to Python)
```

Erste Schritte in fünf Minuten: [docs/de/quickstart.md](docs/de/quickstart.md).
Details, Offline-Installationen und Edge-Geräte: [docs/de/installation.md](docs/de/installation.md).

## Gebrauchsanleitung

Eine ausführlichere Anleitung, auch für mehrere Prozesse, die in einen Store schreiben, steht in [docs/de/quickstart.md](docs/de/quickstart.md).

### 1. Ausprobieren ohne GPU, Modell oder API-Schlüssel

```bash
vrsi demo ./demo-store          # a simulated RSI run (synthetic data, labelled simulated=true)
vrsi verify ./demo-store        # check chain, schema, sequence, checkpoints
vrsi serve ./demo-store         # local read-only dashboard; open the printed URL and log in (new: admin / admin)
vrsi report ./demo-store --out report.html   # self-contained offline HTML report
vrsi report ./demo-store --aggregate-only --out overview.html   # cross-run counts only, no hashes
# dashboard, report and command line speak en, zh-CN, ja, ko, es, de, fr: switch in the page, or set --lang / VRSI_LANG
```

Dashboard, Bericht und Kommandozeilenausgabe gibt es in en, zh-CN, ja, ko, es, de und fr: Sprache auf der Seite umschalten
oder mit `--lang` bzw. der Umgebungsvariable `VRSI_LANG` festlegen.

### 2. In Ihrer Schleife verwenden

```python
import vrsi

with vrsi.Recorder("./vrsi-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                 # ids are pseudonymised (HMAC) by default
    parent = rec.artifact(prompt_v1, kind="prompt")       # only the SHA-256 is stored, never the text
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)   # list[bool] -> bitset; ints -> counts; floats -> scores

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)
    rec.model_call("openai", "gpt-x", response=api_response)  # token usage only, never messages

    dev_facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # per split: n, scores, gained, lost, p, ci
    accept = dev_facts["effect"] > 0 and dev_facts["p"] < 0.05           # the loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

### 3. Einen vorhandenen Evaluator umhüllen, ohne sein Verhalten zu ändern

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

### 4. Wiederverwendungsmodus (ausdrücklich einzuschalten, pro Funktion)

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

### 5. Die aufgezeichneten Daten laden

Ein Store ist ein Verzeichnis einfacher JSON-Lines-Dateien (`log/NNNNNN.jsonl`, ein Datensatz pro Zeile) und lässt sich
mit jedem JSON-Leser lesen. Um ihn mit Prüfungen zu lesen oder an andere Werkzeuge weiterzugeben:

```bash
vrsi verify ./vrsi-store --json                        # integrity check first (exit code 1 on failure)
vrsi cat ./vrsi-store --type eval                      # the records of one type
vrsi export ./vrsi-store --format csv --out ./export   # also jsonl, sqlite, parquet, grafana; with SQL table definitions
vrsi metrics ./vrsi-store --out metrics.csv            # numbers only, one table
```

```python
import csv, glob                                       # any tool that reads CSV works the same way
for path in sorted(glob.glob("export/eval-*.csv")):    # one file per record type and range of sequence numbers
    with open(path, newline="", encoding="utf-8-sig") as f:
        evals = list(csv.DictReader(f))
```

Die Felder jedes Datensatztyps sind in [docs/de/data-format.md](docs/de/data-format.md) und im JSON Schema
[schema/vrsi-0.1.schema.json](schema/vrsi-0.1.schema.json) festgelegt.

### 6. Importieren, was ein Framework bereits geschrieben hat

Fertige Trainingsverzeichnisse, Samples von lm-evaluation-harness, autoresearch-Protokolle, PenguinHarness-Scoreboards,
OpenEvolve-Checkpoints, ShinkaEvolve-Datenbanken und Validierungsdateien von verl werden mit den Befehlen `vrsi import-*`
der Tabelle [CLI](#cli) gelesen ([Anleitung](docs/de/adapters.md)).

## Evidenzstufen

Evidenzstufen sind **die Interpretation von vRSI** der aufgezeichneten Fakten, kein Teil davon, und **standardmäßig aus**:
Log, Dashboard und Bericht enthalten dann nur Fakten (Urteile, Werte je Split, gewonnene und verlorene Items, p-Werte).
Eingeschaltet werden sie mit `Recorder(..., interpret=True)` (speichert die Stufe mit jeder Entscheidung), dem Schalter
„Interpretation von vRSI anzeigen“ im Dashboard, `vrsi serve --interpretation` / `vrsi report --interpretation` oder
`vrsi evidence`. Wo immer eine Stufe gezeigt wird, ist sie als Interpretation von vRSI gekennzeichnet.

| Stufe | Bedeutung |
|---|---|
| E0 | der Kandidat hat eine Bewertung (nur Punktschätzung) |
| E1 | positiver gepaarter Gewinn auf einem Split, der kein Holdout ist; der Split mit den meisten Aufgaben entscheidet, sodass ein Minibatch-Gewinn, dem eine größere Menge widerspricht, bei E0 bleibt |
| E2 | der Gewinn auf dev ist signifikant: exakter Vorzeichentest (binär) oder gepaarter t-Test (stetig), p < α und KI oberhalb von 0 (korrigiertes p, wenn eine Familie von Kandidaten deklariert ist). Für eine als `exact` deklarierte Metrik genügt ein positiver Gewinn |
| E3 | ≥ 2 dev-Replikate mit unterschiedlichen Seeds, jedes positiv, zusammengeführtes Ergebnis signifikant |
| E4 | signifikant auf dem Holdout, innerhalb des deklarierten Holdout-Budgets |

Jedes Evidenzergebnis führt auf, **warum die nächste Stufe nicht erreicht ist**, sodass das Dashboard Ihnen genau sagen
kann, was als Nächstes auszuführen ist.

## CLI

| Befehl | Zweck |
|---|---|
| `vrsi init STORE [--encrypt]` | einen Store anlegen |
| `vrsi verify STORE [--json]` | Kette, kanonische Form, Schema, Sequenz, Segmente und Checkpoints prüfen (Exit-Code 1 bei Fehlern) |
| `vrsi cat STORE [--type T] [--since N] [--until N]` | Datensätze ausgeben |
| `vrsi items STORE --metric M` | dieselbe Aufgabe über die Auswertungen hinweg: ihr aufgezeichnetes Ergebnis in jeder, in der Reihenfolge des Protokolls |
| `vrsi compare STORE --cand H --base H --metric M` | aufgezeichnete Fakten eines Kandidaten gegenüber einer Basis, alle Splits nebeneinander |
| `vrsi evidence STORE --cand H --base H --metric M` | dieselben Fakten plus die Interpretation von vRSI (Evidenzstufe) |
| `vrsi export STORE --format jsonl\|csv\|sqlite\|parquet\|grafana --out DIR [--incremental]` | Dateien für MySQL, Postgres, Hive/Spark, Grafana |
| `vrsi serve STORE` / `vrsi report STORE` | lokales Dashboard / Offline-HTML-Bericht |
| `vrsi import-adapter STORE DIR --run R [--quant-bits 4]` | ein PEFT-Adapterverzeichnis importieren (LoRA, QLoRA): Einstellungen, Loss-Kurve, Hash der Gewichtsdatei |
| `vrsi import-train STORE DIR --run R [--base-model NAME]` | das Ausgabeverzeichnis eines vollständigen Fine-Tunings importieren: Loss-Kurve, Hash der Gewichtsdatei |
| `vrsi import-scalars STORE FILE --run R [--step COLUMN] [--train ID]` | ein Trainingsprotokoll mit Zahlen pro Schritt aus einer JSONL- oder CSV-Datei importieren |
| `vrsi import-lm-eval STORE FILE --run R --artifact ID --split SPLIT` | Ergebnisse pro Dokument aus einer Samples-Datei von lm-evaluation-harness importieren |
| `vrsi import-autoresearch STORE FILE --run R [--descriptions]` | das Experimentprotokoll einer autoresearch-Schleife importieren (`results.tsv` oder `.auto/log.jsonl`): Experimente, Messungen, behalten oder verwerfen ([Anleitung](docs/de/adapters.md)) |
| `vrsi import-penguin STORE scoreboard.yaml --run R` | die Auswertungen eines PenguinHarness-Scoreboards importieren: den Wert jedes Laufs je Case, keinen gespeicherten Durchschnitt; braucht `vrsi[yaml]` ([Anleitung](docs/de/adapters.md)) |
| `vrsi import-openevolve STORE CHECKPOINT --run R [--trace FILE]` | die Programme eines OpenEvolve-Checkpoints importieren: Code-Hashes, Abstammung, ein Wert pro Programm; der Trace ergänzt Programme, die der Checkpoint verloren hat ([Anleitung](docs/de/adapters.md)) |
| `vrsi import-shinka STORE programs.sqlite --run R` | die Programme einer ShinkaEvolve-Datenbank importieren: Code-Hashes, Abstammung, Wert und Korrektheit pro Programm ([Anleitung](docs/de/adapters.md)) |
| `vrsi watch STORE openevolve\|shinka PATH --run R` | den Dateien einer laufenden OpenEvolve- oder ShinkaEvolve-Suche aus einem eigenen Prozess folgen und aufzeichnen, was neu ist; die Suche wird nicht verändert ([Anleitung](docs/de/adapters.md)) |
| `vrsi import-verl STORE DIR --run R` | die Validierungsdateien pro Sample eines verl-Trainings importieren (`<step>.jsonl`): jedes Sample über die Trainingsschritte ([Anleitung](docs/de/adapters.md)) |
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | einen neuen Adapter beginnen: eine Adapterklasse und ihr Vertragstest ([Anleitung](docs/de/adapter-sdk.md)) |
| `vrsi adapter list` | Adapter auflisten, die installierte Pakete registriert haben |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | Vorlagen auflisten, anzeigen, kopieren, importieren, exportieren und verwenden: eine CSV-Datei je Art von RSI-Schleife ([Anleitung](docs/de/templates.md)) |
| `vrsi skill list\|install\|plugin\|navigator` | `navigator.md` schreiben, die eine Datei, die jedem Programmierassistenten sagt, wie vRSI zu benutzen ist, oder die vRSI-Skills für Programmierassistenten (eine Schleife aufzeichnen, einen Adapter schreiben) dorthin legen, wo Codex, Claude Code, WorkBuddy, opencode, VS Code, Trae, Antigravity oder Gemini CLI sie lesen, oder sie als Plugin schreiben ([Anleitung](docs/de/coding-tools.md)) |
| `vrsi metrics STORE [--out FILE]` | die Kennzahlen des Speichers als eine CSV-Tabelle: nur Zahlen, nichts vom Inhalt eines Datensatzes |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | Zentralknoten für viele Unterknoten, der Sender auf einem Unterknoten und ein Schlüssel mit Zertifikat für die Verbindung dazwischen ([Anleitung](docs/de/center.md)) |
| `vrsi hook claude-code STORE --settings` | Werkzeugaufrufe von Claude Code über dessen Hooks aufzeichnen ([Anleitung](docs/de/adapters.md)) |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | DSGVO-Werkzeuge |
| `vrsi zerotrust status\|harden [STORE]` | Zero-Trust-Status und Härtung |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | Schema, SQL-DDL, Umgebungsprüfung, simulierter Lauf |
| `vrsi crash-report list` / `show` / `delete` | lokale Absturzberichte lesen und löschen (standardmäßig aus; mit `VRSI_CRASH_DUMP=1` einschalten, es wird nichts gesendet) |

`python -m vrsi ...` funktioniert überall, wo `vrsi` funktioniert. Globale Optionen: `--zero-trust`, `--require-encryption`, `--crash-dump`.

## Code-Informationen

vRSI ist in Python geschrieben (nur Standardbibliothek), mit einem zweiten Prüfer in JavaScript. Aufbau des Quellcodes:

| Pfad | Inhalt |
|---|---|
| `src/vrsi/core/` | der Recorder (`recorder.py`), der nur anfügbare, hash-verkettete Store (`store.py`), kanonisches JSON nach RFC 8785 (`canonical.py`), Hashes, Pseudonyme und UUIDv7-IDs (`ids.py`), Item-Bitsets (`bitset.py`), gepaarte Statistik (`stats.py`), aufgezeichnete Fakten je Split (`facts.py`), Schemaprüfungen (`schema.py`), DSGVO-Werkzeuge (`gdpr.py`), optionaler Payload-Speicher (`payload.py`) |
| `src/vrsi/cli/` | die Kommandozeile `vrsi` |
| `src/vrsi/dashboard/` | der lokale Dashboard-Server, das Prozessdiagramm und sein Zustandsautomat, der Offline-Bericht; Webdateien in `static/` |
| `src/vrsi/adapters/`, `src/vrsi/hooks/`, `src/vrsi/sdk/` | Importer und Live-Adapter für Trainingswerkzeuge und RSI-Frameworks, der Hook für Claude Code, das Adapter-SDK und sein Vertragstest |
| `src/vrsi/exporters/`, `src/vrsi/metrics/` | Export nach JSON Lines, CSV, SQLite, Parquet und Grafana; die Kennzahlentabelle |
| `src/vrsi/interpret/`, `src/vrsi/reuse/` | optionale Evidenzstufen und der einzuschaltende Wiederverwendungsmodus, beide außerhalb des Kerns |
| `src/vrsi/security/` | Anmeldung, Zero-Trust-Modus, optionale Verschlüsselung |
| `src/vrsi/templates/`, `src/vrsi/icons/`, `src/vrsi/skill/`, `src/vrsi/locale/` | Vorlagen je Art von RSI-Schleife (je eine CSV-Datei), Symbole, Skills für Programmierassistenten, Meldungen in 7 Sprachen |
| `packages/vrsi-center/` | separates Paket: Zentralknoten, Kennzahlen-Uplink, Zertifikate für die TLS-1.3-Verbindung |
| `npm/` | Node.js-Paket `@vrsi/vrsi`: Leser und Prüfer, CLI-Frontend |
| `schema/`, `conformance/` | JSON Schema des Formats; Konformitätssuite, die beide Implementierungen bestehen müssen |
| `examples/` | lauffähige Schleifen: `live_selftrain` (CPU), `live_llm` (ein lokaler Modellserver), `kernel_opt` |
| `tests/` | pytest-Suite; `tests/adapters/data/` enthält Dateien echter Werkzeuge als Testdaten |
| `tools/` | Änderungsaudit, Robustheits- und Ressourcenaudit, Release-Manifest und Signatur, Paketprüfung, Wiederholung von Paper 1.0 |
| `audit/` | ein geprüfter Änderungsdatensatz je Änderung und die Basislinie aller geprüften Dateien |

## Datensatz-Informationen

vRSI ist Software, kein Datensatz. Es liefert keine Trainings- oder Auswertungsdaten mit und sammelt keine. Die Daten,
mit denen es arbeitet, sind die Aufzeichnung, die Ihre eigene Schleife in einen lokalen Store schreibt. Das Repository
enthält diese Datendateien:

| Daten | wo | was es ist |
|---|---|---|
| Simulierter Lauf | erzeugt von `vrsi demo STORE` | ein synthetischer RSI-Lauf (264 Datensätze), jeder Datensatz als `simulated=true` gekennzeichnet; nur zum Ausprobieren von vRSI |
| Konformitätssuite | `conformance/` | ein gültiger Store (31 Datensätze in 2 Segmenten, sein letzter Kettenkopf und seine Datensatztypen in `valid/basic.expected.json`), sechs Stores, deren Prüfung fehlschlagen muss (geändertes Feld, gelöschte Zeile, vertauschte Zeilen, nicht kanonische Zeile, abgerissenes Ende, abgeschnittener Checkpoint) sowie Testvektoren für Kanonisierung und Bitsets; erzeugt von `scripts/make_conformance.py` |
| Testdaten echter Werkzeuge | `tests/adapters/data/` | Dateien, die echte Werkzeuge geschrieben haben (transformers, lm-evaluation-harness, autoresearch, verl, OpenEvolve, ShinkaEvolve, PenguinHarness) oder die von Hand in deren Form gebaut wurden; Herkunft, Version und Lizenz jeder Datei stehen in ihrer [README](tests/adapters/data/README.md) |

Was ein Store über Ihren Lauf enthält: SHA-256-Hashes der Kandidaten (nie ihren Text), Item-IDs als HMAC-Pseudonyme
(standardmäßig), das Ergebnis jeder Auswertung pro Item, Entscheidungen, Token-Zahlen von Modellaufrufen, Zahlen von
Trainingsläufen und Metadaten von Werkzeugaufrufen. Rohtext wird nie ins Log geschrieben. Hostname, Benutzername und
Verzeichnisse kommen in eine löschbare lokale Kontextdatei außerhalb des Logs. Format:
[docs/de/data-format.md](docs/de/data-format.md); Datenschutz: [docs/de/gdpr.md](docs/de/gdpr.md).

Die Ergebnisse der im vRSI-Paper berichteten Tests sind getrennt auf Zenodo archiviert:
[doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## Methodik

vRSI zeichnet auf und berichtet; es entscheidet nicht. Was mit den Daten geschieht, der Reihe nach:

1. **Aufzeichnung.** Die Schleife ruft den `Recorder` auf (oder ein Adapter tut es). Ein Kandidat wird als SHA-256
   seines Inhalts gespeichert, mit seinen Eltern und der Operation, die ihn erzeugt hat. Eine Auswertung wird Item für
   Item gespeichert, ausgerichtet an einem deklarierten Item-Index: Wahrheitswerte als Bitset, ganze Zahlen als
   Zählungen, Gleitkommazahlen als Werte. Item-IDs werden durch HMAC-Pseudonyme ersetzt, mit einem Schlüssel im
   Verzeichnis `keys/` des Stores.
2. **Kodierung.** Jeder Datensatz ist eine Zeile kanonisches JSON (RFC 8785, Zahlen wie in RFC 7493) mit einer
   UUIDv7-ID, einer Sequenznummer und `prev`, dem SHA-256 der vorherigen Zeile. Zeilen werden an Segmentdateien
   angefügt, und jedes Segment wird mit einem Checkpoint-Datensatz abgeschlossen. Schreibzugriffe sind auf einen
   Schreiber pro Store gesperrt.
3. **Prüfung.** `vrsi verify` liest jede Zeile und prüft der Reihe nach: gültiges JSON, kanonische Bytes, `prev`
   gleich dem Hash der vorherigen Zeile, Sequenznummern, Schema, Segmentstruktur und Checkpoints. Jede geänderte,
   gelöschte, eingefügte oder umgestellte Zeile und jedes abgerissene Ende wird gemeldet. Der Python- und der
   JavaScript-Prüfer sind getrennt geschrieben und bestehen beide die Konformitätssuite Byte für Byte.
4. **Fakten.** Für einen Kandidaten und seine Basis auf denselben Items paart vRSI die Ergebnisse Item für Item und
   berichtet je Split: die Zahl der Items, beide Werte, gewonnene und verlorene Items, die mittlere Differenz mit ihrem
   95-%-Intervall und einen einseitigen p-Wert: den exakten Vorzeichentest (McNemar) auf diskordanten Paaren für
   binäre Metriken, den gepaarten t-Test für stetige. Deklariert die Schleife eine Familie von Kandidaten, wird auch
   das nach Benjamini-Hochberg korrigierte p gezeigt. Die Statistiken werden in zusammenführbarer Form gespeichert
   (Zählungen und Summen), sodass sich Ergebnisse mehrerer Läufe kombinieren lassen.
5. **Anzeige und Export.** Dashboard, Offline-Bericht, `vrsi items` und die Exporte werden nur aus dem Log berechnet;
   jede Zahl führt zu den Logzeilen zurück, aus denen sie stammt. Die Evidenzstufen sind eine optionale Lesart dieser
   Fakten und als Interpretation von vRSI gekennzeichnet.

Die Entscheidungsregel der Schleife bleibt in der Schleife: vRSI zeichnet die getroffene Entscheidung auf und trifft nie selbst eine.

## Wie vRSI entwickelt wird

vRSI führt Aufzeichnungen, die andere prüfen können müssen, deshalb ist auch seine eigene Entwicklung prüfbar. Jede
Anforderung im [Entwicklungshandbuch](docs/de/engineering.md) nennt den Test oder das Werkzeug, das sie durchsetzt,
und ein Test schlägt fehl, wenn einer Anforderung ihre Prüfung verloren geht.

* **Jede Änderung wird auditiert.** Eine Änderung lässt sich nur protokollieren, wenn Tests, Lint, strenge
  Typprüfung und eine Sicherheitsprüfung bestehen; danach reviewt sie jemand anderes als ihr Autor. CI und der
  Pre-Push-Hook weisen jede Datei zurück, für die kein Änderungsprotokoll Rechenschaft ablegt ([`audit/`](audit/),
  `tools/change_audit/`).
* **Jede Änderung aktualisiert die Produktkarte und die Release Notes**, oder ihr Protokoll sagt, warum sie sie
  lässt, wie sie sind ([spec-card.md](docs/de/spec-card.md), [CHANGELOG.md](CHANGELOG.md)).
* **Eine Ausgaberegel.** Ein Befehl gibt sein Ergebnis auf der Standardausgabe und seine Fehler auf der
  Standardfehlerausgabe aus; alles andere geht über Pythons `logging` in einem Format, als Text oder JSON.
  Lint-Regeln verhindern verirrte `print`-Aufrufe.
* **Das Format kann nicht abdriften.** CI erzeugt das JSON Schema und die Konformitätssuite aus gültigen und
  manipulierten Protokollen neu und schlägt bei jedem Unterschied fehl.
* **Getestet, wie Benutzer es installieren.** Die Tests laufen gegen das gebaute Wheel auf Python 3.8 bis 3.14
  unter Linux (x86-64 und ARM64), macOS und Windows, auf Alpine (musl), die JavaScript-Tests auf Node 18 bis 22.
* **Der Kern bleibt klein und lokal.** Keine Abhängigkeit von Dritten und kein Code, der einen anderen Rechner
  erreicht, im Kern; ein Aufbautest legt fest, welches Paket was importieren darf.
* **Prüfbare Releases.** Jedes Release kommt mit einem signierten Manifest; ein Skript, das nur die
  Standardbibliothek braucht, prüft, dass ein Paket vollständig, unverändert und von den Maintainern ist
  ([verify-package.md](docs/de/verify-package.md)).
* **Bereit für Programmierassistenten.** Skills für die üblichen Programmierwerkzeuge sagen, wie vRSI zu benutzen
  und wie ein Adapter zu schreiben ist ([coding-tools.md](docs/de/coding-tools.md)).

## Entwicklung

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

Siehe [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) und [docs/de/test-environment.md](docs/de/test-environment.md).

## Zitieren

Wenn Sie vRSI in der Forschung verwenden, zitieren Sie bitte das Software-Archiv. Die Zitationsdaten stehen in
[CITATION.cff](CITATION.cff) (GitHub zeigt sie unter „Cite this repository“).

```bibtex
@software{vrsi,
  author    = {{vRSI contributors}},
  title     = {{vRSI: Visible and Verifiable Recursive Self-Improvement}},
  version   = {0.1.0a4},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25225469},
  url       = {https://github.com/gausstang/vRSI}
}
```

Mit der Software berichtete Testergebnisse: [doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## Lizenz und Mitwirken

vRSI steht unter der Apache License 2.0. Siehe [LICENSE](LICENSE) und [NOTICE](NOTICE).

Beiträge sind willkommen. [CONTRIBUTING.md](CONTRIBUTING.md) erklärt die Entwicklungsumgebung, die Prüfungen, die
eine Änderung bestehen muss (Tests, ruff, mypy, bandit), und den Änderungsdatensatz, den jede Änderung braucht
([docs/de/engineering.md](docs/de/engineering.md)). Fehler melden und Funktionen wünschen Sie über den
[Issue-Tracker](https://github.com/gausstang/vRSI/issues); Sicherheitsprobleme melden Sie vertraulich wie in
[SECURITY.md](SECURITY.md) beschrieben.
