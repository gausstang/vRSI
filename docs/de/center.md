# Zentralknoten: mehrere RSI-Prozesse auf einer Seite

[English](../center.md) · [简体中文](../zh-CN/center.md) · [日本語](../ja/center.md) · [한국어](../ko/center.md) · [Español](../es/center.md) · **Deutsch** · [Français](../fr/center.md)

Ein Dashboard zeigt einen Speicher. Um mehrere RSI-Prozesse gleichzeitig zu beobachten, behält jede Maschine ihr Dashboard (ein **Unterknoten**) und sendet ihre Zahlen an einen **Zentralknoten**, ein eigenes Programm mit eigener Seite. Der Zentralknoten zeigt nur Zahlen. Datensätze, Artefakte und Protokolle verlassen den Unterknoten nie.

## 1. Was ein Unterknoten sendet

Eine Tabelle, dieselbe, die `vrsi metrics` ausgibt und die beide Seiten als CSV exportieren (Format `vrsi-metrics/1`):

```
store,snapshot,run,template,stage,metric,field,value,of
01a25545-8bc1-751a-970b-ed3106b7af55,54,,,,verified,,1,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,count,,120,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,latest,loss,0.41,120
```

* `store` ist die zufällige Kennung des Speichers, `snapshot` die Zahl der gelesenen Datensätze.
* Die erste Zeile sagt, ob der Speicher die Prüfung besteht (`verified`: 1 oder 0).
* Ein Lauf, der mit einer [Vorlage](templates.md) eingerichtet wurde, hat eine `count`-Zeile je Stufe und eine Zeile je Kachel der Vorlage (`latest`, `mean`, `min`, `max`, `sum` eines Zahlenfelds; `of` = wie viele Datensätze das Feld hatten). Jeder andere Lauf hat eine `count`-Zeile je Datensatztyp.
* Mehr gibt es im Format nicht. Der Zentralknoten liest jede Zelle streng: eine Zahl, wo eine Zahl hingehört, eine Kennzahl aus der Liste oben, Namen mit höchstens 128 Zeichen ohne Steuerzeichen. Eine Protokollzeile, eine weitere Spalte oder ein längerer Text wird als Ganzes abgelehnt.

**Namen verlassen den Unterknoten**: Die Namen von Läufen, Vorlagen, Stufen und Feldern werden so gesendet, wie sie geschrieben sind. Keine personenbezogenen Daten in diese Namen schreiben.

```bash
vrsi metrics ./store --out metrics.csv           # the same table from the command line
```

## 2. Einrichten

Der Zentralknoten und der Sender sind ein eigenes Paket, `vrsi-center`, mit dem Befehl `vrsi-center`. Installieren Sie es auf dem Rechner des Zentralknotens und auf jedem Unterknoten, der sendet. `vrsi` selbst hat keinen Code, der über den eigenen Rechner hinaus lauscht oder sich mit einem anderen verbindet; ein Rechner ohne `vrsi-center` kann nichts senden.

```bash
python -m pip install vrsi-center                # brings vrsi in the same version
```

Jede Seite erzeugt einen Schlüssel und ein Zertifikat und gibt das Zertifikat der anderen Seite. `vrsi-center cert` braucht das optionale Paket (`pip install "vrsi[crypto]"`); ohne es gibt der Befehl die gleichwertige `openssl`-Zeile aus. Zertifikate aus eigenen Werkzeugen funktionieren ebenfalls, solange der Schlüssel ein Elliptische-Kurven-Schlüssel ist (P-256 oder Ed25519).

```bash
# on the machine or in the container of the centre
vrsi-center cert center --out /srv/vrsi-center          # center.key (stays here) and center.pem
mkdir /srv/vrsi-center/nodes

# on every sub-node
vrsi-center cert gpu-box-1 --out ~/.vrsi-link           # gpu-box-1.key (stays here) and gpu-box-1.pem

# exchange the .pem files (they are not secret):
#   gpu-box-1.pem  ->  centre:   /srv/vrsi-center/nodes/gpu-box-1.pem
#   center.pem     ->  sub-node: ~/.vrsi-link/center.pem
```

Den Zentralknoten starten. Er lauscht standardmäßig auf allen Adressen seiner Maschine (`--host` wählt eine), denn von anderen Maschinen zu empfangen ist sein Zweck. Der Dateiname in `nodes/` ist der Name, den die Seite zeigt; einen Unterknoten hinzuzufügen oder zu entfernen erfordert einen Neustart.

```bash
vrsi-center serve /srv/vrsi-center --port 8766         # https://<address of the centre>:8766/
```

Den Uplink auf dem Unterknoten starten. Er ist ein eigener Prozess, aus, solange er nicht gestartet wird, und sendet nur an die angegebene Adresse.

```bash
vrsi-center uplink ./store --center centre.example:8766 \
    --cert ~/.vrsi-link/gpu-box-1.pem --key ~/.vrsi-link/gpu-box-1.key \
    --center-cert ~/.vrsi-link/center.pem        # every 30 s; --interval N, --once
vrsi serve ./store                               # the sub-node's own dashboard, as before
```

## 3. Anmeldung

Beide Seiten verlangen eine Anmeldung: das Dashboard des Unterknotens (`vrsi serve`) und der Zentralknoten.

