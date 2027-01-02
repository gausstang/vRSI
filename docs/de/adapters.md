# Training und Werkzeugaufrufe aufzeichnen

[English](../adapters.md) · [简体中文](../zh-CN/adapters.md) · [日本語](../ja/adapters.md) · [한국어](../ko/adapters.md) · [Español](../es/adapters.md) · **Deutsch** · [Français](../fr/adapters.md)

Neben Kandidaten, Auswertungen und Entscheidungen zeichnet vRSI zwei weitere Teile einer RSI-Schleife auf: wie Gewichte trainiert wurden und welche Werkzeuge ein Agent aufgerufen hat. Beide Adapter lesen nur. Sie speichern Fakten wie gemeldet, niemals Inhalte, und ein Aufzeichnungsproblem hält weder das Training noch den Agenten an. Format der Einträge: [Datenformat §6.2](data-format.md).

## 1. Training: vollständiges Fine-Tuning, LoRA, QLoRA

### 1.1 Hugging Face `Trainer`, live aufgezeichnet

```python
import vrsi
from vrsi.adapters.hf import trainer_callback

rec = vrsi.Recorder("./vrsi-store", run="sft-1")
base = rec.artifact(hash="sha256:...", kind="weights")   # optional
cb = trainer_callback(rec, base=base)
trainer = Trainer(model=model, args=args, train_dataset=ds, callbacks=[cb])
trainer.train()
model.save_pretrained("out/adapter")
cb.record_output("out/adapter")
rec.close()
```

Derselbe Callback funktioniert mit `SFTTrainer` (TRL) und mit Werkzeugen, die einen `Trainer` verwenden. Er schreibt:

* Einen `train`-Eintrag bei Trainingsbeginn: Adapter-Einstellungen aus `model.peft_config` (Methode, Rang, alpha, dropout, Zielmodule), Quantisierung aus `model.config.quantization_config`, Hyperparameter, Anzahl Beispiele, Gesamtzahl und trainierbare Parameter, Gerät, Bibliotheksversion.
* Einen `train_log`-Eintrag bei jedem Protokollschritt des Trainers: Loss, Lernrate, Gradientennorm, Evaluationsmetriken. Ein NaN- oder unendlicher Wert bleibt mit seinem Namen in `nonfinite` erhalten.
* Einen `artifact`-Eintrag je gespeichertem Checkpoint, der aus einer einzelnen Gewichtsdatei besteht (Art `adapter` oder `weights`), über das Feld `train` mit dem Training verknüpft.
* Einen `train_end`-Eintrag, wenn das Training endet. Ein Training, das mit einer Ausnahme abbricht, schreibt keinen, und das Dashboard führt es als Training ohne Ende-Eintrag.

### 1.2 Ein fertiges Adapterverzeichnis

```bash
vrsi import-adapter STORE path/to/adapter --run sft-1 [--quant-bits 4] [--base sha256:...] [--label NAME]
```

Das liest `adapter_config.json`, berechnet den Hash der Gewichtsdatei und importiert die Loss-Kurve aus `trainer_state.json`, falls das Werkzeug eine hinterlassen hat. Es braucht keine der Trainingsbibliotheken und deckt damit Adapter von PEFT, LLaMA-Factory, Axolotl, Unsloth und anderen Werkzeugen ab, die das PEFT-Layout verwenden. Alles, was es schreibt, ist als importiert markiert (`src` = `imp`). `training_args.bin` ist ein Pickle und wird nie geöffnet.

**QLoRA.** Ein Adapterverzeichnis sagt nicht, ob das Basismodell beim Training quantisiert war: Ein QLoRA-Adapter sieht aus wie ein LoRA-Adapter. vRSI zeichnet die Quantisierung nur auf, wenn der Callback sie live beobachtet oder wenn Sie `--quant-bits` angeben. Ohne beides fehlt das Feld `quant`, und das bedeutet „nicht aufgezeichnet“, nicht „nicht quantisiert“.

### 1.3 Ein fertiges Verzeichnis eines vollständigen Fine-Tunings

```bash
vrsi import-train STORE path/to/output --run sft-1 [--base-model NAME] [--base sha256:...] [--label NAME]
```

Für ein Training, das alle Gewichte aktualisiert hat (kein Adapter). Der Befehl hasht die Gewichtsdatei (`model.safetensors` oder `pytorch_model.bin`) und importiert die Verlustkurve aus `trainer_state.json`. Der `Trainer` von Hugging Face schreibt diese Datei in jedes Verzeichnis `checkpoint-<step>`. Fehlt sie im angegebenen Verzeichnis, wird deshalb der Zustand des Checkpoints mit der höchsten Nummer gelesen, und der Befehl nennt die gelesene Datei. Das Verzeichnis nennt das Basismodell nicht: Geben Sie `--base-model` an. Ältere transformers-Versionen schrieben den Pfad, von dem das Modell geladen wurde, in `config.json`; steht er dort und Sie geben keinen Namen an, wird er verwendet und als abgeleitet markiert. Ein Verzeichnis mit `adapter_config.json` wird abgelehnt: Verwenden Sie dafür `import-adapter`.

### 1.4 Ein Protokoll mit Zahlen pro Schritt (JSONL oder CSV)

```bash
vrsi import-scalars STORE train_log.jsonl --run sft-1 [--step iteration] [--epoch epoch] [--columns loss,lr]
                    [--trainer megatron-lm] [--base-model NAME] [--train ID]
```

Für Werkzeuge, die ihr eigenes Protokoll schreiben (Megatron-LM, Ihre eigene Schleife): Exportieren Sie die Zahlen als JSONL (ein Objekt pro Zeile) oder CSV (mit Kopfzeile; `.tsv` mit Tabulatoren) und importieren Sie die Datei. Eine Spalte enthält den Schritt (`step` oder die mit `--step` benannte). Jede andere Spalte, deren Wert eine Zahl ist, wird zu einer Metrik eines `train_log`-Datensatzes; Text, leere Zellen und verschachtelte Werte werden ausgelassen. Eine Zeile ohne ganze Schrittnummer ab 0 wird übersprungen und gezählt, und der Befehl gibt die Anzahl aus.

