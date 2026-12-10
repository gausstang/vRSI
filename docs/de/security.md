# Sicherheitsmodell und Zero Trust

[English](../security.md) · [简体中文](../zh-CN/security.md) · [日本語](../ja/security.md) · [한국어](../ko/security.md) · [Español](../es/security.md) · **Deutsch** · [Français](../fr/security.md)

[Eine Schwachstelle melden](../../SECURITY.md) · [DSGVO](gdpr.md) · [Datenformat](data-format.md)

vRSI ist eine lokale Bibliothek. Sie enthält **überhaupt keinen Netzwerk-Client-Code**: keine Telemetrie, keine
Update-Prüfung, kein Remote-Logging, kein „Nach-Hause-Telefonieren“. Der einzige Socket, den sie je öffnet, ist das
optionale Dashboard, und auch das nur auf Loopback.

## 1. Zwei Schichten

| | Grundschutz | strikter Zero-Trust-Modus |
|---|---|---|
| Standard | **immer an**, nicht abschaltbar | **aus**, damit die tägliche Fehlersuche nicht gebremst wird |
| so wird er eingeschaltet | | `Recorder(..., zero_trust=True)`, `vrsi --zero-trust <cmd>` oder `VRSI_ZERO_TRUST=1` |
| Netzwerk | das Dashboard des Speichers bindet sich nur an `127.0.0.1` / `::1`. Zwei Teile nutzen das Netzwerk, beide aus, bis sie gestartet werden, und beide nur mit TLS 1.3: `vrsi-center uplink` sendet die Kennzahlentabelle an den angegebenen Zentralknoten, `vrsi-center serve` empfängt Tabellen und liefert seine Seite ([Zentralknoten](center.md)) | gleich |
| Telemetrie | keine | keine |
| Wirkung auf die RSI-Schleife | standardmäßig Beobachtungsmodus (nur lesend); der Wiederverwendungsmodus wird pro Funktion eingeschaltet | gleich |
| Zugriff auf das Dashboard | Anmeldung mit Benutzername und Passwort (auf der Platte nur der scrypt-Hash; anfängliche Anmeldung `admin` / `admin`, mit Warnung, bis sie geändert ist) → HttpOnly-Sitzungs-Cookie mit `SameSite=Strict`, 8 h; `Host` muss ein Loopback-Name sein (blockiert DNS-Rebinding); Datenrouten nur GET/HEAD, POST nur für die Anmeldeformulare und nur von der Seite selbst; strikte CSP; keine externen Ressourcen | + das Dashboard sperrt nach 10 fehlgeschlagenen Anmeldungen |
| Integrität | Hash-Kette + Checkpoints, auf Anforderung von `vrsi verify` geprüft | + der Schreiber prüft den gesamten Store vor dem Anfügen; Wiederverwendungsabfragen und das Dashboard prüfen erneut, sobald sich das Protokoll geändert hat, und **verweigern im Fehlerfall den Zugriff** |
| Validierung | beim Schreiben | + jeder Datensatz wird beim Lesen erneut validiert |
| Manipulationsschutz gegen einen Angreifer, der den ganzen Store umschreiben kann | nicht abgedeckt (ein stimmiges Umschreiben aller Segmente besteht `verify`) | geschlossene Segmente sind **verankert**: ein HMAC über den Checkpoint mit einem Schlüssel, der **außerhalb** des Stores liegt (`~/.config/vrsi/anchor.key` oder `VRSI_ANCHOR_KEY`) |
| Berechtigungen | Dateien mit Geheimnissen werden mit 0600 angelegt | jede Datei 0600 / jedes Verzeichnis 0700; Stores, auf deren Dateien Gruppe oder alle zugreifen können, werden abgelehnt (POSIX) |
| Verschlüsselung | optional (`init --encrypt`) | optional; `--require-encryption` lehnt Klartext-Stores ab |

