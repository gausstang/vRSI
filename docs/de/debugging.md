# Fehlersuche in vRSI

[English](../debugging.md) · [简体中文](../zh-CN/debugging.md) · [日本語](../ja/debugging.md) · [한국어](../ko/debugging.md) · [Español](../es/debugging.md) · **Deutsch** · [Français](../fr/debugging.md)

## 1. Erste Schritte

```bash
vrsi --version
vrsi doctor                  # Python, OS/CPU, sqlite3, cryptography (ok / missing / BROKEN), Argon2id, pyarrow
vrsi info STORE              # store id, format, segments, head seq, encryption, runs
vrsi verify STORE            # exit 0 = valid, 1 = problems found (listed), 3 = could not run
vrsi verify STORE --json     # machine-readable report
```

Exit-Codes aller Befehle: `0` in Ordnung, `1` Prüfung fehlgeschlagen (verify, validate, evidence unter dem Schwellenwert,
wo zutreffend), `2` Aufruffehler, `3` Laufzeitfehler (fehlender Store, falscher Schlüssel, Berechtigungsproblem, ...),
`141` der Leser einer Pipe hat sie geschlossen, bevor die Ausgabe zu Ende war (`vrsi cat STORE | head`); das ist kein
Fehler.

So erhalten Sie einen vollständigen Python-Traceback statt einer einzeiligen `error:`-Meldung:

```bash
VRSI_DEBUG=1 vrsi verify STORE          # Windows PowerShell: $env:VRSI_DEBUG=1; vrsi verify STORE
```

### Das Log

Ein Befehl gibt sein Ergebnis auf der Standardausgabe und seine Fehler (`error: ...`) auf der Standardfehlerausgabe
aus. Alles andere, was während des Laufs geschieht, geht an das Standardmodul `logging`: ein gestarteter Server,
eine Anmeldung, die noch auf dem Standard steht, ein Eintrag, der nicht geschrieben werden konnte, eine Tabelle, die
das Zentrum abwies, eine abgebrochene Verbindung. Die Befehle `vrsi` und `vrsi-center` schreiben dieses Log auf die
Standardfehlerausgabe, eine Zeile pro Eintrag:

```
2026-12-27T12:40:01Z WARNING vrsi.core.recorder: failed to record eval (loop continues)
```

Die Zeit ist UTC; dann folgen die Stufe (`DEBUG`, `INFO`, `WARNING`, `ERROR`), der Logger und die Meldung. Jedes
Modul protokolliert unter seinem eigenen Namen (`vrsi.core.recorder`, `vrsi.dashboard.server`,
`vrsi_center.server`, ...), sodass die Logger `vrsi` und `vrsi_center` alle enthalten. Zwei Variablen ändern es:

| Variable | Werte | Standard |
|---|---|---|
| `VRSI_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO`; `DEBUG`, wenn `VRSI_DEBUG` gesetzt ist |
| `VRSI_LOG_FORMAT` | `text`, oder `json`: ein Objekt pro Zeile mit `ts`, `level`, `logger`, `msg` und `exc` mit einem Traceback | `text` |

Auf `DEBUG` protokollieren das Dashboard und das Zentrum jede Anfrage (Methode, Pfad, Status; nie die Adresse des
Clients) und das Zentrum den Traceback jeder Verbindung, die es geschlossen hat. Das Log enthält keine Nutzdaten,
Prompts, Schlüssel oder Passwörter.

Ein Programm, das vRSI importiert, konfiguriert das Logging selbst, wie bei jeder Bibliothek; vRSI fügt dann keinen
Handler hinzu. Ganz ohne Konfiguration zeigt Python trotzdem `WARNING` und `ERROR` auf der Standardfehlerausgabe. Um
mehr zu sehen:

```python
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger("vrsi").setLevel(logging.DEBUG)
```

## 2. Aufzeichnungsprobleme in Ihrer Schleife

* `Recorder(strict=True)` (Standard) löst bei ungültiger Eingabe eine Ausnahme aus. Das ist während der Integration
  genau richtig.
* `Recorder(strict=False)` protokolliert das Problem über den Logger `vrsi` und lässt Ihre Schleife weiterlaufen.
  Verwenden Sie das in Produktionsläufen.
* Der Wrapper `@rec.evaluator` löst wegen vRSI nie eine Ausnahme aus, egal was `strict` sagt; er gibt das Ergebnis Ihres
  Evaluators immer unverändert zurück.
* `Recorder(background=True)` schreibt aus einem Thread. Validierungsfehler treten bei `flush()`/`close()` zutage. Mit
  `on_full="drop"` steht die Zahl der verworfenen Datensätze in `rec.dropped` und wird beim Schließen gemeldet.