Ohne `--train` wird zuerst ein neuer `train`-Datensatz mit Ihren Angaben geschrieben (`--trainer`, `--base-model`, `--base`, `--label`): Die Datei selbst sagt nichts über die Einstellungen des Trainings. Mit `--train ID` werden die Zahlen diesem Training hinzugefügt, zum Beispiel ein Evaluationsprotokoll neben dem Trainingsprotokoll. TensorBoard-Ereignisdateien und Läufe von Weights & Biases werden nicht gelesen.

### 1.5 Jede andere Trainingsschleife

```python
tr = rec.train(base=base, peft={"type": "LORA", "r": 16, "alpha": 32, "targets": ["q_proj", "v_proj"]},
               quant={"bits": 4, "type": "nf4"}, hp={"lr": 2e-4, "batch": 8}, data={"n": len(examples)})
for step, loss in loop():
    rec.train_log(tr, step, {"loss": loss})
rec.train_end(tr, steps=step)
rec.artifact(adapter_bytes, kind="adapter", parents=[base], op="train", train=tr)
```

### 1.6 Grenzen

* Gewichtsdateien über 1 GiB werden während des Trainings nicht gehasht, weil das Hashen die Trainingsschleife blockiert (`hash_limit` ändert das). Ein solcher Checkpoint erhält keinen Artefakt-Eintrag. Auf mehrere Dateien verteilte Gewichte werden ebenfalls nicht gehasht.
* Die Basisgewichte werden nicht automatisch gehasht. Geben Sie `base=` an, wenn Sie sie aufgezeichnet haben.
* Von einem lokalen Modellpfad wird nur die letzte Komponente gespeichert, sodass kein Verzeichnis mit einem Benutzernamen ins Log gelangt.
* Getestet mit transformers 5.27 und peft 0.22 auf der CPU mit einem echten LoRA-Training. Das Auslesen der Quantisierung eines bitsandbytes-Modells ist gegen dessen Konfigurationsobjekt getestet, noch nicht auf einer GPU.
* `import-train` und `import-scalars` schreiben keinen `train_end`-Datensatz: Ein Verzeichnis oder eine Protokolldatei sagt nicht, wie das Training endete.
* `import-train` ist mit dem Ausgabeverzeichnis eines echten vollständigen Fine-Tunings getestet (transformers 5.27, CPU).
* Das Dashboard zeichnet die Verlustkurve aus der Metrik mit dem Namen `loss`. Ein Protokoll, das sie anders nennt (zum Beispiel `lm loss`), wird vollständig gespeichert und gezählt, aber seine Kurve wird nicht gezeichnet.

## 2. Werkzeugaufrufe eines Agenten-Harness

### 2.1 Claude Code

```bash
vrsi hook claude-code STORE --settings [--run NAME]   # creates the store, prints the settings
vrsi hook claude-code STORE --flush  [--run NAME]     # write waiting tool calls into the log now
```

Fügen Sie den ausgegebenen `hooks`-Block in `.claude/settings.json` (Projekt) oder `~/.claude/settings.json` ein. Von da an gilt:

* `PostToolUse`, `PostToolUseFailure` und `PermissionDenied` erzeugen je einen `tool_call`-Eintrag mit dem Ergebnis `ok`, `error` oder `denied`.
* Ein Eintrag enthält Werkzeugname, MCP-Server, Agententyp, Ergebnis, die von Claude Code gemessene Dauer, die Größen von Eingabe und Ergebnis sowie schlüsselgebundene Hashes von Eingabe, Ergebnis, Sitzungs-ID und Aufruf-ID. Eingabe, Ergebnis, Arbeitsverzeichnis und Transkriptpfad werden nicht gespeichert.
* Der Hook-Prozess hängt den vorbereiteten Eintrag nur an `spool/` im Store an (etwa 50 ms, im Hintergrund). Wenn Claude einen Zug beendet (`Stop`) oder die Sitzung endet (`SessionEnd`), werden die wartenden Einträge in einem Segment in das Hash-verkettete Log geschrieben. Bis dahin stehen sie nicht im Log, im Dashboard oder in Exporten; `--flush` schreibt sie sofort.
* Der Hook gibt nichts aus, endet immer mit Status 0 und ist als `async` registriert, kann einen Werkzeugaufruf also weder blockieren noch verändern. Ein Fehlschlag ist eine Zeile in `hook-errors.log` im Store.

Über diese Hook-Ereignisse nicht beobachtbar und daher nicht aufgezeichnet: ein Aufruf, den der Benutzer während der Ausführung abgebrochen hat, ein Aufruf, den der Benutzer in einem Berechtigungsdialog abgelehnt hat, und ein Aufruf, der abgelehnt wurde, bevor ein Hook lief (unbekanntes Werkzeug, ungültige Eingabe). Verschlüsselte Stores unterstützt der Hook nicht.

### 2.2 Eine Python-Agentenschleife oder ein anderes Harness

```python
@rec.tool(server="local")            # returns and raises exactly what the tool does
def search(query): ...

rec.tool_call("search", harness="my-agent", outcome="ok", session=sid, call=cid,
              args=arguments, result=output, latency_ms=12.5)
```

`args` und `result` werden mit dem Schlüssel des Stores gehasht, gemessen und dann verworfen. Daten ohne kanonische JSON-Form hinterlassen weder Hash noch Größe.

**Programmatischer Werkzeugaufruf.** Wenn das Modell ein Programm schreibt, das Ihre Werkzeuge aufruft (zum Beispiel
der programmatische Werkzeugaufruf der Claude-API), kommt jeder Aufruf trotzdem zu Ihrem Code zurück, der ihn
ausführt. Zeichnen Sie ihn dort auf, wo Sie ihn ausführen, mit dem Aufrufer, den die API nennt:

```python
for block in response.content:
    if block.type == "server_tool_use":          # e.g. code_execution: the code run, its code as a keyed hash
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, via="direct")
    elif block.type == "tool_use":
        output = run_tool(block.name, block.input)
        from_code = block.caller.type != "direct"
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, result=output,
                      via="code" if from_code else "direct",
                      parent=block.caller.tool_id if from_code else None)
```

Die Aufrufe eines Codelaufs teilen sich dann `parent`, das gleich dem `call` des Eintrags des Codelaufs ist. Das
Dashboard zählt sie je Werkzeug in der Spalte „Aus Code“: Ihre Ergebnisse gingen an das Programm, nicht in den
Kontext des Modells. Der Dekorator `@rec.tool` kann nicht erkennen, wie ein Aufruf zustande kam, und lässt `via` weg.

### 2.3 Grenzen

* Nur für Claude Code gibt es einen fertigen Hook-Adapter. Andere Harnesses rufen `rec.tool_call` aus ihrem eigenen Hook oder Plugin auf.
* Der Claude-Code-Hook sieht jeden Werkzeugaufruf, den Claude Code ausführt. Ruft ein Skript, das Claude mit Bash ausführt, selbst Programme oder Dienste auf, zeichnet der Hook einen `Bash`-Aufruf auf; was das Skript darin tat, steht nicht im Protokoll.
* Ein Store hat immer nur einen Schreiber. Richten Sie den Hook auf einen eigenen Store, nicht auf einen, in den eine laufende Schleife schreibt; findet ein Schreibvorgang den Store belegt, bleibt der Spool bis zum nächsten liegen.
* Werkzeugnamen werden unverändert gespeichert. Nehmen Sie keine personenbezogenen Daten in selbst definierte Werkzeugnamen auf.

## 3. Evaluationsergebnisse

### 3.1 lm-evaluation-harness

```bash
lm_eval --model ... --tasks TASK --output_path out --log_samples
vrsi import-lm-eval STORE out/.../samples_TASK_<time>.jsonl --run sft-1 --artifact sha256:... --split dev
                    [--filter NAME] [--scores] [--task NAME]
```

Der Befehl schreibt pro Metrik einen `eval`-Datensatz mit dem Ergebnis jedes Dokuments für das Artefakt, das Sie nennen: die bewerteten Gewichte oder den bewerteten Adapter. Es muss im Lauf bereits aufgezeichnet sein, zum Beispiel durch `import-train`. Aus jeder Zeile werden nur `doc_id`, der Filtername und die Metrikwerte gelesen. Dokumente, Prompts und Antworten gelangen nicht ins Log, und Dokument-IDs werden wie alle Item-IDs als schlüsselgebundene Hashes gespeichert.

* `--split` ist erforderlich: Die Datei kann nicht sagen, ob diese Dokumente zur Auswahl dienten (`dev`) oder zurückgehalten wurden (`holdout`).
* Eine Metrik, deren Werte alle 0 oder 1 sind, wird pro Dokument als bestanden oder nicht bestanden aufgezeichnet, jede andere als Punktzahl pro Dokument. Mit `--scores` bleiben alle Metriken Punktzahlen.
* Eine Metrik unter einem anderen lm-eval-Filter als `none` wird als `metric@filter` aufgezeichnet.
* Eine Metrik ohne einzelne Zahl pro Dokument (`bleu`, `perplexity`) wird ausgelassen und in der Ausgabe genannt. Werte auf Korpusebene stehen in der `results_*.json` von lm-eval, die nicht gelesen wird.
* Geprüft mit Dateien, die lm-eval 0.4.13 geschrieben hat.

### 3.2 Grenzen

* Ergebnisverzeichnisse von OpenCompass werden noch nicht gelesen. Jeder Evaluator kann über `rec.eval` aufzeichnen.

## 4. Experimentprotokolle einer Schleife

### 4.1 autoresearch-Schleifen

Eine autoresearch-Schleife lässt einen Programmieragenten ein Programm ändern, einen Benchmark laufen und die Änderung behalten, wenn die Zahl besser wurde. Ihr Protokoll wird nachträglich importiert:

```bash
vrsi import-autoresearch STORE results.tsv     --run NAME [--metric COLUMN] [--higher-is-better] [--descriptions]
vrsi import-autoresearch STORE .auto/log.jsonl --run NAME [--descriptions]
```

* `results.tsv` ist die Datei, die der Agent laut `program.md` von karpathy/autoresearch schreiben soll: Spalten `commit`, die Metrik (`val_bpb`), `memory_gb`, `status` (`keep`, `discard`, `crash`) und `description`. Die Datei sagt nicht, welche Spalte die Metrik ist und welche Richtung besser ist: Genommen wird die erste Spalte, die nicht `commit`, `status` oder `description` ist, und eine kleinere Zahl gilt als besser, sofern Sie nichts anderes angeben.
* `.auto/log.jsonl` ist das Protokoll von pi-autoresearch. Es nennt seine Metrik und Richtung selbst. Eine `config`-Zeile beginnt ein neues Baseline-Segment, wie im Werkzeug.

Was geschrieben wird, alles als importiert gekennzeichnet:

* Ein `artifact` der Art `code` pro Experiment. **Das Protokoll enthält den Code nicht, daher ist die Artefakt-ID der Hash eines Namens, nicht des Codes**: der Commit-ID, wo die Zeile einen eigenen Commit hat, sonst des Laufnamens und der Laufnummer (pi-autoresearch committet nur, was es behält). Die Beschriftung sagt, welches. Elter ist das Experiment, das vor der Zeile zuletzt behalten wurde; das Protokoll nennt es nicht, daher ist `parents` als erschlossen gekennzeichnet.
* Ein `eval` pro Zeile mit einer Messung: die einzelne Zahl, die der Benchmark lieferte, auf einem Item-Index mit einem Item. Ein abgestürzter Lauf hat keine Messung und bekommt kein `eval`.
* Eine `decision` pro Zeile: `keep` als Annahme, jeder andere Status als Ablehnung, mit Laufnummer und Status in der Begründung. Der mit einer Entscheidung aufgezeichnete Vergleich ist das Paar einzelner Messungen, er nennt also `n` = 1. Eine Zeile, die den behaltenen Code erneut gemessen hat, fügt eine zweite Auswertung desselben Artefakts hinzu.