Die Richtlinie kommt immer vom Aufrufer (Code, CLI-Option, Umgebungsvariable). Sie wird **nie aus dem Store gelesen**,
denn der Store ist genau das, dem wir nicht vertrauen.

Prüfen, was aktiv ist: `vrsi zerotrust status [STORE]`. Berechtigungen korrigieren: `vrsi zerotrust harden STORE`.

### Debug-Schalter für die Dashboard-Anmeldung

Die Anmeldung und die `Host`-Prüfung gehören zum Grundschutz. Für kurze Debug-Sitzungen lassen sie sich mit einer
ausdrücklich so benannten Option abschalten:

```bash
vrsi serve STORE --insecure-debug-no-auth
```

Sie gibt beim Start eine große Warnung aus, behält die Bindung nur an Loopback und den nur lesenden Zugriff bei und wird
zusammen mit `--zero-trust` abgelehnt. Es gibt keine Entsprechung als Umgebungsvariable oder in einer
Konfigurationsdatei, sodass sie nicht versehentlich eingeschaltet bleiben kann.

## 2. Bedrohungsmodell

Im Umfang:

* **Versehentliche Offenlegung** von Experimentdaten: Nichts wird gesendet, solange `vrsi-center uplink` nicht gestartet ist,
  und dann nur die Kennzahlentabelle (Zahlen und die Namen von Läufen und Stufen) an den angegebenen Zentralknoten;
  Dashboard des Speichers nur auf Loopback; Datenminimierung (Hashes und HMAC-Pseudonyme statt Rohtext); optionale
  Verschlüsselung ruhender Daten.
* **Andere lokale Webseiten**, die das Dashboard lesen (CSRF, DNS-Rebinding): Anmeldung + `Host`-Prüfung +
  `SameSite=Strict` + CSP; die Daten-API kennt nur GET, und die Anmeldeformulare werden nur von der Seite selbst
  angenommen (`Origin`-Prüfung).
* **Jemand im Netzwerk zwischen Unterknoten und Zentralknoten**: TLS 1.3, auf beiden Seiten ist das Zertifikat der
  Gegenseite gepinnt, kein RSA; der Zentralknoten nimmt nur eine Tabelle an, die eine strenge Prüfung Zelle für Zelle
  besteht, und hält nur Zahlen.
* **Die Standardanmeldung** `admin` / `admin` ist allgemein bekannt. Bis sie geändert ist, kann sich jeder anmelden,
  der die Seite erreicht; die Seite und die Startausgabe sagen das jedes Mal.
* **Stille Änderungen** am Protokoll (durch ein Werkzeug, ein Skript, eine Person oder eine fehlerhafte Schleife):
  Hash-Kette, Prüfung der kanonischen Form, lückenlose Sequenznummern, Checkpoints und Begleitdateien erkennen Einfügen,
  Löschen, Umsortieren, Abschneiden und Bearbeiten.
* **Vollständiges Umschreiben** des Stores durch jemanden, der den Store schreiben kann, aber den Ankerschlüssel nicht
  hat: wird im strikten Modus erkannt.
* **Die RSI-Schleife, die ihre eigene Bewertung austrickst**: Holdout-Ergebnisse sind nur über ein gezähltes
  Bestanden/Nicht-bestanden-Gate mit deklariertem Budget verfügbar; E4 verlangt, dass das Budget eingehalten wird; jede
  Wiederverwendungsantwort wird protokolliert.
* **Lieferkette**: keine Laufzeitabhängigkeiten für den Kern; die optionalen Extras sind weithin bekannt
  (`cryptography`, `pyarrow`); keine Installationsskripte im npm-Paket; Veröffentlichungen sind mit PyPI Trusted
  Publishing und npm-Provenance geplant.

Außerhalb des Umfangs (dafür brauchen Sie Kontrollen auf Betriebssystemebene):

* Ein Angreifer mit Ihrem Benutzerkonto oder mit root auf dem Rechner (er kann Schlüssel im Speicher oder auf der Platte
  lesen).
