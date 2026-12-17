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

> Status: **0.1.0a5 (Alpha)**. Das Datenformat `vrsi/0.1` ist ein Entwurf; Nebenversionen fügen nur optionale Felder hinzu.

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

Gilt für 0.1.0a5. Dieselbe Tabelle steht auf der [Produktkarte](docs/de/spec-card.md), Abschnitt 8.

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

## Installation

```bash
pip install --pre vrsi                    # core: no dependencies (--pre because the version is an alpha)
uv pip install --prerelease=allow vrsi    # the same with uv
pip install --pre "vrsi[crypto]"          # + optional at-rest encryption (cryptography)
pip install --pre "vrsi[parquet]"         # + Parquet export (pyarrow)
npm install @vrsi/vrsi                    # Node.js verifier + CLI front-end (forwards to Python)
```

Erste Schritte in fünf Minuten: [docs/de/quickstart.md](docs/de/quickstart.md).
Details, Offline-Installationen und Edge-Geräte: [docs/de/installation.md](docs/de/installation.md).

## Ausprobieren ohne GPU, Modell oder API-Schlüssel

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

## In Ihrer Schleife verwenden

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

Einen vorhandenen Evaluator umhüllen, ohne sein Verhalten zu ändern:

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

Wiederverwendungsmodus (pro Funktion einzuschalten):

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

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
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | einen neuen Adapter beginnen: eine Adapterklasse und ihr Vertragstest ([Anleitung](docs/de/adapter-sdk.md)) |
| `vrsi adapter list` | Adapter auflisten, die installierte Pakete registriert haben |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | Vorlagen auflisten, anzeigen, kopieren, importieren, exportieren und verwenden: eine CSV-Datei je Art von RSI-Schleife ([Anleitung](docs/de/templates.md)) |
| `vrsi skill list\|install\|plugin` | die vRSI-Skills für Programmierassistenten (eine Schleife aufzeichnen, einen Adapter schreiben) dorthin legen, wo Codex, Claude Code, WorkBuddy, opencode, VS Code, Trae, Antigravity oder Gemini CLI sie lesen, oder sie als Plugin schreiben ([Anleitung](docs/de/coding-tools.md)) |
| `vrsi metrics STORE [--out FILE]` | die Kennzahlen des Speichers als eine CSV-Tabelle: nur Zahlen, nichts vom Inhalt eines Datensatzes |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | Zentralknoten für viele Unterknoten, der Sender auf einem Unterknoten und ein Schlüssel mit Zertifikat für die Verbindung dazwischen ([Anleitung](docs/de/center.md)) |
| `vrsi hook claude-code STORE --settings` | Werkzeugaufrufe von Claude Code über dessen Hooks aufzeichnen ([Anleitung](docs/de/adapters.md)) |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | DSGVO-Werkzeuge |
| `vrsi zerotrust status\|harden [STORE]` | Zero-Trust-Status und Härtung |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | Schema, SQL-DDL, Umgebungsprüfung, simulierter Lauf |
| `vrsi crash-report list` / `show` / `delete` | lokale Absturzberichte lesen und löschen (standardmäßig aus; mit `VRSI_CRASH_DUMP=1` einschalten, es wird nichts gesendet) |

`python -m vrsi ...` funktioniert überall, wo `vrsi` funktioniert. Globale Optionen: `--zero-trust`, `--require-encryption`, `--crash-dump`.

## Entwicklung

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

Siehe [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) und [docs/de/test-environment.md](docs/de/test-environment.md).

## Lizenz

Apache License 2.0. Siehe [LICENSE](LICENSE) und [NOTICE](NOTICE). Wenn Sie vRSI in der Forschung verwenden, siehe [CITATION.cff](CITATION.cff).
