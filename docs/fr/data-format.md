# Spécification du format de données vRSI, `vrsi/0.1`

[English](../data-format.md) · [简体中文](../zh-CN/data-format.md) · [日本語](../ja/data-format.md) · [한국어](../ko/data-format.md) · [Español](../es/data-format.md) · [Deutsch](../de/data-format.md) · **Français**

État : **brouillon, normatif pour vRSI 0.1.x**. Les mots-clés MUST, MUST NOT, SHOULD et MAY sont employés au sens de la RFC 2119.
Ce document est une traduction. S'il diffère de la [version anglaise](../data-format.md), le texte anglais fait foi.

Le schéma lisible par machine est [`schema/vrsi-0.1.schema.json`](../../schema/vrsi-0.1.schema.json) (JSON Schema draft 2020-12),
généré à partir de `src/vrsi/core/schema.py`. La suite de conformité, indépendante du langage, se trouve dans [`conformance/`](../../conformance).

## 1. Objectifs

Le format enregistre le flux de données d'une boucle d'auto-amélioration récursive (RSI) : les candidats (artefacts), leur
lignée, les résultats d'évaluation par élément, les statistiques appariées, les décisions d'acceptation/de rejet, les
métadonnées des appels de modèle et les lectures que fait une boucle lorsqu'elle réutilise les données. Il est conçu pour
être :

* **Révélateur d'altération** : un journal en ajout seul, chaîné par hachage ; toute modification, suppression,
  réorganisation ou troncature est détectable.
* **Minimal et compatible avec le RGPD** : pas de texte brut par défaut ; les identifiants susceptibles de se rapporter à
  une personne sont des pseudonymes à clé.
* **Portable** : des lignes JSON en UTF-8 sous la forme canonique de la RFC 8785 ; pas d'ordre d'octets de la machine, pas
  de pickle, pas d'encodage propre à une bibliothèque. Un journal écrit sur une carte ARM se vérifie octet pour octet sur
  x86 et dans tout langage disposant de SHA-256.
* **Fusionnable** : chaque statistique de synthèse est une somme, si bien que les données de nombreuses exécutions ou
  machines s'agrègent avec `GROUP BY ... SUM()`.
* **Neutre vis-à-vis des modèles et des fournisseurs** : les appels de modèle sont décrits par des métadonnées normalisées,
  mises en correspondance avec les noms d'OpenTelemetry GenAI.

## 2. Organisation du magasin

Un *magasin* est un répertoire :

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
spool/                   appels d'outils qu'un hook a signalés et qui ne sont pas encore dans le journal (docs/fr/adapters.md)
hook-errors.log          une ligne par appel de hook échoué : heure, événement, classe d'exception
.lock                    single-writer lock file
.gitignore               ignores keys/, payload/, index files, .lock
```

Les noms des fichiers de segment sont six chiffres décimaux commençant à `000001`, sans trou. Un nouveau segment est
ouvert lorsque le segment courant dépasse `segment_max_bytes` (64 MiB par défaut) et chaque fois qu'un écrivain démarre
(un écrivain n'ajoute jamais à un segment qu'il n'a pas créé).

### 2.1 Manifeste `vrsi.json`

| clé | type | signification |
|---|---|---|
| `format` | chaîne | `"vrsi/0.1"` |
| `store` | chaîne UUIDv7 | identifiant du magasin, écrit aussi dans chaque enregistrement `seg` |
| `created` | chaîne d'horodatage | date de création (§3.4) |
| `writer` | chaîne | logiciel qui a créé le magasin |
| `segment_max_bytes` | entier | seuil de rotation |
| `enc` | objet ou `null` | configuration du chiffrement (§8) ; `null` en l'absence de chiffrement |
| `payload` | objet | `{"enabled": bool, "encrypted": bool}` |

Le manifeste est de la configuration, pas une preuve. Les vérificateurs ne doivent pas (MUST NOT) s'y fier pour les
décisions d'intégrité (voir §9).

### 2.2 Fichier annexe de point de contrôle `NNNNNN.ckpt`

Objet JSON écrit à la fermeture d'un segment : `seg`, `lines` (nombre de lignes, enregistrement de point de contrôle
compris), `bytes`, `last` (SHA-256 en hexadécimal de la dernière ligne du segment), `next_seq` et, en mode zero trust,
`mac` (§9). Un vérificateur doit (MUST) signaler une erreur lorsqu'un fichier annexe existe et que son `last` ou son
`lines` ne concorde pas avec le segment. Il devrait (SHOULD) aussi signaler un fichier annexe qui n'est pas un objet
JSON, ou dont `seg`, `bytes` ou `next_seq` ne concorde pas avec le segment.

## 3. Lignes et encodage

### 3.1 JSON canonique

Chaque ligne est un objet JSON sérialisé selon le **JSON Canonicalization Scheme, RFC 8785**, encodé en UTF-8 et suivi
d'un unique `\n` (0x0A). Il n'y a ni BOM ni `\r`. Par conséquent :

* les clés d'objet sont triées par unités de code UTF-16 ; aucun espace n'est émis ;
* les chaînes n'échappent que `"`, `\` et U+0000-U+001F (formes courtes `\b \f \n \r \t`, sinon `\u00xx` en hexadécimal
  minuscule) ;
* les nombres utilisent la forme de `Number.prototype.toString` d'ECMAScript (`1`, `0.1`, `1e+21`, `5e-324` ; `-0` s'écrit
  `0`).

Un vérificateur doit (MUST) resérialiser chaque ligne analysée et la rejeter si les octets diffèrent. Les analyseurs
doivent (MUST) rejeter les clés en double.

### 3.2 Nombres (I-JSON, RFC 7493)

