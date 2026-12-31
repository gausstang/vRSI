# Adapter-SDK: die eigene Schleife an vRSI anschließen

[English](../adapter-sdk.md) · [简体中文](../zh-CN/adapter-sdk.md) · [日本語](../ja/adapter-sdk.md) · [한국어](../ko/adapter-sdk.md) · [Español](../es/adapter-sdk.md) · **Deutsch** · [Français](../fr/adapter-sdk.md)

Ein Adapter steht neben einer RSI-Schleife und berichtet, was die Schleife getan hat. Er nimmt nie an der Schleife teil. Mit diesem SDK ist ein Adapter eine kleine Klasse: Sie geben an, was er sehen kann, schreiben eine Methode je Ereignis Ihrer Schleife, und ein Testkit prüft, ob er die Regeln einhält. Die mit vRSI gelieferten Adapter sind unter [Training und Werkzeugaufrufe aufzeichnen](adapters.md) beschrieben.

## 1. Start mit zwei Befehlen

```bash
vrsi adapter new my-loop          # writes my_loop_adapter.py and test_my_loop_adapter.py
python test_my_loop_adapter.py    # or: pytest test_my_loop_adapter.py
```

```text
declaration              pass
loop_repeatable          pass
same_result              pass
no_errors                pass
log_valid                pass
declared_types           pass
numbers_match            pass
survives_write_failure   pass
survives_missing_store   pass
no_network               pass
```

Der Test besteht so, wie er erzeugt wird, mit einer kleinen Platzhalter-Schleife. Was bleibt: die Platzhalter-Schleife durch einen Aufruf Ihrer Schleife ersetzen und die Hooks mit dem füllen, was Ihre Schleife meldet.

## 2. Die Adapterklasse

```python
from vrsi.sdk import Adapter

class MyLoopAdapter(Adapter):
    name = "my-loop"
    via = "callback"                              # callback | files | protocol | api
    observes = ("artifact", "eval", "decision")   # what this adapter can report

    def on_start(self, item_ids):
        self.dev = self.rec.item_index("dev", item_ids)

    def on_candidate(self, text, parent_text, results, accepted):
        parent = self.rec.artifact(parent_text, kind="prompt")
        cand = self.rec.artifact(text, kind="prompt", parents=[parent])
        self.rec.eval(cand, self.dev, results, metric="acc")
        self.rec.decide(cand, "accept" if accepted else "reject", base=parent, metric="acc")
```

In einem Hook ist `self.rec` ein `vrsi.Recorder`: alle Aufzeichnungsaufrufe der Bibliothek stehen zur Verfügung. Schlüsselwortargumente des Adapters gehen an den Recorder (`run`, `name`, `metrics`, `labels`, `seed`, `background`, `encrypt` usw.).

| Attribut | Bedeutung |
|---|---|
| `name` | kurzer Bezeichner, wird ins Log geschrieben |
| `via` | wo der Adapter andockt: `callback` (ein Callback des Frameworks), `files` (Dateien, die die Schleife schreibt), `protocol` (Verkehr zwischen Schleife und einem Dienst), `api` (Aufrufe, die die Schleife selbst macht) |
| `observes` | Recordtypen, die er meldet: `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` |
| `roles` | optional, mit `model_call`: `proposer`, `evaluator`, `judge`, `other` |
| `version` | optionaler Versionstext |
| `source` | `"obs"` (Standard) für einen Adapter, der eine laufende Schleife beobachtet; `"imp"` für einen, der liest, was eine beendete Schleife hinterlassen hat |

## 3. Der Vertrag

- **Nur Bypass.** Der Adapter zeichnet im observe-Modus auf; der reuse-Modus wird abgelehnt. Jede `on_...`-Methode gibt `None` zurück, was auch immer ihr Rumpf zurückgibt; es fließt also nichts in die Schleife zurück.
- **Ein Fehler erreicht die Schleife nie.** Eine Ausnahme in einer `on_...`-Methode, eine volle Platte oder ein Store, der sich nicht öffnen lässt, wird protokolliert und in `adapter.errors` gezählt; die Schleife läuft weiter. Mit `strict=True` wird stattdessen die Ausnahme ausgelöst; das ist für die Entwicklung gedacht.
- **Erklärte Reichweite.** `observes` wird als `adapter`-Record ins Log geschrieben ([Datenformat §6.2](data-format.md)). Eine Stufe, die der Adapter nicht aufführt, liegt außerhalb seiner Reichweite; zu einer aufgeführten Stufe ohne Records wurde nichts gemeldet. Das Dashboard kann beides unterscheiden und muss nie raten.
- Hooks sind gewöhnliche Methoden: `async def` und Generatoren werden bei der Klassendefinition abgelehnt. Methoden, die nicht `on_...` heißen, sind normale Methoden ohne diesen Schutz.

## 4. An die Schleife anschließen

**Die Schleife hat Callbacks oder lässt sich ändern:** die Hooks aufrufen.

```python
adapter = MyLoopAdapter("./vrsi-store", run="exp-1")
adapter.on_start(item_ids)
for ... in my_loop:
    adapter.on_candidate(text, parent_text, results, accepted)
adapter.close()
```

**Die Schleife hat keine Callbacks:** eine Funktion der Schleife umhüllen. Die Hülle gibt das Ergebnis der Funktion unverändert zurück und meldet es danach. Eine Ausnahme der Funktion wird durchgereicht und nicht gemeldet.