Was dies zeigt, das Protokoll allein aber nicht: `vrsi items STORE --metric val_bpb` listet jede Messung der Reihe nach, jede Entscheidung nennt die zwei Auswertungen, auf denen sie beruht, und jede davon ist eine Messung gegen eine Messung. vRSI fügt keine Schätzung des Rauschens hinzu.

### 4.2 Grenzen

* `results.tsv` wurde auf einer Datei ausgeführt, die eine echte Sitzung geschrieben hat: karpathy/autoresearch bei Commit `228791fb`, gesteuert von opencode 2.6.7 am 2026-12-22 auf einer RTX 5070 Ti mit 16 GB, eine Baseline und vier Experimente (drei behalten, zwei verworfen). `train.py` wurde vor der Baseline geändert, damit es auf dieser GPU läuft: ein kleinerer Batch und die Attention von PyTorch anstelle des vorkompilierten Kernels, für den es keinen Build für diese GPU gibt. Die fünf gespeicherten Werte und die fünf Entscheidungen stimmen mit der Datei überein. Nicht in dieser Datei: ein abgestürztes Experiment. Der Leser wurde nach `program.md` von karpathy/autoresearch geschrieben (Stand 2026-12-20).
* `.auto/log.jsonl` ist experimentell: geschrieben nach dem Quellcode von pi-autoresearch 2.4.0 und getestet mit einer von Hand gebauten Protokolldatei in der Form, die dieser Quellcode schreibt. **Noch nicht auf einem Protokoll ausgeführt, das pi-autoresearch in einer echten Sitzung geschrieben hat.**
* Der Import ist eine nachträglich angelegte Aufzeichnung. Die Hash-Kette schützt das Importierte ab dem Zeitpunkt des Imports; sie kann nicht zeigen, ob die Protokolldatei vorher bearbeitet wurde.
* Die Beschreibung einer Zeile ist freier Text, den der Agent geschrieben hat; sie wird nur mit `--descriptions` gespeichert, in der Beschriftung des Artefakts, gekürzt auf 200 Zeichen.
* Die `confidence` von pi-autoresearch ist dessen eigene Zahl. Sie wird in die Begründung der Entscheidung kopiert und als solche benannt; vRSI berechnet sie nicht neu.
* Nicht importiert: Speicherverbrauch, Zeitmessung, Nebenmetriken, Hook-Zeilen, die Begründungen des Agenten und der Zeitpunkt jedes Experiments (die Datensätze tragen den Zeitpunkt des Imports). Die Ausgabe nennt, was ausgelassen wurde.
* Im Modus von pi-autoresearch mit mehreren Zielen wird nur die Zahl in `metric` importiert.
* Ein Zurücksetzen des Branches von Hand ist in keinem der beiden Protokolle zu sehen; der erschlossene Elter ist dann für die Zeilen danach falsch.
* Ein Protokoll, in dem ein Metrikname in einem Teil „kleiner ist besser“ und in einem anderen „größer ist besser“ ist, wird abgelehnt.

## 5. Eine laufende Suche

### 5.1 GEPA

GEPA (`gepa.optimize`, `optimize_anything`, der GEPA-Optimierer von DSPy) ruft bei jedem Schritt die Objekte in seiner Liste `callbacks` auf. Der Adapter von vRSI ist ein solches Objekt:

```python
from vrsi.adapters.gepa import GepaAdapter

with GepaAdapter("./vrsi-store", run="gepa-1") as adapter:      # kind="prompt" by default; "code", "skill" ...
    result = gepa.optimize(seed_candidate=..., trainset=..., valset=..., callbacks=[adapter], ...)
```

Er hört nur zu: Nichts, was er tut, erreicht die Suche, und GEPA fängt selbst ab, was ein Callback auslöst. Während die Suche läuft, wird geschrieben:

* Ein `artifact` pro Kandidat und pro Vorschlag, **auch für einen Vorschlag, den GEPA ablehnt**. Die ID ist der SHA-256 des kanonischen JSON des Kandidaten (Komponentenname und Text); der Text wird nie gespeichert. GEPAs eigene Zustandsdatei bewahrt den Text eines abgelehnten Vorschlags nicht auf, daher gibt es seinen Hash nur, wenn der Lauf live aufgezeichnet wurde.
* Pro Vorschlag: die Werte des Elters und des Vorschlags auf demselben Minibatch, Item für Item (Split `search`), und GEPAs Entscheidung mit der Begründung, die GEPA angab, zum Beispiel „New subsample score 1.0 not better than old score 3.0“ oder „Passed acceptance ... but was not selected by the selection strategy“.
* Pro Kandidat, der in GEPAs Pool aufgenommen wird: sein Wert auf jedem Validierungs-Item, auf dem er ausgewertet wurde (Split `dev`).
* Pro Merge: der zusammengeführte Kandidat mit beiden Eltern und ob er aufgenommen wurde.
* Am Ende: der Kandidat, den GEPA als besten zurückgibt, gegenüber dem Startkandidaten, mit jedem anderen auf der Validierung bewerteten Kandidaten als Familie dieser Auswahl, und ein `run_end`-Eintrag: Ergebnis `done`, dieser Kandidat sowie die Metrikaufrufe und Iterationen, die GEPA verbraucht hat. Beendet ein Fehler die Suche (GEPAs Fehlerereignis sagt, dass sie nicht weiterläuft), sagt `run_end` `error` mit dem Klassennamen der Ausnahme.

GEPAs Ereignisse enthalten sein Budget nicht (`max_metric_calls` und die anderen Abbruchbedingungen). Um es aufzuzeichnen, übergeben Sie es mit dem Adapter: `GepaAdapter(store, run=..., budget={"evals": 500})`. Die Übersicht zeigt dann, welchen Anteil davon der Lauf verbraucht hat.

