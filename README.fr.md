# vRSI — Auto-amélioration récursive visible et vérifiable

**Un flux de données local, sans dépendance, infalsifiable et visuel pour les boucles d’IA qui s’améliorent elles-mêmes.**

[English](README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Deutsch](README.de.md) · **Français**

[Démarrage rapide](docs/fr/quickstart.md) · [Installation](docs/fr/installation.md) · [Format de données](docs/fr/data-format.md) · [Entraînement et appels d'outils](docs/fr/adapters.md) ·
[SDK d'adaptateurs](docs/fr/adapter-sdk.md) ·
[Assistants de programmation](docs/fr/coding-tools.md) ·
[Modèles](docs/fr/templates.md) · [Optimisation de noyaux](docs/fr/kernel-optimisation.md) ·
[Nœud central](docs/fr/center.md) ·
[Débogage](docs/fr/debugging.md) · [Sécurité et zero trust](docs/fr/security.md) · [RGPD](docs/fr/gdpr.md) ·
[Environnement de test](docs/fr/test-environment.md) ·
[Vérifier un paquet](docs/fr/verify-package.md) · [Ingénierie](docs/fr/engineering.md) ·
[Fiche produit](docs/fr/spec-card.md) · [FAQ](docs/fr/faq.md)

> État : **0.1.0a7 (alpha)**. Le format de données `vrsi/0.1` est un brouillon ; les versions mineures n'ajoutent que des champs facultatifs.

**Sommaire :** [Description](#description) · [Ce que vRSI sait faire et ne sait pas faire](#ce-que-vrsi-sait-faire-et-ne-sait-pas-faire) ·
[Prérequis](#prérequis) · [Installation](#installation) · [Mode d'emploi](#mode-demploi) ·
[Informations sur le code](#informations-sur-le-code) · [Informations sur les données](#informations-sur-les-données) ·
[Méthodologie](#méthodologie) · [Niveaux de preuve](#niveaux-de-preuve) · [CLI](#cli) · [Développement](#développement) ·
[Citation](#citation) · [Licence et contribution](#licence-et-contribution)

## Description

Une boucle d'auto-amélioration récursive (RSI) propose un candidat (un prompt, une mémoire, une compétence, une
configuration, un adaptateur...), l'évalue élément par élément, puis l'accepte ou le rejette. vRSI enregistre cette boucle
sous la forme d'un journal en ajout seul, chaîné par hachage, et répond à deux questions sur lesquelles toute boucle finit
tôt ou tard par se tromper :

1. **Que s’est-il passé exactement ?** Chaque évaluation est conservée item par item, de sorte que chaque décision est montrée
   avec les faits qui la sous-tendent : scores sur toutes les partitions côte à côte, items gagnés et perdus, valeurs p. vRSI
   enregistre et rapporte ces faits fidèlement ; il ne juge pas si le modèle s’est amélioré. Les niveaux de preuve E0 à E4 sont
   une interprétation facultative, clairement signalée, désactivée par défaut.
2. **La boucle peut-elle réutiliser son propre historique sans se tromper elle-même ?** Un mode de réutilisation, à activer
   explicitement, sert des requêtes en lecture seule (pull) liées à un instantané (cache d'évaluations, sélection des
   parents tenant compte de l'incertitude, éléments réparés/cassés, garde anti-régression) selon des règles de fuite
   propres à chaque partition ; le holdout n'est accessible que par une porte réussite/échec soumise à un budget.

## Ce que vRSI sait faire et ne sait pas faire

Valable pour 0.1.0a7. Le même tableau figure sur la [fiche produit](docs/fr/spec-card.md), section 8.

**Il sait, aujourd'hui**

* Enregistrer une boucle d'auto-amélioration de n'importe quelle longueur comme un journal vérifiable : candidats avec
  leur lignée, évaluations item par item, décisions, appels de modèles (nombres de jetons seulement), entraînements et
  appels d'outils. Le format ne fixe ni nombre de tours ni point final.
* Travailler avec tout modèle que vous appelez par une API (OpenAI, Anthropic, un serveur local, n'importe quel
  autre). vRSI n'appelle jamais de modèle lui-même et n'a besoin ni de GPU, ni de modèle local, ni de clé d'API : votre
  boucle fait les appels et remet les résultats.
* Montrer la boucle : un tableau de bord local et un rapport HTML hors ligne avec les scores sur chaque partition, le
  même item d'une évaluation à l'autre (faux d'abord, juste ensuite), un automate d'états de l'exécution, et chaque
  nombre traçable jusqu'à ses lignes du journal.
* Enregistrer aussi bien des modèles de texte que des modèles vision-langage, lorsqu'ils sont évalués sur un ensemble
  d'items et que la boucle change ensuite un prompt, une mémoire, une skill, une configuration ou les poids.
* Enregistrer l'entraînement (ajustement fin complet, LoRA, QLoRA) et importer des répertoires d'entraînement terminés,
  des journaux de nombres par pas et des résultats de lm-evaluation-harness ([guide](docs/fr/adapters.md)).
* Enregistrer une recherche GEPA en cours via ses callbacks, et importer le journal d'expériences d'une boucle
  autoresearch ([guide](docs/fr/adapters.md), sections 4 et 5).
* Enregistrer l'optimisation de noyaux : chaque version du noyau avec son exactitude et sa latence par forme de test,
  via le modèle `kernel-opt` ([guide](docs/fr/kernel-optimisation.md)). vRSI ne compile, n'exécute ni ne chronomètre aucun noyau.
* Vérifier un magasin (`vrsi verify`), l'exporter (JSON Lines, CSV, SQLite, Parquet, Grafana) et n'envoyer que des
  métriques à un nœud central avec le paquet séparé `vrsi-center`.

**Il convient le mieux**

Aux boucles à évaluation bornée : un ensemble fixe d'items et un score. Le tableau de bord, la vue par item et les
comparaisons sont construits autour de « évaluer sur un ensemble fixe d'items ».

**Il ne sait pas, aujourd'hui**

| | état |
|---|---|
| Robots, modèles incarnés vision-langage-action, appareils en périphérie | **Interfaces réservées seulement, rien d'implémenté.** Un tel modèle peut être noté avec le type `other` et vos propres champs `x` avec espace de noms, mais il n'y a pas d'adaptateur, et les trajectoires d'action, les données de capteurs et les épisodes sur robot réel ne sont pas enregistrés |
| Boucles ouvertes (sans évaluation fixe ; guidées par la nouveauté ou par une archive) | Le déroulement peut être enregistré, mais le tableau de bord n'a **aucune vue** de la nouveauté, de la couverture de l'archive ou de la diversité des comportements |
| Adaptateur prêt à l'emploi pour les appels des SDK d'OpenAI ou d'Anthropic | Aucun : vous ajoutez une ligne, `rec.model_call(...)`, après chaque appel |
| Très grandes exécutions dans le tableau de bord | Le tableau de bord garde tout le magasin en mémoire, environ 35 KB par candidat (environ 3.5 GB pour 100,000 candidats). L'enregistrement et `vrsi verify` ne sont pas concernés |
| Juger, décider, piloter | Jamais. vRSI ne juge pas si le modèle s'est amélioré, n'accepte ni ne rejette à la place de votre boucle, et le tableau de bord n'a aucun bouton de commande. C'est voulu et cela le restera |
| Service hébergé, télémétrie | Aucun. vRSI n'est ni un service hébergé, ni un framework d'agents, ni un optimiseur |

vRSI n'est pas un conseil juridique : vous restez le responsable du traitement de vos données.

## Principes

* **Local par défaut.** Pas de télémétrie, pas de vérification de mises à jour. Le tableau de bord du magasin ne se lie
  qu'à `127.0.0.1` / `::1`. Rien n'est envoyé nulle part tant que vous ne démarrez pas `vrsi-center uplink`, qui n'envoie que
  des nombres au nœud central que vous indiquez.
* **Non intrusif.** Le mode observation (par défaut) ne renvoie jamais rien à la boucle ; l'enveloppe d'évaluateur renvoie
  exactement ce que votre évaluateur a renvoyé ; les échecs d'enregistrement peuvent être rendus non fatals.
* **Minimisation des données par défaut.** Le texte brut n'est jamais journalisé. Les identifiants d'éléments sont par
  défaut des pseudonymes HMAC. Magasin de charges utiles facultatif, avec des clés par personne concernée et un effacement
  cryptographique. Un registre au titre de l'art. 30 du RGPD est généré.
* **Vérifiable.** Lignes JSON canoniques selon la RFC 8785, chaîne SHA-256 à travers les segments, points de contrôle, un
  JSON Schema et une suite de conformité que les implémentations Python et JavaScript réussissent toutes deux octet pour
  octet.
* **Portable.** Bibliothèque standard Python pure, Python 3.8 à 3.15 (CPython ; PyPy devrait fonctionner mais n'est pas encore testé), x86-64 et ARM64 (Raspberry Pi, RK3588,
  Jetson), Linux, macOS et Windows. Extras facultatifs : `crypto` (chiffrement), `parquet` (export pour Spark/Hive).
* **Zero trust, quand vous le voulez.** Un mode strict (désactivé par défaut, pour que le débogage reste simple) revérifie
  à chaque lecture, ancre l'historique avec une clé conservée hors du magasin, impose le moindre privilège et échoue en
  mode fermé.

## Prérequis

| | |
|---|---|
| Python | CPython 3.8 à 3.15. PyPy devrait fonctionner mais n'est pas testé |
| Paquets Python requis | **aucun** : le cœur n'utilise que la bibliothèque standard |
| Paquets Python facultatifs | `cryptography>=49` (`>=47` sous Python 3.8) pour le chiffrement au repos, extra `crypto` ; `pyarrow>=14.0.1` pour l'export Parquet, extra `parquet` ; `pyyaml>=6.0.1` pour lire un tableau de scores PenguinHarness, extra `yaml` ; le paquet séparé `vrsi-center` pour le nœud central |
| Node.js (facultatif) | 18 ou plus récent, uniquement pour le paquet npm `@vrsi/vrsi` (un second vérificateur indépendant) ; il n'a aucune dépendance |
| Système d'exploitation | Linux, macOS, Windows ; x86-64 et ARM64 |
| Matériel | ni GPU, ni réseau, ni modèle, ni clé d'API ; un cœur de processeur et environ 25 MiB de mémoire pour un processus qui enregistre ; 1.4 MB sur disque plus le magasin (chiffres mesurés : [fiche produit](docs/fr/spec-card.md)) |
| Développement | `pip install -e ".[dev]"` ajoute pytest, pytest-cov, ruff, mypy, build, twine, bandit et pip-audit |

## Installation

```bash
pip install --pre vrsi                    # core: no dependencies (--pre because the version is an alpha)
uv pip install --prerelease=allow vrsi    # the same with uv
pip install --pre "vrsi[crypto]"          # + optional at-rest encryption (cryptography)
pip install --pre "vrsi[parquet]"         # + Parquet export (pyarrow)
pip install --pre "vrsi[yaml]"            # + reading YAML files such as a PenguinHarness scoreboard (PyYAML)
npm install @vrsi/vrsi                    # Node.js verifier + CLI front-end (forwards to Python)
```

Premiers pas en cinq minutes : [docs/fr/quickstart.md](docs/fr/quickstart.md).
Détails, installations hors ligne et appareils en périphérie : [docs/fr/installation.md](docs/fr/installation.md).

## Mode d'emploi

Un parcours plus long, y compris plusieurs processus qui écrivent dans un même magasin, se trouve dans [docs/fr/quickstart.md](docs/fr/quickstart.md).

### 1. L'essayer sans GPU, sans modèle et sans clé d'API

```bash
vrsi demo ./demo-store          # a simulated RSI run (synthetic data, labelled simulated=true)
vrsi verify ./demo-store        # check chain, schema, sequence, checkpoints
vrsi serve ./demo-store         # local read-only dashboard; open the printed URL and log in (new: admin / admin)
vrsi report ./demo-store --out report.html   # self-contained offline HTML report
vrsi report ./demo-store --aggregate-only --out overview.html   # cross-run counts only, no hashes
# dashboard, report and command line speak en, zh-CN, ja, ko, es, de, fr: switch in the page, or set --lang / VRSI_LANG
```

Le tableau de bord, le rapport et la sortie de la ligne de commande existent en en, zh-CN, ja, ko, es, de et fr : changez
de langue dans la page, ou utilisez `--lang` ou la variable d'environnement `VRSI_LANG`.

### 2. L'utiliser dans votre boucle

```python
import vrsi

with vrsi.Recorder("./vrsi-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                 # ids are pseudonymised (HMAC) by default
    parent = rec.artifact(prompt_v1, kind="prompt")       # only the SHA-256 is stored, never the text
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)   # list[bool] -> bitset; ints -> counts; floats -> scores

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)
    rec.model_call("openai", "gpt-x", response=api_response)  # token usage only, never messages

    dev_facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # per split: n, scores, gained, lost, p, ci
    accept = dev_facts["effect"] > 0 and dev_facts["p"] < 0.05           # the loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

### 3. Envelopper un évaluateur existant sans changer son comportement

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

### 4. Mode de réutilisation (à activer explicitement, par fonction)

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

### 5. Charger les données enregistrées

Un magasin est un répertoire de simples fichiers JSON Lines (`log/NNNNNN.jsonl`, un enregistrement par ligne) et peut
être lu avec n'importe quel lecteur JSON. Pour le lire avec des vérifications, ou le transmettre à d'autres outils :

```bash
vrsi verify ./vrsi-store --json                        # integrity check first (exit code 1 on failure)
vrsi cat ./vrsi-store --type eval                      # the records of one type
vrsi export ./vrsi-store --format csv --out ./export   # also jsonl, sqlite, parquet, grafana; with SQL table definitions
vrsi metrics ./vrsi-store --out metrics.csv            # numbers only, one table
```

```python
import csv, glob                                       # any tool that reads CSV works the same way
for path in sorted(glob.glob("export/eval-*.csv")):    # one file per record type and range of sequence numbers
    with open(path, newline="", encoding="utf-8-sig") as f:
        evals = list(csv.DictReader(f))
```

Les champs de chaque type d'enregistrement sont spécifiés dans [docs/fr/data-format.md](docs/fr/data-format.md) et dans
le JSON Schema [schema/vrsi-0.1.schema.json](schema/vrsi-0.1.schema.json).

### 6. Importer ce qu'un framework a déjà écrit

Les répertoires d'entraînements terminés, les échantillons de lm-evaluation-harness, les journaux autoresearch, les
tableaux de scores PenguinHarness, les checkpoints OpenEvolve, les bases de données ShinkaEvolve et les fichiers de
validation de verl se lisent avec les commandes `vrsi import-*` du tableau [CLI](#cli) ([guide](docs/fr/adapters.md)).

## Niveaux de preuve

Les niveaux de preuve sont **l’interprétation de vRSI** des faits enregistrés, ils n’en font pas partie et sont **désactivés
par défaut** : le journal, le tableau de bord et le rapport ne contiennent alors que des faits (verdicts, scores par partition,
items gagnés et perdus, valeurs p). On les active avec `Recorder(..., interpret=True)` (enregistre le niveau avec chaque
décision), l’interrupteur « Afficher l’interprétation de vRSI » du tableau de bord, `vrsi serve --interpretation` /
`vrsi report --interpretation` ou `vrsi evidence`. Partout où un niveau est affiché, il est signalé comme interprétation de vRSI.

| niveau | signification |
|---|---|
| E0 | le candidat a une évaluation (estimation ponctuelle seulement) |
| E1 | gain apparié positif sur une partition autre que le holdout ; la partition qui compte le plus d'items décide, de sorte qu'un gain sur un mini-lot contredit par un ensemble plus grand reste à E0 |
| E2 | le gain sur dev est significatif : test exact des signes (binaire) ou t apparié (continu), p < α et IC au-dessus de 0 (p ajusté lorsqu'une famille de candidats est déclarée). Pour une métrique déclarée `exact`, un gain positif suffit |
| E3 | ≥ 2 réplicats dev avec des graines distinctes, chacun positif, résultat fusionné significatif |
| E4 | significatif sur le holdout, dans la limite du budget de holdout déclaré |

Chaque résultat de preuve indique **pourquoi le niveau suivant n'est pas atteint**, de sorte que le tableau de bord peut
vous dire exactement quoi exécuter ensuite.

## CLI

| commande | rôle |
|---|---|
| `vrsi init STORE [--encrypt]` | créer un magasin |
| `vrsi verify STORE [--json]` | vérifier la chaîne, la forme canonique, le schéma, la séquence, les segments et les points de contrôle (code de sortie 1 en cas d'échec) |
| `vrsi cat STORE [--type T] [--since N] [--until N]` | afficher les enregistrements |
| `vrsi items STORE --metric M` | le même item d'une évaluation à l'autre : son résultat enregistré dans chacune, dans l'ordre du journal |
| `vrsi compare STORE --cand H --base H --metric M` | faits enregistrés d’un candidat par rapport à une base, toutes les partitions côte à côte |
| `vrsi evidence STORE --cand H --base H --metric M` | les mêmes faits, plus l’interprétation de vRSI (niveau de preuve) |
| `vrsi export STORE --format jsonl\|csv\|sqlite\|parquet\|grafana --out DIR [--incremental]` | fichiers pour MySQL, Postgres, Hive/Spark, Grafana |
| `vrsi serve STORE` / `vrsi report STORE` | tableau de bord local / rapport HTML hors ligne |
| `vrsi import-adapter STORE DIR --run R [--quant-bits 4]` | importe un répertoire d'adaptateur PEFT (LoRA, QLoRA) : réglages, courbe de perte, hachage du fichier de poids |
| `vrsi import-train STORE DIR --run R [--base-model NAME]` | importe le répertoire de sortie d'un affinage complet : courbe de perte, hachage du fichier de poids |
| `vrsi import-scalars STORE FILE --run R [--step COLUMN] [--train ID]` | importe un journal d'entraînement de nombres par pas depuis un fichier JSONL ou CSV |
| `vrsi import-lm-eval STORE FILE --run R --artifact ID --split SPLIT` | importe les résultats par document depuis un fichier d'échantillons de lm-evaluation-harness |
| `vrsi import-autoresearch STORE FILE --run R [--descriptions]` | importer le journal d'expériences d'une boucle autoresearch (`results.tsv` ou `.auto/log.jsonl`) : expériences, mesures, conserver ou rejeter ([guide](docs/fr/adapters.md)) |
| `vrsi import-penguin STORE scoreboard.yaml --run R` | importer les évaluations d'un tableau de scores PenguinHarness : le score de chaque exécution par cas, aucune moyenne stockée ; nécessite `vrsi[yaml]` ([guide](docs/fr/adapters.md)) |
| `vrsi import-openevolve STORE CHECKPOINT --run R [--trace FILE]` | importer les programmes d'un checkpoint OpenEvolve : hachages du code, lignée, un score par programme ; la trace ajoute les programmes que le checkpoint a perdus ([guide](docs/fr/adapters.md)) |
| `vrsi import-shinka STORE programs.sqlite --run R` | importer les programmes d'une base de données ShinkaEvolve : hachages du code, lignée, score et exactitude par programme ([guide](docs/fr/adapters.md)) |
| `vrsi watch STORE openevolve\|shinka PATH --run R` | suivre depuis un processus séparé les fichiers d'une recherche OpenEvolve ou ShinkaEvolve en cours et enregistrer ce qui est nouveau ; la recherche n'est pas modifiée ([guide](docs/fr/adapters.md)) |
| `vrsi import-verl STORE DIR --run R` | importer les fichiers de validation par échantillon d'un entraînement verl (`<step>.jsonl`) : chaque échantillon au fil des pas d'entraînement ([guide](docs/fr/adapters.md)) |
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | démarre un nouvel adaptateur : une classe d'adaptateur et son test de contrat ([guide](docs/fr/adapter-sdk.md)) |
| `vrsi adapter list` | liste les adaptateurs enregistrés par les paquets installés |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | liste, affiche, copie, importe, exporte et utilise des modèles : un fichier CSV par type de boucle RSI ([guide](docs/fr/templates.md)) |
| `vrsi skill list\|install\|plugin\|navigator` | écrire `navigator.md`, le fichier unique qui explique à tout assistant de programmation comment utiliser vRSI, ou placer les skills vRSI pour assistants de programmation (enregistrer une boucle, écrire un adaptateur) là où Codex, Claude Code, WorkBuddy, opencode, VS Code, Trae, Antigravity ou Gemini CLI les lisent, ou les écrire sous forme de plugin ([guide](docs/fr/coding-tools.md)) |
| `vrsi metrics STORE [--out FILE]` | les indicateurs du magasin en un tableau CSV : uniquement des nombres, rien du contenu d'un enregistrement |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | nœud central pour de nombreux sous-nœuds, l'émetteur sur un sous-nœud, et une clé avec certificat pour le lien entre eux ([guide](docs/fr/center.md)) |
| `vrsi hook claude-code STORE --settings` | enregistre les appels d'outils de Claude Code via ses hooks ([guide](docs/fr/adapters.md)) |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | outils RGPD |
| `vrsi zerotrust status\|harden [STORE]` | état et durcissement zero trust |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | schéma, DDL SQL, vérification de l'environnement, exécution simulée |
| `vrsi crash-report list` / `show` / `delete` | lire et supprimer les rapports de plantage locaux (désactivés par défaut ; activez-les avec `VRSI_CRASH_DUMP=1`, rien n'est envoyé) |

`python -m vrsi ...` fonctionne partout où `vrsi` fonctionne. Options globales : `--zero-trust`, `--require-encryption`, `--crash-dump`.

## Informations sur le code

vRSI est écrit en Python (bibliothèque standard uniquement), avec un second vérificateur en JavaScript. Organisation des sources :

| chemin | contenu |
|---|---|
| `src/vrsi/core/` | l'enregistreur (`recorder.py`), le magasin en ajout seul chaîné par hachage (`store.py`), le JSON canonique RFC 8785 (`canonical.py`), hachages, pseudonymes et identifiants UUIDv7 (`ids.py`), ensembles de bits d'éléments (`bitset.py`), statistiques appariées (`stats.py`), faits enregistrés par partition (`facts.py`), contrôles de schéma (`schema.py`), outils RGPD (`gdpr.py`), magasin de contenu facultatif (`payload.py`) |
| `src/vrsi/cli/` | la ligne de commande `vrsi` |
| `src/vrsi/dashboard/` | le serveur local du tableau de bord, le diagramme du processus et sa machine à états, le rapport hors ligne ; fichiers web dans `static/` |
| `src/vrsi/adapters/`, `src/vrsi/hooks/`, `src/vrsi/sdk/` | importateurs et adaptateurs en direct pour les outils d'entraînement et les frameworks RSI, le hook Claude Code, le SDK d'adaptateurs et son test de contrat |
| `src/vrsi/exporters/`, `src/vrsi/metrics/` | export vers JSON Lines, CSV, SQLite, Parquet et Grafana ; la table des métriques |
| `src/vrsi/interpret/`, `src/vrsi/reuse/` | niveaux de preuve facultatifs et mode de réutilisation à activer explicitement, tous deux hors du cœur |
| `src/vrsi/security/` | connexion, mode zéro confiance, chiffrement facultatif |
| `src/vrsi/templates/`, `src/vrsi/icons/`, `src/vrsi/skill/`, `src/vrsi/locale/` | modèles par type de boucle RSI (un fichier CSV chacun), icônes, skills pour assistants de programmation, messages en 7 langues |
| `packages/vrsi-center/` | paquet séparé : nœud central, envoi des métriques, certificats pour la liaison TLS 1.3 |
| `npm/` | paquet Node.js `@vrsi/vrsi` : lecteur et vérificateur, interface en ligne de commande |
| `schema/`, `conformance/` | JSON Schema du format ; suite de conformité que les deux implémentations doivent réussir |
| `examples/` | boucles exécutables : `live_selftrain` (CPU), `live_llm` (un serveur de modèles local), `kernel_opt` |
| `tests/` | suite pytest ; `tests/adapters/data/` contient des fichiers d'outils réels utilisés comme données de test |
| `tools/` | audit des changements, audit de robustesse et d'empreinte, manifeste et signature de version, contrôle des paquets, rejeu de l'article 1.0 |
| `audit/` | un enregistrement de changement revu par changement, et la base de référence de tous les fichiers audités |

## Informations sur les données

vRSI est un logiciel, pas un jeu de données. Il ne fournit aucune donnée d'entraînement ou d'évaluation et n'en collecte
aucune. Les données qu'il traite sont l'enregistrement que votre propre boucle écrit dans un magasin local. Le dépôt
contient ces fichiers de données :

| données | où | ce que c'est |
|---|---|---|
| Exécution simulée | créée par `vrsi demo STORE` | une exécution RSI synthétique (264 enregistrements), chaque enregistrement marqué `simulated=true` ; uniquement pour essayer vRSI |
| Suite de conformité | `conformance/` | un magasin valide (31 enregistrements en 2 segments, sa tête de chaîne finale et ses types d'enregistrement dans `valid/basic.expected.json`), six magasins dont la vérification doit échouer (champ modifié, ligne supprimée, lignes permutées, ligne non canonique, fin arrachée, checkpoint tronqué) et des vecteurs de test de canonicalisation et d'ensembles de bits ; générés par `scripts/make_conformance.py` |
| Données de test d'outils réels | `tests/adapters/data/` | fichiers écrits par de vrais outils (transformers, lm-evaluation-harness, autoresearch, verl, OpenEvolve, ShinkaEvolve, PenguinHarness) ou construits à la main sous leur forme ; l'origine, la version et la licence de chaque fichier figurent dans son [README](tests/adapters/data/README.md) |

Ce qu'un magasin contient de votre exécution : les hachages SHA-256 des candidats (jamais leur texte), les identifiants
d'éléments sous forme de pseudonymes HMAC (par défaut), le résultat par élément de chaque évaluation, les décisions, les
nombres de tokens des appels de modèle, les chiffres des entraînements et les métadonnées des appels d'outils. Le texte
brut n'est jamais écrit dans le journal. Le nom d'hôte, le nom d'utilisateur et les répertoires vont dans un fichier de
contexte local effaçable, hors du journal. Format : [docs/fr/data-format.md](docs/fr/data-format.md) ; protection des
données : [docs/fr/gdpr.md](docs/fr/gdpr.md).

Les résultats des tests présentés dans l'article sur vRSI sont archivés séparément sur Zenodo :
[doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## Méthodologie

vRSI enregistre et rend compte ; il ne décide pas. Ce qui arrive aux données, dans l'ordre :

1. **Enregistrement.** La boucle appelle le `Recorder` (ou un adaptateur l'appelle). Un candidat est stocké comme le
   SHA-256 de son contenu, avec ses parents et l'opération qui l'a produit. Une évaluation est stockée élément par
   élément, alignée sur un index d'éléments déclaré : les booléens comme ensemble de bits, les entiers comme comptages,
   les flottants comme scores. Les identifiants d'éléments sont remplacés par des pseudonymes HMAC avec une clé gardée
   dans le répertoire `keys/` du magasin.
2. **Encodage.** Chaque enregistrement est une ligne de JSON canonique (RFC 8785, nombres comme dans RFC 7493) avec un
   identifiant UUIDv7, un numéro de séquence et `prev`, le SHA-256 de la ligne précédente. Les lignes sont ajoutées à des
   fichiers de segment, et chaque segment est fermé par un enregistrement de checkpoint. L'écriture est verrouillée à un
   seul écrivain par magasin.
3. **Vérification.** `vrsi verify` lit chaque ligne et contrôle, dans l'ordre : JSON valide, octets canoniques, `prev`
   égal au hachage de la ligne précédente, numéros de séquence, schéma, structure des segments et checkpoints. Toute
   ligne modifiée, supprimée, insérée ou réordonnée, ainsi qu'une fin arrachée, est signalée. Les vérificateurs Python et
   JavaScript sont écrits séparément et réussissent tous deux la suite de conformité octet par octet.
4. **Faits.** Pour un candidat et sa base sur les mêmes éléments, vRSI apparie les résultats élément par élément et
   rapporte, par partition : le nombre d'éléments, les deux scores, les éléments gagnés et perdus, la différence moyenne
   avec son intervalle à 95 % et une valeur p unilatérale : le test exact des signes (McNemar) sur les paires discordantes
   pour les métriques binaires, le test t apparié pour les continues. Quand la boucle déclare une famille de candidats,
   le p ajusté par Benjamini-Hochberg est aussi affiché. Les statistiques sont stockées sous forme fusionnable (comptages
   et sommes), de sorte que les résultats de plusieurs exécutions peuvent être combinés.
5. **Affichage et export.** Le tableau de bord, le rapport hors ligne, `vrsi items` et les exports sont calculés à
   partir du journal seul ; chaque nombre renvoie aux lignes du journal dont il provient. Les niveaux de preuve sont une
   lecture facultative de ces faits et sont signalés comme interprétation de vRSI.

La règle de décision de la boucle reste dans la boucle : vRSI enregistre la décision qu'elle a prise, il n'en prend jamais.

## Comment vRSI est conçu

vRSI tient des enregistrements que d'autres doivent pouvoir vérifier ; son ingénierie est donc vérifiable elle
aussi. Chaque exigence du [manuel d'ingénierie](docs/fr/engineering.md) nomme le test ou l'outil qui la fait
respecter, et un test échoue si une exigence perd son contrôle.

* **Chaque changement est audité.** Un changement ne peut être enregistré que si les tests, le lint, la vérification
  stricte des types et une analyse de sécurité passent ; il est ensuite relu par quelqu'un d'autre que son auteur. La
  CI et le hook pre-push refusent tout fichier dont aucun enregistrement de changement ne rend compte
  ([`audit/`](audit/), `tools/change_audit/`).
* **Chaque changement met à jour la fiche produit et les notes de version**, ou son enregistrement dit pourquoi il
  les laisse telles quelles ([spec-card.md](docs/fr/spec-card.md), [CHANGELOG.md](CHANGELOG.md)).
* **Une seule règle de sortie.** Une commande écrit son résultat sur la sortie standard et ses erreurs sur la sortie
  d'erreur standard ; tout le reste passe par le `logging` de Python dans un seul format, en texte ou en JSON. Des
  règles de lint bloquent les appels `print` égarés.
* **Le format ne peut pas dériver.** La CI régénère le JSON Schema et la suite de conformité de journaux valides et
  falsifiés, et échoue à la moindre différence.
* **Testé tel que les utilisateurs l'installent.** Les tests tournent sur la wheel construite, avec Python 3.8 à
  3.14 sous Linux (x86-64 et ARM64), macOS et Windows, sur Alpine (musl), et les tests JavaScript sur Node 18 à 22.
* **Le cœur reste petit et local.** Aucune dépendance tierce et aucun code qui contacte une autre machine dans le
  cœur ; un test de structure fixe quel paquet peut importer quoi.
* **Versions vérifiables.** Chaque version est accompagnée d'un manifeste signé ; un script qui n'a besoin que de la
  bibliothèque standard vérifie qu'un paquet est complet, inchangé et vient des mainteneurs
  ([verify-package.md](docs/fr/verify-package.md)).
* **Prêt pour les assistants de programmation.** Des skills pour les outils de programmation courants expliquent
  comment utiliser vRSI et comment écrire un adaptateur ([coding-tools.md](docs/fr/coding-tools.md)).

## Développement

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

Voir [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) et [docs/fr/test-environment.md](docs/fr/test-environment.md).

## Citation

Si vous utilisez vRSI dans vos recherches, veuillez citer l'archive du logiciel. Les métadonnées de citation sont dans
[CITATION.cff](CITATION.cff) (GitHub les affiche sous « Cite this repository »).

```bibtex
@software{vrsi,
  author    = {{vRSI contributors}},
  title     = {{vRSI: Visible and Verifiable Recursive Self-Improvement}},
  version   = {0.1.0a4},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25225469},
  url       = {https://github.com/gausstang/vRSI}
}
```

Résultats de tests publiés avec le logiciel : [doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## Licence et contribution

vRSI est distribué sous la Apache License 2.0. Voir [LICENSE](LICENSE) et [NOTICE](NOTICE).

Les contributions sont les bienvenues. [CONTRIBUTING.md](CONTRIBUTING.md) explique la mise en place de l'environnement de
développement, les contrôles qu'un changement doit réussir (tests, ruff, mypy, bandit) et l'enregistrement de changement
dont chaque changement a besoin ([docs/fr/engineering.md](docs/fr/engineering.md)). Signalez les bogues et demandez des
fonctionnalités via le [gestionnaire de tickets](https://github.com/gausstang/vRSI/issues) ; signalez les problèmes de
sécurité en privé, comme décrit dans [SECURITY.md](SECURITY.md).
