# Spezifikation des vRSI-Datenformats, `vrsi/0.1`

[English](../data-format.md) · [简体中文](../zh-CN/data-format.md) · [日本語](../ja/data-format.md) · [한국어](../ko/data-format.md) · [Español](../es/data-format.md) · **Deutsch** · [Français](../fr/data-format.md)

Status: **Entwurf, normativ für vRSI 0.1.x**. Die Schlüsselwörter MUST, MUST NOT, SHOULD und MAY werden wie in RFC 2119 verwendet.
Dieses Dokument ist eine Übersetzung. Weicht es von der [englischen Fassung](../data-format.md) ab, gilt der englische Text.

Das maschinenlesbare Schema ist [`schema/vrsi-0.1.schema.json`](../../schema/vrsi-0.1.schema.json) (JSON Schema draft 2020-12),
erzeugt aus `src/vrsi/core/schema.py`. Die sprachneutrale Konformitätssuite liegt in [`conformance/`](../../conformance).

## 1. Ziele

Das Format zeichnet den Datenfluss einer Schleife zur rekursiven Selbstverbesserung (RSI) auf: Kandidaten (Artefakte),
ihre Abstammung, Bewertungsergebnisse pro Element, gepaarte Statistiken, Annahme-/Ablehnungsentscheidungen, Metadaten von
Modellaufrufen und die Lesezugriffe, die eine Schleife macht, wenn sie die Daten wiederverwendet. Es ist so entworfen,
dass es Folgendes ist:

* **Manipulationserkennend**: ein nur anfügbares, hash-verkettetes Protokoll; jede Bearbeitung, Löschung, Umsortierung
  oder Kürzung ist erkennbar.
* **Minimal und DSGVO-freundlich**: standardmäßig kein Rohtext; Kennungen, die sich auf eine Person beziehen könnten, sind
  schlüsselbasierte Pseudonyme.
* **Portabel**: UTF-8-JSON-Zeilen in der kanonischen Form nach RFC 8785; keine Host-Byte-Reihenfolge, kein pickle, keine
  bibliotheksspezifischen Kodierungen. Ein auf einem ARM-Board geschriebenes Protokoll lässt sich Byte für Byte auf x86
  und in jeder Sprache mit SHA-256 prüfen.
* **Zusammenführbar**: Jede zusammenfassende Statistik ist eine Summe, sodass sich Daten aus vielen Läufen oder von vielen
  Rechnern mit `GROUP BY ... SUM()` aggregieren lassen.
* **Modell- und anbieterneutral**: Modellaufrufe werden durch normalisierte Metadaten beschrieben, die auf die Namen von
  OpenTelemetry GenAI abgebildet sind.

## 2. Aufbau des Stores

Ein *Store* ist ein Verzeichnis:

```
vrsi.json                store manifest (no secrets)
log/000001.jsonl         segment 1 (one record per line)
log/000001.ckpt          sidecar written when segment 1 is closed
log/000002.jsonl         ...
keys/                    secrets, owner-only, NEVER exported or committed
  pseudonym.key          32-byte HMAC key for pseudonyms
  000001.dek             wrapped data key of segment 1 (encrypted stores only)
  payload/<subject>.key  payload keys (payload store only)
payload/                 optional payload store, absent unless enabled
context/                 local debugging context files (§6.2 `env`); not part of the log, never exported
spool/                   Werkzeugaufrufe, die ein Harness-Hook gemeldet hat und die noch nicht im Log stehen (docs/de/adapters.md)
hook-errors.log          eine Zeile je fehlgeschlagenem Hook-Aufruf: Zeit, Ereignis, Ausnahmeklasse
.lock                    single-writer lock file
.gitignore               ignores keys/, payload/, index files, .lock
```

Die Namen der Segmentdateien bestehen aus sechs Dezimalziffern, beginnend bei `000001`, ohne Lücken. Ein neues Segment
wird geöffnet, wenn das aktuelle `segment_max_bytes` überschreitet (Standard 64 MiB), und jedes Mal, wenn ein Schreiber
startet (ein Schreiber fügt nie an ein Segment an, das er nicht selbst angelegt hat).

### 2.1 Manifest `vrsi.json`

| Schlüssel | Typ | Bedeutung |
|---|---|---|
| `format` | Zeichenkette | `"vrsi/0.1"` |
| `store` | UUIDv7-Zeichenkette | Store-ID, steht auch in jedem `seg`-Datensatz |
| `created` | Zeitstempel-Zeichenkette | Erstellungszeit (§3.4) |
| `writer` | Zeichenkette | Software, die den Store angelegt hat |
| `segment_max_bytes` | Ganzzahl | Rotationsschwelle |
| `enc` | Objekt oder `null` | Verschlüsselungskonfiguration (§8); `null`, wenn nicht verschlüsselt |
| `payload` | Objekt | `{"enabled": bool, "encrypted": bool}` |

Das Manifest ist Konfiguration, kein Beleg. Verifizierer dürfen ihm bei Integritätsentscheidungen nicht vertrauen
(MUST NOT; siehe §9).

### 2.2 Checkpoint-Begleitdatei `NNNNNN.ckpt`

JSON-Objekt, das beim Schließen eines Segments geschrieben wird: `seg`, `lines` (Zahl der Zeilen einschließlich des
Checkpoint-Datensatzes), `bytes`, `last` (SHA-256 in Hex der letzten Zeile des Segments), `next_seq` und im
Zero-Trust-Modus `mac` (§9). Ein Verifizierer muss (MUST) einen Fehler melden, wenn eine Begleitdatei existiert und ihr
`last` oder ihr `lines` nicht zum Segment passt. Er sollte (SHOULD) außerdem eine Begleitdatei melden, die kein
JSON-Objekt ist oder deren `seg`, `bytes` oder `next_seq` nicht zum Segment passt.

## 3. Zeilen und Kodierung

### 3.1 Kanonisches JSON

Jede Zeile ist ein JSON-Objekt, serialisiert mit dem **JSON Canonicalization Scheme, RFC 8785**, kodiert als UTF-8,
gefolgt von genau einem `\n` (0x0A). Es gibt kein BOM und kein `\r`. Daraus folgt:

* Objektschlüssel werden nach UTF-16-Codeeinheiten sortiert; es wird kein Leerraum ausgegeben;
* Zeichenketten maskieren nur `"`, `\` und U+0000-U+001F (Kurzformen `\b \f \n \r \t`, sonst `\u00xx` mit
  kleingeschriebenem Hex);
* Zahlen verwenden die Form von `Number.prototype.toString` aus ECMAScript (`1`, `0.1`, `1e+21`, `5e-324`; `-0` wird als
  `0` geschrieben).

Ein Verifizierer muss (MUST) jede geparste Zeile neu serialisieren und sie ablehnen, wenn die Bytes abweichen. Parser
müssen (MUST) doppelte Schlüssel ablehnen.

### 3.2 Zahlen (I-JSON, RFC 7493)

* Ganzzahlen müssen (MUST) `|n| <= 2^53 - 1` erfüllen. Größere Ganzzahlen müssen (MUST) als Dezimalzeichenketten kodiert
  werden (wie `tns`). Das schließt ganzzahlige Werte in `(2^53-1, 1e21)` ein, die RFC 8785 als bloße Ziffern ausgeben würde.
* `NaN`, `Infinity` und `-Infinity` dürfen nicht vorkommen (MUST NOT).
* Nicht-Ganzzahlen sind IEEE 754 binary64.

### 3.3 Hashes und Kennungen

| Form | Muster | Verwendung |
|---|---|---|
| Inhalts-Hash | `sha256:` + 64 Hex-Zeichen in Kleinbuchstaben | schlüsselloser SHA-256 nicht personenbezogener Inhalte: Code, Prompt-Vorlagen, Konfigurationen, Gewichte |
| Pseudonym | `hmac:` + 64 Hex-Zeichen in Kleinbuchstaben | HMAC-SHA256 mit dem `keys/pseudonym.key` des Stores; für alles, was sich auf eine Person beziehen kann |
| Ketten-Hash | 64 Hex-Zeichen in Kleinbuchstaben | SHA-256 einer rohen Zeile (`prev`, `last`) |
| Datensatz-ID | UUIDv7 (RFC 9562), Kleinbuchstaben, mit Bindestrichen | global eindeutig, zeitlich geordnet; Idempotenzschlüssel für Exporte |

Pseudonymisierte Daten sind weiterhin personenbezogene Daten (EDSA-Leitlinien 01/2025). Der Pseudonymschlüssel darf nicht
(MUST NOT) in das Protokoll, in Exporte oder in Berichte geschrieben werden. `run.pkey` trägt einen Fingerabdruck
(`sha256("vrsi-pkey-fp|" || key)`), damit Verbraucher erkennen können, ob zwei Stores eine Pseudonymdomäne teilen, ohne
den Schlüssel zu erfahren.

### 3.4 Zeit

`ts` ist UTC in der exakten Form `YYYY-MM-DDTHH:MM:SS.nnnnnnnnnZ` (Nanosekunden, immer 9 Ziffern). `tns` ist derselbe
Zeitpunkt als ganzzahlige Nanosekunden seit der Unix-Epoche, geschrieben als Dezimal-**Zeichenkette** (er überschreitet
2^53). Beide müssen (MUST) übereinstimmen.

### 3.5 Bitsets

Binäre Ergebnisse pro Element sind Bitsets. Element *i* (0-basierte Position im Elementindex) ist Bit `i mod 8`
(niederwertigstes Bit zuerst) von Byte `floor(i / 8)`. Die Bytefolge hat `ceil(n / 8)` Bytes; Füllbits jenseits von `n`
müssen (MUST) null sein. Im Austauschformat ist sie Standard-base64 mit Auffüllung (RFC 4648 §4). Beispiel: `n = 10`,
Elemente {0, 3, 8} gesetzt: Bytes `09 01`, base64 `CQE=`.

## 4. Hash-Kette und Sequenznummern

* `seq` ist ein globaler, lückenloser Zähler über den ganzen Store, beginnend bei 0. Er dient zugleich als **Snapshot**:
  „der Store zum Snapshot *s*“ bedeutet alle Datensätze mit `seq < s`. Weil das Protokoll nur anfügbar ist, ändert sich
  ein Snapshot nie.
* `prev` ist der SHA-256 (Hex) der **rohen Bytes der vorherigen Zeile** (ohne ihren Zeilenumbruch), auch über
  Segmentgrenzen hinweg. Die erste Zeile des Stores hat `prev` = 64 Nullen.
* Der Hash wird über die Zeile genau so berechnet, wie sie gespeichert ist: bei verschlüsselten Datensätzen über den
  Chiffretext-Umschlag (§8).

Ein Verifizierer muss (MUST) in der Reihenfolge der Zeilen prüfen: gültiges JSON-Objekt; kanonische Bytes; `prev` gleich
dem Hash der vorherigen Zeile; `seq` gleich dem erwarteten Zähler; Schemagültigkeit (§6); eindeutige `id`;
Segmentstruktur (§5).

## 5. Segmentstruktur

* Zeile 1 jedes Segments muss (MUST) ein `seg`-Datensatz sein, dessen `seg` der Dateinummer und dessen `store` der ID im
  Manifest entspricht.
* Ein geschlossenes Segment endet mit einem `checkpoint`-Datensatz; in diesem Segment darf kein Datensatz darauf folgen.
  `count` ist die Zahl der Zeilen im Segment vor dem Checkpoint; `last` ist der Hash der Zeile davor (gleich dem `prev`
  des Checkpoints).
* Ein Segment ohne Checkpoint ist entweder das aktive Segment (das letzte) oder wurde von einem abgestürzten Schreiber
  hinterlassen. Letzteres wird als Warnung gemeldet, nicht als Fehler, weil die Kette seinen Inhalt weiterhin belegt.
* **Abgerissenes Ende**: Ist ein Schreiber mitten in einer Zeile abgestürzt, fehlt den letzten Bytes des letzten Segments
  der Zeilenumbruch. Sie wurden nie festgeschrieben. Der nächste Schreiber schneidet sie ab und vermerkt
  `{"seg", "bytes", "sha256"}` der entfernten Bytes im Feld `torn` des neuen `seg`-Datensatzes. Vor der Reparatur meldet
  ein Verifizierer das abgerissene Ende als Fehler.

## 6. Datensätze

### 6.1 Umschlag (jeder Datensatz)

| Feld | Typ | Pflicht | Bedeutung |
|---|---|---|---|
| `v` | `"vrsi/0.1"` | ja | Formatversion |
| `t` | Zeichenkette | ja | Datensatztyp (§6.2) |
| `id` | UUIDv7 | ja | eindeutige Datensatz-ID |
| `run` | Name | ja (außer `seg`, `checkpoint`) | Lauf-ID; `[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}` |
| `seq` | Ganzzahl | ja | globale Sequenznummer (§4) |
| `ts`, `tns` | Zeichenkette | ja | Zeit (§3.4) |
| `prev` | hex64 | ja | Ketten-Hash (§4) |
| `pd` | `none` / `pseudo` / `ref` | ja | Klasse personenbezogener Daten: keine; enthält Pseudonyme; enthält Payload-Referenzen |
| `src` | `obs` / `inf` / `imp` | ja | Herkunft: live beobachtet; von einem Adapter abgeleitet; nachträglich importiert |
| `x` | Objekt | nein | Erweiterungen, Schlüssel `namespace/name` (z. B. `org.example/notes`), höchstens 32 |
| `inferred` | Liste von Feldnamen | nein | Felder dieses Datensatzes, die der Adapter abgeleitet statt beobachtet hat; jedes MUSS ein im Datensatz vorhandenes Feld sein, Umschlagfelder ausgenommen |

**Strenge.** Unbekannte Felder sind Fehler. Unbekannte Werte werden **weggelassen**, nie mit Standardwerten gefüllt
(schreiben Sie kein `tok.cache_r` statt `0`, wenn ein Anbieter es nicht meldet). Datensätze sind unveränderlich;
Korrekturen sind neue Datensätze.

Regeln für `pd`: Ein Datensatz, der irgendeinen `hmac:`-Wert enthält, muss (MUST) `pd` = `pseudo` (oder `ref`) haben; ein
Datensatz, der eine Payload-Referenz enthält, muss (MUST) `pd` = `ref` haben.

### 6.2 Datensatztypen

#### `seg` — Segmentkopf (vom Store geschrieben)
| Feld | Typ | Pfl. | Bedeutung |
|---|---|---|---|
| `seg` | Ganzzahl ≥ 1 | ja | Segmentnummer |
| `store` | UUIDv7 | ja | Store-ID |
| `writer` | Zeichenkette ≤128 | ja | schreibende Software und Laufzeitumgebung |
| `enc` | `{alg, kid, dek}` | nein | in verschlüsselten Stores vorhanden: Algorithmus, Schlüssel-ID, SHA-256 der Datei mit dem eingewickelten Schlüssel |
| `anchored` | Boolescher Wert | nein | Zero Trust: der Checkpoint dieses Segments trägt einen Anker-MAC |
| `torn` | `{seg, bytes, sha256}` | nein | nicht festgeschriebene Bytes, die aus dem vorherigen Segment entfernt wurden |

#### `run` — Laufdeklaration
| Feld | Typ | Pfl. | Bedeutung |
|---|---|---|---|
| `mode` | `observe` / `reuse` | ja | observe = vRSI gibt nie etwas an die Schleife zurück; reuse = reine Pull-Abfragen eingeschaltet |
| `name` | Zeichenkette ≤256 | nein | lesbare Bezeichnung |
| `framework` | `{name, version}` | nein | das beobachtete RSI-System |
| `reuse` | Liste von Funktionen | nein | eingeschaltete Wiederverwendungsfunktionen (§7); muss (MUST) im Modus observe leer sein |
| `metrics` | Liste von `{name, lower_is_better, score_type, min?, max?, exact?}` | nein | Metrikdeklarationen; `score_type` ∈ binary, continuous, levels. `exact: true` erklärt, dass der Wert deterministisch ist und die dev-Aufgaben das vollständige Ziel sind, keine Stichprobe (zum Beispiel eine einzelne Optimierungsinstanz); ein positiver dev-Gewinn ergibt dann E2 ohne Signifikanztest, und E2 ist die höchste Stufe |
| `holdout_budget` | Ganzzahl | nein | Zahl der erlaubten gezählten Holdout-Nutzungen (§7.3) |
| `budget` | Objekt | nein | was die Schleife zu Beginn bekam: beliebige von `usd`, `tokens`, `evals`, `secs`, `iterations` (mindestens eines); siehe `run_end` |
| `retention_days` | Ganzzahl | nein | Aufbewahrungsfrist für Payloads |
| `seed` | Ganzzahl | nein | Seed des Laufs |
| `config` | Inhalts-Hash | nein | Hash der Laufkonfiguration |
| `pkey` | Inhalts-Hash | nein | Fingerabdruck des Pseudonymschlüssels (§3.3) |
| `labels` | Abbildung Name→Zeichenkette ≤256 | nein | freie Labels (schreiben Sie hier keine personenbezogenen Daten hinein) |
| `latents` | Liste von `{space, dtype, shape, encoder, layer?, pooling?}` | nein | Deklarationen latenter Räume (§6.3) |

#### `item_index` — geordnete Elementliste eines Splits
| Feld | Typ | Pfl. | Bedeutung |
|---|---|---|---|
| `split` | `[a-z][a-z0-9_-]{0,31}` | ja | für `search`, `dev` und `holdout` sind Leckage-Regeln definiert (§7.2); andere sind erlaubt |
| `ver` | Ganzzahl ≥ 1 | ja | Version innerhalb von (run, split) |
| `n` | Ganzzahl | ja | Zahl der Elemente; muss (MUST) gleich `len(items)` sein |
| `items` | Liste | ja | Element-IDs: standardmäßig Pseudonyme, oder öffentliche IDs, wenn `pd` = `none` |
| `hash` | Inhalts-Hash | ja | SHA-256 des kanonischen JSON von `items` |

Bit *i* jedes Ergebnisses, das auf diesen Index verweist, ist das Element `items[i]`.

#### `artifact` — Kandidat
| Feld | Typ | Pfl. | Bedeutung |
|---|---|---|---|
| `hash` | Inhalts-Hash oder Pseudonym | ja | Inhaltsadresse des Kandidaten; der Inhalt selbst wird nie gespeichert |
| `kind` | prompt, memory, skill, config, code, weights, adapter, workflow, data, other | ja | |
| `parents` | Liste von IDs (≤64) | ja | Abstammungskanten; darf `hash` nicht enthalten (MUST NOT) |
| `op` | Name | nein | Operator, der ihn erzeugt hat (mutation, crossover, reflect, ...) |
| `gen` | Ganzzahl | nein | Generation |
| `ctx` | Inhalts-Hash | nein | Hash des Kontexts des Vorschlagenden |
| `label` | Zeichenkette ≤200 | nein | lesbare Bezeichnung |
| `size` | Ganzzahl | nein | Inhaltsgröße in Bytes |
| `train` | UUIDv7 | nein | ID des `train`-Eintrags des Trainings, das dieses Artefakt erzeugt hat |
| `shown` | Liste von IDs (≤64) | nein | andere aufgezeichnete Artefakte, die dem Vorschlagenden gezeigt wurden, als er dieses erzeugte, **außer seinen Eltern**: Inspirationen, Beispiele aus einem Archiv oder einer Liste der besten Kandidaten. DARF WEDER `hash` NOCH eine ID aus `parents` enthalten; IDs sind eindeutig. Fehlt = der Schreiber sagt es nicht |

#### `eval` — eine Bewertung eines Artefakts auf einem Elementindex
| Feld | Typ | Pfl. | Bedeutung |
|---|---|---|---|
| `artifact` | ID | ja | bewertetes Artefakt |
| `evaluator` | Zeichenkette ≤256 | ja | Evaluator-ID (ein Inhalts-Hash wird empfohlen); Leser warnen, wenn zwei gepaarte Auswertungen verschiedene nennen ([debugging.md](debugging.md) Abschnitt 12) |
| `split`, `index` | Split, UUIDv7 | ja | Split-Name und die `id` des `item_index`-Datensatzes |
| `metric` | Name | ja | |
| `n` | Ganzzahl | ja | gleich dem `n` des Index |
| `k` | Ganzzahl ≥ 1 | ja | Stichproben pro Element |
| `bits` / `counts` / `scores` | | genau eines, außer bei Fehlschlag | Ergebnisse pro Element: Bitset (erfordert `k` = 1); Erfolgszahlen 0..k; Zahlen. Fehlen, wenn die Auswertung fehlschlug |
| `mask` | Bitset | nein | tatsächlich bewertete Elemente; fehlt = alle |
| `seed` | Ganzzahl | nein | Seed des Replikats (Evidenzstufe E3 braucht ≥2 verschiedene Seeds) |
| `mean` | Zahl | ja, außer bei Fehlschlag | Mittelwert über die bewerteten Elemente (Zählwerte: Erfolge / (k · Elemente)). Fehlt, wenn die Auswertung fehlschlug |
| `cost` | `{usd, secs, tok_in, tok_out}` | nein | |
| `outcome` | `ok` / `error` / `timeout` / `invalid` / `infra` | nein | wie die Auswertung endete; fehlt = `ok`. Jeder andere Wert heißt, dass der Kandidat **keinen Wert** bekam |
| `error` | Klassenname ≤128 | nein | Klasse oder Art des Fehlers, der eine fehlgeschlagene Auswertung beendete (`ZeroDivisionError`, `TimeoutError`); nie die Meldung. Nur mit einem `outcome` außer `ok` |
| `attempt` | int ≥ 1 | nein | welchen Versuch an diesen Aufgaben diese Auswertung aufzeichnet; 1 = der erste. Fehlt = der Schreiber sagt es nicht |
| `after` | UUIDv7 | nein | `id` des `eval`-Datensatzes des Versuchs, auf den dieser folgt; nur mit `attempt` ≥ 2 |
| `feedback` | `{kind, items?, hints?}` | nein | was dem ausgewerteten System über den vorigen Versuch gezeigt wurde, bevor es es erneut versuchte; nur mit `attempt` ≥ 2 |

**Versuche und Rückmeldung.** Eine Schleife, die das System eine Aufgabe beantworten lässt, ihm etwas zeigt und es
erneut antworten lässt, schreibt einen `eval` pro Versuch: dasselbe `artifact` und derselbe Aufgabenindex, `attempt` 1,
2, ..., wobei jeder spätere den vorigen in `after` nennt. `feedback.kind` ist einer von `none` (erneut gefragt, nichts
gezeigt), `verdict` (nur mitgeteilt, ob es richtig war), `error` (eine Fehlermeldung oder die Ausgabe des Prüfers),
`hint` (ein Hinweis), `reference` (die Referenzantwort), `critique` (eine Beurteilung durch ein Modell oder einen
Menschen), `other`. `feedback.items` ist ein Bitset der Aufgaben, denen etwas gezeigt wurde; fehlt es, sagt der
Schreiber nicht, welchen. `feedback.hints` nennt für genau diese Aufgaben in Indexreihenfolge den Inhalts-Hash (oder
das Pseudonym, dann `pd` = `pseudo`) dessen, was jeder gezeigt wurde. Der Text eines Hinweises wird nie gespeichert.
Diese Felder sind Fakten, die die Schleife meldet; vRSI leitet nichts aus ihnen ab und vergleicht Versuche nur anhand
der aufgezeichneten Ergebnisse.

**Vor einem Wert fehlgeschlagen.** Ein Kandidat, dessen Auswertung ohne Ergebnis endete, wird als `eval` mit einem
`outcome` außer `ok` aufgezeichnet: `error` (er löste einen Fehler aus oder endete mit einem Fehler), `timeout` (ihm
ging die Zeit aus), `invalid` (eine Prüfung wies ihn ab, bevor er bewertet wurde, zum Beispiel ließ er sich nicht
kompilieren oder ein Wächter verwarf ihn) oder `infra` (die Maschine oder ein Dienst versagte, nicht der Kandidat).
Ein solcher Eintrag hat kein `bits`, `counts`, `scores`, `mask` oder `mean`: Ein Wert, den das Framework nur als
Platzhalter für „kein Ergebnis“ schrieb (zum Beispiel 0.0), wird nicht als Wert aufgezeichnet. `error` nennt Klasse
oder Art des Fehlers; die Meldung wird nie gespeichert, weil sie personenbezogene Daten oder den Inhalt des Kandidaten
enthalten kann. Leser halten fehlgeschlagene Auswertungen von bewerteten getrennt: Sie zählen sie (wie viele
Kandidaten fehlschlugen und wie) und lassen sie aus jedem Mittelwert, Vergleich und jeder Statistik heraus. Ein
Fehlschlag einzelner Elemente in einer Auswertung, die Ergebnisse geliefert hat, bleibt in den Ergebnissen, wie der
Evaluator ihn bewertet hat. Ein Vorschlag, der gar keinen Kandidaten hervorbrachte, hat kein `artifact` zum Auswerten
und ist kein `eval`; er zählt in `family_size` (§ `decision`).

#### `stats` — zusammenführbare gepaarte Statistiken, `d_i = cand_i − base_i`
`base`, `cand`, `split`, `metric`, `index`, `n`, `sum_d` (Σd), `sum_d2` (Σd²), `n10` (Basis richtig, Kandidat falsch),
`n01` (Kandidat richtig, Basis falsch), optional `log_e` (Logarithmus des E-Werts), `e_n`, `evals` (IDs der verwendeten Basis-Auswertung und Kandidaten-Auswertung, in dieser Reihenfolge; ältere Protokolle nennen nur die Kandidaten-Auswertung). Bei Metriken, bei denen kleiner besser ist, wird das Vorzeichen der Differenz umgekehrt,
sodass positiv immer „Kandidat besser“ bedeutet. `base` muss (MUST) von `cand` verschieden sein; `n10 + n01 ≤ n`. Alle
Felder außer `log_e` werden beim Zusammenführen komponentenweise addiert.
Ein `stats`-Datensatz, auf den eine `decision` verweist, beschreibt einen einzigen gepaarten Vergleich auf dem einen
`index`, den er nennt; für die Evidenzstufe E3 zusammengeführte Replikate werden nicht hineingeschrieben.

#### `decision`
`artifact`, `verdict` (accept / reject / hold), `by` (rsi / human / gate), optional `base`, `gate`, `evidence` (E0–E4),
`stats` (ID des `stats`-Datensatzes), `reason` (≤500 Zeichen; keine personenbezogenen Daten), `holdout_left`, `family`,
`family_size`, `p_adj`. vRSI zeichnet die Entscheidung der Schleife auf; es trifft sie nicht.

`evidence` ist **die Interpretation von vRSI** der aufgezeichneten Fakten, kein aufgezeichnetes Faktum. Standardmäßig fehlt das
Feld: Ein Schreiber DARF es NICHT (MUST NOT) schreiben, sofern die Interpretation nicht ausdrücklich aktiviert wurde
(`Recorder(interpret=True)`). Leser DÜRFEN es NICHT (MUST NOT) voraussetzen und MÜSSEN (MUST) es als Interpretation getrennt von
den Fakten (`verdict`, `stats`, `p_adj`, die `eval`-Datensätze) darstellen. Ein Leser kann auf Anfrage eine Stufe aus den Fakten
berechnen; er verwendet dann sein eigenes `alpha` (Standard 0.05), das von dem einer gespeicherten Stufe abweichen kann.

**Mehrere Kandidaten pro Schritt.** Testet eine Schleife in einem Schritt (eine Runde des Vorschlagenden, ein Batch)
mehrere Kandidaten gegen dieselbe Basis, teilen sich die Entscheidungen dieses Schritts einen `family`-Namen.
`family_size` (≥ 1) ist die Zahl der Hypothesen im Schritt, **einschließlich der Vorschläge, die keinen Kandidaten
hervorgebracht haben** (sie zählen als p = 1), sodass die Korrektur allein aus dem Protokoll neu berechnet werden kann.
`p_adj` ist der nach Benjamini–Hochberg innerhalb der Familie adjustierte einseitige dev-p-Wert von `artifact`. Ist
`p_adj` vorhanden, verlangt die Evidenzstufe E2 `p_adj ≤ alpha` (das eigene Niveau der Schleife, z. B. ihr BH-`q`) statt
des `p < alpha` eines Einzeltests; ohne Familie ist E2 ein Einzeltest und überschätzt die Evidenz, wenn viele Kandidaten
ausprobiert werden.

**Auswahl über einen ganzen Lauf.** Wenn die Schleife am Ende ihren besten Kandidaten auf dem dev-Split auswählt, wird
diese Wahl als eine weitere Entscheidung aufgezeichnet (bester Kandidat gegen das Startartefakt), deren `family` jeden
Kandidaten enthält, der auf diesem Split bewertet wurde. E2 für die endgültige Wahl verwendet dann den für die Auswahl
korrigierten p-Wert.

**Widerlegte Gewinne.** E1 verlangt einen positiven gepaarten Gewinn auf einem Split, der kein Holdout ist. Wenn mehrere
solche Splits einen Paarvergleich haben, entscheidet der mit den meisten Aufgaben (bei Gleichstand dev). Ein Gewinn auf
einem kleineren Split (zum Beispiel einem Minibatch mit 3 Aufgaben), den der größere Split nicht bestätigt, bleibt bei
E0, und das Evidenzergebnis trägt `contradicted: true`.

#### `model_call` — Metadaten eines LLM-Aufrufs
| Feld | OTel-GenAI-Attribut | Bedeutung |
|---|---|---|
| `provider` | `gen_ai.provider.name` | normalisiert: openai, anthropic, gcp.gemini, deepseek, mistral_ai, local, ... |
| `model` / `model_resp` | `gen_ai.request.model` / `gen_ai.response.model` | angefragtes und tatsächliches Modell |
| `tok.in` | `gen_ai.usage.input_tokens` | **einschließlich** der gecachten Eingabe (`input_tokens` von Anthropic + Cache-Lesen + Cache-Schreiben) |
| `tok.out` | `gen_ai.usage.output_tokens` | |
| `tok.cache_r` / `tok.cache_w` | `gen_ai.usage.cache_read.input_tokens` / `cache_creation.input_tokens` | |
| `tok.reason` | `gen_ai.usage.reasoning.output_tokens` | |
| `params` | Attribute der Anfrage | temperature, top_p, top_k, max_tokens, seed, reasoning_effort |
| `finish`, `latency_ms` | Attribute der Antwort | |
| `msgs_ref` | (Nachrichten) | nur Payload-Referenz; der Nachrichtentext steht nie im Protokoll |
| `engine`, `weights_hash`, `role`, `artifact`, `cost` | — | Inferenz-Engine, Hash der lokalen Gewichte, Vorschlagender/Evaluator/Richter, zugehöriges Artefakt |

#### `train` — Beginn eines Trainings (vollständiges Fine-Tuning, LoRA, QLoRA ...)
Jedes Feld ist optional: Ein fehlendes Feld wurde nicht beobachtet. vRSI speichert kein Methoden-Etikett. Ein `peft`-Objekt besagt, dass ein Adapter trainiert wurde; `peft.type` `LORA` zusammen mit einem `quant`-Objekt ist das, was üblicherweise QLoRA genannt wird.

| Feld | Typ | Bedeutung |
|---|---|---|
| `base` | id | Artefakt-ID der Ausgangsgewichte |
| `base_model` | string ≤256 | Name des Basismodells, wie ihn das Trainingswerkzeug angab; von einem lokalen Pfad nur die letzte Komponente |
| `base_rev` | string ≤128 | Revision des Basismodells |
| `trainer` | {name, version} | Trainingsbibliothek |
| `peft` | object | Adapter-Einstellungen: `type` (Pflicht, z. B. `LORA`), `r`, `alpha`, `dropout`, `targets` (Zielmodule), `bias`, `task`, `dora`, `rslora`, `save` (modules_to_save), `config` (SHA-256 von `adapter_config.json`) |
| `quant` | object | Quantisierung des Basismodells beim Training: `bits` (Pflicht), `type` (z. B. `nf4`), `double`, `compute`, `lib` |
| `hp` | object | Hyperparameter: `lr`, `epochs`, `max_steps`, `batch`, `grad_accum`, `weight_decay`, `warmup`, `optimizer`, `scheduler`, `max_grad_norm`, `precision`, `seed` |
| `data` | object | Trainingsdaten: `n` (Anzahl Beispiele), `fingerprint`, `artifact` (ID eines aufgezeichneten `data`-Artefakts); niemals die Beispiele |
| `params` | object | Parameterzahlen: `total`, `trainable` |
| `steps` | int | geplante Optimierungsschritte |
| `device` | string ≤64 | Gerät, auf dem das Modell lag |
| `label` | string ≤200 | Bezeichnung für Menschen |

#### `train_log` — Werte, die ein Training bei einem Schritt protokolliert hat
| Feld | Typ | Bedeutung |
|---|---|---|
| `train` | UUIDv7 | ID des `train`-Eintrags |
| `step` | int | Optimierungsschritt |
| `epoch` | number | Epoche (auch gebrochen) |
| `metrics` | {name: number} | protokollierte Werte nach Namen (`loss`, `learning_rate`, `grad_norm`, `eval_loss`, ...) |
| `nonfinite` | list of names | Namen protokollierter Werte, die NaN oder unendlich waren; JSON kann eine solche Zahl nicht aufnehmen, daher bleibt der Name |

#### `train_end` — ein Training hat sein Ende gemeldet
Ein `train`-Eintrag ohne `train_end`-Eintrag hat sein Ende nicht gemeldet: abgestürzt, abgebrochen oder noch laufend.

| Feld | Typ | Bedeutung |
|---|---|---|
| `train` | UUIDv7 | ID des `train`-Eintrags |
| `outcome` | enum | `ok` oder `error` |
| `steps` | int | ausgeführte Optimierungsschritte |
| `epoch` | number | Epoche (auch gebrochen) |
| `secs` | number | Sekunden Laufzeit |
| `error` | string ≤128 | Name der Ausnahmeklasse, wenn `outcome` `error` ist; niemals die Meldung |

#### `tool_call` — ein Werkzeugaufruf eines Agenten-Harness
Argumente und Ergebnisse werden nie gespeichert. `args`, `result`, `session`, `call` und `parent` sind HMAC-Pseudonyme (§3.3); ist eines davon vorhanden, ist `pd` `pseudo`. Gleiche `args`-Werte bedeuten gleiche Eingaben.

**Aus Code ausgeführte Aufrufe (programmatischer Werkzeugaufruf).** Ein Modell kann ein Programm schreiben, das Werkzeuge aufruft, zum Beispiel beim programmatischen Werkzeugaufruf der Claude-API, wo jeder `tool_use`-Block eines solchen Aufrufs den Codelauf in `caller.tool_id` nennt. Das Programm bekommt die Ergebnisse; nur seine eigene Ausgabe geht in den Kontext des Modells. `via` `code` markiert einen solchen Aufruf, und `parent` enthält den schlüsselgebundenen Hash der ID des Codelaufs, sodass `parent` gleich dem `call` des eigenen Eintrags des Codelaufs ist, wenn das Harness diesen Lauf mit seiner ID aufzeichnet. Ohne `via` sagt das Protokoll nicht, wie der Aufruf zustande kam.

| Feld | Typ | Bedeutung |
|---|---|---|
| `harness` | name | Name des Harness, z. B. `claude-code` |
| `tool` | string ≤256 | Werkzeugname, wie ihn das Harness nennt |
| `server` | string ≤128 | MCP-Server, der das Werkzeug bereitstellt |
| `agent` | string ≤128 | Typ des Agenten oder Subagenten, der den Aufruf machte |
| `outcome` | enum | `ok` (lief und kehrte zurück), `error` (lief und schlug fehl), `denied` (vor der Ausführung abgelehnt) |
| `interrupt` | bool | der Fehlschlag war ein Abbruch, kein vom Werkzeug gemeldeter Fehler |
| `session` | pseudonym | Pseudonym der Sitzungs-ID des Harness |
| `call` | pseudonym | Pseudonym der Aufruf-ID des Harness |
| `args`, `args_size` | pseudonym, int | Pseudonym und Bytegröße der serialisierten Argumente |
| `result`, `result_size` | pseudonym, int | Pseudonym und Bytegröße des serialisierten Ergebnisses |
| `latency_ms` | number | Dauer, wie das Harness sie gemessen hat |
| `artifact` | id | Kandidat, den der Agent ausführte, falls bekannt |
| `via` | Enum | `direct` (das Modell verlangte den Aufruf) oder `code` (ein Programm, das das Modell schrieb, führte den Aufruf aus; sein Ergebnis ging an dieses Programm, nicht in den Kontext des Modells) |
| `parent` | Pseudonym | Pseudonym der ID, unter der das Harness den Codelauf führt, der den Aufruf ausführte; nur mit `via` `code` |
| `at` | string (ns) | Unix-Zeit in ns, zu der das Harness den Aufruf meldete, wenn der Eintrag später geschrieben wurde (Hook-Spool) |

#### `run_end` — die Schleife meldete, wie der Lauf endete
Ein Lauf ohne `run_end`-Eintrag hat sein Ende nicht gemeldet: Er stürzte ab, wurde beendet, läuft noch oder sein Framework sagt es nicht. Der Eintrag wird nur geschrieben, wenn die Schleife sagt, dass der Lauf endete (`Recorder.end(...)` oder ein Adapter, der das Ende-Ereignis des Frameworks sieht), nie weil ein Recorder geschlossen wurde. Ein Lauf, der fortgesetzt wird und erneut endet, schreibt einen weiteren `run_end`; der letzte zählt.

| Feld | Typ | Bedeutung |
|---|---|---|
| `outcome` | Enum | `done` (die eigene Abbruchregel der Schleife), `budget` (die Schleife sagt, ein Budget sei aufgebraucht), `stopped` (von außen angehalten) oder `error` |
| `error` | string ≤128 | Klassenname der Ausnahme, wenn `outcome` `error` ist; nie die Meldung |
| `best` | Artefakt-ID | das Artefakt, das die Schleife am Ende gewählt hat, wenn sie eines nennt |
| `used` | Objekt | was der Lauf verbraucht hat, in den Einheiten von `run.budget`: `usd`, `tokens`, `evals`, `secs`, `iterations` (mindestens eines) |
| `budget` | Objekt | ein Budget, das die Schleife erst an ihrem Ende nennt, gleiche Einheiten; eines, das zu Beginn bekannt ist, gehört in `run.budget` |

vRSI beurteilt nicht, ob ein Budget eingehalten wurde: Die Übersicht zeigt den verbrauchten Anteil neben dem Ergebnis, das die Schleife gemeldet hat.

#### `latent` — Verweis auf einen Vektor oder Tensor
`hash` (SHA-256 der Bytes), `space` (Hash, der Encoder-Gewichte, Schicht, Pooling, Normalisierung, Dimension und
Tokenizer identifiziert), `dtype` (f16, bf16, f32, f64, i8, u8), `shape`, optional `store` (Payload-Referenz), `artifact`,
`item`. Aus personenbezogenen Daten berechnete Vektoren sind personenbezogene Daten (die Invertierung von Embeddings ist
praktisch machbar), daher liegen die Bytes nur im Payload-Speicher. Vektoren mit unterschiedlichen `space`-Werten dürfen
nicht verglichen werden (MUST NOT).

#### `read` — eine Wiederverwendungsabfrage (§7)
`query`, `snapshot` (seq), `outcome` (ok, timeout, error, denied, budget_exhausted), `latency_ms`, optional `split`,
`result` (SHA-256 der kanonischen Antwort, nur bei ok), `budget_left`.

#### `env` — wo und womit ein Teil des Protokolls geschrieben wurde
Ein Datensatz bei jedem Öffnen des Stores durch einen Recorder (eine *Sitzung*). Alle Felder außer `level` sind
optional und entfallen, wenn sie nicht gelesen werden können.

| Feld | Typ | Bedeutung |
|---|---|---|
| `level` | `basic` / `host` | `host`: Für diese Sitzung existiert eine lokale Kontextdatei |
| `host` | Pseudonym | schlüsselbasiertes Pseudonym des Hostnamens: unterscheidet „dieselbe Maschine“ von „einer anderen Maschine“ |
| `os` | `{system, release, machine}` | Betriebssystem und CPU-Architektur |
| `py` | `{impl, version}` | Python-Implementierung und -Version |
| `vrsi` | Zeichenkette | vRSI-Version |
| `cpus`, `pid` | Ganzzahl | CPU-Anzahl, Prozess-ID |
| `pkgs` | Abbildung Name→Version | Versionen bekannter ML-Pakete, die der Prozess bereits importiert hatte |
| `git` | hexadezimal | im Arbeitsverzeichnis ausgecheckter Commit |
| `detail` | Pseudonym | schlüsselbasierter Hash (HMAC-SHA256 mit dem Pseudonymschlüssel) der lokalen Kontextdatei |

**Lokale Kontextdatei.** Hostname, Benutzername, Arbeitsverzeichnis, Store-Pfad, Skriptpfad, Interpreterpfad,
Befehlszeile (wahrscheinliche Geheimnisse durch `***` ersetzt) und eine Positivliste von Umgebungsvariablen werden in
`context/<Hex von detail>.json` im Store-Verzeichnis geschrieben, niemals ins Protokoll. Die Datei ist nicht von der
Hash-Kette erfasst, DARF NICHT exportiert werden und DARF jederzeit gelöscht werden; das Löschen wird als
`erase`-Datensatz mit `target` = `context` und `ref` = dem Wert von `detail` aufgezeichnet. Ein Leser DARF eine
Kontextdatei, deren schlüsselbasierter Hash von `detail` abweicht, NICHT anzeigen. Schreiber DÜRFEN für einen
verschlüsselten Store KEINE Kontextdatei anlegen. Ein Datensatz mit `host` oder `detail` MUSS `pd` = `pseudo` haben.
Die Erfassung ist passiv: kein Unterprozess, kein Netzwerk, keine DNS-Abfrage.

#### `adapter` — was ein Adapter beobachten kann
Ein Record je Adapter und Lauf, geschrieben beim Start des Adapters. Er ist die eigene Angabe des Adapters über seine Reichweite, keine Messung. Ein Leser unterscheidet damit einen Teil der Schleife, den der Adapter nicht sehen kann, von einem Teil, den er sehen kann, für den aber kein Record existiert. Ein Lauf ohne `adapter`-Record macht keine Angabe.

| Feld | Typ | Bedeutung |
|---|---|---|
| `name` | Name | Bezeichner des Adapters |
| `version` | Zeichenkette, optional | Version des Adapters |
| `via` | `callback` / `files` / `protocol` / `api` | wo der Adapter an die Schleife andockt |
| `observes` | Liste | Recordtypen, die der Adapter meldet, aus `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` |
| `roles` | Liste, optional | für `model_call`: die Rollen, deren Aufrufe der Adapter meldet. Fehlt es: jede Rolle |

#### `template` — mit welcher Vorlage ein Lauf eingerichtet wurde
Wird geschrieben, wenn ein Lauf nach einer Vorlage eingerichtet wird ([Vorlagen](templates.md)). Er sagt, welche Beschreibung der Schleife gewählt wurde, nicht etwas, das die Schleife getan hat. Dieselbe Vorlage mit demselben Hash wird je Lauf einmal geschrieben; ein Lauf, der mit geänderter Vorlage erneut eingerichtet wird, erhält einen weiteren Record, und der neueste gilt. Ein Lauf ohne `template`-Record wurde nicht nach einer Vorlage eingerichtet.

| Feld | Typ | Bedeutung |
|---|---|---|
| `template` | Vorlagenkennung | Kennung der Vorlage: Kleinbuchstaben, Ziffern, `_` oder `-`, mit einem Buchstaben beginnend, höchstens 64 Zeichen |
| `hash` | 64 Hex-Ziffern | SHA-256 des Inhalts der Vorlage, wie `vrsi template show` ihn ausgibt. Die Vorlagendatei selbst steht nicht im Log |

#### `erase` — Löschereignis
`target` (payload, subject, segment_key, context), `ref` (Payload-Referenz, Pseudonym der betroffenen Person oder `segment:NNNNNN`),
`reason` (retention, request, other), `key_destroyed`.

#### `checkpoint` — Segmentabschluss (vom Store geschrieben)
`count`, `last`, optional `mac` (Zero-Trust-Anker, §9).

### 6.3 Semantische Regeln, die sich in JSON Schema nicht ausdrücken lassen

1. `item_index.n == len(items)`; `eval.n` ist gleich dem `n` des referenzierten Index; die Bitset-Längen passen zu `n`.
2. `eval` hat genau eines von `bits`, `counts`, `scores`; `bits` erfordert `k == 1`; jeder Zählwert ≤ `k`.
3. Ein `eval` enthält genau eines von `bits`, `counts`, `scores` und ein `mean`, außer sein `outcome` ist nicht `ok`; dann enthält es keines davon und kein `mask`; `error` nur mit einem solchen Ergebnis. `stats.n10 + stats.n01 ≤ stats.n`; `base ≠ cand`; `decision.base ≠ decision.artifact`; ein Artefakt ist nicht sein eigener Elternteil; `artifact.shown` enthält eindeutige IDs, weder `hash` noch einen Elternteil, und `pd` ist `pseudo`, wenn eine davon ein Pseudonym ist.
4. Konsistenz von `pd` (§6.1); `run.reuse` leer im Modus observe; `ts` und `tns` stimmen überein.
5. `train_log` hat `metrics` oder `nonfinite`, und kein Name steht in beiden; `train_end.error` nur mit `outcome` `error`; `train.params.trainable ≤ total`; `run_end.error` nur mit `outcome` `error`, und `pd` ist `pseudo`, wenn `run_end.best` ein Pseudonym ist; ein `tool_call` mit `session`, `call`, `args`, `result` oder `parent` hat `pd` `pseudo`, und `parent` erscheint nur mit `via` `code`.
6. `adapter.observes` und `adapter.roles` enthalten keinen Wert doppelt; `roles` nur, wenn `observes` `model_call` aufführt.
7. `eval.after` und `eval.feedback` nur mit `attempt` ≥ 2; `after` ist nicht die eigene `id` des Datensatzes;
   `feedback.items` hat die Länge `n`; `feedback.hints` braucht `feedback.items` und hat einen Eintrag pro darin
   gesetzter Aufgabe.

## 7. Semantik der Wiederverwendung

### 7.1 Garantien

Der Wiederverwendungsmodus wird pro Lauf und pro Funktion eingeschaltet. vRSI beantwortet nur **Pull**-Abfragen, die die
RSI-Schleife stellt; es ruft die Schleife nie auf, schiebt ihr nichts zu und verändert sie nicht. Jede Abfrage liest einen
unveränderlichen Snapshot und wird als `read`-Datensatz mit dem Snapshot und einem Hash der Antwort protokolliert, sodass
sich jede Antwort nachvollziehen lässt. Bei Zeitüberschreitung oder Fehler lautet die Antwort „kein Rat“, und die Schleife
fährt mit ihrem eigenen Standardverhalten fort.

Funktionen: `eval_cache`, `parent_select`, `contrast`, `regression_guard`, `holdout_gate`, `advise`.

### 7.2 Leckage-Regeln je Split

| Split | was eine Abfrage zurückgeben darf |
|---|---|
| `search` | Details pro Element einschließlich der Element-IDs |
| `dev` | nur Positionen und Korrektheit (keine Element-IDs) |
| `holdout` | nur `{"pass": bool}` von `holdout_gate`, was Budget verbraucht |
| andere | werden wie `dev` behandelt |

### 7.3 Zählung der Holdout-Nutzung

`run.holdout_budget` begrenzt die adaptive Nutzung des Holdout-Splits. Jedes beantwortete `holdout_gate` verbraucht eine
Einheit (`read`-Datensätze mit `query = holdout_gate` und `outcome = ok`). Ist das Budget verbraucht, liefern Abfragen
`budget_exhausted`, und die Evidenzstufe E4 ist für spätere Kandidaten nicht mehr erreichbar.

## 8. Verschlüsselung ruhender Daten (optional, standardmäßig aus)

* Verschlüsselte Datensätze werden als Umschlag `{"v","t":"enc","seq","prev","kid","ct"}` geschrieben; `seg` und
  `checkpoint` bleiben im Klartext (sie enthalten keine personenbezogenen Daten). `ct` ist das base64 von
  AEAD(Klartext = kanonischer innerer Datensatz).
* Algorithmen: AES-256-GCM (Standard) oder ChaCha20-Poly1305. Kein RSA.
* Nonce: 4-Byte-Segmentnummer in Big-Endian || 8-Byte-`seq` in Big-Endian. Jedes Segment hat einen frischen
  256-Bit-Datenschlüssel, sodass eine Nonce nie unter demselben Schlüssel wiederverwendet wird.
* Zugehörige Daten: kanonisches JSON des Umschlags ohne `ct` (bindet Version, seq, prev und Schlüssel-ID).
* Schlüsselhierarchie: Passphrase → KEK über Argon2id (t=3, p=4, m=64 MiB; zweite empfohlene Option aus RFC 9106) oder
  scrypt (N=2^17, r=8, p=1), wo Argon2id nicht verfügbar ist, oder eine rohe 32-Byte-Schlüsseldatei. Die Datenschlüssel
  pro Segment werden mit dem KEK eingewickelt (AES-256-GCM, AAD `vrsi-dek|store|seg|alg`) und liegen in
  `keys/NNNNNN.dek`, außerhalb der Kette; `seg.enc.dek` enthält den Hash der Datei.
* `seq` und `prev` des inneren Datensatzes müssen (MUST) denen des Umschlags entsprechen.
* Das Löschen einer `.dek`-Datei vernichtet ihr Segment kryptografisch: Die Kette lässt sich weiterhin prüfen, der Inhalt
  ist unlesbar.
* Die Verschlüsselung verbirgt den Inhalt, nicht die Zahl der Datensätze, ihre Größen oder die Zeitpunkte.

## 9. Zero-Trust-Verankerung (optional, standardmäßig aus)

Eine schlüssellose Hash-Kette belegt die innere Konsistenz, aber ein Angreifer, der das ganze Verzeichnis umschreiben kann,
kann sie neu berechnen. Im strikten Zero-Trust-Modus ist der `checkpoint.mac` jedes geschlossenen Segments
`HMAC-SHA256(anchor_key, "vrsi-anchor|" || store_id || "|" || seg || "|" || last)` (Hex), und die Begleitdatei trägt
denselben MAC über den letzten Kopf. Der Ankerschlüssel muss (MUST) außerhalb des Stores liegen (Standard
`~/.config/vrsi/anchor.key`). Ein Verifizierer mit dem Schlüssel muss (MUST) eine Abweichung als Fehler melden; ein
strikter Verifizierer muss (MUST) ein geschlossenes Segment ohne MAC als Fehler melden. Das aktive (noch nicht
geschlossene) Segment ist bis zu seinem Schließen nur durch die Kette geschützt.

## 10. Exporte

| Format | Aufbau | Hinweise |
|---|---|---|
| JSONL | `records-<since>-<until>.jsonl` | kanonische Datensätze, entschlüsselt |
| CSV | `<type>-<since>-<until>.csv` + `schema.{mysql,postgres,sqlite,hive}.sql` | eine Tabelle pro Typ; verschachtelte Objekte abgeflacht zu `parent_child`; Listen als JSON-Text |
| SQLite | `vrsi.sqlite` | inkrementell; `vrsi_meta.until` hält den Fortschritt fest |
| Parquet | `<type>/run=<run>/date=<YYYY-MM-DD>/part-<since>-<until>.parquet` | Hive-Partitionierung für Spark/Hive/Trino; braucht `vrsi[parquet]` |
| Grafana | `grafana-dashboard.json` | für die SQLite-Datenquelle von Grafana; vRSI startet oder kontaktiert Grafana nie |

Jeder Export schreibt `_manifest.json` mit dem Snapshot-Bereich. Ein erneuter Import ist über `id` idempotent. Schlüssel
und Payloads werden nie exportiert. Der Export eines verschlüsselten Stores erfordert ein ausdrückliches
`--allow-plaintext`.

## 11. Versionierung

* Nebenversionen (`vrsi/0.x` → `0.y`) dürfen nur optionale Felder, Datensatztypen oder Aufzählungswerte hinzufügen (zum
  Beispiel ein neues `artifact.kind`); sie benennen nie um, ändern nie Typen und entfernen nie etwas.
* Die Validierung bleibt innerhalb einer Version streng: Ein Aufzählungswert, den die Version nicht definiert, ist ein
  Fehler. Bis ein Wert hinzugefügt ist, müssen (MUST) Schreiber den nächstliegenden definierten Wert verwenden (`other`
  für `artifact.kind`) und dürfen (MAY) den genauen Typ in die Erweiterungsabbildung schreiben, z. B. `"x": {"org.example/kind": "policy_checkpoint"}`.
* Leser müssen (MUST) ein `v`, das sie nicht kennen, ablehnen, statt zu raten.
* Jede Version liefert ihr JSON Schema und ihre Konformitätssuite mit. Ergänzungen gegenüber dem 0.1-Entwurf aus den
  Designnotizen: der Kopf-Datensatz `seg`, die globale `seq`, die Erweiterungsabbildung `x`, `latent` und die
  Zero-Trust-Felder `mac`/`anchored`.
* Am 2026-12-10 zu `vrsi/0.1` hinzugefügt, alle optional: `eval.attempt`, `eval.after`, `eval.feedback`. Ein Protokoll
  ohne sie ist unverändert und gültig. Ein Leser, der vor diesem Datum gebaut wurde, weist ein Protokoll zurück, das sie
  verwendet.
* Am 2026-12-30 zu `vrsi/0.1` hinzugefügt, beide optional: `tool_call.via` und `tool_call.parent` (aus Code ausgeführte
  Aufrufe, programmatischer Werkzeugaufruf). Ein Protokoll ohne sie ist unverändert und gültig. Ein Leser, der vor
  diesem Datum gebaut wurde, weist ein Protokoll zurück, das sie verwendet.
* Am 2026-12-30 zu `vrsi/0.1` hinzugefügt, optional: `artifact.shown` (was dem Vorschlagenden neben den Eltern gezeigt
  wurde). Ein Protokoll ohne es ist unverändert und gültig. Ein Leser, der vor diesem Datum gebaut wurde, weist ein
  Protokoll zurück, das es verwendet.
* Am 2026-12-31 zu `vrsi/0.1` hinzugefügt, optional: `eval.outcome` und `eval.error` (eine Auswertung, die vor einem
  Wert fehlschlug); mit einem `outcome` außer `ok` fehlen die Ergebnisse und `mean`. Ein Protokoll ohne sie ist
  unverändert und gültig. Ein Leser, der vor diesem Datum gebaut wurde, weist ein Protokoll zurück, das sie verwendet.
* Am 2026-12-31 zu `vrsi/0.1` hinzugefügt, optional: `run.budget` und der Eintragstyp `run_end` (wie ein Lauf endete,
  sein bestes Artefakt und was er verbraucht hat). Ein Protokoll ohne sie ist unverändert und gültig. Ein Leser, der
  vor diesem Datum gebaut wurde, weist ein Protokoll zurück, das sie verwendet.

## 12. Durchgerechnetes Beispiel

Zwei aufeinanderfolgende Zeilen aus `conformance/valid/basic/log/000001.jsonl` (jede ist auf der Platte eine physische
Zeile):

```json
{"gen":1,"hash":"sha256:fe221f023205bf17e3047ff94eed1ff70e5c7b1367f43550bca4d081d5aa77ab","id":"019b76da-a812-700a-8000-00000000000b","kind":"prompt","op":"append","parents":["sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882"],"pd":"none","prev":"95821d0606e55fcf3a0451bff7a8bae9d22e6e25537eb6f70a584c8e968b8302","run":"conformance","seq":5,"size":33,"src":"obs","t":"artifact","tns":"1767225600016500000","ts":"2026-01-01T00:00:00.016500000Z","v":"vrsi/0.1"}
{"artifact":"sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882","bits":"SQE=","cost":{"secs":1.25},"evaluator":"exact-match@1","id":"019b76da-a815-700c-8000-00000000000d","index":"019b76da-a809-7004-8000-000000000005","k":1,"mean":0.4444444444444444,"metric":"acc","n":9,"pd":"none","prev":"8624a9ab7f33251e0a9ab54f482cc29054376c2c1652fb13272c5577ec551040","run":"conformance","seed":1,"seq":6,"split":"dev","src":"obs","t":"eval","tns":"1767225600019500000","ts":"2026-01-01T00:00:00.019500000Z","v":"vrsi/0.1"}
```

In der `eval`-Zeile ist `bits` = `SQE=` = Bytes `49 01` = Elemente {0, 3, 6, 8} gelöst von `n` = 9, also `mean` = 4/9.
Das `prev` der zweiten Zeile ist der SHA-256 der Bytes der ersten Zeile.