GEPAs Tracking mit W&B und MLflow zeigt diese Zahlen; hier ist jede davon eine Zeile eines hash-verketteten Logs, aus dem jeder nachrechnen kann: `vrsi verify`, `vrsi compare`, `vrsi items STORE --metric score`.

Für einen abgeschlossenen Lauf, der nicht live aufgezeichnet wurde, liest `tools/replay/import_gepa_state.py` GEPAs `gepa_state.bin`; ein Kandidat erhält auf beiden Wegen dieselbe Artefakt-ID.

### 5.2 Grenzen

* Ausgeführt gegen GEPA 0.1.4 mit einer echten `gepa.optimize`-Suche auf einer Spielaufgabe ohne Sprachmodell: ein Vorschlag pro Iteration, mehrere Vorschläge pro Iteration mit einer Auswahlstrategie, und Merges. Validierungswerte, Abstammung und bester Kandidat im Store stimmen mit dem überein, was GEPA zurückgibt (`tests/adapters/test_gepa_live.py`; CI führt es in den Jobs mit den Extras `all` aus, die GEPA 0.1.4 installieren; anderswo läuft es, wo GEPA installiert ist). **Noch nicht mit einem Sprachmodell, über `optimize_anything` oder innerhalb von DSPy ausgeführt.**
* Nicht aufgezeichnet: Prompts, Modellausgaben, Trajektorien, der reflektive Datensatz, Token-Kosten und Budget, eine Minibatch-Auswertung, nach der GEPA keinen Vorschlag machte, und die Minibatch-Werte eines Merges.
* Die Werte einer Iteration werden aus GEPAs eigener Aufzeichnung davon (`state.full_program_trace`) gelesen, wenn die Iteration endet. Widersprechen sich diese Aufzeichnung und die Ereignisse der Iteration, wird von der Iteration nichts geschrieben und der Fehler in `adapter.errors` gezählt.
* Zwei Kandidaten mit demselben Text sind ein Artefakt; es behält die Eltern, mit denen es zuerst aufgezeichnet wurde.
* IDs von Trainings- und Validierungsbeispielen werden als schlüsselgebundene Hashes gespeichert; `public_ids=True` speichert sie im Klartext.
* Ein Beispiel, das in einem Minibatch zweimal gezogen wird, wird einmal aufgezeichnet (sein erster Wert), wie im Importer der Zustandsdatei.

## 6. Eine Datei mit Auswertungen

### 6.1 PenguinHarness-Scoreboard

PenguinHarness führt ein `scoreboard.yaml` pro Benchmark. Jeder Eintrag ist eine Auswertung einer Agent-State-Version: das Modell, auf dem sie lief, und pro Case der Wert jedes Runs (0 bis 100) neben Durchschnitten, die das Modell geschrieben hat. PenguinHarness zeigt diese Durchschnitte so, wie sie geschrieben wurden; sein Leser hält fest, dass nichts sie nachrechnet. Die Datei wird nachträglich importiert:

```bash
pip install "vrsi[yaml]"                                  # reading YAML needs PyYAML
vrsi import-penguin STORE scoreboard.yaml --run NAME [--agent ID] [--model PROVIDER/MODEL_ID@THINKING] [--split dev]
```

Ein Lauf des Stores nimmt die Auswertungen eines Agenten mit einer Modelleinstellung auf, denn Werte verschiedener Agenten oder Modelle messen nicht dasselbe. Enthält die Datei mehrere, hält der Befehl an und listet sie auf; wählen Sie mit `--agent` und `--model`.

Was geschrieben wird, alles als importiert gekennzeichnet:

* Ein `artifact` der Art `other` pro Agent-State-Version. **Das Scoreboard enthält keinen Inhalt einer Version, daher ist die Artefakt-ID der Hash eines Namens** (Agenten-ID und Version); die Beschriftung sagt das. Elter ist die andere Version, die zuletzt vor der ersten Auswertung der Version ausgewertet wurde; die Datei nennt ihn nicht, daher ist `parents` als erschlossen gekennzeichnet.
* Ein Item-Index pro unterschiedlicher Liste von Case-IDs.
* Pro Auswertung ein `eval` pro Run-Position, mit dem Wert dieses Runs für jeden Case, der einen hat. `seed` enthält die Position des Runs in der Liste des Case (1, 2, ...): PenguinHarness hat keine Seeds, und die Position ist das, was die Runs einer Auswertung unterscheidet. `evaluator` enthält die Modelleinstellung.

**Kein Durchschnitt der Datei wird gespeichert.** Jeder Mittelwert im Store wird aus den Run-Werten berechnet, sodass `vrsi items STORE --metric score` und `vrsi compare` auf Zahlen beruhen, die jeder nachrechnen kann. Der Befehl gibt außerdem aus, wie viele Durchschnitte der Datei vom Durchschnitt der Werte, für die sie stehen, um mehr als die Rundung abweichen, die PenguinHarness vorschreibt (zwei Nachkommastellen): der Wert eines Case gegenüber seinen Runs, der Wert einer Auswertung gegenüber ihren Case-Werten. Er zählt; er lehnt nichts ab und korrigiert nichts.

### 6.2 Grenzen