```python
loop.evaluate = adapter.watch(loop.evaluate, adapter.on_evaluated)
# on_evaluated(result, *args, **kwargs) is called after each loop.evaluate(*args, **kwargs)
```

**Die Schleife ist beendet und hat Dateien hinterlassen:** `via = "files"` und `source = "imp"` setzen, die Dateien lesen und die Hooks aufrufen; jeder Record ist dann als importiert markiert.

**Mehrere Adapter in einem Lauf** teilen sich einen Recorder; jeder schreibt seine eigene Erklärung.

```python
with vrsi.Recorder("./vrsi-store", run="exp-1") as rec:
    loop_adapter = MyLoopAdapter(rec)
    trainer_cb = vrsi.adapters.hf.trainer_callback(rec)
```

## 5. Das Testkit

```python
from vrsi.sdk.testing import check_adapter

def run_loop(adapter):                 # adapter is None or a started MyLoopAdapter
    return my_loop(seed=0, adapter=adapter)        # the loop's own outcome, plain data

def expected(outcome):                 # optional: what the log must hold
    return {"records": {"eval": len(outcome)},
            "verdicts": {"accept": sum(1 for o in outcome if o.accepted)},
            "means": [o.score for o in outcome]}

def test_my_adapter():
    check_adapter(MyLoopAdapter, run_loop, expect=expected).assert_ok()
```

`run_loop` muss wiederholbar sein (fester Seed), weil das Kit Läufe vergleicht. Es führt die Schleife ohne den Adapter aus, mit ihm, mit lauter fehlschlagenden Schreibvorgängen, mit Schreibvorgängen, die ab der Mitte des Laufs fehlschlagen, und mit einem Store, der sich nicht öffnen lässt.

| Prüfung | was gelten muss |
|---|---|
| `declaration` | die Klassenattribute sind eine gültige Erklärung |
| `loop_repeatable` | zwei Läufe ohne den Adapter liefern gleiche Ergebnisse |
| `same_result` | der Lauf mit dem Adapter liefert dasselbe Ergebnis |
| `no_errors` | der Adapter ist gestartet und hat keinen Fehler gezählt |
| `log_valid` | der geschriebene Store besteht `vrsi verify` |
| `declared_types` | er hat jeden erklärten Recordtyp und jede erklärte Modellaufruf-Rolle geschrieben und nichts Unerklärtes |
| `numbers_match` | das Log enthält die Anzahlen und Mittelwerte, die die Schleife selbst meldet (nur mit `expect`) |
| `survives_write_failure` | bei fehlschlagenden Schreibvorgängen: gleiches Ergebnis, keine Ausnahme, Fehler gezählt |
| `survives_missing_store` | bei einem Store, der sich nicht öffnen lässt: gleiches Ergebnis |
| `no_network` | der Adapter fügt keine Verbindung und keine Namensauflösung hinzu, die den Rechner verlässt |

`print(report)` zeigt die Tabelle aus §1 und die Dauer eines Schleifenlaufs mit und ohne Adapter. `workdir=` behält die geschriebenen Stores zur Ansicht.

## 6. Einen Adapter als eigenes Paket ausliefern

Ein Adapter muss nicht im vRSI-Repository liegen. Registrieren Sie die Klasse in der Entry-Point-Gruppe `vrsi.adapters`:

```toml
[project.entry-points."vrsi.adapters"]
my-loop = "my_package.adapter:MyLoopAdapter"
```

```bash
vrsi adapter list                 # reads package metadata; runs no adapter code
```

```python
from vrsi import sdk
sdk.installed()                   # [{"name": "my-loop", "target": "...", "package": "...", ...}]
cls = sdk.load("my-loop")         # imports the package that registered it
```

Das Auflisten liest nur Paketmetadaten. `sdk.load()` importiert das Paket; rufen Sie es daher nur für ein Paket auf, das Sie selbst installieren wollten.

## 7. Die Erklärungen lesen

```python
from vrsi.sdk import declared
declared(view, run)
# {"adapters": [...], "observes": ["artifact", "decision", "eval"], "roles": None}   or None
```

Für Betrachter und Werkzeuge. `None` bedeutet, dass der Lauf keine Erklärung hat: Über seine Reichweite ist nichts bekannt. `roles` ist `None`, wenn ein Adapter Modellaufrufe meldet, ohne Rollen zu nennen. Die Dashboard-Zusammenfassung enthält dasselbe Objekt als `adapters`.

## 8. Grenzen

- Eine geschlossene Umgebung ohne Callbacks, ohne Dateien, ohne Standardprotokoll und ohne Code, den man umhüllen kann, lässt sich nicht beobachten. Der einzige Weg ist, die Aufzeichnungs-API von innen aufzurufen.
- Das Kit zeigt, dass der Adapter die Schleife in den durchgeführten Läufen nicht verändert hat. Es ist ein Test, kein Beweis.
- `no_network` zählt Verbindungen und Namensauflösungen, die im selben Prozess über Pythons `socket`-Modul laufen. Verkehr eines Kindprozesses oder einer nativen Bibliothek wird nicht gesehen.
- Die mit vRSI gelieferten Adapter (`hf-trainer`, `peft-dir`, `claude-code`) schreiben ihre Erklärung, sind aber noch keine Unterklassen von `Adapter`.