* Ein Angreifer, der sowohl den Store als auch den Ankerschlüssel besitzt.
* Verfügbarkeit: Wer in das Store-Verzeichnis schreiben kann, kann es auch löschen. Halten Sie Sicherungen vor.
* Seitenkanäle sowie die Sicherheit Ihrer RSI-Schleife, Ihrer Modelle und Ihrer Evaluatoren selbst.

## 3. Verschlüsselung ruhender Daten (optional)

Standardmäßig aus; `pip install "vrsi[crypto]"`, dann `vrsi init STORE --encrypt` oder `Recorder(..., encrypt=True)`.

* AEAD pro Zeile: AES-256-GCM (Standard) oder ChaCha20-Poly1305. Nirgends RSA.
* Nonce = Segmentnummer (4 Bytes) ‖ Sequenznummer (8 Bytes): konstruktionsbedingt eindeutig, nie zufällig.
* AAD = der kanonische äußere Umschlag, sodass Chiffretext nicht an eine andere Position verschoben werden kann.
* Ein frischer Datenschlüssel pro Segment, eingewickelt mit einem Schlüsselverschlüsselungsschlüssel, der mit Argon2id
  (t=3, p=4, m=64 MiB) abgeleitet wird oder, wo dem OpenSSL-Build Argon2id fehlt, mit scrypt (N=2^17, r=8, p=1); oder
  eine rohe 32-Byte-Schlüsseldatei.
* Die Hash-Kette wird über den Chiffretext berechnet, sodass `vrsi verify` (und der npm-Verifizierer) die Integrität ohne
  den Schlüssel prüfen kann.
* Das Vernichten des eingewickelten Schlüssels eines Segments (`vrsi gdpr shred-segment`) macht dieses Segment unlesbar,
  während die Kette überprüfbar bleibt (Krypto-Shredding).
* Eine verlorene Passphrase lässt sich nicht wiederherstellen. Das ist beabsichtigt.

Holen Sie Rechtsrat ein, bevor Sie Builds mit Verschlüsselung in manchen Rechtsordnungen verteilen (zum Beispiel wegen
Exportmeldungen oder nationaler Algorithmusvorgaben in China).

## 4. Geheimnisse auf der Platte

| Datei | Inhalt | wer sie anlegt |
|---|---|---|
| `STORE/keys/pseudonym.key` | HMAC-Schlüssel für die Pseudonyme der Element-IDs | der erste `Recorder` auf dem Store |
| `STORE/keys/NNNNNN.dek` | eingewickelte (verschlüsselte) Segment-Datenschlüssel | verschlüsselte Stores |
| `STORE/keys/payload/...` | Payload-Schlüssel je betroffener Person / je Element | Payload-Speicher, falls eingeschaltet |
| `~/.config/vrsi/anchor.key` | Zero-Trust-Ankerschlüssel | strikter Modus, erste Verwendung |

Alle werden mit `O_EXCL` und Modus 0600 angelegt. Halten Sie sie aus der Versionsverwaltung heraus (die `.gitignore` des
Repositorys schließt Stores mit den Namen `*-store/`, `keys/`, `payload/`, `*.key` aus). Sichern Sie den Ankerschlüssel
getrennt von den Stores.

## 5. Empfehlungen

* Lassen Sie lange Experimente mit eingeschaltetem striktem Modus laufen; schalten Sie ihn aus, wenn Sie von Hand an
  Dateien herumprobieren müssen.
* Sehen Sie sich entfernte Dashboards über `ssh -L` an, nie durch das Freigeben von Ports.
* Lassen Sie die Payload-Speicherung aus, sofern Sie Rohinhalte nicht aufbewahren müssen; siehe [gdpr.md](gdpr.md).
* Prüfen Sie, bevor Sie exportierten Zahlen vertrauen: `vrsi --zero-trust verify STORE && vrsi export ...`.