* Experimentell: geschrieben nach dem Scoreboard-Format von `@penguinharness/rsi-workbench` 0.2.0 (sein Leser `scoreboard.ts` und seine Skills) und getestet mit dem Scoreboard des Beispiel-Benchmarks, den dieses Paket mitliefert und den sein eigener Text Beispieldaten nennt, sowie mit von Hand gebauten Dateien. **Noch nicht auf einem Scoreboard ausgeführt, das eine echte PenguinHarness-Auswertung geschrieben hat.**
* Es wird keine `decision` geschrieben. Die Datei enthält Auswertungen, keine Entscheidungen: Ob eine Version angenommen wurde, steht nicht darin, und ein Kandidat, den PenguinHarness abgelehnt hat, kommt nie hinein.
* Der Import ist eine nachträglich angelegte Aufzeichnung. Die Hash-Kette schützt das Importierte ab dem Zeitpunkt des Imports; sie kann nicht zeigen, ob die Datei vorher bearbeitet wurde.
* Ein erneuter Import derselben Datei fügt ihre Auswertungen ein zweites Mal hinzu. Importieren Sie ein Scoreboard einmal, in einen neuen Lauf.
* Nicht importiert: Kosten, Dauer, Sitzungs-IDs, Zusammenfassungen und der Zeitpunkt jeder Auswertung (die Datensätze tragen den Zeitpunkt des Imports; die Reihenfolge der Datei bleibt erhalten).
* Ein Eintrag, den PenguinHarness' eigener Leser als formwidrig verwirft, wird nach denselben Regeln übersprungen, ebenso ein Eintrag, der einen Case zweimal aufführt. Der Befehl gibt aus, wie viele.
* Die Paarung von Run 1 mit Run 1 in einem Vergleich zweier Versionen folgt der Position in der Datei; die Runs sind unabhängige Wiederholungen, daher ist eine andere Paarung ebenso gültig.

## 7. Programme einer evolutionären Suche

OpenEvolve und ShinkaEvolve bewahren das Ergebnis einer Suche als Menge von Programmen auf: jedes mit einer ID, seinem Code, der ID seines Elters und den Zahlen, die seine Auswertung lieferte. Beide werden nachträglich importiert, in dieselben Datensätze.

```bash
vrsi import-openevolve STORE out/checkpoints/checkpoint_100 --run NAME [--trace out/evolution_trace.jsonl] [--metric combined_score] [--lower-is-better]
vrsi import-shinka     STORE results/programs.sqlite        --run NAME
```

Was geschrieben wird, alles als importiert gekennzeichnet:

* Ein `artifact` der Art `code` pro Programm. **Die ID ist der SHA-256 des Codes des Programms**, den beide Frameworks speichern. Zwei Programme mit demselben Code sind ein Artefakt. Elter ist der, den das Framework notiert hat.
* Ein `eval` pro Programm und Metrik: die Zahl, die das Framework gespeichert hat, auf einem Item-Index mit einem Item. **Diese Frameworks bewahren eine Zahl pro Programm auf, kein Ergebnis pro Testfall**, daher beruht ein Vergleich zweier Programme auf einer Messung pro Seite (`n` = 1). vRSI fügt keine Schätzung des Rauschens hinzu.
* Ein Programm, dessen Auswertung **vor einem Wert fehlschlug**, bekommt ein `eval` der Hauptmetrik mit seinem `outcome` (`error` oder `timeout`; die Art des Fehlers, wo die Dateien sie nennen) und ohne Zahl; es wird also als fehlgeschlagen gezählt und nie als Wert 0.
* Eine `decision` für das Programm, das das Framework als sein bestes führt (`best_program_id`), gegenüber dessen ältestem Vorfahren, den die Dateien enthalten.

Keines der beiden Frameworks schreibt sein Budget (Iterationen, Generationen, Kostengrenze der API) oder wie der Lauf endete in diese Dateien; deshalb wird für sie kein `run.budget` und kein `run_end` aufgezeichnet.

### 7.1 OpenEvolve

Ein Checkpoint-Verzeichnis enthält die Programme, **die in diesem Moment in der Population sind**. Ein Programm, das die Populationsgrenze entfernt hat, fehlt darin, und ein Programm im Checkpoint kann einen Elter nennen, der nicht mehr da ist; der Befehl gibt aus, wie viele das tun.

Hatte der Lauf `evolution_trace.enabled: true`, übergeben Sie seine `evolution_trace.jsonl` mit `--trace`. Jede ihrer Zeilen nennt einen Elter, ein Kind und die Metriken beider, sodass die Programme, die der Checkpoint verloren hat, mit ihren Werten und ihrem Platz in der Abstammung zurückkommen. Der Trace enthält ihren Code nur, wenn der Lauf `include_code: true` gesetzt hatte; ohne das wird ein solches Programm über seine ID aufgezeichnet (die Artefakt-ID ist dann der Hash eines Namens, und die Beschriftung sagt das).

Eine Metrik wird importiert, `combined_score`, sofern Sie mit `--metric` keine andere nennen. OpenEvolve ordnet nach `combined_score`, und ein höherer Wert ist besser; bei einer anderen Metrik sagen die Dateien nicht, welche Richtung besser ist, geben Sie es also mit `--lower-is-better` an, wo es zutrifft.

OpenEvolve speichert `{"error": 0.0}` für ein Programm, dessen Auswertung eine Ausnahme auslöste, mit `"timeout": true`, wenn ihm die Zeit ausging. Ein solches Programm wird als fehlgeschlagen aufgezeichnet (`outcome` `error` oder `timeout`). Wo Evaluator-Artefakte eingeschaltet sind, gibt `error_type` in `artifacts_json` des Programms die Art des Fehlers an (den Klassennamen einer Ausnahme oder `crash`, `memory_limit` ...); die Fehlermeldung wird nicht gelesen.

### 7.2 ShinkaEvolve

`programs.sqlite` bewahrt jedes Programm des Laufs auf, korrekt oder nicht. Pro Programm werden zwei Metriken so importiert, wie sie gespeichert sind: `combined_score` und `correct` (ob das Programm die Validierung der Aufgabe bestanden hat). Die Kopie des ersten Programms, die ShinkaEvolve für eine andere Insel anlegt, ist derselbe Code und wurde nicht erneut ausgewertet; sie fügt kein Artefakt und keine Messung hinzu. Die Datenbank wird nur lesend geöffnet.

ShinkaEvolve schreibt auch, welche Programme es neben dem Elter in den Prompt gelegt hat (`archive_inspiration_ids`, `top_k_inspiration_ids`). Sie werden zur Liste `shown` des Artefakts: was dem Modell neben dem Elter gezeigt wurde, als es das Programm schrieb. Nur bereits aufgezeichnete Programme werden aufgeführt, nie das Programm selbst oder sein Elter; haben zwei Programme denselben Code, sind sie ein Artefakt und werden einmal aufgeführt.

