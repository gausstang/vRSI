# Fiche produit

[English](../spec-card.md) · [简体中文](../zh-CN/spec-card.md) · [日本語](../ja/spec-card.md) · [한국어](../ko/spec-card.md) · [Español](../es/spec-card.md) · [Deutsch](../de/spec-card.md) · **Français**

**vRSI 0.1.0a7** (alpha, publié le 2027-01-02) · fiche du 2027-01-02 · mise à jour à chaque modification
([engineering.md](engineering.md), R14) · ce qui a changé : [CHANGELOG](../../CHANGELOG.md)

« Mesuré » signifie ci-dessous : `python tools/audit/footprint.py` sur une machine cloud (4 cœurs virtuels Intel Xeon 2.30 GHz,
16 GB, Ubuntu 24.04, Python 3.13.18, disque local). D'autres machines donnent d'autres chiffres ; lancez le script sur la vôtre.

## 1. Systèmes et processeurs

| | état |
|---|---|
| Linux x86-64, CPython 3.8 à 3.14 | **testé** : toute la suite de tests le 2026-12-10 (3.13 à chaque modification) |
| CPython 3.15 (préversion) | cœur testé le 2026-12-10 ; chiffrement **non** (ses tests y sont sautés : `cryptography` ne se charge pas sous 3.15) |
| Linux ARM64, macOS (Apple silicon), Windows, Alpine (musl) | **testés** : toute la suite de tests dans l'exécution de tests hébergée du 2026-12-10 |
| Windows 11 (un PC) | installé et `vrsi skill install` utilisé le 2026-12-09 ; suite de tests non exécutée |
| ARM 32 bits, RISC-V, autres processeurs, PyPy | **non testés**. Aucun code compilé dans `vrsi`, donc rien de connu ne s'y oppose |
| Appareils embarqués et robots | non testés ; interfaces réservées seulement |

## 2. Configuration minimale

