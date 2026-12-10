# DSGVO-Leitfaden

[English](../gdpr.md) · [简体中文](../zh-CN/gdpr.md) · [日本語](../ja/gdpr.md) · [한국어](../ko/gdpr.md) · [Español](../es/gdpr.md) · **Deutsch** · [Français](../fr/gdpr.md)

> Diese Seite erklärt, wie vRSI darauf ausgelegt ist, die Einhaltung der DSGVO zu unterstützen. Sie ist **keine
> Rechtsberatung**. Sie (die Organisation, die vRSI betreibt) sind der Verantwortliche für die Daten, die Sie aufzeichnen;
> ziehen Sie Ihren Datenschutzbeauftragten oder einen Anwalt hinzu.

## 1. Rollen

vRSI ist Software, die vollständig auf Ihren Rechnern läuft und nie Daten überträgt. Die Autoren von vRSI erhalten daher
keine personenbezogenen Daten und sind für Ihre Nutzung weder Verantwortlicher noch Auftragsverarbeiter. Verantwortlicher
sind Sie. Wenn Sie Exporte an andere Systeme weiterleiten (ein Data Warehouse, einen Cloud-Bucket), bauen und steuern Sie
diese Übermittlung selbst; vRSI hat bewusst keine Weiterleitungsfunktion.

## 2. Was vRSI standardmäßig aufzeichnet (Datenminimierung, Art. 5 Abs. 1 lit. c, Art. 25)

| Daten | gespeichert als | personenbezogen? |
|---|---|---|
| IDs der Bewertungselemente | **HMAC-SHA256-Pseudonyme** mit einem Schlüssel pro Store (`pd: "pseudo"`) | pseudonymisierte Daten sind weiterhin personenbezogene Daten (EDSA-Leitlinien 01/2025), wenn sich die Elemente auf Personen beziehen |
| Artefakte (Prompts, Skills, Konfigurationen, Adapter) | nur der SHA-256-Hash, nie der Inhalt; `private=True` verwendet stattdessen HMAC | der Hash allein ist nicht lesbar, aber Inhalte mit geringer Entropie lassen sich erraten: Verwenden Sie `private=True` für alles Sensible |
| Ergebnisse pro Element | Bits, Zählwerte oder Zahlen | meist nicht, es sei denn, sie lassen sich über Element-IDs einer Person zuordnen |
| Modellaufrufe | Anbieter, Modell, Token-Zahlen, Latenz, Kosten | es werden keine Nachrichten oder Antworten protokolliert |
| Training (vollständiges Fine-Tuning, LoRA, QLoRA) | Adapter-Einstellungen, Hyperparameter, Anzahl Beispiele, protokollierte Werte, Name des Basismodells (von einem lokalen Pfad nur die letzte Komponente) | es werden keine Trainingsbeispiele protokolliert |
| Werkzeugaufrufe eines Agenten-Harness | Werkzeug-, Server- und Agentennamen, Ergebnis, Dauer, Größen; Eingabe, Ergebnis, Sitzungs-ID und Aufruf-ID als **HMAC-SHA256-Pseudonyme** (`pd: "pseudo"`) | Argumente, Ergebnisse, Arbeitsverzeichnis und Transkriptpfad werden nicht protokolliert; selbst gewählte Werkzeugnamen dürfen keine personenbezogenen Daten enthalten |
| Latente Daten (Embeddings, verborgene Zustände) | standardmäßig nur abgeleitete Skalare; Vektoren nur über den Payload-Speicher | **ja**: Embeddings lassen sich zu Text invertieren |
| Rohtext, Eingaben, Ausgaben | **nicht aufgezeichnet**, es sei denn, Sie schalten den Payload-Speicher ein | ja |

Schreiben Sie nie personenbezogene Daten in Freitextfelder wie `labels`, Laufnamen oder die Erweiterungsfelder `x`.
Verwenden Sie IDs.

## 3. Payload-Speicher (standardmäßig aus)

Wenn Sie Rohinhalte aufbewahren müssen (zum Beispiel, um eine Regression zu untersuchen), schalten Sie den
Payload-Speicher ausdrücklich ein:

```bash
vrsi payload enable STORE
```

```python
ref = rec.payload(content_bytes, subject="customer-123")   # sealed with a per-subject key (AES-GCM with vrsi[crypto])
```

* Jede betroffene Person (oder jede Payload, wenn keine Person angegeben ist) erhält einen eigenen Schlüssel. Ist
  `vrsi[crypto]` installiert, wenn der Payload-Speicher eingeschaltet wird, werden Payloads mit AES-256-GCM versiegelt;
  ohne das Extra werden sie als Klartextdateien abgelegt, und Löschen bedeutet nur das Löschen der Datei. Installieren Sie
  das Extra also zuerst.
* Das Protokoll enthält nur die undurchsichtige Referenz, nie den Inhalt.
* Die Löschung vernichtet den Schlüssel (**Krypto-Shredding**), löscht die Datei und fügt einen `erase`-Datensatz an,
  sodass das Protokoll zeigt, dass und wann es geschehen ist, ohne zu verraten, was gelöscht wurde.

## 4. Rechte der betroffenen Personen