Ein Programm, dessen Auswertung fehlschlug, wird mit `combined_score` 0.0 und `correct` false gespeichert. Neuere Versionen markieren es in den Metadaten des Programms (`evaluation_failed`); ein solches Programm wird als fehlgeschlagen aufgezeichnet (`outcome` `error`) statt mit diesen beiden Zahlen. Ein Vorschlag, der gar kein Programm hervorbrachte (ShinkaEvolves `attempt_log`), hat keinen Kandidaten zum Aufzeichnen und wird nicht gelesen.

### 7.3 Einer laufenden Suche folgen: `vrsi watch`

`vrsi watch` liest dieselben Dateien, **während die Suche läuft**, aus einem eigenen Prozess daneben, und zeichnet auf, was neu ist, wenige Sekunden nachdem das Framework es schreibt:

```bash
vrsi watch STORE openevolve out                     --run NAME [--interval 5] [--metric combined_score] [--lower-is-better]
vrsi watch STORE shinka     results/programs.sqlite --run NAME [--interval 5]
```

* **Die Suche wird nicht verändert.** Nichts wird in sie importiert, nichts ihrer Konfiguration hinzugefügt und nichts in ihr Verzeichnis geschrieben. Der Watcher liest die Dateien alle `--interval` Sekunden (Standard 5); die Datenbank wird schreibgeschützt geöffnet. Beenden Sie ihn mit Strg+C (oder SIGTERM): Er hält zwischen zwei Lesevorgängen an und schließt den Store sauber. `--once` liest einmal und hält an.
* **Er sieht Zustände, die das Framework später entfernt.** Bei OpenEvolve liest er jedes `checkpoints/checkpoint_<N>`, sobald es erscheint, das älteste zuerst, sobald seine `metadata.json` vollständig ist (OpenEvolve schreibt diese Datei zuletzt). Ein Programm, das ein späterer Checkpoint nicht mehr enthält, wird daher trotzdem aufgezeichnet, mit seinem Code und seinem Platz in der Abstammung; wer nach dem Lauf nur den letzten Checkpoint liest, verliert es. `evolution_trace.jsonl` wird ebenfalls gelesen, wenn es existiert. In einem Lauf von OpenEvolve 0.4.1 auf der Spielaufgabe (30 Iterationen, ein Checkpoint alle 3, Populationsgrenze 6, Trace aus) zeichnete der Watcher 27 der 31 Programme und 7 Wechsel des besten Programms auf; der letzte Checkpoint allein enthält 6 Programme.
* **Jeder Wechsel des besten Programms ist eine Entscheidung**, mit dem Zeitpunkt, zu dem er gesehen wurde: eine `decision` jedes Mal, wenn das Programm wechselt, das das Framework als bestes führt, gegenüber seinem ältesten aufgezeichneten Vorfahren (Gate `<framework>-best-program`).
* **Einträge sind als `obs` markiert** (aufgenommen, während der Lauf weiterging), nicht als `imp`; der `adapter`-Eintrag sagt, dass sie über Dateien kamen (`via` = `files`).
* **Er führt keine Zustandsdatei.** Das Protokoll sagt, was aufgezeichnet ist: Eine Messung wird nur geschrieben, wenn der Lauf noch nicht so viele Messungen dieses Codes und dieser Metrik enthält, wie die Dateien angeben. Ein angehaltener Watcher kann mit demselben Befehl wieder gestartet werden und schreibt nur, was neu ist; dasselbe gilt für `vrsi import-openevolve` und `vrsi import-shinka`, erneut auf dieselben Dateien angewandt.
* Während er läuft, hält der Watcher die Schreibsperre des Stores wie jeder `Recorder`; geben Sie ihm einen eigenen Store (oder wenigstens einen eigenen Lauf). Das Dashboard und andere Leser arbeiten gleichzeitig.

### 7.4 Grenzen

* Ausgeführt gegen OpenEvolve 0.4.1 und ShinkaEvolve 0.0.8 (PyPI `shinka-evolve`): je eine echte Suche auf einer Spielaufgabe, 12 Iterationen mit `openevolve-run` und 10 Generationen mit `ShinkaEvolveRunner`, mit einem lokalen Ersatz für das Sprachmodell, der jede Anfrage mit einer festen Änderung beantwortet. Checkpoint, Trace und Datenbank, die diese Läufe geschrieben haben, sind die Testdaten (`tests/adapters/data`). **Noch nicht auf der Ausgabe einer Suche mit einem echten Sprachmodell oder einer echten Aufgabe ausgeführt.** Bei ShinkaEvolve waren Embeddings, Meta-Empfehlungen und Prompt-Evolution ausgeschaltet.
* Der Import ist eine nachträglich angelegte Aufzeichnung. Die Hash-Kette schützt das Importierte ab dem Zeitpunkt des Imports; sie kann nicht zeigen, ob die Dateien vorher bearbeitet wurden. `vrsi watch` verkleinert diese Lücke auf ein Intervall; schließen kann er sie nicht.
* Ein erneuter Import oder ein erneutes Beobachten derselben Dateien schreibt nichts Neues. Eine Datei, die das Framework nach dem Lesen an Ort und Stelle ändert (eine später aktualisierte Programmzeile), wird nicht erneut gelesen: Was zuerst aufgezeichnet wurde, bleibt.
* `vrsi watch` wurde neben einer laufenden OpenEvolve-0.4.1-Suche auf der obigen Spielaufgabe ausgeführt. ShinkaEvolve wurde nur in Tests beobachtet, die einer Kopie der Datenbank des echten Laufs Zeilen hinzufügen, nicht neben einem laufenden `ShinkaEvolveRunner`.
* Es wird keine Entscheidung pro Programm geschrieben: Keines der beiden Frameworks nimmt ein einzelnes Programm an oder lehnt es ab, es fügt jedes ausgewertete Programm seiner Population hinzu. Die eine aufgezeichnete Entscheidung ist die Wahl des besten Programms durch das Framework.
* Nicht importiert: Prompts, Modellantworten, Änderungsbeschreibungen und Diffs, Artefakte und Textrückmeldungen des Evaluators, Embeddings, Inseln, Archive und Merkmalsraster, Modellnamen, Token-Verbrauch, Kosten und Zeiten. Bei ShinkaEvolve außerdem die öffentlichen und privaten Metriken, die freie, von der Aufgabe definierte Zuordnungen sind. Bei OpenEvolve jede Metrik außer der gewählten.
* OpenEvolves Trace wird als unkomprimiertes JSONL gelesen; seine Formen als JSON, HDF5 und komprimiert sowie seine Datei der fehlgeschlagenen Iterationen werden nicht gelesen.
* Ein Programm, dessen Code dem seines Elters gleicht, ist dasselbe Artefakt wie der Elter.

