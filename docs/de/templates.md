# Vorlagen: eine Art von RSI-Schleife anbinden und darstellen

[English](../templates.md) · [简体中文](../zh-CN/templates.md) · [日本語](../ja/templates.md) · [한국어](../ko/templates.md) · [Español](../es/templates.md) · **Deutsch** · [Français](../fr/templates.md)

RSI-Schleifen unterscheiden sich: eine schreibt Prompts um, eine trainiert Gewichte, eine ist ein Agenten-Harness, das Werkzeuge aufruft. Eine **Vorlage** beschreibt eine Art von Schleife: welche Adapter sie melden und welche Stufen ihr Diagramm hat. Sie ist eine einzige CSV-Datei und enthält nur Daten: keinen Code, keine Formel, nichts über einen bestimmten Rechner. Die Wahl einer Vorlage ändert nichts an der Schleife; vRSI zeichnet weiterhin nur auf und zeigt, was die Schleife meldet.

## 1. Eine Vorlage verwenden

```bash
vrsi template list                               # built-in templates and yours
vrsi template show hf-lora                       # sources, adapters on this machine, stages
vrsi template use hf-lora ./store --run exp-1    # record the template for the run
```

`vrsi template use` schreibt einen `template`-Record in den Lauf (die Kennung der Vorlage und den SHA-256 ihres Inhalts) und für Quellen, die den Recorder selbst aufrufen, einen `adapter`-Record mit dem, was sie laut Vorlage melden. Danach gibt es je Quelle aus, was als Nächstes zu tun ist. Eine Vorlage installiert oder lädt nie einen Adapter:

| angezeigt als | Bedeutung |
|---|---|
| eingebaut | der Adapter wird mit vRSI ausgeliefert; die Zeile zeigt den auszuführenden Befehl oder den Python-Aufruf |
| installiert | ein von Ihnen installiertes Paket registriert den Adapter. Sein Code wird nur geladen, wenn Sie ihn nennen: `vrsi.attach(..., allow=["name"])` |
| kein Adapter | nichts auf diesem Rechner meldet diese Quelle. Die Zeile zeigt den Befehl `vrsi adapter new ...`, der einen mit dem [Adapter-SDK](adapter-sdk.md) beginnt. Der Lauf zeichnet weiterhin auf, was die anderen Quellen melden |

In Python tut `vrsi.attach` dasselbe und gibt den Recorder und die Adapterobjekte zurück:

```python
import vrsi

with vrsi.attach("hf-lora", "./store", run="exp-1") as run:
    trainer.add_callback(run.adapter("trainer"))   # trainer: your transformers.Trainer
    trainer.train()

with vrsi.attach("generic", "./store", run="exp-2") as run:
    a = run.rec.artifact("prompt v1", kind="prompt")   # run.rec is a vrsi.Recorder in observe mode
```

Das Dashboard zeichnet einen nach einer Vorlage eingerichteten Lauf mit dieser Vorlage: ihre Kästen, Pfeile, Positionen und Symbole, gefüllt mit den Zahlen aus den Records des Laufs (`vrsi serve`, `vrsi report`). Es verwendet genau die Version, die der Lauf aufgezeichnet hat; hat dieser Rechner sie nicht, sagt es das und zeichnet nichts nach einer anderen. Das allein aus den Records abgeleitete Diagramm bleibt darunter.

## 2. Eingebaute Vorlagen

| Vorlage | Schleife | Adapter | Status |
|---|---|---|---|
| `generic` | eine Schleife, die den Recorder selbst aufruft: vorschlagen, Kandidaten, bewerten, vergleichen, entscheiden, angenommen | `record-api` | `experimental` |
| `selftrain` | eine Schleife, die ihre eigenen nächsten Gewichte trainiert; Trainingsstufen optional, über den Hugging-Face-Callback | `record-api`, `hf-trainer` | `experimental` |
| `hf-lora` | ein Training mit Hugging Face Trainer und LoRA / QLoRA; ein fertiges Adapterverzeichnis kann importiert werden | `hf-trainer`, `peft-dir` | `experimental` |
| `claude-code` | Werkzeugaufrufe einer Claude-Code-Sitzung, nach Ergebnis | `claude-code` | `experimental` |
| `sft-data` | überwachtes Fine-Tuning mit einem Datenrezept pro Runde: Daten, Training, Gewichte, Bewertung, Entscheidung; Training und Bewertung können aus Dateien importiert werden | `record-api`, `hf-trainer`, `train-dir`, `scalar-log`, `lm-eval-samples` | `experimental` |
| `kernel-opt` | Kernel-Optimierung: Kernel-Versionen, Korrektheit und Latenz je Testform, Entscheidung, Korrektheit auf Holdout-Formen ([Anleitung](kernel-optimisation.md)) | `record-api` | `experimental` |