* Sehen Sie sich an, was geschrieben wurde: `vrsi cat STORE --type eval --since 0 | head` (entschlüsselt, wenn Sie den
  Schlüssel angeben).
* Prüfen Sie eine von Hand geschriebene oder konvertierte Datei vor dem Import: `vrsi validate records.jsonl`.

## 3. Meldungen von `vrsi verify` und was zu tun ist

| Meldung | Bedeutung | was zu tun ist |
|---|---|---|
| `torn tail (N bytes without newline)` | der Prozess oder der Rechner ist mitten im Schreiben abgestürzt | harmlos; der nächste Schreiber schneidet es ab und vermerkt die entfernten Bytes in einem Feld `seg.torn` |
| `hash chain broken (prev mismatch)` | eine Zeile wurde bearbeitet, eingefügt, gelöscht oder umsortiert | behandeln Sie den Store als manipuliert; stellen Sie ihn aus einer Sicherung wieder her; vergleichen Sie mit `vrsi cat` rund um diese seq |
| `seq N, expected M` | eine Zeile fehlt oder ist doppelt | wie oben |
| `line is not in RFC 8785 canonical form` | ein Werkzeug hat die Datei umgeschrieben (Pretty-Printer, Editor, `jq`) | Stores nie an Ort und Stelle bearbeiten; exportieren, umwandeln, neu importieren |
| `checkpoint sidecar mismatch` / `checkpoint count` / `last-hash mismatch` | ein geschlossenes Segment wurde abgeschnitten oder verändert | dieses Segment wiederherstellen |
| `segment gap: 000004 follows 000002` | eine ganze Segmentdatei fehlt | stellen Sie sie wieder her, oder `vrsi gdpr shred-segment` wurde falsch verwendet (das Shreddern behält die Datei) |
| `wrapped data key file was altered` | `keys/NNNNNN.dek` wurde ersetzt | die Schlüsseldatei wiederherstellen; ein geshreddertes Segment erscheint als geshreddert, nicht als verändert |
| `zero-trust: closed segment is not anchored` | der strikte Modus erwartet Anker, das Segment wurde aber ohne geschrieben | wurde geschrieben, bevor der strikte Modus an war; hinnehmen oder im strikten Modus neu exportieren |
| `zero-trust: anchor MAC mismatch (history rewritten ...)` | die Kette ist in sich stimmig, passt aber nicht zu Ihrem externen Ankerschlüssel | gehen Sie davon aus, dass der Store umgeschrieben wurde; prüfen Sie auch, ob Sie den richtigen Ankerschlüssel verwenden |
| Schema-Meldungen (`eval: missing field ...`) | ein Datensatz verletzt das Schema `vrsi/0.1` | den Schreiber finden; `vrsi verify --shallow` prüft nur die Kette |

## 4. Häufige Laufzeitfehler

| Fehler | Ursache | Abhilfe |
|---|---|---|
| `store is locked by another writer` | ein Schreiber pro Store (Dateisperre des Betriebssystems) | den anderen Prozess beenden; Leser (`cat`, `serve`, `verify`) brauchen die Sperre nie. Verwenden Sie einen Store pro Prozess oder pro Laufverzeichnis |
| `not a vRSI store (missing vrsi.json)` | falscher Pfad | auf das Verzeichnis zeigen, das `vrsi.json` enthält |
| `store is encrypted; unlock it ...` | kein Schlüssel angegeben | `VRSI_PASSPHRASE=...`, `--passphrase-file` oder `--key-file` |
| `DecryptionError` / Authentifizierung fehlgeschlagen | falsche Passphrase oder veränderter Chiffretext | die Passphrase prüfen; ist sie richtig, wurden die Daten verändert |
| `encryption unavailable` / `cryptography: BROKEN` | Extra nicht installiert oder die Bindungen funktionieren auf diesem Python nicht | `pip install "vrsi[crypto]"`; bei Python-Vorabversionen eine veröffentlichte Version verwenden |
| `existing store is not encrypted; encryption cannot be added later` | die Verschlüsselung wird bei `init` gewählt | einen neuen verschlüsselten Store anlegen und neu aufzeichnen, oder exportieren und den Klartext-Store geschützt halten |
| `zero-trust: unsafe store permissions` | strikter Modus und Dateien, auf die Gruppe oder alle zugreifen können | `vrsi zerotrust harden STORE` (setzt 0700/0600) |
| `zero-trust: the anchor key must live outside the store` | `VRSI_ANCHOR_KEY` zeigt in den Store hinein | den Schlüssel verschieben, z. B. nach `~/.config/vrsi/anchor.key` |
| `PayloadDisabled` | der Payload-Speicher ist standardmäßig aus | `vrsi payload enable STORE` nur, wenn Sie Rohinhalte wirklich brauchen; lesen Sie zuerst docs/gdpr.md |
| `--format parquet` schlägt fehl | `pyarrow` fehlt oder es gibt kein Wheel für dieses Python/diese CPU | `pip install "vrsi[parquet]"` auf Python ≥ 3.10, oder CSV exportieren und anderswo konvertieren |

