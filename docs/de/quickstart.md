# Schnellstart

[English](../quickstart.md) · [简体中文](../zh-CN/quickstart.md) · [日本語](../ja/quickstart.md) · [한국어](../ko/quickstart.md) · [Español](../es/quickstart.md) · **Deutsch** · [Français](../fr/quickstart.md)

Fünf Minuten, auf jedem Laptop. Sie brauchen Python 3.8 oder neuer und sonst nichts: keine GPU, kein lokales Modell,
keinen API-Schlüssel. vRSI ruft selbst nie ein Modell auf. Ihre Schleife ruft das Modell auf, über eine API oder auf
jedem anderen Weg, und übergibt die Ergebnisse an vRSI.

Jeder Befehl auf dieser Seite wurde am 2026-12-15 mit vRSI 0.1.0a4 unter Linux mit Python 3.13 ausgeführt.

## 1. Installieren

Wählen Sie eine Variante. Die Version ist eine Alpha, daher muss pip und uv gesagt werden, dass sie eine Vorabversion
annehmen sollen.

```bash
pip install --pre vrsi
uv pip install --prerelease=allow vrsi
```

Optional, für Node.js-Nutzer: `npm install @vrsi/vrsi` liefert einen Prüfer und denselben Befehl `vrsi` (als
`npx vrsi ...` aufrufen). Sein `verify` läuft in Node.js; die anderen Befehle werden an das Python-Paket
weitergereicht, das ebenfalls installiert sein muss.

Die Installation prüfen:

```bash
vrsi doctor
```

Es gibt die Version, die Plattform und am Ende `ok` aus.

## 2. Einen simulierten Lauf ansehen

```bash
vrsi demo ./demo-store
vrsi verify ./demo-store
```

`demo` schreibt einen simulierten Lauf einer Schleife, die einen Prompt verbessert (synthetische Daten, als simuliert
gekennzeichnet). `verify` prüft die Hash-Kette und gibt `OK: 264 records in 1 segments, head ...` aus.

## 3. Das Dashboard öffnen

```bash
vrsi serve ./demo-store
```

Öffnen Sie die ausgegebene Adresse (`http://127.0.0.1:PORT/`) in einem Browser auf demselben Rechner und melden Sie
sich mit dem Benutzernamen `admin` und dem Passwort `admin` an. **Ändern Sie beides sofort** unter *Konto* unten auf
der Seite; das neue Passwort braucht mindestens 8 Zeichen. Seite und Terminal warnen, bis Sie es getan haben. Das
Dashboard lauscht nur auf diesem Rechner und ändert keine Daten. Beenden mit Strg+C.

## 4. Einen Offline-Bericht schreiben

```bash
vrsi report ./demo-store --out report.html
```

Eine HTML-Datei, die sich ohne Server und ohne Netzwerk öffnen lässt.

## 5. Dieselbe Aufgabe über die Auswertungen hinweg verfolgen

```bash
vrsi items ./demo-store --metric acc
```

Für jede Auswertung, in der Reihenfolge des Protokolls: der Kandidat, sein Mittelwert, die Entscheidung und wie viele
Aufgaben gegenüber der vorherigen Auswertung besser oder schlechter wurden. Darunter: die Aufgaben, gruppiert nach
ihrem ersten und letzten Ergebnis, zum Beispiel „zuerst falsch, zuletzt richtig". `--metric` ist in dieser Version
Pflicht; `acc` ist die Metrik der Demo.

## 6. Die eigene Schleife aufzeichnen

Als `loop.py` speichern und ausführen. Die beiden Ergebnislisten stehen für das, was Ihr eigener Auswerter liefert.

```python
import vrsi

item_ids = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]
prompt_v1, prompt_v2 = "Answer briefly.", "Think step by step, then answer."
results_v1 = [True, False, False, True, False, True, False, False]   # one result per item, from YOUR evaluator
results_v2 = [True, True, False, True, True, True, False, True]

with vrsi.Recorder("./my-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                     # ids are stored as pseudonyms, never as text
    parent = rec.artifact(prompt_v1, kind="prompt")           # only the SHA-256 is stored, never the prompt
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)

    facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # n, scores, gained, lost, p, ci
    accept = facts["effect"] > 0                              # your loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

```bash
python loop.py
vrsi verify ./my-store
vrsi items ./my-store --metric acc
vrsi serve ./my-store
```

`items` meldet zwei Auswertungen und „3 zuerst falsch, zuletzt richtig".

Wenn Ihre Schleife ein Modell über eine API aufruft, fügen Sie nach jedem Aufruf eine Zeile im `with`-Block hinzu.
Gespeichert werden nur der Anbieter, der Modellname und die Token-Zahlen, nie die Nachrichten:

```python
response = client.messages.create(...)                  # your own call, here with the Anthropic SDK
rec.model_call("anthropic", "your-model-name", response=response)