## 8. Validierungs-Samples über die Schritte eines Trainings

### 8.1 verl

Mit gesetztem `trainer.validation_data_dir` schreibt verl bei jeder Validierung `<global step>.jsonl` in dieses Verzeichnis: eine Zeile pro erzeugtem Sample mit `input` (dem Prompt), `output`, `gts`, `score` (der Belohnung des Samples) und den zusätzlichen Zahlen, die die Belohnungsfunktion lieferte. Das Verzeichnis wird nachträglich importiert:

```bash
vrsi import-verl STORE path/to/validation_data_dir --run NAME [--metric score] [--lower-is-better]
vrsi items STORE --run NAME --metric score      # each sample over the steps
```

Es liefert den Weg jedes Validierungs-Samples über das Training: falsch bei Schritt 0, richtig ab Schritt 100, bei Schritt 200 wieder falsch. Es importiert keine Loss- oder Belohnungskurve.

Was geschrieben wird, alles als importiert gekennzeichnet:

* Die Zeilen tragen keine ID, die über die Schritte bei einem Sample bleibt (verl 0.11.0.dev schreibt eine `uid`, aber sie ist bei jeder Validierung ein neuer Wert), daher **wird ein Sample an seinem Prompt erkannt**: Die Item-ID ist der SHA-256 des `input`-Texts, gespeichert als schlüsselgebundenes Pseudonym wie jede Item-ID. Prompt, Ausgabe und Ground Truth werden nie gespeichert. Die Dateien können die Samples bei jedem Schritt in anderer Reihenfolge aufführen; dieselbe Menge von Prompts ist ein Item-Index.
* Ein `artifact` der Art `weights` pro Schritt. **Die Dateien enthalten keine Gewichte, daher ist die Artefakt-ID der Hash eines Namens** (Laufname und Schritt); die Beschriftung sagt das. Elter ist der vorherige Schritt im Verzeichnis; die Dateien nennen ihn nicht, daher ist `parents` als erschlossen gekennzeichnet.
* Ein `eval` pro Schritt mit der Zahl jedes Samples. Kommt ein Prompt in einem Schritt mehrmals vor (`val_kwargs.n` über 1 oder ein Prompt, der zweimal in den Daten steht), geht jedes weitere Vorkommen in ein weiteres `eval`, und `seed` enthält die Position des Vorkommens (1, 2, ...).

### 8.2 Grenzen

* Ausgeführt auf Dateien, die ein verl-Training geschrieben hat: verl 0.11.0.dev bei Commit `531dd74a` (2026-12-22), `main_ppo` mit GRPO auf GSM8K, Qwen2.5-0.5B-Instruct, 6 Trainingsschritte auf einer RTX 5070 Ti mit 16 GB; vier Dateien mit 100 Zeilen. Jede Zeile wurde gelesen, und die 400 gespeicherten Werte stimmen Zeile für Zeile mit den Dateien überein. **In diesem Lauf bewertete verl jedes Sample mit 0**: Sein GSM8K-Bewerter akzeptiert eine Antwort nur in der Form `#### number`, die dieses kleine Modell nicht schreibt. Gleiche Nullen zeigen nicht, dass ein Wert zum richtigen Sample ging, daher wurde das auf denselben Dateien geprüft, mit dem Feld `score` neu berechnet durch verls eigenen GSM8K-Bewerter in seinem Modus `flexible`: 162 der 400 Werte sind 1, alle 400 gespeicherten Werte stimmen mit den Dateien überein, und eine um eine Zeile verschobene Paarung würde an 198 Stellen abweichen. Nicht ausgeführt: ein verl-Training, dessen eigene Werte sich zwischen Samples unterscheiden, andere Belohnungsfunktionen, `val_kwargs.n` über 1, die anderen Trainer von verl. Der Importer wurde zuerst nach dem Quellcode von verl 0.9.0 geschrieben (`RayPPOTrainer._write_generations`).
* Zwei verschiedene Samples mit demselben Prompt-Text lassen sich nicht unterscheiden; sie werden als zwei Vorkommen eines Samples gelesen.
* Ein Sample, dessen Prompt sich zwischen Schritten ändert (zum Beispiel ein System-Prompt mit dem Datum), ist bei jedem Schritt ein anderes Sample und hat keinen Weg.
* Es wird keine `decision` geschrieben: verl trifft keine. Der Import ist eine nachträglich angelegte Aufzeichnung; die Hash-Kette schützt das Importierte ab dem Zeitpunkt des Imports.
* Eine Zahl pro Sample wird importiert: `score` oder das mit `--metric` genannte Feld. Nicht importiert: die erzeugte Ausgabe, die Ground Truth und die anderen Felder. Ein Wert, den verl als Text geschrieben hat (das tut es bei einigen Zahlentypen der Zusatzwerte der Belohnungsfunktion), wird nicht als Zahl gelesen; solche Zeilen werden als übersprungen gezählt.
* Ein erneuter Import desselben Verzeichnisses fügt seine Messungen ein zweites Mal hinzu. Importieren Sie es einmal, in einen neuen Lauf.
