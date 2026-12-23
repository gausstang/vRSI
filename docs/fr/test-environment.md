# Exigences pour l'environnement de test

[English](../test-environment.md) · [简体中文](../zh-CN/test-environment.md) · [日本語](../ja/test-environment.md) · [한국어](../ko/test-environment.md) · [Español](../es/test-environment.md) · [Deutsch](../de/test-environment.md) · **Français**

Le cœur de vRSI est du Python pur sans dépendance ; l'environnement de test est donc réduit. **Ni GPU, ni modèle, ni clé
d'API, ni accès réseau ne sont nécessaires** pour aucun test ; la démonstration et les tests utilisent des données
simulées.

## 1. Minimum pour un contributeur

| composant | exigence |
|---|---|
| Python | n'importe quelle version de 3.8 à 3.14 (3.12 recommandé) |
| paquets pip | `pip install -e ".[dev]"` → pytest, pytest-cov, ruff, mypy (+ `jsonschema`, facultatif, pour les tests de schéma ; `gepa`, facultatif, pour les vraies recherches GEPA de `tests/adapters/test_gepa_live.py` ; nécessite Python 3.10 ou plus récent) |
| Node.js | 18, 20 ou 22 pour les tests du paquet npm (`cd npm && npm test`), aucune dépendance npm |
| disque / RAM | < 200 Mo de disque, < 512 Mo de RAM |
| durée | environ une minute pour la suite Python, quelques secondes pour la suite npm |
| OS | Linux, macOS ou Windows |

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check src tests scripts
mypy src
(cd npm && npm test)
```

## 2. Matrice complète de publication

Une version est testée sur chacune des cases ci-dessous. La CI (`.github/workflows/ci.yml`) exécute la partie hébergée
par GitHub ; le reste est exécuté à la main avec `scripts/test-matrix.sh` (qui utilise `uv` pour récupérer les
interpréteurs).

### Versions de Python × extras

| Python | cœur | `[crypto]` | `[parquet]` | état de 0.1.0 |
|---|---|---|---|---|
| 3.8 | ✔ | ✔ | – (les wheels pyarrow s'arrêtent à d'anciennes versions ; non requis) | réussi |
| 3.9 | ✔ | ✔ | facultatif | réussi (cœur, crypto) |
| 3.10 | ✔ | ✔ | ✔ | réussi (cœur, crypto) |
| 3.11 | ✔ | ✔ | ✔ | réussi (cœur, crypto) |
| 3.12 | ✔ | ✔ | ✔ | réussi (cœur, crypto) |
| 3.13 | ✔ | ✔ | ✔ | réussi (cœur, crypto) |
| 3.14 | ✔ | ✔ | ✔ | réussi (cœur, crypto) |
| 3.15 (préversion) | ✔ | échec toléré | échec toléré | cœur réussi ; les liaisons de `cryptography` ne fonctionnent pas encore, les tests crypto sont ignorés |
| PyPy 3.10 / 3.11 | ✔ | ✔ | – | **pas encore testé** |

Les tests Parquet (`tests/exporters/test_export.py::test_parquet*`) sont ignorés automatiquement lorsque `pyarrow` est absent ;
exécutez-les au moins sur un Python ≥ 3.11 par version.

### Systèmes d'exploitation × CPU

| plateforme | exécuteur / appareil | quoi exécuter |
|---|---|---|
| Linux x86-64 (glibc) | `ubuntu-latest` | matrice complète |
| Linux ARM64 | `ubuntu-24.04-arm` | 3.8, 3.12, 3.14 avec crypto |
| macOS ARM64 | `macos-latest` | 3.10, 3.14 |
| Windows x86-64 | `windows-latest` | 3.8, 3.12, 3.14 (exerce le verrouillage `msvcrt`, pas de permissions POSIX) |
| Linux musl | conteneur `python:3.12-alpine` | cœur + crypto |
| Périphérie (manuel, avant une publication) | NVIDIA Jetson AGX Thor (JetPack 7) ou GB10/DGX Spark ; une carte RK3588 (Debian 12) | `pytest -q`, `vrsi demo`, `vrsi verify`, `vrsi serve` consulté via `ssh -L` |

### Node.js

| Node | quoi |
|---|---|
| 18, 20, 22 | `npm test` (suite de conformité, vecteurs JCS, vérificateur) sous Linux ; 22 également sous Windows |

## 3. Ce que couvrent les suites

* **Tests unitaires et tests de propriétés** (`tests/`) : JSON canonique (vecteurs de la RFC 8785), monotonie des UUIDv7,
  bitsets, statistiques fusionnables, tests exacts, e-processus, écriture dans le magasin / réparation de fin tronquée /
  rotation / verrouillage, chiffrement (les deux AEAD, les deux KDF, destruction), schéma, API de l'enregistreur, niveaux
  de preuve E0–E4, règles de fuite de la réutilisation et comportement d'échec ouvert, exports et DDL, outils RGPD,
  tableau de bord (connexion, vérification de Host, CSP, verrouillage), codes de sortie de la CLI, politique zero trust.
* **Suite de conformité** (`conformance/`) : un magasin valide déterministe et six magasins altérés avec les verdicts
  attendus, plus des vecteurs de canonicalisation et de bitsets. Les implémentations Python et JavaScript doivent produire
  des résultats identiques. Régénérez-la avec `python scripts/make_conformance.py` ; le diff doit être vide.
* **Mode paquet installé** : `VRSI_TEST_INSTALLED=1 pytest` exécute les tests sur le wheel construit plutôt que sur
  `src/` (utilisé par `scripts/test-matrix.sh`), ce qui détecte les erreurs d'empaquetage.

## 4. Vérifications de construction et d'empaquetage (avant une publication)

```bash
python -m build                       # sdist + wheel
python -m twine check dist/*
python -m pip install dist/vrsi-*.whl && vrsi doctor
(cd npm && npm pack --dry-run)        # check the file list: no tests, no keys, no stores
```

## 5. Matériel pour les expériences de recherche (pas pour les tests)

Les suites de tests n'ont besoin de rien de tout cela. Pour les expériences de recherche construites sur vRSI, le projet
utilise une machine GB10 (128 Go de mémoire unifiée) et un ordinateur de bureau équipé d'une RTX 5070 Ti 16 Go. Les
utilisateurs de la bibliothèque n'ont besoin ni de l'une ni de l'autre : vRSI fonctionne sur un ordinateur portable sans
GPU ou sur une carte ARM.