| Recht | wie |
|---|---|
| Auskunft / Datenübertragbarkeit (Art. 15, 20) | `vrsi cat STORE --run R` oder `vrsi export --format jsonl`; um die Elemente einer Person zu finden, berechnen Sie das Pseudonym mit dem Store-Schlüssel (`vrsi.Store(path).pseudonymizer()(item_id)`) und filtern Sie |
| Löschung (Art. 17) | `vrsi gdpr erase STORE --subject ID` (alle Payloads einer betroffenen Person) oder `--ref REF` (eine Payload) |
| Löschung ganzer Segmente | nur bei verschlüsselten Stores: `vrsi gdpr shred-segment STORE N --yes` vernichtet den Segmentschlüssel; die Kette lässt sich weiterhin prüfen |
| Einschränkung / Widerspruch | zeichnen Sie die Elemente der betroffenen Person nicht mehr auf; der Evaluator-Wrapper akzeptiert jede Teilmenge |

Das Ereignisprotokoll selbst ist nur anfügbar und enthält konstruktionsbedingt keine rohen personenbezogenen Inhalte.
Wenn eine pseudonymisierte Element-ID nicht mehr zuordenbar sein soll, rotieren oder vernichten Sie
`keys/pseudonym.key`, nachdem Sie exportiert haben, was Sie noch brauchen; die Pseudonyme sind danach für alle
unumkehrbar, auch für Sie.

## 5. Speicherbegrenzung (Art. 5 Abs. 1 lit. e)

Legen Sie pro Lauf eine Aufbewahrungsfrist fest und wenden Sie sie regelmäßig an (zum Beispiel per cron):

```python
vrsi.Recorder("STORE", run="exp-1", retention_days=90)
```

```bash
vrsi gdpr retention STORE       # erases payloads older than their run's retention period
```

## 6. Verzeichnis von Verarbeitungstätigkeiten (Art. 30)

```bash
vrsi gdpr record STORE          # Markdown, fill in controller and DPO
vrsi gdpr record STORE --json
```

Es führt die Datenkategorien auf, die der Store tatsächlich enthält, die Pseudonymisierung, die Verschlüsselung, die
Aufbewahrung, ob der Payload-Speicher eingeschaltet ist, und „keine Empfänger, keine Übermittlungen“ (vRSI selbst
übermittelt nichts).

## 7. Sicherheit der Verarbeitung (Art. 32)

Siehe [security.md](security.md): rein lokales Design, optionale Verschlüsselung ruhender Daten, Integritätsschutz,
strikter Zero-Trust-Modus, Dateiberechtigungen nur für den Eigentümer.

## 8. Checkliste für einen Einsatz

1. Legen Sie Zweck und Rechtsgrundlage für die Bewertungsdaten fest, die Sie aufzeichnen.
2. Lassen Sie die Pseudonymisierung eingeschaltet (`pseudonymize_items=True`, der Standard) und verwenden Sie
   `private=True` für sensible Artefakte.
3. Lassen Sie den Payload-Speicher aus, sofern er nicht gebraucht wird; ist er an, verwenden Sie betroffene Personen und
   Aufbewahrungsfristen.
4. Schalten Sie die Verschlüsselung (`--encrypt`) für Stores ein, die irgendetwas Personenbezogenes enthalten; bewahren
   Sie Passphrasen in einem Secret-Manager oder im Schlüsselbund des Betriebssystems auf.
5. Erzeugen Sie das Verzeichnis nach Art. 30 und legen Sie es ab.
6. Beschränken Sie Exporte: Exporte verschlüsselter Stores erfordern `--allow-plaintext`, und Sie sind dafür
   verantwortlich, wohin sie gehen.
7. Planen Sie `vrsi gdpr retention` regelmäßig ein.

## 9. Laufumgebung und lokale Kontextdateien

Damit Ingenieure Maschine, Verzeichnis und Befehl eines Laufs finden können, zeichnet vRSI die Laufumgebung an zwei
Stellen auf:

* Der `env`-Datensatz im Protokoll enthält Laufzeitangaben, die keine Person identifizieren (Betriebssystem,
  CPU-Architektur, Softwareversionen, CPU-Anzahl, Prozess-ID, Git-Commit), und den Hostnamen **nur als
  schlüsselbasiertes Pseudonym**.
* Eine lokale Datei `context/<hex>.json` im Store-Verzeichnis enthält Hostname, Benutzername, Verzeichnisse und
  Befehlszeile im Klartext. Ein Hostname oder Benutzername kann eine Person identifizieren, daher ist diese Datei ein
  personenbezogenes Datum. Sie ist nicht Teil des Nur-Anhängen-Protokolls, wird nie exportiert, fehlt in Berichten,
  sofern nicht `--include-host` angegeben ist, und wird nur von `vrsi env` und dem lokalen Dashboard hinter seiner Anmeldung
  angezeigt.
* `vrsi-center uplink` (aus, solange es nicht gestartet wird) sendet die Kennzahlentabelle an den angegebenen Zentralknoten:
  Anzahlen und Zahlen je Stufe, mit den Namen von Läufen, Vorlagen, Stufen und Feldern. Identifiziert ein solcher Name
  eine Person, ist er ein personenbezogenes Datum und der Zentralknoten dessen Empfänger; wählen Sie Namen ohne
  personenbezogene Daten. Vom Inhalt eines Datensatzes wird nichts gesendet. Siehe [Zentralknoten](center.md).

Löschung: `vrsi env STORE --erase` löscht die Dateien und hängt je Datei einen `erase`-Datensatz an; im Protokoll
bleibt nur das Pseudonym. Minimierung: Setzen Sie `VRSI_CONTEXT=basic` (keine Datei, kein Host-Pseudonym) oder `off`
(nichts), wenn Host-Details nicht gebraucht werden. `vrsi gdpr record` führt beides im Verzeichnis der
Verarbeitungstätigkeiten auf.