* Ein neues Dashboard beginnt mit dem Benutzernamen `admin` und dem Passwort `admin`. **Beides ändern** unter *Konto* am Ende der Seite. Bis dahin zeigen die Seite und die Startausgabe eine Warnung; die Standardanmeldung funktioniert weiter.
* Das Passwort wird nicht gespeichert. Die Datei enthält je Benutzer ein zufälliges Salt und den scrypt-Hash (N=2^15, r=8, p=1): `<store>/keys/dashboard-users.json` beim Unterknoten, `<directory>/center-users.json` beim Zentralknoten, nur für den Eigentümer lesbar.
* Falsche Passwörter werden je Benutzername und je Herkunftsadresse gezählt: fünf innerhalb einer Minute sperren dieses Paar für eine Minute, sodass die falschen Passwörter eines Fremden Sie nicht von Ihrer eigenen Adresse aussperren. Höchstens zwei Passwortprüfungen laufen gleichzeitig; eine weitere Anmeldung in diesem Moment erhält `429` und kann einfach wiederholt werden.
* Eine Anmeldung ist ein Sitzungs-Cookie (`HttpOnly`, `SameSite=Strict`, beim Zentralknoten auch `Secure`), 8 Stunden gültig und nach einem Neustart des Servers verfallen. Eine Änderung von Benutzername oder Passwort beendet alle anderen Sitzungen.
* Passwort vergessen: Server stoppen, Benutzerdatei löschen, neu starten. Die Anmeldung ist wieder `admin` / `admin`.

## 4. Die verschlüsselte Verbindung

* Nur TLS 1.3, aus der Python-Standardbibliothek. Ältere Versionen und unverschlüsseltes HTTP bekommen keine Antwort.
* Keine Zertifizierungsstelle und keine Hostnamen: Jede Seite akzeptiert genau die Zertifikatsdatei, die ihr gegeben wurde (Pinning). Der Unterknoten prüft das Zertifikat des Zentralknotens, der Zentralknoten das des Unterknotens.
* Zertifikate mit RSA-Schlüssel werden beim Start abgelehnt.
* Die Seite des Zentralknotens verwendet dasselbe Zertifikat. Ein Browser kennt es nicht und zeigt eine Warnung, bis `center.pem` als vertrauenswürdig importiert ist oder der Zentralknoten hinter einem eigenen Reverse-Proxy steht.
* Beim Start gibt der Zentralknoten den SHA-256-Fingerabdruck seines Zertifikats aus. Vergleichen Sie ihn mit dem Fingerabdruck, den der Browser zeigt, bevor Sie die Warnung des Browsers akzeptieren; sonst könnte jemand zwischen Ihnen und dem Zentralknoten Ihr Passwort mitlesen.
* Die privaten Schlüssel liegen unverschlüsselt auf der Platte, nur für ihren Eigentümer lesbar. Unter Windows wirkt der Dateimodus nicht: Schützen Sie den Ordner über seine Zugriffsrechte. Ein Zertifikat von `vrsi-center cert` gilt fünf Jahre.
* Um einen Unterknoten zu entziehen, löschen Sie seine Datei in `nodes/` und starten den Zentralknoten neu.

## 5. Nicht im selben Container

Der Zentralknoten darf keinen Container mit einem Unterknoten teilen. Zwei Prüfungen setzen durch, was ein Programm sehen kann: `vrsi-center uplink` lehnt eine Adresse des Zentralknotens ab, die diese Maschine ist (Loopback), und der Zentralknoten lehnt eine Tabelle ab, deren Absender eine Loopback-Adresse oder die eigene Adresse des Zentralknotens hat, was genau dann der Fall ist, wenn beide in einem Netzwerk-Namensraum laufen. Zwei Container auf einem Host haben verschiedene Adressen und werden akzeptiert. Diese Prüfung vergleicht Adressen und ist nur eine Annäherung: Ein anderer Container, der das Netzwerk des Hosts nutzt, wird abgelehnt, obwohl er ein anderer Container ist, und ein Absender, dessen Adresse unterwegs umgeschrieben wird (NAT), kann durchkommen, obwohl er im selben läuft. Die Trennung bleibt eine Frage Ihres Deployments.

## 6. Export

Beide Seiten haben genau einen Export: *Kennzahlen exportieren (CSV)*, die Tabelle oben (der Zentralknoten ergänzt die Spalten `node` und `received`). Weder die Seiten noch die Verbindung können Datensätze oder JSONL herausgeben. `vrsi export` auf der eigenen Befehlszeile des Unterknotens bleibt unverändert; damit werden die eigenen Datensysteme gespeist, und es braucht Zugriff auf den Speicher selbst. In einer exportierten Datei erhält ein Name, der mit `=`, `+`, `-`, `@` oder einem Tabulator beginnt, einen Apostroph vorangestellt, damit ein Tabellenprogramm ihn nicht als Formel liest. Was ein Unterknoten sendet, bleibt unverändert.

## 7. Grenzen

* Der Zentralknoten behält die jeweils neueste Tabelle jedes Speichers (`<directory>/metrics/<node>/<store>.csv`), keinen Verlauf. Das Löschen des Ordners eines Knotens löscht, was der Zentralknoten von ihm hält.
* Die Seite des Zentralknotens liest alle 5 Sekunden neu; ein Speicher, von dem 2 Minuten nichts kam, wird markiert.
* Der Zentralknoten kann nur beobachten. Er hat keinen Code, der einen Speicher öffnet, und keinen Weg, etwas an einen Unterknoten zu senden.
* Getestet auf einer Maschine, wobei die Prüfungen auf denselben Container in den Tests ersetzt wurden; noch nicht über echte Container oder Maschinen hinweg ausgeführt.
* Der Zentralknoten bedient höchstens 64 Verbindungen gleichzeitig, behält höchstens 64 Speicher je Unterknoten und nimmt die Tabelle eines Speichers höchstens alle 5 Sekunden an (sonst `429`). Eine Tabelle hat höchstens 4 MiB und 50.000 Zeilen.
