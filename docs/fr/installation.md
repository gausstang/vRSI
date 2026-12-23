# Installer vRSI

[English](../installation.md) · [简体中文](../zh-CN/installation.md) · [日本語](../ja/installation.md) · [한국어](../ko/installation.md) · [Español](../es/installation.md) · [Deutsch](../de/installation.md) · **Français**

vRSI n'a **aucune dépendance obligatoire**. Le cœur fonctionne avec la seule bibliothèque standard de Python ; il
s'installe donc de la même façon sur un ordinateur portable, un exécuteur de CI, un serveur isolé du réseau ou une carte
ARM en périphérie.

## 1. Prérequis

| | minimum | remarques |
|---|---|---|
| Python | **3.8** | testé de 3.8 à 3.14 ; cœur testé sur 3.15 (préversion). Voir « Pourquoi 3.8 » ci-dessous. |
| module `sqlite3` | facultatif | uniquement pour `vrsi export --format sqlite`. Certaines compilations minimales de Python l'omettent. |
| OS | Linux, macOS, Windows | le verrouillage de fichiers utilise `fcntl` (POSIX) ou `msvcrt` (Windows). |
| CPU | n'importe lequel | Python pur, aucun code compilé. Testé sur x86-64 et ARM64 (aarch64) ; ARM 32 bits, RISC-V et PyPy ne sont **pas testés** (voir la [fiche produit](spec-card.md)). |
| Node.js | 18 | uniquement pour le paquet npm facultatif. |

Extras facultatifs :

| extra | installe | vous apporte | remarque de plateforme |
|---|---|---|---|
| `vrsi[crypto]` | `cryptography>=49` (`>=47` sous Python 3.8) | chiffrement au repos (AES-256-GCM / ChaCha20-Poly1305, Argon2id ou scrypt) | wheels pour x86-64 et aarch64 sous Linux (glibc et musl), macOS et Windows |
| `vrsi[parquet]` | `pyarrow>=14.0.1` | export Parquet partitionné façon Hive pour Spark/Hive/Trino | les versions récentes de pyarrow exigent Python ≥ 3.10 (pyarrow 26 exige ≥ 3.11) ; des wheels aarch64 existent |
| `vrsi[yaml]` | `pyyaml>=6.0.1` | lecture d'un `scoreboard.yaml` PenguinHarness (`vrsi import-penguin`) | repli en Python pur là où il n'y a pas de wheel |
| `vrsi[all]` | les trois | | |

Le nœud central et la commande avec laquelle un sous-nœud envoie ses métriques forment un paquet séparé, `vrsi-center`
(`python -m pip install vrsi-center`, [Nœud central](center.md)). Sans lui, `vrsi` n'a aucun code qui se connecte à une
autre machine.

### Pourquoi 3.8 et pas « tous les Python 3 »

Python 3.0 à 3.7 sont en fin de vie (3.7 depuis juin 2023) ; les versions actuelles de `pip`, `setuptools`, `hatchling` et
de la chaîne d'envoi vers PyPI n'y fonctionnent plus, et la CI hébergée par GitHub ne les fournit plus. Un paquet qui
prétendrait prendre en charge 3.0 ne pourrait y être ni construit, ni installé avec un pip moderne, ni testé ;
l'affirmation serait donc fausse. 3.8 est la version la plus ancienne que nous pouvons installer et tester de bout en
bout, et le code évite toute syntaxe plus récente pour que cela reste vrai. `requires-python = ">=3.8"` fait en sorte que
pip, sur un interpréteur plus ancien, refuse proprement au lieu d'échouer à l'import.

## 2. Depuis PyPI (une fois publié)

> vRSI est publié sur PyPI et npm en version alpha. pip n'installe une préversion que si on le lui demande : ajoutez `--pre`
> aux commandes ci-dessous ou indiquez la version (`vrsi==0.1.0a6`).

```bash
python -m pip install vrsi              # core
python -m pip install "vrsi[crypto]"    # + encryption
python -m pip install "vrsi[parquet]"   # + Parquet
python -m pip install "vrsi[yaml]"      # + reading YAML files
vrsi doctor                             # check the environment
```

Installations isolées de la CLI :

```bash
pipx install vrsi
uv tool install vrsi
```