response = client.chat.completions.create(...)          # or with the OpenAI SDK
rec.model_call("openai", "your-model-name", response=response)
```

## 7. Wenn Ihr Programm mehrere Prozesse startet

**Ein Store, ein Schreiber.** Nur ein `Recorder` zur selben Zeit darf einen Store zum Schreiben geöffnet haben. vRSI
erzwingt das mit einer Sperre auf der Datei `.lock` im Store, denn jeder Datensatz bekommt die nächste Nummer einer
lückenlosen Folge (`seq`) und den Hash des Datensatzes davor. Zwei Schreiber würden dieselben Nummern doppelt vergeben.

**Welcher Prozess aufzeichnet: der, der entscheidet.** Das ist die Steuerschleife: der Prozess, der einen Kandidaten
erzeugt, seine Ergebnisse sammelt und ihn annimmt oder ablehnt. Worker, Auswertungs-Unterprozesse und Modellserver
öffnen den Store nicht. Sie geben ihre Ergebnisse (ein Ergebnis pro Aufgabe, Token-Zahlen) an den Steuerprozess
zurück, und der Steuerprozess zeichnet sie mit `rec.eval(...)` und `rec.model_call(...)` auf. Threads im Steuerprozess
dürfen seinen einen `Recorder` gemeinsam nutzen.

```python
from concurrent.futures import ProcessPoolExecutor
import vrsi

ITEMS = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]

def score(job):                       # runs in a worker process: no vRSI here
    prompt, item = job
    return my_evaluator(prompt, item)  # YOUR evaluator, returns True or False

def evaluate(pool, prompt):
    return list(pool.map(score, [(prompt, item) for item in ITEMS]))

if __name__ == "__main__":            # the control process: the only one that records
    with ProcessPoolExecutor() as pool, \
         vrsi.Recorder("./my-store", run="exp-1",
                       metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
        dev = rec.item_index("dev", ITEMS)
        base = rec.artifact("Answer briefly.", kind="prompt")
        rec.eval(base, dev, evaluate(pool, "Answer briefly."), metric="acc", seed=1)
        # ... new candidates, rec.eval(...), rec.decide(...) as in section 6
```

**Ein zweiter Schreiber wird abgewiesen, nie zusammengeführt.** Ein zweiter `Recorder` auf demselben Store, in einem
anderen oder im selben Prozess, scheitert sofort mit

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` ist eine Unterklasse von `vrsi.StoreError`. Es wird nichts geschrieben. Die Sperre wird frei, wenn der
erste `Recorder` geschlossen wird oder sein Prozess endet, auch nach einem Absturz; dann lässt sich der Store wieder
öffnen, und die neuen Datensätze setzen dieselbe Folge fort. Lesen ist kein Schreiben: `vrsi serve`, `verify`,
`report`, `items`, `metrics` und `vrsi-center uplink` lesen einen Store, während die Schleife noch hineinschreibt.

**Ein `Recorder` schreibt nur in dem Prozess, der ihn geöffnet hat.** Unter Linux startet `multiprocessing` Worker
standardmäßig mit `fork`, und ein so gestarteter Kindprozess erbt den offenen `Recorder` des Elternprozesses samt
seiner Sperre. Ein Schreibversuch des Kindes über diese Kopie wird abgewiesen, denn sonst würden die beiden Prozesse
dieselben Folgenummern schreiben und die Hash-Kette zerbrechen:

```
vrsi.core.store.StoreLocked: this store writer belongs to process 4101; process 4117 cannot write through it. ...
```

Wie bei jedem Datensatz, der sich nicht schreiben lässt, zählt der `Recorder` ihn in `rec.errors`, protokolliert ihn
und lässt die Schleife weiterlaufen; mit `strict=True` wird der Fehler ausgelöst. Nichts erreicht den Store, und das
Schließen der Kopie im Kind lässt die Sperre und die Datensätze des Elternprozesses unberührt. Zeichnen Sie im
Steuerprozess auf, wie im Beispiel oben.

**Mehrere unabhängige Schleifen: je ein Store.** Zwei Experimente oder eine Schleife pro GPU bekommen jeweils ein
eigenes Verzeichnis: `vrsi.Recorder("./store-a", ...)` und `vrsi.Recorder("./store-b", ...)`. Um sie auf einer Seite
zu beobachten, starten Sie pro Store einen `vrsi-center uplink` und einen Zentralknoten ([Anleitung](center.md)); der
Zentralknoten zeigt die Zahlen aller Stores nebeneinander.

Mehrere Prozesse, die in einen Store schreiben, werden in dieser Version nicht unterstützt.

## Was diese Version nicht kann

* Roboter, verkörperte Bild-Sprach-Aktions-Modelle und Edge-Geräte: nur reservierte Schnittstellen, nichts umgesetzt.
* Offene Schleifen ohne feste Auswertung lassen sich aufzeichnen, aber das Dashboard hat keine Ansicht dafür.
* Das Dashboard hält den ganzen Store im Speicher, etwa 35 KB pro Kandidat.
* vRSI bewertet nie und entscheidet nie für Ihre Schleife.

Die vollständige Liste steht in der [README](../../README.de.md#was-vrsi-kann-und-was-nicht).

## Weiter

[Installation im Detail](installation.md) · [Training und Werkzeugaufrufe](adapters.md) · [Vorlagen](templates.md) ·
[Skills für Programmierassistenten](coding-tools.md) · [Fehlersuche](debugging.md) · [Sicherheit](security.md) ·
[Produktkarte](spec-card.md) · [FAQ](faq.md)
