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

### 2.3 Grenzen

* Nur für Claude Code gibt es einen fertigen Hook-Adapter. Andere Harnesses rufen `rec.tool_call` aus ihrem eigenen Hook oder Plugin auf.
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
