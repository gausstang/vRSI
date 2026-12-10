# Ein vRSI-Paket prüfen

[English](../verify-package.md) · [简体中文](../zh-CN/verify-package.md) · [日本語](../ja/verify-package.md) · [한국어](../ko/verify-package.md) · [Español](../es/verify-package.md) · **Deutsch** · [Français](../fr/verify-package.md)

So prüfen Sie, dass ein erhaltenes vRSI-Paket vollständig und unverändert ist und von den vRSI-Maintainern stammt.
Das Prüfprogramm ist eine einzige Python-Datei. Es braucht Python 3.8 oder neuer und sonst nichts, nutzt kein Netz,
sendet nichts und importiert oder startet vRSI nicht.

> Der Release-Schlüssel wurde am 2026-12-10 erzeugt. Sein Fingerabdruck ist
> `4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`
> und der öffentliche Schlüssel ist die Datei [`vrsi-release.pub`](../../vrsi-release.pub) im Quell-Repository. Veröffentlichungen sind
> ab 0.1.0a1 mit diesem Schlüssel signiert: Manifest und Signatur hängen an der Seite der Veröffentlichung auf [GitHub](https://github.com/gausstang/vRSI/releases).

## 1. Was Sie brauchen

| | Datei | woher |
|---|---|---|
| das Paket | `vrsi-<version>-py3-none-any.whl`, `vrsi-<version>.tar.gz`, `vrsi-<version>.tgz` (npm) | von dort, wo Sie es bekommen haben |
| das Manifest und seine Signatur | `vrsi-<version>.manifest.json`, `vrsi-<version>.manifest.json.sig` | mit dem Paket |
| das Prüfprogramm | `vrsi_verify.py` (`tools/verify/` im Quellcode) | **anderer Kanal** |
| der öffentliche Schlüssel und sein Fingerabdruck | `vrsi-release.pub`, 64 Hex-Ziffern | **anderer Kanal** |

Wer das Paket unterwegs ändern kann, kann auch ein mitgeliefertes Prüfprogramm oder einen mitgelieferten Schlüssel
ändern. Holen Sie beides von einer zweiten Stelle, zum Beispiel aus dem Quell-Repository, und vergleichen Sie den
Fingerabdruck mit dem, den die Maintainer veröffentlichen.

## 2. Vor der Installation

```bash
python vrsi_verify.py package vrsi-0.1.0a2.manifest.json vrsi-0.1.0a2-py3-none-any.whl \
    --key vrsi-release.pub --fingerprint <64 Hex-Ziffern>
```

```
Release: vrsi 0.1.0a2
OK      das Manifest ist mit dem Schlüssel mit Fingerabdruck 5f0c... signiert
OK      vrsi-0.1.0a2-py3-none-any.whl
VERIFIZIERT: vollständig, unverändert und mit dem angegebenen Schlüssel signiert.
```

Es können mehrere Paketdateien auf einmal angegeben werden.

## 3. Nach der Installation

```bash
python vrsi_verify.py installed vrsi-0.1.0a2.manifest.json --key vrsi-release.pub --fingerprint <64 Hex-Ziffern>
```

vergleicht jede Datei des installierten Pakets `vrsi` mit der Dateiliste des Wheels im Manifest und nennt jede
Datei, die geändert wurde, fehlt oder hinzugekommen ist. Führen Sie es mit dem Python aus, in dem vRSI installiert
ist, oder geben Sie das Paketverzeichnis mit `--path` an. Bytecode in `__pycache__` entsteht auf Ihrem Rechner und
wird nicht verglichen.

## 4. Ergebnisse

| Exit-Status | Bedeutung |
|---|---|
| 0 | verifiziert: die Dateien stimmen mit dem Manifest überein, und das Manifest ist mit dem angegebenen Schlüssel signiert |
| 1 | fehlgeschlagen: eine Datei weicht ab, ist unbekannt oder fehlt, die Signatur ist falsch, oder der Schlüssel ist nicht der erwartete. Das Paket nicht verwenden |
| 2 | nicht ausführbar: eine Datei lässt sich nicht lesen oder ist nicht, was sie sein muss |
| 3 | nur Integrität: die Dateien stimmen mit dem Manifest überein, aber es wurde kein Schlüssel angegeben; nichts zeigt, wer das Manifest geschrieben hat |

`--json` liefert dasselbe Ergebnis für Programme. `--lang en|zh|ja|ko|es|de|fr` legt die Sprache fest; Standard ist
`VRSI_LANG`, danach die Systemsprache.

## 5. Was die Prüfung zeigt und was nicht

Sie zeigt, dass die Bytes, die Sie haben, die Bytes sind, die der Inhaber des Release-Schlüssels signiert hat. Das
Manifest nennt außerdem den Stand des Änderungsaudits der Quellen, aus denen die Pakete gebaut wurden
(`change_audit`: Zahl der Änderungsprotokolle, Protokolle ohne Review, Probleme; siehe
[engineering.md](engineering.md)); das Werkzeug der Maintainer verweigert die Signatur, wenn dieser Stand Probleme
hat.

Sie zeigt nicht, dass die Software fehlerfrei ist, und sie hilft nicht, wenn der Release-Schlüssel selbst gestohlen
wurde oder wenn Prüfprogramm und Fingerabdruck von derselben Stelle kamen wie ein gefälschtes Paket.

## 6. Formate

* **Manifest** `vrsi-release/1`, JSON: `name`, `version`, `created`, `change_audit` und `artifacts`, jeweils mit
  `file`, `kind` (`wheel`, `sdist`, `npm`, `sbom`), `size`, `sha256`; ein Wheel hat zusätzlich `files`: `path`,
  `size`, `sha256` jeder enthaltenen Datei.
* **Signatur** `vrsi-signature/1`, JSON: `algorithm` (`ed25519`), `key_sha256`, `signature` (base64). Sie ist die
  Ed25519-Signatur (RFC 8032) der exakten Bytes der Manifestdatei.
* **Öffentlicher Schlüssel**: eine Zeile, `vrsi-ed25519 <base64 der 32 Schlüsselbytes>`.
* **Fingerabdruck**: SHA-256 der 32 Schlüsselbytes, hexadezimal.

Eine zweite Meinung ohne das Prüfprogramm: `sha256sum` auf eine Paketdatei ergibt das `sha256` im Manifest, und mit
dem Paket `cryptography`:

```python
import base64, json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
key = Ed25519PublicKey.from_public_bytes(base64.b64decode(open("vrsi-release.pub").read().split()[1]))
sig = base64.b64decode(json.load(open("vrsi-0.1.0a2.manifest.json.sig"))["signature"])
key.verify(sig, open("vrsi-0.1.0a2.manifest.json", "rb").read())   # wirft InvalidSignature, wenn falsch
```