## 5. Wiederverwendungsmodus

Jede Wiederverwendungsantwort ist ein `Advice` mit `outcome` = `ok`, `denied`, `budget_exhausted`, `timeout` oder `error`
und `value=None`, sofern nicht ok. Ihre Schleife muss mit ihrem eigenen Standardverhalten fortfahren, wenn `adv.ok` falsch
ist; vRSI blockiert sie nie. Der Grund für `denied` und der Traceback für `error` werden über den Logger `vrsi`
protokolliert.

* `denied`: Die Funktion steht nicht in `reuse=[...]`, der Recorder ist im Beobachtungsmodus, eine Leckage-Regel hat die
  Abfrage abgelehnt (zum Beispiel eine Holdout-Abfrage außerhalb von `holdout_gate`), oder das Protokoll hat im
  Zero-Trust-Modus die Prüfung nicht bestanden.
* `budget_exhausted`: Das deklarierte `holdout_budget` ist aufgebraucht.
* `timeout`: Die Abfrage hat länger gedauert als das Zeitlimit der Wiederverwendung (Standard 2 s; zum Ändern
  `rec.reuse.timeout = 5.0`).
* Jede beantwortete Abfrage wird selbst als `read`-Datensatz mit der Snapshot-seq und einem Hash der Antwort
  protokolliert, sodass `vrsi cat STORE --type read` genau zeigt, was die Schleife gesehen hat.

## 6. Dashboard

```bash
vrsi serve STORE                 # prints http://127.0.0.1:PORT/   log in there (a new dashboard: admin / admin)
vrsi serve STORE --port 8765
```

* `401 log in first` oder die Anmeldeseite statt des Dashboards: Melden Sie sich mit Benutzername und Passwort an (ein
  neues Dashboard: `admin` / `admin`; beides unter *Konto* ändern). Ein Neustart des Servers beendet jede Anmeldung.
* `421 Misdirected Request`: Der `Host`-Header ist nicht `127.0.0.1`, `localhost` oder `[::1]`. Verwenden Sie einen davon;
  über einen SSH-Tunnel verwenden Sie `http://127.0.0.1:LOCALPORT/`.
* Das richtige Passwort wird abgelehnt, und der Server hat `dashboard locked after N failed authentication attempts`
  ausgegeben (Zero-Trust-Modus, 10 Fehlversuche): Starten Sie den Server neu. Ohne Zero Trust sperren fünf falsche
  Passwörter in Folge diesen Benutzernamen für eine Minute.
* Nach einer langen Sitzung wieder auf der Anmeldeseite: Eine Anmeldung gilt 8 Stunden; melden Sie sich erneut an.
  Passwort vergessen: Server stoppen, `<store>/keys/dashboard-users.json` löschen und neu starten; die Anmeldung ist
  wieder `admin` / `admin`.
* Der Zero-Trust-Modus verweigert im Fehlerfall den Zugriff: Schlägt die Prüfung fehl, zeigt das Dashboard den Fehler
  statt der Daten.
* Nichts lädt, und die Browserkonsole erwähnt CSP: Etwas hat versucht, eine externe Ressource zu laden; die Seiten von
  vRSI tun das nicht, prüfen Sie also Ihre Browsererweiterungen.
* Das Binden an `0.0.0.0` oder eine LAN-Adresse wird bewusst verweigert. Verwenden Sie für die Fernansicht einen
  SSH-Tunnel.

### Der unsichere Debug-Schalter

Für kurze Debug-Sitzungen, in denen die Anmeldung im Weg ist (zum Beispiel beim Skripten von `curl` gegen die
JSON-Endpunkte):

```bash
vrsi serve STORE --insecure-debug-no-auth
```

Das schaltet die Anmeldung und die Host-Prüfung ab und gibt beim Start eine große Warnung auf stderr aus:

```
################################################################################
#  WARNING: vRSI dashboard started with --insecure-debug-no-auth               #
#  Login and Host checks are OFF. Any local process or any web page open in a  #
#  browser on this machine (via DNS rebinding) can read this dashboard.        #
...
```

Es wird weiterhin nur an Loopback gebunden, und der Zugriff bleibt nur lesend. Zusammen mit `--zero-trust` wird der
Schalter abgelehnt. Verwenden Sie ihn nicht auf gemeinsam genutzten Rechnern.

## 7. Zero-Trust-Modus