Alle sechs sind als `experimental` markiert: Ihre Adapter wurden getestet (siehe [Training und Werkzeugaufrufe aufzeichnen](adapters.md)), aber noch keine Vorlage wurde von Anfang bis Ende gegen eine benannte Framework-Version ausgeführt. Eine Vorlage wird erst `verified`, wenn `tested_with` diese Version nennt.

## 3. Eigene Vorlagen

```bash
vrsi template new my-loop --from generic         # your copy, version 1
vrsi template export my-loop my-loop.csv         # edit this file in a spreadsheet or an editor
vrsi template validate my-loop.csv               # lists every problem, saves nothing
vrsi template import my-loop.csv                 # saved as version 2
vrsi template show my-loop --store ./store --run exp-1   # the stages with the numbers of a run
```

Ihre Vorlagen liegen in einem eigenen Verzeichnis (`VRSI_TEMPLATES`, sonst `vrsi/templates` unter Ihrem Konfigurationsverzeichnis; `--library DIR` für einen einzelnen Befehl). Speichern überschreibt nie: Jeder Import ist eine neue Datei `<id>/<number>-<hash>.csv`, und die höchste Nummer ist die aktuelle Version. Eingebaute Vorlagen sind schreibgeschützt; kopieren Sie eine unter neuer Kennung, um sie zu ändern. Eine Vorlage weiterzugeben heißt, diese eine CSV-Datei zu senden.

## 4. Die Datei

Eine Zeile, deren einzige Zelle `[name]` ist, beginnt einen Abschnitt, die nächste Zeile ist dessen Kopfzeile, die Zeilen danach sind seine Daten. Komma, Semikolon und Tabulator werden als Trennzeichen akzeptiert, mit oder ohne Byte-Order-Mark, sodass die Datei eine Tabellenkalkulation in jeder Ländereinstellung übersteht.

```
[template]
key,value
format,vrsi-template/1
id,my-loop
name,t_name

[sources]
source,adapter,via,required,observes,roles
loop,record-api,api,yes,artifact eval decision,

[stages]
stage,label,record_type,where,expected,icon,x,y,group
candidate,s_candidate,artifact,,yes,,0,0,
accepted,s_accepted,decision,verdict=accept,optional,,1,0,

[edges]
from,to,kind,label
candidate,accepted,flow,

[tiles]
stage,metric,field,unit,order
candidate,count,,,1

[labels]
key,en,zh-CN,ja,ko,es,de,fr
t_name,My loop,,,,,,
s_candidate,Candidates,,,,,,
s_accepted,Accepted,,,,,,
```