Dans un projet géré par uv ou Poetry : `uv add vrsi` / `poetry add vrsi`.
Conda : il n'existe pas encore de paquet conda-forge ; dans un environnement conda, utilisez `python -m pip install vrsi`
(aucun code compilé, c'est donc sans risque).

## 3. Depuis le dépôt Git

Le dépôt est public ; aucun compte ni identifiant GitHub n'est nécessaire.

```bash
python -m pip install "git+https://github.com/gausstang/vRSI.git"
python -m pip install "vrsi[crypto] @ git+https://github.com/gausstang/vRSI.git@main"
```

Installation modifiable pour le développement :

```bash
git clone git@github.com:gausstang/vRSI.git && cd vRSI
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m pytest
```

## 4. Installation hors ligne / isolée du réseau

Construisez une fois sur une machine connectée, copiez les fichiers, installez sans index :

```bash
# connected machine
python -m pip install build
python -m build                      # -> dist/vrsi-0.1.0a6-py3-none-any.whl and dist/vrsi-0.1.0a6.tar.gz
# optional extras for the TARGET platform, e.g. an aarch64 board with Python 3.12:
python -m pip download "cryptography>=49" -d wheelhouse \
    --only-binary=:all: --platform manylinux_2_28_aarch64 --python-version 3.12
# target machine
python -m pip install --no-index --find-links ./dist --find-links ./wheelhouse "vrsi[crypto]"
```

Le wheel du cœur est `py3-none-any` : un seul fichier pour tous les OS, tous les CPU et tout Python ≥ 3.8.

## 5. Appareils ARM en périphérie

Le cœur n'a besoin de rien d'autre que Python et ne contient aucun code compilé. Linux ARM64 est testé par l'exécution de tests hébergée ; les cartes ci-dessous n'ont **pas** été testées elles-mêmes (voir la [fiche produit](spec-card.md)). Remarques sur les cartes que nous visons :

| appareil | OS habituel | Python | remarques |
|---|---|---|---|
| NVIDIA Jetson AGX Thor | JetPack 7 (Ubuntu 24.04, aarch64) | 3.12 | wheels disponibles pour le cœur, crypto et parquet |
| NVIDIA Jetson Orin | JetPack 6 (Ubuntu 22.04) | 3.10 | comme ci-dessus |
| NVIDIA DGX Spark / GB10 | DGX OS (Ubuntu 24.04, aarch64) | 3.12 | comme ci-dessus |
| cartes Rockchip RK3588 | Debian 12 / Ubuntu 22.04 du fabricant, aarch64 | 3.11 / 3.10 | comme ci-dessus ; sur les espaces utilisateur 32 bits, n'utilisez que le cœur |
| Raspberry Pi 4/5 | Raspberry Pi OS 64 bits (Debian 12) | 3.11 | comme ci-dessus |
| images Alpine / musl | | | `cryptography` et `pyarrow` fournissent des wheels musllinux |

Recommandations pour l'usage en périphérie :

* Écrivez le magasin sur la mémoire flash locale, pas sur un partage réseau. La valeur par défaut `fsync="segment"`
  transmet chaque enregistrement à l'OS et fait un fsync à la rotation et à la fermeture ; sur les cartes qui perdent
  brutalement l'alimentation, utilisez `Recorder(..., fsync="always")`. Une dernière ligne tronquée est réparée et
  consignée (`seg.torn`) à l'ouverture suivante.
* Sur un stockage très lent, utilisez `Recorder(..., background=True)` pour que la journalisation ne bloque jamais la
  boucle, et `on_full="drop"` si vous préférez perdre des enregistrements plutôt que de vous arrêter (les pertes sont
  comptées).
* Exécutez le tableau de bord sur l'appareil et accédez-y par un tunnel SSH (`ssh -L 8765:127.0.0.1:8765 board`), jamais
  en le liant à une interface publique (vRSI le refuse de toute façon).
* Utilisez `vrsi export --incremental` et copiez les fichiers avec vos propres outils ; vRSI n'envoie rien sur le
  réseau, sauf le tableau d'indicateurs de `vrsi-center uplink` quand vous le démarrez ([Nœud central](center.md)).

## 6. Paquet Node.js / npm

Le paquet npm `@vrsi/vrsi` est un petit compagnon JavaScript sans dépendance. Il **n'installe pas Python** et n'a **aucun script
d'installation**.

```bash
npm install @vrsi/vrsi            # library: JCS, store reader, chain verifier, bitsets
npm install -g @vrsi/vrsi         # CLI
```

* `vrsi verify|cat|info` s'exécutent nativement dans Node (magasins non chiffrés ; les magasins chiffrés sont vérifiés au
  niveau du texte chiffré).
* Toute autre commande est transmise à `python -m vrsi`. Définissez `VRSI_PYTHON=/path/to/python` si le `python3`/`python`
  du `PATH` n'est pas celui où vRSI est installé.
* Nécessite Node.js 18 ou plus récent. Les deux paquets lisent les mêmes fichiers et réussissent la même suite de
  conformité.

## 7. Vérifier l'installation

```bash
vrsi --version
vrsi doctor             # Python, platform, optional modules, Argon2id support
vrsi demo /tmp/vrsi-demo && vrsi verify /tmp/vrsi-demo
python -c "import vrsi; print(vrsi.__version__)"
```

`vrsi doctor` affiche `cryptography: BROKEN` lorsque le paquet est installé mais que ses liaisons compilées ne se
chargent pas (constaté sur des préversions de Python) ; le chiffrement est alors désactivé et tout le reste continue de
fonctionner.

## 8. Désinstaller

```bash
python -m pip uninstall vrsi
```

Les magasins sont de simples répertoires ; supprimez-les vous-même. N'oubliez pas que la clé d'ancrage zero trust se
trouve hors du magasin, dans `~/.config/vrsi/anchor.key` (ou `VRSI_ANCHOR_KEY`).