```bash
vrsi zerotrust status [STORE]     # what is always on, what strict mode adds, anchor key location, permission problems
vrsi --zero-trust verify STORE    # verify with anchors and permissions enforced
VRSI_ZERO_TRUST=1 python train.py # strict mode for the Recorder via environment
```

Wenn der strikte Modus bei sehr langen Protokollen zu langsam ist, lassen Sie ihn für `verify` und das Dashboard an und
deaktivieren Sie `verify_reads` für den Recorder, indem Sie eine explizite Richtlinie übergeben (`Recorder(..., zero_trust=vrsi.security.zerotrust.Policy.strict(verify_reads=False))`), und dokumentieren Sie diese Entscheidung.

## 8. Einen Fehler melden

Führen Sie `vrsi doctor --json` und `vrsi verify STORE --json` aus und hängen Sie beide Ausgaben an. **Hängen Sie nicht
den Store selbst, Schlüsseldateien oder Payloads an**; sie können personenbezogene Daten enthalten. Ideal ist eine
minimale Reproduktion mit Daten aus `vrsi demo`. Sicherheitsprobleme gehören in den privaten Kanal aus
[SECURITY.md](../../SECURITY.md), nicht in öffentliche Issues.

### Absturzberichte (standardmäßig aus)

Ein Fehler in vRSI beendet einen Befehl mit einem Python-Traceback statt mit einer einzeiligen `error:`-Meldung. Um ihn
für einen Fehlerbericht festzuhalten, schalten Sie Absturzberichte ein und führen den Befehl erneut aus:

```bash
VRSI_CRASH_DUMP=1 vrsi verify STORE     # or: vrsi --crash-dump verify STORE
                                        # Windows PowerShell: $env:VRSI_CRASH_DUMP=1; vrsi verify STORE
vrsi crash-report list                  # newest first
vrsi crash-report show                  # the newest, exactly as it is on disk; or give a name from the list
vrsi crash-report delete NAME           # or --all
```