| Abschnitt | Spalten | Bedeutung |
|---|---|---|
| `[template]` | `key,value` | `format`, `id`, `name` (ein Label-Schlüssel); optional `family`, `status`, `tested_with` |
| `[sources]` | `source,adapter,via,required,observes,roles` | eine Zeile je Stelle, an der die Schleife beobachtet wird: Adaptername, Art der Anbindung, ob die Vorlage ihn braucht, die Record-Typen (und Modellaufruf-Rollen), die er meldet |
| `[params]` | `source,param,type,required,default` | optionale Einstellungen einer Quelle: `str`, `int`, `float`, `bool` oder `path`. Ein `path` hat keinen Standardwert, da er zu einem Rechner gehört |
| `[stages]` | `stage,label,record_type,where,expected,icon,x,y,group` | Kästen des Diagramms: der Record-Typ, den ein Kasten enthält, ein optionaler Filter, ob die Schleife ihn erwartungsgemäß meldet, Position |
| `[edges]` | `from,to,kind,label` | Pfeile zwischen Kästen: `flow`, `feedback` oder `about` |
| `[tiles]` | `stage,metric,field,unit,order` | Zahlen in einem Kasten: `count` oder `latest`, `mean`, `min`, `max`, `sum` eines Zahlenfelds |
| `[labels]` | `key,en,zh-CN,ja,ko,es,de,fr` | jeder angezeigte Text, in bis zu sieben Sprachen; Englisch ist Pflicht, die anderen fallen darauf zurück |
| `[icons]` | `icon,path` | eigene Bilder für Stufen: ein Name und der Pfad einer PNG- oder JPEG-Datei auf Ihrem Rechner |
| `[alerts]` | `alert,label,level,on,stage,from,to,metric,field,is,op,value` | eigene Regeln, die auf dem Dashboard eine Stufe oder einen Pfeil markieren (Abschnitt 4.1) |

vRSI liefert einen Satz Symbole mit; `vrsi template show` einer eingebauten Vorlage zeigt ihre Namen in der Spalte `icon`. Für ein eigenes Symbol fügen Sie in `[icons]` eine Zeile mit einem Namen und dem Pfad einer PNG- oder JPEG-Datei hinzu (höchstens 256 KiB; ein relativer Pfad gilt ab Ihrer Vorlagenbibliothek) und verwenden den Namen in `[stages]`. vRSI liest die Datei nur; eine, die es nicht anzeigen kann, wird auf der Seite genannt und durch das Standardsymbol ersetzt.

### 4.1 Eigene Regeln: `[alerts]`

vRSI zeichnet auf und zeigt an; es hat keine Regel, die sagt, wann ein Lauf in Schwierigkeiten ist, und seine
eingebauten Vorlagen haben keine. Wenn das Dashboard etwas markieren soll, schreiben Sie die Regel selbst in den
Abschnitt `[alerts]` Ihrer Vorlage. Der Zustandsautomat des Laufs ([debugging.md](debugging.md), Abschnitt 11) führt
dann jede Regel mit der Zahl auf, die sie gelesen hat, und färbt die Stufe oder den Pfeil einer Regel, die zutrifft.
Die Seite sagt, dass dies die Regeln des Autors der Vorlage sind. Eine Regel ändert nur, was angezeigt wird. Sie hält
Ihre Schleife nie an, gibt nichts frei und ändert sie nicht.

Eine Regel liest **eine Zahl** aus den Datensätzen des Laufs, vergleicht sie mit **einem festen Wert** und nennt eine
Stufe der Dringlichkeit.

| Spalte | Bedeutung |
|---|---|
| `alert` | Name der Regel, in der Datei eindeutig |
| `label` | Schlüssel in `[labels]`: der Text, der für die Regel angezeigt wird |
| `level` | `info`, `warn` oder `alarm`: blau, bernsteinfarben oder rot. Sie wählen; vRSI verbindet damit keine Bedeutung |
| `on` | was die Regel liest: `stage`, `move`, `quiet` oder `streak` (unten) |
| `op`, `value` | der Vergleich: `lt` <, `le` ≤, `gt` >, `ge` ≥, `eq` =, `ne` ≠, und die Zahl, mit der verglichen wird |

| `on` | liest | verwendete Zellen |
|---|---|---|
| `stage` | eine Zahl einer Stufe, genau wie eine Kachel sie zeigt | `stage`, `metric` (`count`, `latest`, `mean`, `min`, `max`, `sum`), `field` (nicht für `count`) |
| `move` | wie oft das Protokoll von einer Stufe direkt zu einer anderen ging | `from`, `to` |
| `quiet` | Sekunden seit dem letzten Datensatz des Laufs oder einer Stufe | `stage` (optional) |
| `streak` | wie viele der letzten Datensätze einer Stufe in Folge einen bestimmten Text in einem Feld haben; `!text` bedeutet alles außer diesem Text | `stage`, `field`, `is` |

Zellen, die eine Regelart nicht verwendet, bleiben leer. Beispiel:

```
[alerts]
alert,label,level,on,stage,from,to,metric,field,is,op,value
low,a_low,warn,stage,evaluate,,,latest,mean,,lt,0.6
rej,a_rej,alarm,streak,decide,,,,verdict,!accept,ge,3
back,a_back,info,move,,evaluate,candidate,,,,gt,0
quiet,a_quiet,alarm,quiet,,,,,,,gt,600
```

Die erste Regel trifft zu, solange die letzte Auswertung einen Mittelwert unter 0,6 hat; die zweite, wenn die drei
letzten Entscheidungen nicht `accept` waren; die dritte, sobald auf eine Auswertung direkt ein neuer Kandidat folgte;
die vierte, wenn zehn Minuten lang kein Datensatz ankam.

* Eine Regel, deren Zahl es noch nicht gibt (ein Mittelwert über keine Datensätze), wird als *noch nichts zu lesen*
  angezeigt. Sie trifft weder zu noch nicht zu.
* Eine `quiet`-Regel wird nur vom laufenden Dashboard ausgewertet: Sie braucht den Zeitpunkt des Lesens. Der
  Offline-Bericht und der Rückblick-Schieberegler werten sie nicht aus. Die laufende Seite liest dafür den
  Zustandsautomaten alle 30 Sekunden neu.
* Es gibt keine Regel nach Runden („keine Verbesserung seit N Runden“): Das Datenformat benennt keine Runden. `streak`
  über die Entscheidungen ist das Nächstliegende, das die Datensätze hergeben.
* Regeln gehören zur Version der Vorlage: Eine Vorlage mit anderen Regeln hat einen anderen Hash. Eine Vorlage ohne
  `[alerts]` behält den Hash, den sie hatte, bevor es diesen Abschnitt gab.
* Die Regeln liest das Dashboard des Rechners, der die Vorlage hält. Sie werden nicht an den Zentralknoten gesendet.

## 5. Regeln der Datei

- Das Lesen ist streng. Ein unbekannter Abschnitt, eine unbekannte Spalte, ein unbekannter Schlüssel, Record-Typ oder ein unbekanntes Feld oder ein Verweis auf eine Stufe, Quelle oder ein Label, das die Datei nicht definiert, macht die ganze Datei ungültig. Aus einer ungültigen Datei wird nichts gespeichert, und jedes Problem wird mit Abschnitt, Zeile und Spalte aufgelistet.
- Eine Zelle, die eine Tabellenkalkulation als Formel ausführen würde (sie beginnt mit `=`, `+`, `-` oder `@`, auch in Vollbreite), wird abgelehnt, nicht maskiert. Nur Zahlenspalten dürfen mit einem Minuszeichen beginnen.
- `where` kennt nur Gleichheit, auf Textfeldern des Record-Typs: `role=proposer`, `verdict=accept`, `kind=adapter`; mehrere Bedingungen werden mit `;` verbunden.
- Eine Kachel ist eine schlichte Tatsache der Records in ihrem Kasten. `field` ist ein Zahlenfeld des Record-Typs oder `map.key` wie `metrics.loss`. Ohne Wert bleibt die Kachel leer, nie 0.
- Der Inhalts-Hash erfasst die Zeilen, nicht das Layout: Erneutes Speichern mit anderem Trennzeichen, anderer Quotierung oder Zeilenreihenfolge ändert ihn nicht. Der `template`-Record im Log trägt diesen Hash, sodass ein Leser erkennt, mit welcher Version ein Lauf eingerichtet wurde.
- Grenzen: 1 MiB je Datei, 500 Stufen, 2000 Kanten, 2000 Zeichen je Zelle.

## 6. Noch nicht vorhanden

- Die Seite kann Vorlagen noch nicht bearbeiten; ändern Sie sie mit export und import.
- Es gibt noch keine Vorlage für GEPA, ACE, OpenEvolve, ShinkaEvolve oder LLaMA-Factory: Sie brauchen Adapter, die es noch nicht gibt.
- Es gibt keinen Befehl, der ein Verzeichnis mit Dateien überwacht, die eine Schleife schreibt.