* Les entiers doivent (MUST) vérifier `|n| <= 2^53 - 1`. Les entiers plus grands doivent (MUST) être encodés sous forme de
  chaînes décimales (comme l'est `tns`). Cela inclut les valeurs entières dans `(2^53-1, 1e21)`, que la RFC 8785
  imprimerait comme de simples chiffres.
* `NaN`, `Infinity` et `-Infinity` ne doivent pas (MUST NOT) apparaître.
* Les non-entiers sont des binary64 IEEE 754.

### 3.3 Hachages et identifiants

| forme | motif | usage |
|---|---|---|
| hachage de contenu | `sha256:` + 64 caractères hexadécimaux minuscules | SHA-256 sans clé d'un contenu non personnel : code, modèles de prompt, configurations, poids |
| pseudonyme | `hmac:` + 64 caractères hexadécimaux minuscules | HMAC-SHA256 avec la `keys/pseudonym.key` du magasin ; pour tout ce qui peut se rapporter à une personne |
| hachage de chaîne | 64 caractères hexadécimaux minuscules | SHA-256 d'une ligne brute (`prev`, `last`) |
| identifiant d'enregistrement | UUIDv7 (RFC 9562), en minuscules, avec tirets | unique globalement, ordonné dans le temps ; clé d'idempotence pour les exports |

Les données pseudonymisées restent des données personnelles (lignes directrices 01/2025 du CEPD). La clé de pseudonymes ne
doit pas (MUST NOT) être écrite dans le journal, les exports ou les rapports. `run.pkey` porte une empreinte
(`sha256("vrsi-pkey-fp|" || key)`) afin que les consommateurs puissent savoir si deux magasins partagent un domaine de
pseudonymes sans connaître la clé.

### 3.4 Temps

`ts` est en UTC, sous la forme exacte `YYYY-MM-DDTHH:MM:SS.nnnnnnnnnZ` (nanosecondes, toujours 9 chiffres). `tns` est le
même instant en nanosecondes entières depuis l'époque Unix, écrit sous forme de **chaîne** décimale (il dépasse 2^53). Ils
doivent (MUST) concorder.

### 3.5 Bitsets

Les résultats binaires par élément sont des bitsets. L'élément *i* (position à partir de 0 dans l'index d'éléments) est le
bit `i mod 8` (bit de poids faible en premier) de l'octet `floor(i / 8)`. La chaîne d'octets compte `ceil(n / 8)` octets ;
les bits de remplissage au-delà de `n` doivent (MUST) être à zéro. Dans le format d'échange, c'est du base64 standard avec
remplissage (RFC 4648 §4). Exemple : `n = 10`, éléments {0, 3, 8} positionnés : octets `09 01`, base64 `CQE=`.

## 4. Chaîne de hachage et numéros de séquence

* `seq` est un compteur global et sans trou sur l'ensemble du magasin, commençant à 0. Il sert aussi d'**instantané** :
  « le magasin à l'instantané *s* » désigne tous les enregistrements avec `seq < s`. Le journal étant en ajout seul, un
  instantané ne change jamais.
* `prev` est le SHA-256 (hexadécimal) des **octets bruts de la ligne précédente** (sans son saut de ligne), y compris
  par-delà les limites de segment. La première ligne du magasin a `prev` = 64 zéros.
* Le hachage est calculé sur la ligne exactement telle qu'elle est stockée : pour les enregistrements chiffrés, sur
  l'enveloppe de texte chiffré (§8).

Un vérificateur doit (MUST) contrôler, dans l'ordre des lignes : objet JSON valide ; octets canoniques ; `prev` égal au
hachage de la ligne précédente ; `seq` égal au compteur attendu ; validité vis-à-vis du schéma (§6) ; `id` unique ;
structure des segments (§5).

## 5. Structure des segments

* La ligne 1 de chaque segment doit (MUST) être un enregistrement `seg` dont le `seg` est égal au numéro du fichier et
  dont le `store` est égal à l'identifiant du manifeste.
* Un segment fermé se termine par un enregistrement `checkpoint` ; aucun enregistrement ne peut le suivre dans ce segment.
  `count` est le nombre de lignes du segment avant le point de contrôle ; `last` est le hachage de la ligne qui le précède
  (égal au `prev` du point de contrôle).
* Un segment sans point de contrôle est soit le segment actif (le dernier), soit un segment laissé par un écrivain qui
  s'est interrompu. Ce dernier cas est signalé comme un avertissement, pas comme une erreur, car la chaîne prouve toujours
  son contenu.
* **Fin tronquée** : si un écrivain s'est interrompu au milieu d'une ligne, les derniers octets du dernier segment n'ont
  pas de saut de ligne. Ils n'ont jamais été validés. L'écrivain suivant les tronque et consigne
  `{"seg", "bytes", "sha256"}` des octets retirés dans le champ `torn` du nouvel enregistrement `seg`. Avant réparation, un
  vérificateur signale la fin tronquée comme une erreur.

## 6. Enregistrements

### 6.1 Enveloppe (tous les enregistrements)

| champ | type | obligatoire | signification |
|---|---|---|---|
| `v` | `"vrsi/0.1"` | oui | version du format |
| `t` | chaîne | oui | type d'enregistrement (§6.2) |
| `id` | UUIDv7 | oui | identifiant unique de l'enregistrement |
| `run` | nom | oui (sauf `seg`, `checkpoint`) | identifiant de l'exécution ; `[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}` |
| `seq` | entier | oui | numéro de séquence global (§4) |
| `ts`, `tns` | chaîne | oui | temps (§3.4) |
| `prev` | hex64 | oui | hachage de chaîne (§4) |
| `pd` | `none` / `pseudo` / `ref` | oui | classe de données personnelles : aucune ; contient des pseudonymes ; contient des références de charges utiles |
| `src` | `obs` / `inf` / `imp` | oui | provenance : observé en direct ; inféré par un adaptateur ; importé après coup |
| `x` | objet | non | extensions, clés `namespace/name` (p. ex. `org.example/notes`), 32 au plus |
| `inferred` | liste de noms de champ | non | champs de cet enregistrement que l'adaptateur a déduits au lieu de les observer ; chacun DOIT être un champ présent dans l'enregistrement, champs d'enveloppe exclus |

**Rigueur.** Les champs inconnus sont des erreurs. Les valeurs inconnues sont **omises**, jamais remplies par des valeurs
par défaut (n'écrivez pas de `tok.cache_r` plutôt que d'écrire `0` lorsqu'un fournisseur ne le communique pas). Les
enregistrements sont immuables ; les corrections sont de nouveaux enregistrements.

Règles pour `pd` : un enregistrement contenant une valeur `hmac:` doit (MUST) avoir `pd` = `pseudo` (ou `ref`) ; un
enregistrement contenant une référence de charge utile doit (MUST) avoir `pd` = `ref`.

### 6.2 Types d'enregistrement

#### `seg` — en-tête de segment (écrit par le magasin)
| champ | type | oblig. | signification |
|---|---|---|---|
| `seg` | entier ≥ 1 | oui | numéro de segment |
| `store` | UUIDv7 | oui | identifiant du magasin |
| `writer` | chaîne ≤128 | oui | logiciel d'écriture et environnement d'exécution |
| `enc` | `{alg, kid, dek}` | non | présent dans les magasins chiffrés : algorithme, identifiant de clé, SHA-256 du fichier de clé enveloppée |
| `anchored` | booléen | non | zero trust : le point de contrôle de ce segment porte un MAC d'ancrage |
| `torn` | `{seg, bytes, sha256}` | non | octets non validés retirés du segment précédent |

#### `run` — déclaration d'exécution
| champ | type | oblig. | signification |
|---|---|---|---|
| `mode` | `observe` / `reuse` | oui | observe = vRSI ne renvoie jamais rien à la boucle ; reuse = requêtes en lecture seule (pull) activées |
| `name` | chaîne ≤256 | non | libellé lisible |
| `framework` | `{name, version}` | non | le système RSI observé |
| `reuse` | liste de fonctions | non | fonctions de réutilisation activées (§7) ; doit (MUST) être vide en mode observe |
| `metrics` | liste de `{name, lower_is_better, score_type, min?, max?, exact?}` | non | déclarations de métriques ; `score_type` ∈ binary, continuous, levels. `exact: true` déclare que le score est déterministe et que les items de dev constituent la cible complète, et non un échantillon (par exemple une seule instance d'optimisation) ; un gain positif sur dev donne alors E2 sans test de significativité, et E2 est le niveau le plus élevé |
| `holdout_budget` | entier | non | nombre d'utilisations comptées du holdout autorisées (§7.3) |
| `budget` | objet | non | ce que la boucle a reçu au départ : n'importe lesquels de `usd`, `tokens`, `evals`, `secs`, `iterations` (au moins un) ; voir `run_end` |
| `retention_days` | entier | non | durée de conservation des charges utiles |
| `seed` | entier | non | graine de l'exécution |
| `config` | hachage de contenu | non | hachage de la configuration de l'exécution |
| `pkey` | hachage de contenu | non | empreinte de la clé de pseudonymes (§3.3) |
| `labels` | table nom→chaîne ≤256 | non | étiquettes libres (n'y mettez pas de données personnelles) |
| `latents` | liste de `{space, dtype, shape, encoder, layer?, pooling?}` | non | déclarations d'espaces latents (§6.3) |

#### `item_index` — liste ordonnée des éléments d'une partition
| champ | type | oblig. | signification |
|---|---|---|---|
| `split` | `[a-z][a-z0-9_-]{0,31}` | oui | `search`, `dev` et `holdout` ont des règles de fuite définies (§7.2) ; d'autres sont permises |
| `ver` | entier ≥ 1 | oui | version au sein de (run, split) |
| `n` | entier | oui | nombre d'éléments ; doit (MUST) être égal à `len(items)` |
| `items` | liste | oui | identifiants d'éléments : pseudonymes par défaut, ou identifiants publics lorsque `pd` = `none` |
| `hash` | hachage de contenu | oui | SHA-256 du JSON canonique de `items` |

Le bit *i* de tout résultat qui référence cet index correspond à l'élément `items[i]`.

#### `artifact` — candidat
| champ | type | oblig. | signification |
|---|---|---|---|
| `hash` | hachage de contenu ou pseudonyme | oui | adresse par contenu du candidat ; le contenu lui-même n'est jamais stocké |
| `kind` | prompt, memory, skill, config, code, weights, adapter, workflow, data, other | oui | |
| `parents` | liste d'identifiants (≤64) | oui | arêtes de lignée ; ne doit pas (MUST NOT) contenir `hash` |
| `op` | nom | non | opérateur qui l'a produit (mutation, crossover, reflect, ...) |
| `gen` | entier | non | génération |
| `ctx` | hachage de contenu | non | hachage du contexte du proposeur |
| `label` | chaîne ≤200 | non | libellé lisible |
| `size` | entier | non | taille du contenu en octets |
| `train` | UUIDv7 | non | id de l'enregistrement `train` de l'entraînement qui a produit cet artefact |
| `shown` | liste d'ids (≤64) | non | autres artefacts enregistrés montrés au proposeur quand il a produit celui-ci, **en plus de ses parents** : inspirations, exemples tirés d'une archive ou d'une liste des meilleurs candidats. NE DOIT contenir ni `hash` ni un id de `parents` ; les ids sont uniques. Absent = l'écrivain ne le dit pas |

#### `eval` — une évaluation d'un artefact sur un index d'éléments
| champ | type | oblig. | signification |
|---|---|---|---|
| `artifact` | identifiant | oui | artefact évalué |
| `evaluator` | chaîne ≤256 | oui | identifiant de l'évaluateur (un hachage de contenu est recommandé) ; les lecteurs avertissent quand deux évaluations appariées en nomment des différents ([debugging.md](debugging.md) section 12) |
| `split`, `index` | partition, UUIDv7 | oui | nom de la partition et `id` de l'enregistrement `item_index` |
| `metric` | nom | oui | |
| `n` | entier | oui | égal au `n` de l'index |
| `k` | entier ≥ 1 | oui | échantillons par élément |
| `bits` / `counts` / `scores` | | exactement un, sauf en cas d'échec | résultats par élément : bitset (exige `k` = 1) ; nombres de succès 0..k ; nombres. Absents quand l'évaluation a échoué |
| `mask` | bitset | non | éléments réellement évalués ; absent = tous |
| `seed` | entier | non | graine du réplicat (le niveau de preuve E3 exige ≥2 graines distinctes) |
| `mean` | nombre | oui, sauf en cas d'échec | moyenne sur les éléments évalués (comptes : succès / (k · éléments)). Absent quand l'évaluation a échoué |
| `cost` | `{usd, secs, tok_in, tok_out}` | non | |
| `outcome` | `ok` / `error` / `timeout` / `invalid` / `infra` | non | comment l'évaluation s'est terminée ; absent = `ok`. Toute autre valeur signifie que le candidat n'a **obtenu aucun score** |
| `error` | nom de classe ≤128 | non | classe ou type de l'erreur qui a mis fin à une évaluation échouée (`ZeroDivisionError`, `TimeoutError`) ; jamais le message. Seulement avec un `outcome` autre que `ok` |
| `attempt` | int ≥ 1 | non | quelle tentative sur ces items cette évaluation enregistre ; 1 = la première. Absent = l'écrivain ne le dit pas |
| `after` | UUIDv7 | non | `id` de l'enregistrement `eval` de la tentative que celle-ci suit ; seulement avec `attempt` ≥ 2 |
| `feedback` | `{kind, items?, hints?}` | non | ce qui a été montré au système évalué à propos de la tentative précédente avant qu'il réessaie ; seulement avec `attempt` ≥ 2 |

**Tentatives et retour.** Une boucle qui laisse le système répondre à un item, lui montre quelque chose et le laisse
répondre de nouveau écrit un `eval` par tentative : le même `artifact` et le même index d'items, `attempt` 1, 2, ...,
chaque tentative ultérieure nommant la précédente dans `after`. `feedback.kind` vaut `none` (redemandé, rien montré),
`verdict` (on lui a seulement dit si c'était juste), `error` (un message d'erreur ou la sortie du vérificateur), `hint`
(un indice), `reference` (la réponse de référence), `critique` (un avis d'un modèle ou d'une personne) ou `other`.
`feedback.items` est un bitset des items auxquels quelque chose a été montré ; absent = l'écrivain ne dit pas
lesquels. `feedback.hints` donne, pour exactement ces items dans l'ordre de l'index, le hash de contenu (ou le
pseudonyme, alors `pd` = `pseudo`) de ce qui a été montré à chacun. Le texte d'un indice n'est jamais stocké. Ces
champs sont des faits que la boucle rapporte ; vRSI n'en déduit rien et ne compare les tentatives que par les
résultats enregistrés.

**Échec avant un score.** Un candidat dont l'évaluation s'est terminée sans résultat est enregistré comme un `eval`
avec un `outcome` autre que `ok` : `error` (il a levé une erreur ou s'est terminé en erreur), `timeout` (il a manqué
de temps), `invalid` (un contrôle l'a refusé avant qu'il soit noté, par exemple il ne compilait pas ou une garde l'a
rejeté) ou `infra` (la machine ou un service a défailli, pas le candidat). Un tel enregistrement n'a ni `bits`,
`counts`, `scores`, `mask`, ni `mean` : un score que le framework n'a écrit que pour signifier « pas de résultat »
(par exemple 0.0) n'est pas enregistré comme score. `error` nomme la classe ou le type de l'erreur ; le message n'est
jamais stocké, car il peut contenir des données personnelles ou le contenu du candidat. Les lecteurs gardent les
évaluations échouées à part des évaluations notées : ils les comptent (combien de candidats ont échoué, et comment)
et les excluent de toute moyenne, comparaison et statistique. L'échec de quelques éléments dans une évaluation qui a
bien produit des résultats reste dans les résultats tel que l'évaluateur l'a noté. Une proposition qui n'a produit
aucun candidat n'a pas d'`artifact` à évaluer et n'est pas un `eval` ; elle compte dans `family_size` (§ `decision`).

#### `stats` — statistiques appariées fusionnables, `d_i = cand_i − base_i`
`base`, `cand`, `split`, `metric`, `index`, `n`, `sum_d` (Σd), `sum_d2` (Σd²), `n10` (base juste, candidat faux),
`n01` (candidat juste, base fausse), facultativement `log_e` (logarithme de la e-valeur), `e_n`, `evals` (identifiants de l'évaluation de la base et de celle du candidat utilisées, dans cet ordre ; les anciens journaux ne citent que celle du candidat). Pour les métriques où plus petit est meilleur, le signe de la différence est inversé,
de sorte que positif signifie toujours « le candidat est meilleur ». `base` doit (MUST) différer de `cand` ;
`n10 + n01 ≤ n`. Tous les champs sauf `log_e` s'additionnent composante par composante lors d'une fusion.
Un enregistrement `stats` référencé par une `decision` décrit une seule comparaison appariée sur l'unique `index` qu'il
nomme ; les réplicats fusionnés pour le niveau de preuve E3 n'y sont pas écrits.

#### `decision`
`artifact`, `verdict` (accept / reject / hold), `by` (rsi / human / gate), facultativement `base`, `gate`, `evidence`
(E0–E4), `stats` (identifiant de l'enregistrement `stats`), `reason` (≤500 caractères ; pas de données personnelles),
`holdout_left`, `family`, `family_size`, `p_adj`. vRSI enregistre la décision de la boucle ; il ne la prend pas.

`evidence` est **l’interprétation de vRSI** des faits enregistrés, et non un fait enregistré. Il est absent par défaut : un
rédacteur NE DOIT PAS (MUST NOT) l’écrire sauf si l’interprétation a été explicitement activée (`Recorder(interpret=True)`).
Les lecteurs NE DOIVENT PAS (MUST NOT) l’exiger et DOIVENT (MUST) le présenter comme une interprétation, à part des faits
(`verdict`, `stats`, `p_adj`, les enregistrements `eval`). Un lecteur peut calculer un niveau à partir des faits sur demande ; il
utilise alors son propre `alpha` (0.05 par défaut), qui peut différer de celui utilisé pour un niveau stocké.

**Plusieurs candidats par étape.** Lorsqu'une boucle teste plusieurs candidats contre la même base en une étape (un tour
du proposeur, un lot), les décisions de cette étape partagent un nom de `family`. `family_size` (≥ 1) est le nombre
d'hypothèses de l'étape, **y compris les propositions qui n'ont produit aucun candidat** (elles comptent pour p = 1), de
sorte que la correction peut être recalculée à partir du seul journal. `p_adj` est la valeur p unilatérale sur dev de
`artifact`, ajustée par Benjamini–Hochberg au sein de la famille. Lorsque `p_adj` est présent, le niveau de preuve E2 exige
`p_adj ≤ alpha` (le niveau propre à la boucle, p. ex. son `q` de BH) au lieu du `p < alpha` d'un test unique ; sans
famille, E2 est un test unique et surestime la preuve lorsque de nombreux candidats sont essayés.

**Sélection sur l'ensemble d'une exécution.** Lorsque la boucle choisit finalement son meilleur candidat sur la partition
dev, enregistrez ce choix comme une décision supplémentaire (le meilleur candidat contre l'artefact de départ) dont la
`family` contient tous les candidats évalués sur cette partition. E2 pour le choix final utilise alors la valeur p
ajustée pour la sélection.

**Gains contredits.** E1 exige un gain apparié positif sur une partition autre que le holdout. Lorsque plusieurs de ces
partitions ont une comparaison appariée, celle qui compte le plus d'items décide (dev l'emporte en cas d'égalité). Un
gain sur une partition plus petite (par exemple un mini-lot de 3 items) que la partition plus grande ne confirme pas
reste à E0, et le résultat de preuve porte `contradicted: true`.

#### `model_call` — métadonnées d'un appel de LLM
| champ | attribut OTel GenAI | signification |
|---|---|---|
| `provider` | `gen_ai.provider.name` | normalisé : openai, anthropic, gcp.gemini, deepseek, mistral_ai, local, ... |
| `model` / `model_resp` | `gen_ai.request.model` / `gen_ai.response.model` | modèle demandé et modèle réel |
| `tok.in` | `gen_ai.usage.input_tokens` | **inclut** l'entrée mise en cache (`input_tokens` d'Anthropic + lecture du cache + écriture du cache) |
| `tok.out` | `gen_ai.usage.output_tokens` | |
| `tok.cache_r` / `tok.cache_w` | `gen_ai.usage.cache_read.input_tokens` / `cache_creation.input_tokens` | |
| `tok.reason` | `gen_ai.usage.reasoning.output_tokens` | |
| `params` | attributs de la requête | temperature, top_p, top_k, max_tokens, seed, reasoning_effort |
| `finish`, `latency_ms` | attributs de la réponse | |
| `msgs_ref` | (messages) | référence de charge utile uniquement ; le texte des messages n'est jamais dans le journal |
| `engine`, `weights_hash`, `role`, `artifact`, `cost` | — | moteur d'inférence, hachage des poids locaux, proposeur/évaluateur/juge, artefact associé |

#### `train` — début d'un entraînement (ajustement fin complet, LoRA, QLoRA ...)
Tous les champs sont facultatifs : un champ absent n'a pas été observé. vRSI ne stocke aucune étiquette de méthode. Un objet `peft` indique qu'un adaptateur a été entraîné ; `peft.type` `LORA` avec un objet `quant` est ce qu'on appelle couramment QLoRA.

| champ | type | signification |
|---|---|---|
| `base` | id | id d'artefact des poids de départ |
| `base_model` | string ≤256 | nom du modèle de base tel que l'outil d'entraînement l'a donné ; d'un chemin local, seulement le dernier composant |
| `base_rev` | string ≤128 | révision du modèle de base |
| `trainer` | {name, version} | bibliothèque d'entraînement |
| `peft` | object | réglages de l'adaptateur : `type` (obligatoire, p. ex. `LORA`), `r`, `alpha`, `dropout`, `targets` (modules cibles), `bias`, `task`, `dora`, `rslora`, `save` (modules_to_save), `config` (SHA-256 de `adapter_config.json`) |
| `quant` | object | quantification du modèle de base pendant l'entraînement : `bits` (obligatoire), `type` (p. ex. `nf4`), `double`, `compute`, `lib` |
| `hp` | object | hyperparamètres : `lr`, `epochs`, `max_steps`, `batch`, `grad_accum`, `weight_decay`, `warmup`, `optimizer`, `scheduler`, `max_grad_norm`, `precision`, `seed` |
| `data` | object | données d'entraînement : `n` (nombre d'exemples), `fingerprint`, `artifact` (id d'un artefact `data` enregistré) ; jamais les exemples |
| `params` | object | nombres de paramètres : `total`, `trainable` |
| `steps` | int | pas d'optimisation prévus |
| `device` | string ≤64 | appareil sur lequel se trouvait le modèle |
| `label` | string ≤200 | étiquette humaine |

#### `train_log` — valeurs journalisées par un entraînement à un pas
| champ | type | signification |
|---|---|---|
| `train` | UUIDv7 | id de l'enregistrement `train` |
| `step` | int | pas d'optimisation |
| `epoch` | number | époque (peut être fractionnaire) |
| `metrics` | {name: number} | valeurs journalisées par nom (`loss`, `learning_rate`, `grad_norm`, `eval_loss`, ...) |
| `nonfinite` | list of names | noms des valeurs qui étaient NaN ou infinies ; JSON ne peut pas contenir un tel nombre, le nom est donc conservé |

#### `train_end` — un entraînement a signalé sa fin
Un enregistrement `train` sans enregistrement `train_end` n'a pas signalé sa fin : plantage, arrêt forcé, ou encore en cours.

| champ | type | signification |
|---|---|---|
| `train` | UUIDv7 | id de l'enregistrement `train` |
| `outcome` | enum | `ok` ou `error` |
| `steps` | int | pas d'optimisation effectués |
| `epoch` | number | époque (peut être fractionnaire) |
| `secs` | number | secondes écoulées |
| `error` | string ≤128 | nom de la classe de l'exception quand `outcome` vaut `error` ; jamais le message |

#### `tool_call` — un appel d'outil d'un harness d'agent
Les arguments et les résultats ne sont jamais stockés. `args`, `result`, `session`, `call` et `parent` sont des pseudonymes HMAC (§3.3), donc `pd` vaut `pseudo` quand l'un d'eux est présent. Des valeurs `args` égales signifient des entrées égales.

**Appels faits depuis du code (programmatic tool calling).** Un modèle peut écrire un programme qui appelle des outils, par exemple avec le programmatic tool calling de l'API Claude, où chaque bloc `tool_use` d'un tel appel nomme l'exécution de code dans `caller.tool_id`. Le programme reçoit les résultats ; seule sa propre sortie entre dans le contexte du modèle. `via` `code` marque un tel appel et `parent` contient le hachage à clé de l'id de l'exécution de code, de sorte que `parent` est égal au `call` de l'enregistrement propre de cette exécution quand le harness l'enregistre avec son id. Sans `via`, le journal ne dit pas comment l'appel a été fait.

| champ | type | signification |
|---|---|---|
| `harness` | name | nom du harness, p. ex. `claude-code` |
| `tool` | string ≤256 | nom de l'outil tel que le harness le nomme |
| `server` | string ≤128 | serveur MCP qui fournit l'outil |
| `agent` | string ≤128 | type d'agent ou de sous-agent qui a fait l'appel |
| `outcome` | enum | `ok` (exécuté et retourné), `error` (exécuté et échoué), `denied` (refusé avant exécution) |
| `interrupt` | bool | l'échec était une interruption, pas une erreur signalée par l'outil |
| `session` | pseudonym | pseudonyme de l'id de session du harness |
| `call` | pseudonym | pseudonyme de l'id d'appel du harness |
| `args`, `args_size` | pseudonym, int | pseudonyme et taille en octets des arguments sérialisés |
| `result`, `result_size` | pseudonym, int | pseudonyme et taille en octets du résultat sérialisé |
| `latency_ms` | number | durée mesurée par le harness |
| `artifact` | id | candidat que l'agent exécutait, s'il est connu |
| `via` | enum | `direct` (le modèle a demandé l'appel) ou `code` (un programme écrit par le modèle a fait l'appel ; son résultat est allé à ce programme, pas dans le contexte du modèle) |
| `parent` | pseudonyme | pseudonyme de l'id, selon le harness, de l'exécution de code qui a fait l'appel ; seulement avec `via` `code` |
| `at` | string (ns) | temps Unix en ns auquel le harness a signalé l'appel, quand l'enregistrement a été écrit plus tard (spool du hook) |

#### `run_end` — la boucle a indiqué comment l'exécution s'est terminée
Une exécution sans enregistrement `run_end` n'a pas signalé sa fin : elle a planté, a été tuée, tourne encore ou son framework ne le dit pas. L'enregistrement n'est écrit que lorsque la boucle dit que l'exécution s'est terminée (`Recorder.end(...)` ou un adaptateur qui voit l'événement de fin du framework), jamais parce qu'un recorder a été fermé. Une exécution reprise qui se termine à nouveau écrit un autre `run_end` ; le dernier compte.

| champ | type | signification |
|---|---|---|
| `outcome` | enum | `done` (la propre règle d'arrêt de la boucle), `budget` (la boucle dit qu'un budget est épuisé), `stopped` (arrêtée de l'extérieur) ou `error` |
| `error` | string ≤128 | nom de classe de l'exception quand `outcome` vaut `error` ; jamais le message |
| `best` | id d'artefact | l'artefact que la boucle a choisi à la fin, quand elle en nomme un |
| `used` | objet | ce que l'exécution a utilisé, dans les unités de `run.budget` : `usd`, `tokens`, `evals`, `secs`, `iterations` (au moins un) |
| `budget` | objet | un budget que la boucle ne nomme qu'à la fin, mêmes unités ; un budget connu au départ va dans `run.budget` |

vRSI ne juge pas si un budget a été respecté : la vue d'ensemble montre la part utilisée à côté du résultat que la boucle a indiqué.

#### `latent` — référence à un vecteur ou à un tenseur
`hash` (SHA-256 des octets), `space` (hachage identifiant les poids de l'encodeur, la couche, le pooling, la
normalisation, la dimension et le tokenizer), `dtype` (f16, bf16, f32, f64, i8, u8), `shape`, facultativement `store`
(référence de charge utile), `artifact`, `item`. Les vecteurs calculés à partir de données personnelles sont des données
personnelles (l'inversion d'embeddings est réalisable en pratique) ; les octets ne résident donc que dans le magasin de
charges utiles. Les vecteurs dont les valeurs de `space` diffèrent ne doivent pas (MUST NOT) être comparés.

#### `read` — une requête de réutilisation (§7)
`query`, `snapshot` (seq), `outcome` (ok, timeout, error, denied, budget_exhausted), `latency_ms`, facultativement `split`,
`result` (SHA-256 de la réponse canonique, uniquement si ok), `budget_left`.

#### `env` — où et avec quoi une partie du journal a été écrite
Un enregistrement à chaque ouverture du magasin par un enregistreur (une *session*). Tous les champs sauf `level` sont
facultatifs et sont omis lorsqu'ils ne peuvent pas être lus.

| champ | type | signification |
|---|---|---|
| `level` | `basic` / `host` | `host` : un fichier de contexte local existe pour cette session |
| `host` | pseudonyme | pseudonyme à clé du nom d'hôte : distingue « la même machine » d'« une autre machine » |
| `os` | `{system, release, machine}` | système d'exploitation et architecture CPU |
| `py` | `{impl, version}` | implémentation et version de Python |
| `vrsi` | chaîne | version de vRSI |
| `cpus`, `pid` | entier | nombre de CPU, identifiant de processus |
| `pkgs` | table nom→version | versions des paquets de ML connus que le processus avait déjà importés |
| `git` | hexadécimal | commit extrait dans le répertoire de travail |
| `detail` | pseudonyme | empreinte à clé (HMAC-SHA256 avec la clé de pseudonymisation) du fichier de contexte local |

**Fichier de contexte local.** Le nom d'hôte, le nom d'utilisateur, le répertoire de travail, le chemin du magasin, le
chemin du script, le chemin de l'interpréteur, la ligne de commande (les secrets probables sont remplacés par `***`)
et une liste autorisée de variables d'environnement sont écrits dans `context/<hex de detail>.json` dans le répertoire
du magasin, jamais dans le journal. Le fichier n'est pas couvert par la chaîne de hachage, NE DOIT PAS être exporté et
PEUT être supprimé à tout moment ; sa suppression est consignée par un enregistrement `erase` avec `target` =
`context` et `ref` = la valeur de `detail`. Un lecteur NE DOIT PAS afficher un fichier de contexte dont l'empreinte à
clé diffère de `detail`. Les écrivains NE DOIVENT PAS créer de fichier de contexte pour un magasin chiffré. Un
enregistrement comportant `host` ou `detail` DOIT avoir `pd` = `pseudo`. La collecte est passive : aucun
sous-processus, aucun réseau, aucune requête DNS.

#### `adapter` — ce qu'un adaptateur peut observer
Un enregistrement par adaptateur et par exécution, écrit au démarrage de l'adaptateur. C'est la déclaration de l'adaptateur lui-même sur sa portée, pas une mesure. Un lecteur s'en sert pour distinguer une partie de la boucle que l'adaptateur ne peut pas voir d'une partie qu'il peut voir mais pour laquelle aucun enregistrement n'existe. Une exécution sans enregistrement `adapter` ne déclare rien.

| champ | type | signification |
|---|---|---|
| `name` | nom | identifiant de l'adaptateur |
| `version` | chaîne, facultatif | version de l'adaptateur |
| `via` | `callback` / `files` / `protocol` / `api` | où l'adaptateur se branche sur la boucle |
| `observes` | liste | types d'enregistrement que l'adaptateur rapporte, parmi `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` |
| `roles` | liste, facultatif | pour `model_call` : les rôles dont l'adaptateur rapporte les appels. Absent : n'importe quel rôle |

#### `template` — avec quel modèle une exécution a été configurée
Écrit lorsqu'une exécution est configurée d'après un modèle ([Modèles](templates.md)). Il indique quelle description de la boucle a été choisie, non quelque chose que la boucle a fait. Le même modèle avec le même hachage est écrit une fois par exécution ; une exécution configurée à nouveau avec un modèle modifié reçoit un enregistrement de plus, et le plus récent fait foi. Une exécution sans enregistrement `template` n'a pas été configurée d'après un modèle.

| champ | type | signification |
|---|---|---|
| `template` | identifiant de modèle | identifiant du modèle : minuscules, chiffres, `_` ou `-`, commençant par une lettre, 64 caractères au plus |
| `hash` | 64 chiffres hexadécimaux | SHA-256 du contenu du modèle, tel que `vrsi template show` l'affiche. Le fichier du modèle lui-même n'est pas dans le journal |

#### `erase` — événement d'effacement
`target` (payload, subject, segment_key, context), `ref` (référence de charge utile, pseudonyme de la personne concernée ou
`segment:NNNNNN`), `reason` (retention, request, other), `key_destroyed`.

#### `checkpoint` — fin de segment (écrit par le magasin)
`count`, `last`, facultativement `mac` (ancrage zero trust, §9).

### 6.3 Règles sémantiques non exprimables en JSON Schema

1. `item_index.n == len(items)` ; `eval.n` est égal au `n` de l'index référencé ; les longueurs des bitsets correspondent à `n`.
2. `eval` a exactement un champ parmi `bits`, `counts`, `scores` ; `bits` exige `k == 1` ; tout compte ≤ `k`.
3. Un `eval` contient exactement un de `bits`, `counts`, `scores` et un `mean`, sauf si son `outcome` est autre que `ok`, auquel cas il n'en contient aucun ni `mask` ; `error` seulement avec un tel résultat. `stats.n10 + stats.n01 ≤ stats.n` ; `base ≠ cand` ; `decision.base ≠ decision.artifact` ; un artefact n'est pas son propre parent ; `artifact.shown` contient des ids uniques, ni `hash` ni un parent, et `pd` vaut `pseudo` quand l'un d'eux est un pseudonyme.
4. Cohérence de `pd` (§6.1) ; `run.reuse` vide en mode observe ; `ts` et `tns` concordent.
5. `train_log` a `metrics` ou `nonfinite`, et aucun nom dans les deux ; `train_end.error` seulement avec `outcome` `error` ; `train.params.trainable ≤ total` ; `run_end.error` seulement avec `outcome` `error`, et `pd` vaut `pseudo` quand `run_end.best` est un pseudonyme ; un `tool_call` avec `session`, `call`, `args`, `result` ou `parent` a `pd` `pseudo`, et `parent` n'apparaît qu'avec `via` `code`.
6. `adapter.observes` et `adapter.roles` ne contiennent aucune valeur en double ; `roles` seulement quand `observes` liste `model_call`.
7. `eval.after` et `eval.feedback` seulement avec `attempt` ≥ 2 ; `after` n'est pas l'`id` de l'enregistrement lui-même ;
   `feedback.items` a la longueur `n` ; `feedback.hints` exige `feedback.items` et a une entrée par item qui y est
   positionné.

## 7. Sémantique de la réutilisation

### 7.1 Garanties

Le mode de réutilisation s'active par exécution et par fonction. vRSI ne répond qu'aux requêtes **pull** émises par la
boucle RSI ; il n'appelle jamais la boucle, ne lui pousse rien et ne la modifie pas. Chaque requête lit un instantané
immuable et est journalisée comme un enregistrement `read` avec l'instantané et un hachage de la réponse, de sorte que
toute réponse peut être rejouée. En cas de dépassement de délai ou d'erreur, la réponse est « pas de conseil » et la
boucle continue avec son propre comportement par défaut.

Fonctions : `eval_cache`, `parent_select`, `contrast`, `regression_guard`, `holdout_gate`, `advise`.

### 7.2 Règles de fuite par partition

| partition | ce qu'une requête peut renvoyer |
|---|---|
| `search` | le détail par élément, identifiants d'éléments compris |
| `dev` | positions et exactitude uniquement (pas d'identifiants d'éléments) |
| `holdout` | uniquement `{"pass": bool}` de `holdout_gate`, qui consomme du budget |
| autres | traitées comme `dev` |

### 7.3 Comptage du holdout

`run.holdout_budget` borne l'usage adaptatif de la partition holdout. Chaque `holdout_gate` ayant reçu une réponse consomme
une unité (enregistrements `read` avec `query = holdout_gate` et `outcome = ok`). Une fois le budget consommé, les requêtes
renvoient `budget_exhausted`, et le niveau de preuve E4 n'est plus accessible aux candidats suivants.

## 8. Chiffrement au repos (facultatif, désactivé par défaut)

* Les enregistrements chiffrés sont écrits sous la forme d'une enveloppe `{"v","t":"enc","seq","prev","kid","ct"}` ; `seg`
  et `checkpoint` restent en clair (ils ne contiennent aucune donnée personnelle). `ct` est le base64 de
  AEAD(texte en clair = enregistrement intérieur canonique).
* Algorithmes : AES-256-GCM (par défaut) ou ChaCha20-Poly1305. Pas de RSA.
* Nonce : numéro de segment sur 4 octets gros-boutiste || `seq` sur 8 octets gros-boutiste. Chaque segment a une nouvelle
  clé de données de 256 bits ; un nonce n'est donc jamais réutilisé sous une même clé.
* Données associées : JSON canonique de l'enveloppe sans `ct` (lie la version, seq, prev et l'identifiant de clé).
* Hiérarchie des clés : phrase secrète → KEK via Argon2id (t=3, p=4, m=64 MiB ; deuxième option recommandée de la
  RFC 9106) ou scrypt (N=2^17, r=8, p=1) lorsque Argon2id n'est pas disponible, ou un fichier de clé brute de 32 octets.
  Les clés de données par segment sont enveloppées avec la KEK (AES-256-GCM, AAD `vrsi-dek|store|seg|alg`) dans
  `keys/NNNNNN.dek`, hors de la chaîne ; `seg.enc.dek` contient le hachage du fichier.
* Le `seq` et le `prev` de l'enregistrement intérieur doivent (MUST) être égaux à ceux de l'enveloppe.
* Supprimer un fichier `.dek` efface cryptographiquement son segment : la chaîne reste vérifiable, le contenu est
  illisible.
* Le chiffrement masque le contenu, pas le nombre d'enregistrements, leurs tailles ni leur chronologie.

## 9. Ancrage zero trust (facultatif, désactivé par défaut)

Une chaîne de hachage sans clé prouve la cohérence interne, mais un attaquant capable de réécrire tout le répertoire peut
la recalculer. En mode strict zero trust, le `checkpoint.mac` de chaque segment fermé vaut
`HMAC-SHA256(anchor_key, "vrsi-anchor|" || store_id || "|" || seg || "|" || last)` (hexadécimal), et le fichier annexe porte
le même MAC sur la tête finale. La clé d'ancrage doit (MUST) être stockée hors du magasin (par défaut
`~/.config/vrsi/anchor.key`). Un vérificateur disposant de la clé doit (MUST) signaler une discordance comme une erreur ;
un vérificateur strict doit (MUST) signaler comme une erreur un segment fermé sans MAC. Le segment actif (pas encore fermé)
n'est protégé que par la chaîne jusqu'à sa fermeture.

## 10. Exports

| format | organisation | remarques |
|---|---|---|
| JSONL | `records-<since>-<until>.jsonl` | enregistrements canoniques, déchiffrés |
| CSV | `<type>-<since>-<until>.csv` + `schema.{mysql,postgres,sqlite,hive}.sql` | une table par type ; objets imbriqués aplatis en `parent_child` ; listes en texte JSON |
| SQLite | `vrsi.sqlite` | incrémental ; `vrsi_meta.until` consigne l'avancement |
| Parquet | `<type>/run=<run>/date=<YYYY-MM-DD>/part-<since>-<until>.parquet` | partitionnement Hive pour Spark/Hive/Trino ; nécessite `vrsi[parquet]` |
| Grafana | `grafana-dashboard.json` | pour la source de données SQLite de Grafana ; vRSI n'exécute ni ne contacte jamais Grafana |

Chaque export écrit `_manifest.json` avec la plage d'instantanés. La réimportation est idempotente par `id`. Les clés et
les charges utiles ne sont jamais exportées. Exporter un magasin chiffré exige un `--allow-plaintext` explicite.

## 11. Gestion des versions

* Les versions mineures (`vrsi/0.x` → `0.y`) ne peuvent qu'ajouter des champs facultatifs, des types d'enregistrement ou
  des valeurs d'énumération (par exemple un nouveau `artifact.kind`) ; elles ne renomment, ne changent de type ni ne
  suppriment jamais rien.
* La validation reste stricte au sein d'une version : une valeur d'énumération que la version ne définit pas est une
  erreur. Tant qu'une valeur n'est pas ajoutée, les écrivains doivent (MUST) utiliser la valeur définie la plus proche
  (`other` pour `artifact.kind`) et peuvent (MAY) placer le type précis dans la table d'extensions, p. ex. `"x": {"org.example/kind": "policy_checkpoint"}`.
* Les lecteurs doivent (MUST) rejeter un `v` qu'ils ne connaissent pas plutôt que de deviner.
* Chaque version est livrée avec son JSON Schema et sa suite de conformité. Ajouts par rapport au brouillon 0.1 discuté
  dans les notes de conception : l'enregistrement d'en-tête `seg`, le `seq` global, la table d'extensions `x`, `latent` et
  les champs zero trust `mac`/`anchored`.
* Ajoutés à `vrsi/0.1` le 2026-12-10, tous facultatifs : `eval.attempt`, `eval.after`, `eval.feedback`. Un journal qui
  ne les contient pas est inchangé et valide. Un lecteur construit avant cette date rejette un journal qui les utilise.
* Ajoutés à `vrsi/0.1` le 2026-12-30, tous deux optionnels : `tool_call.via` et `tool_call.parent` (appels faits depuis
  du code, programmatic tool calling). Un journal sans eux est inchangé et valide. Un lecteur construit avant cette date
  rejette un journal qui les utilise.
* Ajouté à `vrsi/0.1` le 2026-12-30, optionnel : `artifact.shown` (ce qui a été montré au proposeur en plus des
  parents). Un journal sans lui est inchangé et valide. Un lecteur construit avant cette date rejette un journal qui
  l'utilise.
* Ajoutés à `vrsi/0.1` le 2026-12-31, optionnels : `eval.outcome` et `eval.error` (une évaluation qui a échoué avant
  un score) ; avec un `outcome` autre que `ok`, les résultats et `mean` sont absents. Un journal sans eux est inchangé
  et valide. Un lecteur construit avant cette date rejette un journal qui les utilise.
* Ajoutés à `vrsi/0.1` le 2026-12-31, optionnels : `run.budget` et le type d'enregistrement `run_end` (comment une
  exécution s'est terminée, son meilleur artefact et ce qu'elle a utilisé). Un journal sans eux est inchangé et
  valide. Un lecteur construit avant cette date rejette un journal qui les utilise.

## 12. Exemple détaillé

Deux lignes consécutives de `conformance/valid/basic/log/000001.jsonl` (chacune est une seule ligne physique sur le
disque) :

```json
{"gen":1,"hash":"sha256:fe221f023205bf17e3047ff94eed1ff70e5c7b1367f43550bca4d081d5aa77ab","id":"019b76da-a812-700a-8000-00000000000b","kind":"prompt","op":"append","parents":["sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882"],"pd":"none","prev":"95821d0606e55fcf3a0451bff7a8bae9d22e6e25537eb6f70a584c8e968b8302","run":"conformance","seq":5,"size":33,"src":"obs","t":"artifact","tns":"1767225600016500000","ts":"2026-01-01T00:00:00.016500000Z","v":"vrsi/0.1"}
{"artifact":"sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882","bits":"SQE=","cost":{"secs":1.25},"evaluator":"exact-match@1","id":"019b76da-a815-700c-8000-00000000000d","index":"019b76da-a809-7004-8000-000000000005","k":1,"mean":0.4444444444444444,"metric":"acc","n":9,"pd":"none","prev":"8624a9ab7f33251e0a9ab54f482cc29054376c2c1652fb13272c5577ec551040","run":"conformance","seed":1,"seq":6,"split":"dev","src":"obs","t":"eval","tns":"1767225600019500000","ts":"2026-01-01T00:00:00.019500000Z","v":"vrsi/0.1"}
```

Dans la ligne `eval`, `bits` = `SQE=` = octets `49 01` = éléments {0, 3, 6, 8} résolus sur `n` = 9, donc `mean` = 4/9.
Le `prev` de la deuxième ligne est le SHA-256 des octets de la première ligne.