- **Nur lokal.** Der Bericht ist eine JSON-Datei in `VRSI_CRASH_DIR`, sonst in `~/.local/state/vrsi/crash/`
  (unter Windows `%LOCALAPPDATA%\vrsi\crash\`, ein Ordner des Benutzers selbst), unter Linux und macOS nur für den
  Eigentümer lesbar. Es wird nichts gesendet; Sie entscheiden, was Sie an ein Issue anhängen. Die neuesten 20 Berichte
  bleiben erhalten, ältere werden gelöscht.
- **Was er enthält:** die Versionen von vRSI, Datenformat und Python, Betriebssystem und Prozessor, die Befehlswörter
  und Optionen, die Namen der gesetzten `VRSI_*`-Variablen (Werte nur für `VRSI_LANG`, `VRSI_ZERO_TRUST`,
  `VRSI_DEBUG`, `VRSI_CRASH_DUMP`, `VRSI_LOG_LEVEL`, `VRSI_LOG_FORMAT`) und den Fehler mit seinen Ursachen und dem Traceback (Datei, Zeile, Funktion; die
  Codezeile nur für Dateien von vRSI und Python selbst).
- **Was er nicht enthält:** Protokolldatensätze, Payloads, Prompts, Schlüssel, Passphrasen oder Passwörter.
  Hostname, Benutzername und jeder absolute Pfad (Home, Arbeitsverzeichnis, Stores, dem Befehl übergebene Dateien)
  werden durch `<host>`, `<user>` und `<path>` ersetzt; die Verzeichnisse von vRSI und Python selbst durch `<vrsi>`
  und `<python>`. Fehlermeldungen werden nach 500 Zeichen abgeschnitten.
- **Lesen Sie ihn, bevor Sie ihn teilen.** Eine Fehlermeldung, die Text aus Ihren Daten enthält, könnte noch etwas
  davon tragen; `vrsi crash-report show` gibt genau das aus, was geteilt würde.
- Nur Fehler, die Bugs sind, schreiben einen Bericht. Bedienfehler, die einzeiligen `error:`-Meldungen (fehlender
  Store, falscher Schlüssel, ...) und Strg+C nicht. Abstürze des Python-Interpreters selbst (ein Speicherzugriffsfehler)
  und Fehler in Ihrem eigenen Programm, das vRSI als Bibliothek nutzt, sind nicht abgedeckt.

## 9. Eine Zahl zurückverfolgen und herausfinden, wo ein Lauf aufgezeichnet wurde

Jede Zahl im Dashboard und im Bericht wird aus Datensätzen im Protokoll berechnet. Unterstrichene Zahlen sind
anklickbar: Ein Bereich listet die Datensätze hinter der Zahl auf, jeweils mit Datei und Zeilennummer, dem SHA-256
dieser Zeile, ob sie mit der vorherigen Zeile verkettet ist, ihrer Herkunft (beobachtet, abgeleitet, importiert),
den von vRSI selbst berechneten Feldern und einer Neuberechnung des gespeicherten Werts aus den Einzelergebnissen
(„40 / 60 = 0.667. Aufgezeichnet: 0.667. Stimmt überein.“). Dasselbe auf der Befehlszeile:

```bash
vrsi trace STORE 0193c1a2            # record id, unique id prefix (8+ characters) or seq number
vrsi trace STORE 412 --json          # the same as JSON
vrsi env STORE                       # host, user, directories, command line, runtime of every session
vrsi env STORE --no-host             # runtime facts only
vrsi env STORE --erase               # delete the local context files
```

```python
rec = vrsi.Recorder("store", run="exp-1", source="obs", context="host")   # the defaults
rec.eval(cand, dev, results, metric="acc", src="inf", inferred=["seed"])  # this record: seed was reconstructed
vrsi.Recorder("store", run="old-run", source="imp", context="off")        # importing finished logs
```

Was Sie von Hand prüfen können: Zeile *N* der genannten Segmentdatei ist der Datensatz, und `sha256sum` dieser Zeile
(ohne ihren Zeilenumbruch) ergibt den angezeigten Hash.

**Herkunft.** `src` gibt an, wie ein Datensatz erfasst wurde: `obs` live aus der Schleife übernommen, `inf` von einem
Adapter rekonstruiert, `imp` nach dem Lauf aus Protokollen geladen. `inferred` nennt einzelne rekonstruierte Felder.
Die Karte „Woher die Daten stammen“ zählt die Datensätze eines Laufs nach Herkunft und listet auf, was der Lauf nicht
aufgezeichnet hat (Entscheidungen ohne Basis, Auswertungen ohne Seed, kein Holdout-Split, ...). Ein nicht
aufgezeichneter Wert wird als „–“ dargestellt; vRSI ergänzt ihn nie. vRSI zeichnet auf, was die Schleife oder ihr
Adapter meldet; ob die Schleife selbst ehrlich ausgewertet hat, kann vRSI nicht prüfen.

**Laufumgebung.** Bei jedem Öffnen des Stores schreibt ein Recorder einen `env`-Datensatz (Betriebssystem,
CPU-Architektur, Versionen von Python, vRSI und ML-Paketen, CPU-Anzahl, Prozess-ID, Git-Commit, Hostname als
Pseudonym) und auf der Standardstufe `host` eine lokale Datei `STORE/context/<hex>.json` mit Hostname, Benutzername,
Arbeitsverzeichnis, Store-Pfad, Skriptpfad, Interpreterpfad, Befehlszeile und einigen Umgebungsvariablen
(`CUDA_VISIBLE_DEVICES`, `OMP_NUM_THREADS`, `SLURM_JOB_ID`, ...). Werte von Optionen, deren Name key, token, secret,
pass, auth oder cred enthält, und Argumente, die wie Zugangsdaten aussehen, werden durch `***` ersetzt; das ist nur
ein bestmöglicher Versuch, übergeben Sie daher keine Geheimnisse auf der Befehlszeile. Die Stufe wählen Sie mit
`Recorder(context=...)` oder `VRSI_CONTEXT`: `host` (Standard), `basic` (nur der `env`-Datensatz, kein
Host-Pseudonym, keine Datei), `off`. Die lokalen Dateien werden von `vrsi env` und vom Live-Dashboard angezeigt und
fehlen in Exporten sowie in Berichten, sofern Sie nicht `vrsi report --include-host` angeben. Verschlüsselte Stores
erhalten keine Kontextdatei.

## 10. Prozessbild der Schleife

Die Einzelansicht eines Laufs beginnt im Dashboard und im Bericht mit einem Prozessbild: ein Kasten je Stufe der
Schleife mit den Zahlen aus den Datensätzen dieser Stufe, und Pfeile für die Daten, die zwischen den Stufen geflossen
sind. Es wird nur aus den Datensätzen des Laufs gezeichnet.

| Stufe | Datensätze |
|---|---|
| `propose` | `model_call`, `role` = `proposer` |
| `candidate` | `artifact` |
| `evaluate` | `eval`; `model_call`, `role` = `evaluator` / `judge` |
| `compare` | `stats` |
| `decide` | `decision` |
| `accepted` | `decision`, `verdict` = `accept` |
| `reuse` | `read` |
| `model_other` | `model_call`, `role` = `other` / — |

* Das Bild **folgt der Schleife**. Kandidaten, Auswerten, Vergleichen, Entscheiden und Angenommen werden immer
  gezeichnet, weil jede Art von Schleife diese Datensätze teilt. Vorschlagen, Reuse-Abfragen und andere Modellaufrufe
  erhalten nur dann einen Kasten, wenn der Lauf solche Datensätze hat oder die Stufe deklariert (ein Lauf im Modus
  `reuse` deklariert Reuse-Abfragen); sonst werden sie in einer Zeile unter dem Bild genannt. Ein Datensatztyp ohne
  eigene Stufe (derzeit `latent`) erhält einen nach dem Typ benannten Kasten, sobald der Lauf einen solchen Datensatz
  hat; neue Datensatztypen erscheinen also ohne Änderung am Dashboard. Die Anordnung wird aus den vorhandenen Kästen
  und Pfeilen berechnet.
* Enthält der Lauf eine **Adapter-Deklaration** (einen `adapter`-Datensatz, geschrieben von `vrsi.sdk.Adapter` oder
  `Recorder.declare_adapter`), sagt ein leerer Kasten, welcher von zwei Fällen vorliegt: Der Adapter meldet diesen
  Datensatztyp und hat nichts gemeldet ("nicht aufgezeichnet"; ein deklarierter Typ erhält seinen Kasten schon vor dem
  ersten Datensatz), oder der Typ liegt außerhalb dessen, was der Adapter meldet (gepunkteter Kasten, "außerhalb der
  Adaptersicht": Die Schleife kann die Stufe haben, vRSI kann sie nicht sehen). Die Zeile unter dem Bild nennt den
  Adapter und die deklarierten Datensatztypen. Ohne Deklaration ist keines von beiden bekannt, und der Kasten sagt nur
  "nicht aufgezeichnet".
* Ein **gestrichelter Kasten** hat keinen Datensatz im Protokoll. vRSI kann nicht erkennen, ob die Schleife die Stufe
  ausgelassen oder ausgeführt, aber nicht gemeldet hat, und das Bild behauptet keines von beiden.
* Die Zahlen an einem **Pfeil** sind aufgezeichnete Verknüpfungen von der Gesamtzahl, zum Beispiel `20 / 21`: 20 von
  21 Artefakten haben mindestens eine Auswertung. Die Differenz ist das, was das Protokoll nicht verbindet. Ein
  gestrichelter Pfeil hat gar keine Verknüpfung.
* Der **hervorgehobene Kasten** hat den neuesten Datensatz des Laufs geschrieben. Bei einer Schleife, die stehen
  geblieben ist, ist das die letzte Stufe, die etwas gemeldet hat.
* Ein **Klick auf einen Kasten** öffnet seine neuesten Datensätze mit Datei, Zeilennummer und Hash (Abschnitt 9).
* Datensatztypen, die keine Stufe beschreiben (`run`, `item_index`, `env`, ...), werden unter dem Bild gezählt; die
  Kästen und diese Zeile ergeben zusammen alle Datensätze des Laufs.
* Im Live-Dashboard wird das Bild neu gelesen (`GET /api/v1/flow?run=...`), sobald der Server neue Einträge meldet (`GET /api/v1/events`, ein Strom, der die Größe des Protokolls und nichts aus den Einträgen überträgt). Die Tabellen darunter
  tun das nicht; wenn sie zurückliegen, zeigt die Seite das an und bietet eine Aktualisierung an. Das Bild ist nur
  lesbar.

## 11. Zustandsautomat des Laufs

Über dem Prozessdiagramm zeigt die Ansicht eines einzelnen Laufs den Lauf als Zustandsautomaten
(`vrsi.dashboard.machine`). Er wird aus dem Protokoll des Laufs gelesen, in der Reihenfolge des Protokolls, und aus
nichts anderem.

* Ein **Zustand** ist eine Stufe. Bei einem Lauf, der aus einer Vorlage eingerichtet wurde, sind die Zustände die
  Stufen genau dieser Vorlagenversion, an den Positionen der Vorlage und mit den Zahlen der Vorlage. Ein Datensatz
  liegt in jeder Stufe, deren Datensatztyp und `where` er erfüllt; einer, der mehrere erfüllt (eine annehmende
  `decision` in den eingebauten Vorlagen), durchläuft sie in der Reihenfolge der Vorlage. Ein Datensatztyp, den keine
  Stufe der Vorlage hält, bekommt ein eigenes Kästchen mit der Markierung *nicht in der Vorlage*. Bei einem Lauf ohne
  Vorlage, oder wenn dieser Rechner die aufgezeichnete Version nicht hat, sind die Zustände die Stufen aus Abschnitt
  10, die Datensätze haben, in der Reihenfolge ihres ersten Auftretens.
* Ein **Pfeil** von A nach B trägt eine Anzahl: wie oft im Protokoll dieses Laufs ein Datensatz in B direkt auf einen
  Datensatz in A folgte. Er sagt, was im Protokoll nebeneinander steht. Er sagt nicht, dass A B verursacht hat: Zwei
  Schreiber, die gleichzeitig protokollieren (ein Trainer und ein Auswerter), erscheinen als Wechsel hin und her
  zwischen ihren Stufen.
* Ein Datensatz in dem Zustand, in dem der Lauf schon ist, ist ein **Verbleib**, kein Wechsel. Ein Kästchen zeigt,
  wie oft der Lauf es betreten hat; sein Tooltip nennt auch die Zahl der Verbleibe. Zeichnet die Vorlage einen Pfeil
  von einer Stufe zu sich selbst, werden die Verbleibe auf diesem Pfeil gezählt.
* Mit einer Vorlage sagt jeder Pfeil, ob **die Vorlage ihn zeichnet**. Ein Pfeil der Vorlage, den das Protokoll nie
  gezeigt hat, ist gestrichelt und trägt `0`. Ein Wechsel, der stattfand und den die Vorlage nicht zeichnet, wird mit
  einer Strichpunktlinie und den Worten *nicht in der Vorlage* gezeichnet. Beides sind Fakten über das Protokoll und
  die Vorlage. vRSI nennt keines von beiden richtig oder falsch.
* Das **hervorgehobene Kästchen** (*aktuell*) ist der Zustand des letzten Datensatzes. Im laufenden Dashboard
  wandert es, wenn neue Datensätze ankommen.
* **Klicken Sie auf ein Kästchen oder einen Pfeil**, um die letzten Datensätze mit Datei, Zeilennummer und Hash zu
  sehen (Abschnitt 9). Bei einem Pfeil sind das die Datensätze, die in B ankamen.
* **Rückblick.** Der Schieberegler und die beiden Schrittknöpfe zeigen den Zustandsautomaten, wie er nach den ersten
  *n* Datensätzen des Laufs stand (`GET /api/v1/flow?run=...&upto=n`); *Dem Protokoll folgen* kehrt zur laufenden
  Ansicht zurück. Die Schritte sind Datensätze, keine Runden: Das Datenformat hat kein Feld, das sagt, zu welcher
  Runde der Schleife ein Datensatz gehört (ein `artifact` kann `gen` tragen und eine `decision` `family`, die anderen
  Datensätze tragen keines von beiden), deshalb zerlegt vRSI das Protokoll nicht in Runden. Der Offline-Bericht hält
  einen Zeitpunkt fest und hat keinen Schieberegler. Das Prozessdiagramm aus Abschnitt 10 zeigt immer den ganzen Lauf.
* Datensätze, die den Lauf selbst beschreiben (`run`, `env`, `template`, ...), liegen in keinem Zustand, es sei denn,
  eine Stufe der Vorlage hält sie.
* **Farben.** Zwei Arten von Markierungen werden auseinandergehalten. *Aufgezeichnete Fakten* werden als das gefärbt,
  was sie sind: die Urteile der Entscheidungen in einem Zustand, Datensätze, deren `outcome` nicht `ok` ist (`error`
  rot, andere bernsteinfarben), Wechsel und Datensatztypen, die die Vorlage nicht hat (bernsteinfarben), eine
  fehlgeschlagene Verifikation des Protokolls (rot, unter dem Diagramm) und die Zeit seit dem letzten Datensatz
  (einfacher Text; darauf wird kein Schwellenwert angewendet). *Regeln des Autors der Vorlage* werden unter dem
  Diagramm mit der Zahl aufgeführt, die jede gelesen hat; eine Regel, die zutrifft, setzt einen Balken und eine
  Markierung in der Farbe ihrer Stufe auf ihre Stufe oder färbt ihren Pfeil. vRSI hat keine eigene Regel, und eine
  Regel wirkt nie auf die Schleife ([templates.md](templates.md), Abschnitt 4.1).

## 12. Dieselbe Aufgabe über die Auswertungen hinweg

Eine sich selbst verbessernde Schleife liest man Aufgabe für Aufgabe: dieselbe Frage, zuerst falsch und später richtig
beantwortet, oder umgekehrt. Ein `eval`-Datensatz hält ein Ergebnis pro Aufgabe, der Verlauf jeder Aufgabe steht also
im Protokoll. Die Karte „Dieselbe Aufgabe über die Auswertungen hinweg“ und der Befehl `vrsi items` stellen diese
Ergebnisse nebeneinander.

```
vrsi items STORE --metric acc                      # split dev, the latest 40 evaluations, 200 items
vrsi items STORE --metric acc --lineage sha256:... # only this candidate and its ancestors
vrsi items STORE --metric acc --path wrong_right   # only the items that were wrong first and right last
vrsi items STORE --metric acc --item q017 --evals 0 --limit 0 --json
```

* **Spalten** sind die `eval`-Datensätze des gewählten Laufs, Splits und der gewählten Metrik, in der Reihenfolge des
  Protokolls. Jede trägt ihre Datensatz-ID; auf der Seite öffnet die Spaltennummer die Protokollzeile mit Datei,
  Zeilennummer und Hash (Abschnitt 9) und den Mittelwert, neu berechnet aus den gespeicherten Ergebnissen pro Aufgabe.
* **Zeilen** sind Aufgaben, über alle Aufgabenindizes, die diese Auswertungen nennen, anhand der Aufgaben-ID
  zugeordnet, in der Reihenfolge ihres ersten Auftretens. Eine Zelle ist das, was diese Auswertung für die Aufgabe
  aufgezeichnet hat: richtig oder falsch bei binären Ergebnissen, die Zahl der Erfolge bei Zählungen, sonst die
  Punktzahl; leer, wenn die Auswertung kein Ergebnis für die Aufgabe hat (nicht in ihrem Index oder durch ihre `mask`
  ausgelassen).
* **Gruppen** gibt es nur, wenn jede gezeigte Auswertung binär ist. Eine Gruppe nennt das erste und das letzte
  aufgezeichnete Ergebnis einer Aufgabe und ob ein Ergebnis dazwischen abweicht: `wrong_right`, `right_wrong`,
  `right_back`, `wrong_back`, `right`, `wrong`, `none`. Das ist eine Beschreibung der Zeile, kein Urteil, und sie
  betrifft die gezeigten Auswertungen, nicht frühere, die abgeschnitten wurden.
* **Zwischen zwei benachbarten Auswertungen** geben der Befehl und der Tooltip der Spalte an, wie viele Aufgaben in
  beiden ein Ergebnis haben und wie viele davon nach oben oder nach unten gingen (als Zahlen; bei einer Metrik, bei
  der niedriger besser ist, ist „nach unten“ die Verbesserung).
* **Versuche und Hinweise.** Eine Schleife kann aufzeichnen, dass eine Auswertung ein späterer Versuch an denselben
  Aufgaben ist, auf welchen Versuch sie folgt und was dem System dazwischen gezeigt wurde (`eval.attempt`, `after`,
  `feedback`; [data-format.md](data-format.md), Abschnitt 6.2, `Recorder.eval(..., attempt=2, after=first_id,
  feedback="hint", hints={item: text})`). Eine solche Spalte ist mit ↻ markiert und gibt gegenüber dem Versuch, auf
  den sie folgt, an, wie viele Aufgaben nach oben oder unten gingen. Eine Aufgabe, der vor dem Versuch etwas gezeigt
  wurde, hat einen Balken über ihrer Zelle (`*` im Befehl), mit dem Hash dessen, was ihr gezeigt wurde; der Text
  selbst wird nie gespeichert. So lässt sich „falsch, Hinweis gezeigt, richtig“ in einer Zeile ablesen, und jeder
  Teil davon öffnet seine Protokollzeile.
* Wo der Schreiber keine Versuche aufzeichnet, wird eine Spalte nur markiert, wenn sie **denselben Kandidaten wie die
  Spalte davor** auswertet; die Ansicht kann dann „nach einem Hinweis korrigiert“ nicht von „erneut ausgewertet“
  unterscheiden. Im Format gibt es keine Rundennummer. Die Ansicht zeigt, was aufgezeichnet ist, und nichts anderes.
* **Verschiedene Evaluatoren.** Jeder Vergleich zweier Auswertungen gibt an, ob ihre `evaluator`-Felder verschieden
  sind (`evaluator_differs`, mit beiden Werten). Wenn ja, zeigt vRSI eine Warnung: auf der Seite über der Tabelle der
  Aufgaben, der Tabelle des ersten und des neuesten Artefakts und der Tabelle der Entscheidungen, mit ⚠ an der
  Spaltennummer oder der Änderung; in `vrsi items` in einer Zeile unter der Spalte; in `vrsi compare` und `vrsi
  evidence` auf der Standardfehlerausgabe, damit die Standardausgabe ein einziges JSON-Dokument bleibt. Die Warnung
  dient nur der Anzeige: Zahlen, aufgezeichnete Entscheidung, `stats`-Datensatz und Evidenzstufe sind dieselben wie
  ohne sie, und vRSI lehnt den Vergleich nicht ab. Ob zwei Evaluator-IDs für denselben Bewerter stehen, beurteilt der
  Leser; vRSI vergleicht die Zeichenketten.
* Die Seite und der Offline-Bericht halten die letzten 40 Auswertungen und die ersten 200 Aufgaben; der Befehl liest
  alles. Aufgaben-IDs erscheinen so, wie sie im Protokoll stehen (standardmäßig Pseudonyme). Die Ansicht gehört nicht
  zu den Metriken, die an einen Zentralknoten gesendet werden, und nicht zu `vrsi metrics`.
