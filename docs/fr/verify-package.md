# Vérifier un paquet vRSI

[English](../verify-package.md) · [简体中文](../zh-CN/verify-package.md) · [日本語](../ja/verify-package.md) · [한국어](../ko/verify-package.md) · [Español](../es/verify-package.md) · [Deutsch](../de/verify-package.md) · **Français**

Comment vérifier qu'un paquet vRSI que vous avez reçu est complet, inchangé et vient des mainteneurs de vRSI. Le
vérificateur est un seul fichier Python. Il lui faut Python 3.8 ou plus récent et rien d'autre ; il n'utilise pas le
réseau, n'envoie rien et n'importe ni n'exécute vRSI.

> La clé de version a été créée le 2026-12-10. Son empreinte est
> `4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`
> et la clé publique est le fichier [`vrsi-release.pub`](../../vrsi-release.pub) du dépôt de sources. Les publications sont
> signées avec cette clé depuis la 0.1.0a1 : le manifeste et sa signature sont joints à la page de la publication sur [GitHub](https://github.com/gausstang/vRSI/releases).

## 1. Ce qu'il vous faut

| | fichier | d'où |
|---|---|---|
| le paquet | `vrsi-<version>-py3-none-any.whl`, `vrsi-<version>.tar.gz`, `vrsi-<version>.tgz` (npm) | là où vous l'avez obtenu |
| le manifeste et sa signature | `vrsi-<version>.manifest.json`, `vrsi-<version>.manifest.json.sig` | avec le paquet |
| le vérificateur | `vrsi_verify.py` (`tools/verify/` dans les sources) | **un autre canal** |
| la clé publique et son empreinte | `vrsi-release.pub`, 64 chiffres hexadécimaux | **un autre canal** |

Quelqu'un qui peut modifier le paquet en chemin peut aussi modifier un vérificateur ou une clé qui voyagent avec
lui. Prenez-les à un deuxième endroit, par exemple le dépôt des sources, et comparez l'empreinte à celle que
publient les mainteneurs.

## 2. Avant l'installation

```bash
python vrsi_verify.py package vrsi-0.1.0a2.manifest.json vrsi-0.1.0a2-py3-none-any.whl \
    --key vrsi-release.pub --fingerprint <64 chiffres hexadécimaux>
```

```
Version : vrsi 0.1.0a2
OK      le manifeste est signé par la clé d'empreinte 5f0c...
OK      vrsi-0.1.0a2-py3-none-any.whl
VÉRIFIÉ : complet, inchangé et signé par la clé indiquée.
```

Plusieurs fichiers de paquet peuvent être donnés à la fois.

## 3. Après l'installation

```bash
python vrsi_verify.py installed vrsi-0.1.0a2.manifest.json --key vrsi-release.pub --fingerprint <64 chiffres hexadécimaux>
```

compare chaque fichier du paquet `vrsi` installé à la liste des fichiers du wheel dans le manifeste et nomme chaque
fichier modifié, manquant ou ajouté. Lancez-le avec le Python où vRSI est installé, ou donnez le répertoire du
paquet avec `--path`. Le bytecode de `__pycache__` est produit sur votre machine et n'est pas comparé.

## 4. Résultats

| statut de sortie | signification |
|---|---|
| 0 | vérifié : les fichiers correspondent au manifeste, et le manifeste est signé par la clé indiquée |
| 1 | échec : un fichier diffère, est inconnu ou manque, la signature est fausse, ou la clé n'est pas celle attendue. N'utilisez pas le paquet |
| 2 | exécution impossible : un fichier est illisible ou n'est pas ce qu'il doit être |
| 3 | intégrité seulement : les fichiers correspondent au manifeste, mais aucune clé n'a été donnée ; rien ne dit donc qui a écrit le manifeste |

`--json` donne le même résultat pour les programmes. `--lang en|zh|ja|ko|es|de|fr` fixe la langue ; par défaut,
`VRSI_LANG`, puis les paramètres régionaux du système.

## 5. Ce que la vérification montre, et ce qu'elle ne montre pas

Elle montre que les octets que vous avez sont ceux que le détenteur de la clé de version a signés. Le manifeste
indique aussi l'état de l'audit des changements des sources à partir desquelles les paquets ont été construits
(`change_audit` : nombre de fiches de changement, fiches sans revue, problèmes ; voir
[engineering.md](engineering.md)) ; l'outil des mainteneurs refuse de signer quand cet état présente des problèmes.

Elle ne montre pas que le logiciel est sans défaut, et elle ne sert à rien si la clé de version elle-même a été
volée ou si le vérificateur et l'empreinte viennent du même endroit qu'un paquet falsifié.

## 6. Formats

* **Manifeste** `vrsi-release/1`, JSON : `name`, `version`, `created`, `change_audit` et `artifacts`, chacun avec
  `file`, `kind` (`wheel`, `sdist`, `npm`, `sbom`), `size`, `sha256` ; un wheel a en plus `files` : `path`, `size`,
  `sha256` de chaque fichier qu'il contient.
* **Signature** `vrsi-signature/1`, JSON : `algorithm` (`ed25519`), `key_sha256`, `signature` (base64). C'est la
  signature Ed25519 (RFC 8032) des octets exacts du fichier de manifeste.
* **Clé publique** : une ligne, `vrsi-ed25519 <base64 des 32 octets de la clé>`.
* **Empreinte** : SHA-256 des 32 octets de la clé, en hexadécimal.

Un second avis sans le vérificateur : `sha256sum` sur un fichier de paquet donne le `sha256` du manifeste, et avec
le paquet `cryptography` :

```python
import base64, json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
key = Ed25519PublicKey.from_public_bytes(base64.b64decode(open("vrsi-release.pub").read().split()[1]))
sig = base64.b64decode(json.load(open("vrsi-0.1.0a2.manifest.json.sig"))["signature"])
key.verify(sig, open("vrsi-0.1.0a2.manifest.json", "rb").read())   # lève InvalidSignature si elle est fausse
```