| | |
|---|---|
| Python | CPython 3.8 ou plus récent |
| Paquets requis | aucun (bibliothèque standard seulement) |
| Facultatif | `cryptography` (chiffrement au repos), `pyarrow` (export Parquet), `pyyaml` (lecture d'un tableau de scores PenguinHarness), `vrsi-center` (nœud central), Node.js 18 (lecteur npm) |
| Processeur | aucun minimum indiqué ; un cœur suffit pour les chiffres de la section 5 |
| Mémoire | environ 25 MiB pour un processus qui enregistre (section 4) ; le tableau de bord en demande davantage à mesure que le magasin grandit |
| Disque | 1.5 MB installé, plus le magasin (section 6) |
| Réseau, GPU | pas nécessaires |

## 3. Sécurité

| | |
|---|---|
| Réseau | `vrsi` ne se connecte à aucune autre machine et n'a pas de télémétrie ; le tableau de bord n'écoute que sur `127.0.0.1` / `::1` |
| Tableau de bord | connexion obligatoire (mot de passe stocké sous forme de hash scrypt salé) ; montre des données, n'en modifie aucune ; identifiants initiaux `admin` / `admin` **jusqu'à ce que vous les changiez** |
| Intégrité | journal à chaîne de hachage ; `vrsi verify` trouve toute modification, suppression, insertion et réordonnancement de lignes du journal |
| Données personnelles (RGPD) | pas de contenu brut par défaut (hashes et pseudonymes) ; commandes d'effacement et de conservation ; noms de machine et d'utilisateur gardés dans un fichier local effaçable, pas dans le journal |
| Chiffrement au repos | facultatif, désactivé par défaut (AES-256-GCM ou ChaCha20-Poly1305) |
| Mode strict zero trust | facultatif, désactivé par défaut |
| Journal | un seul format pour tout le paquet : les commandes l'écrivent sur la sortie d'erreur standard (heure UTC, niveau, logger, message ; `VRSI_LOG_FORMAT=json` pour un objet JSON par ligne) ; ni charges utiles, ni prompts, ni clés, ni mots de passe, ni adresses de clients ([debugging.md](debugging.md), « Le journal ») |
| Rapports de plantage | facultatif, désactivé par défaut ; un fichier JSON local par erreur inattendue, lisible par le seul propriétaire, sans nom de machine, nom d'utilisateur, chemins, enregistrements du journal ni secrets ; les 20 plus récents sont gardés ; jamais envoyés ([debugging.md](debugging.md), section 8) |
| Nœud central (`vrsi-center`) | paquet séparé ; TLS 1.3 avec certificats épinglés ; ne reçoit que la table des métriques, jamais le journal brut |
| Audit | audit de sécurité du 2026-12-08 : tous les constats corrigés sauf deux, qui restent ouverts : les identifiants par défaut (décision du responsable du projet) et les actions de build épinglées par tag, pas par hash |
| Limites connues | l'origine d'un paquet ne peut être vérifiée qu'avec le manifeste signé de sa publication, qui n'est pas dans le paquet (joint à la publication sur GitHub) ; hors mode strict, une réécriture du magasin entier n'est pas détectée ; le manifeste `vrsi.json` est hors de la chaîne de hachage |

Détails : [security.md](security.md), [gdpr.md](gdpr.md), [verify-package.md](verify-package.md).

## 4. Mémoire (mesurée)

Un candidat = un artefact + une évaluation de 200 items vrai/faux + une décision = 4 enregistrements.

| | 1,000 candidats | 10,000 | 100,000 |
|---|---|---|---|
| `import vrsi` | 17 MiB (l'interpréteur Python seul : 11 MiB) | idem | idem |
| Processus qui enregistre, pic | 25 MiB | 68 MiB | 507 MiB |
| `vrsi verify`, pic | 23 MiB | 68 MiB | 200 MiB |
| Tableau de bord avec le résumé chargé, pic | 62 MiB | 380 MiB | 3,572 MiB |

La mémoire croît avec l'exécution : environ 5 KB par candidat dans le processus qui enregistre et environ 35 KB par candidat dans le
tableau de bord, qui garde chaque enregistrement en mémoire. Un tableau de bord pour des exécutions au-delà de quelques dizaines de milliers de candidats demande une
machine dimensionnée pour cela. Chaque vérification de connexion prend environ 32 MiB pendant un instant (scrypt) ; deux au plus tournent à la fois.

**Limite de cette version alpha.** Le tableau de bord garde tout le magasin en mémoire et ne charge pas les détails à la demande : comptez
environ 35 KB par candidat, soit environ 3.5 GB pour 100,000 candidats. L'enregistrement et `vrsi verify` ne sont pas concernés.

## 5. Processeur (mesuré)

| | 1,000 candidats | 10,000 | 100,000 |
|---|---|---|---|
| Enregistrement, par candidat | 0.4 ms | 0.4 ms | 0.4 ms |
| `vrsi verify` | 0.2 s | 2 s | 20 s |
| Tableau de bord, premier résumé | 0.5 s | 4 s | 50 s |
| Tableau de bord laissé inactif 30 s | moins de 0.01 s | 0.02 s | 0.15 s |

L'enregistrement s'exécute dans le processus de la boucle, sur un cœur, sans thread propre sauf si `background=True` est
demandé. `import vrsi` prend environ 30 ms.

## 6. Stockage (mesuré)

| | |
|---|---|
| `vrsi` installé | 1.51 MB, 120 fichiers (wheel : 0.51 MB) |
| `vrsi-center` installé | 0.07 MB, 23 fichiers |
| Magasin | 2.2 KB par candidat tel que défini en section 4 (environ 0.55 KB par enregistrement) : 2.2 MB, 22 MB et 221 MB pour les trois tailles |
| Croissance | lignes JSON en ajout seul, dans des segments de 64 MB ; non compressé ; rien n'est supprimé sauf si vous lancez les commandes d'effacement ou de conservation |

## 7. Non mesuré

Mémoire et processeur utilisés par `vrsi-center`, par le chiffrement et par les exports ; toute machine autre que
celle ci-dessus ; chiffres pour Windows, macOS et ARM ; vraies boucles avec appels de modèle (la boucle mesurée
enregistre des résultats préparés).

## 8. Périmètre : ce qu'il fait et ce qu'il ne fait pas

| | état dans cette version |
|---|---|
| Boucles à évaluation bornée (un ensemble fixe d'items, un score) | **pris en charge** ; le tableau de bord, la vue par item et les comparaisons sont faits pour cela |
| Modèles appelés par une API ; modèles de texte et de vision-langage évalués sur des items | **pris en charge** ; vRSI n'appelle aucun modèle et n'a besoin ni de GPU, ni de modèle local, ni de clé d'API |
| Entraînement (ajustement fin complet, LoRA, QLoRA) et appels d'outils | **pris en charge**, enregistrés en direct ou importés ; un appel d'outil peut indiquer si le modèle l'a demandé ou si un programme écrit par le modèle l'a fait (programmatic tool calling), et de quelle exécution de code il s'agit |
| Optimisation de noyaux (exactitude et latence de chaque version du noyau par forme de test) | **pris en charge** via le modèle `kernel-opt` ([guide](kernel-optimisation.md)) ; vRSI ne compile, n'exécute ni ne chronomètre aucun noyau et n'a besoin d'aucune bibliothèque GPU |
| Journaux d'expériences de boucles autoresearch (`results.tsv` de karpathy/autoresearch, `.auto/log.jsonl` de pi-autoresearch) | **importés après coup** ([guide](adapters.md), section 4) : `results.tsv` exécuté sur le fichier d'une session réelle (karpathy/autoresearch au commit `228791fb`, opencode 2.6.7, 2026-12-22) ; `.auto/log.jsonl` expérimental, pas encore exécuté sur un journal écrit par pi-autoresearch ; le journal ne contient pas de code, donc les id d'artefact sont des hachages d'id de commit ou de numéros d'exécution |
| Une recherche GEPA en cours | **enregistrée en direct** via les `callbacks` de GEPA ([guide](adapters.md), section 5) ; exécuté avec GEPA 0.1.4 sur une tâche jouet sans modèle de langage, pas encore avec un modèle de langage ni dans DSPy |
| Évaluations d'un `scoreboard.yaml` PenguinHarness | **importées après coup, expérimental** ([guide](adapters.md), section 6) : le score de chaque exécution par cas, aucune moyenne stockée ; testé avec le tableau de scores d'exemple fourni dans `@penguinharness/rsi-workbench` 0.2.0, pas encore exécuté sur un tableau de scores écrit par une vraie évaluation ; aucune décision (le fichier n'en contient pas) |
| Programmes d'un checkpoint OpenEvolve (et de sa trace d'évolution) et d'un `programs.sqlite` ShinkaEvolve | **importés après coup** ([guide](adapters.md), section 7) : hachages du code, lignée, un nombre par programme et par métrique, le meilleur programme du framework ; exécuté avec OpenEvolve 0.4.1 et ShinkaEvolve 0.0.8 sur une tâche jouet avec un substitut du modèle de langage, pas encore avec un vrai modèle de langage ni une vraie tâche. **Également suivi pendant que la recherche tourne** (`vrsi watch`, un processus séparé qui lit les mêmes fichiers et ne change rien à la recherche) : lancé à côté d'une recherche OpenEvolve 0.4.1 en cours sur la tâche jouet ; ShinkaEvolve seulement dans des tests |
| Fichiers de validation par échantillon d'un entraînement verl (`validation_data_dir`) | **importés après coup** ([guide](adapters.md), section 8) : chaque échantillon au fil des pas d'entraînement, aucune courbe ; exécuté sur les fichiers d'un entraînement verl 0.11.0.dev (commit `531dd74a`, 2026-12-22) dans lequel verl a noté chaque échantillon 0, et l'appariement score-échantillon vérifié sur les mêmes fichiers notés de nouveau avec le propre évaluateur de verl |
| Boucles ouvertes (sans évaluation fixe ; guidées par la nouveauté ou par une archive) | peuvent être enregistrées ; le tableau de bord n'a **aucune vue** de la nouveauté, de la couverture de l'archive ou de la diversité des comportements |
| Robots, modèles incarnés vision-langage-action, appareils en périphérie | **interfaces réservées seulement**, rien d'implémenté : pas d'adaptateur ; les trajectoires d'action, les données de capteurs et les épisodes sur robot réel ne sont pas enregistrés |
| Adaptateur prêt à l'emploi pour les appels des SDK d'OpenAI ou d'Anthropic | aucun ; une ligne `rec.model_call(...)` après chaque appel |
| Juger, décider pour la boucle, la piloter | jamais, par conception |

Premiers pas : [démarrage rapide](quickstart.md).
