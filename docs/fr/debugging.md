# Déboguer vRSI

[English](../debugging.md) · [简体中文](../zh-CN/debugging.md) · [日本語](../ja/debugging.md) · [한국어](../ko/debugging.md) · [Español](../es/debugging.md) · [Deutsch](../de/debugging.md) · **Français**

## 1. Premiers pas

```bash
vrsi --version
vrsi doctor                  # Python, OS/CPU, sqlite3, cryptography (ok / missing / BROKEN), Argon2id, pyarrow
vrsi info STORE              # store id, format, segments, head seq, encryption, runs
vrsi verify STORE            # exit 0 = valid, 1 = problems found (listed), 3 = could not run
vrsi verify STORE --json     # machine-readable report
```

Codes de sortie de toutes les commandes : `0` succès, `1` vérification échouée (verify, validate, evidence sous le seuil
le cas échéant), `2` erreur d'utilisation, `3` erreur d'exécution (magasin absent, mauvaise clé, problème de
permissions, ...), `141` le lecteur d'un tube l'a fermé avant la fin de la sortie (`vrsi cat STORE | head`), ce qui
n'est pas une erreur.

Pour obtenir une trace Python complète au lieu d'un message `error:` d'une ligne :

```bash
VRSI_DEBUG=1 vrsi verify STORE          # Windows PowerShell: $env:VRSI_DEBUG=1; vrsi verify STORE
```

### Le journal

Une commande écrit son résultat sur la sortie standard et ses erreurs (`error: ...`) sur la sortie d'erreur standard.
Tout le reste, ce qui se passe pendant qu'elle tourne, va au module standard `logging` : un serveur qui a démarré, une
connexion restée sur la valeur par défaut, un enregistrement qui n'a pas pu être écrit, une table que le centre a
refusée, un lien qui s'est rompu. Les commandes `vrsi` et `vrsi-center` écrivent ce journal sur la sortie d'erreur
standard, une ligne par entrée :

```
2026-12-27T12:40:01Z WARNING vrsi.core.recorder: failed to record eval (loop continues)
```

L'heure est en UTC ; viennent ensuite le niveau (`DEBUG`, `INFO`, `WARNING`, `ERROR`), le logger et le message.
Chaque module journalise sous son propre nom (`vrsi.core.recorder`, `vrsi.dashboard.server`, `vrsi_center.server`,
...), si bien que les loggers `vrsi` et `vrsi_center` les contiennent tous. Deux variables le modifient :

| variable | valeurs | par défaut |
|---|---|---|
| `VRSI_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO` ; `DEBUG` quand `VRSI_DEBUG` est définie |
| `VRSI_LOG_FORMAT` | `text`, ou `json` : un objet par ligne avec `ts`, `level`, `logger`, `msg`, et `exc` avec une trace d'appels | `text` |

Au niveau `DEBUG`, le tableau de bord et le centre journalisent chaque requête (méthode, chemin, statut ; jamais
l'adresse du client), et le centre la trace d'appels de chaque connexion qu'il a fermée. Le journal ne contient ni
charges utiles, ni prompts, ni clés, ni mots de passe.

Un programme qui importe vRSI configure lui-même la journalisation, comme pour toute bibliothèque ; vRSI n'ajoute
alors aucun handler. Sans aucune configuration, Python affiche quand même `WARNING` et `ERROR` sur la sortie d'erreur
standard. Pour en voir plus :

```python
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger("vrsi").setLevel(logging.DEBUG)
```

## 2. Problèmes d'enregistrement dans votre boucle

* `Recorder(strict=True)` (par défaut) lève une exception sur une entrée invalide. C'est ce qu'il vous faut pendant
  l'intégration.
* `Recorder(strict=False)` consigne le problème sur le logger `vrsi` et laisse votre boucle tourner. Utilisez-le pour les
  exécutions de production.
* L'enveloppe `@rec.evaluator` ne lève jamais d'exception à cause de vRSI, quoi que dise `strict` ; elle renvoie toujours
  le résultat de votre évaluateur sans le modifier.
* `Recorder(background=True)` écrit depuis un thread. Les erreurs de validation apparaissent à `flush()`/`close()`. Avec
  `on_full="drop"`, le nombre d'enregistrements perdus se trouve dans `rec.dropped` et est signalé à la fermeture.
* Regardez ce qui a été écrit : `vrsi cat STORE --type eval --since 0 | head` (déchiffre si vous fournissez la clé).
* Validez un fichier écrit à la main ou converti avant de l'importer : `vrsi validate records.jsonl`.

## 3. Messages de `vrsi verify` et que faire

| message | signification | que faire |
|---|---|---|
| `torn tail (N bytes without newline)` | le processus ou la machine s'est arrêté en pleine écriture | sans gravité ; le prochain écrivain tronque ces octets et les consigne dans un champ `seg.torn` |
| `hash chain broken (prev mismatch)` | une ligne a été modifiée, insérée, supprimée ou déplacée | considérez le magasin comme altéré ; restaurez depuis une sauvegarde ; comparez avec `vrsi cat` autour de ce seq |
| `seq N, expected M` | une ligne manque ou est en double | comme ci-dessus |
| `line is not in RFC 8785 canonical form` | un outil a réécrit le fichier (formateur, éditeur, `jq`) | ne modifiez jamais les magasins sur place ; exportez, transformez, réimportez |
| `checkpoint sidecar mismatch` / `checkpoint count` / `last-hash mismatch` | un segment fermé a été tronqué ou modifié | restaurez ce segment |
| `segment gap: 000004 follows 000002` | un fichier de segment entier manque | restaurez-le, ou bien `vrsi gdpr shred-segment` a été mal utilisé (la destruction conserve le fichier) |
| `wrapped data key file was altered` | `keys/NNNNNN.dek` a été remplacé | restaurez le fichier de clé ; un segment détruit apparaît comme détruit, pas comme altéré |
| `zero-trust: closed segment is not anchored` | le mode strict attend des ancres, mais le segment a été écrit sans | écrit avant l'activation du mode strict ; acceptez-le ou réexportez en mode strict |
| `zero-trust: anchor MAC mismatch (history rewritten ...)` | la chaîne est cohérente en interne mais ne correspond pas à votre clé d'ancrage externe | supposez que le magasin a été réécrit ; vérifiez aussi que vous utilisez la bonne clé d'ancrage |
| messages de schéma (`eval: missing field ...`) | un enregistrement enfreint le schéma `vrsi/0.1` | trouvez l'écrivain ; `vrsi verify --shallow` ne vérifie que la chaîne |

## 4. Erreurs d'exécution courantes

| erreur | cause | correction |
|---|---|---|
| `store is locked by another writer` | un seul écrivain par magasin (verrou de fichier de l'OS) | arrêtez l'autre processus ; les lecteurs (`cat`, `serve`, `verify`) n'ont jamais besoin du verrou. Utilisez un magasin par processus ou par répertoire d'exécution |
| `not a vRSI store (missing vrsi.json)` | mauvais chemin | pointez vers le répertoire qui contient `vrsi.json` |
| `store is encrypted; unlock it ...` | aucune clé fournie | `VRSI_PASSPHRASE=...`, `--passphrase-file` ou `--key-file` |
| `DecryptionError` / échec d'authentification | mauvaise phrase secrète ou texte chiffré modifié | vérifiez la phrase secrète ; si elle est correcte, les données ont été modifiées |
| `encryption unavailable` / `cryptography: BROKEN` | extra non installé, ou liaisons défaillantes sur ce Python | `pip install "vrsi[crypto]"` ; sur une préversion de Python, utilisez une version publiée |
| `existing store is not encrypted; encryption cannot be added later` | le chiffrement se choisit à `init` | créez un nouveau magasin chiffré et réenregistrez, ou exportez et gardez le magasin en clair protégé |
| `zero-trust: unsafe store permissions` | mode strict et fichiers accessibles au groupe ou à tous | `vrsi zerotrust harden STORE` (applique 0700/0600) |
| `zero-trust: the anchor key must live outside the store` | `VRSI_ANCHOR_KEY` pointe à l'intérieur du magasin | déplacez la clé, par exemple vers `~/.config/vrsi/anchor.key` |
| `PayloadDisabled` | le magasin de charges utiles est désactivé par défaut | `vrsi payload enable STORE` seulement si vous avez vraiment besoin du contenu brut ; lisez d'abord docs/gdpr.md |
| `--format parquet` échoue | `pyarrow` absent ou pas de wheel pour ce Python/CPU | `pip install "vrsi[parquet]"` sur Python ≥ 3.10, ou exportez en CSV et convertissez ailleurs |

## 5. Mode de réutilisation

Chaque réponse de réutilisation est un `Advice` avec `outcome` = `ok`, `denied`, `budget_exhausted`, `timeout` ou `error`,
et `value=None` sauf si ok. Votre boucle doit continuer avec son propre comportement par défaut lorsque `adv.ok` est faux ;
vRSI ne la bloque jamais. La raison d'un `denied` et la trace d'un `error` sont consignées sur le logger `vrsi`.

* `denied` : la fonction n'est pas dans `reuse=[...]`, l'enregistreur est en mode observation, une règle de fuite a refusé
  la requête (par exemple une requête sur le holdout en dehors de `holdout_gate`) ou, en mode zero trust, le journal a
  échoué à la vérification.
* `budget_exhausted` : le `holdout_budget` déclaré est épuisé.
* `timeout` : la requête a duré plus longtemps que le délai de réutilisation (2 s par défaut ; `rec.reuse.timeout = 5.0`
  pour le changer).
* Chaque requête ayant reçu une réponse est elle-même consignée comme un enregistrement `read` avec le seq de
  l'instantané et un hachage de la réponse, de sorte que `vrsi cat STORE --type read` montre exactement ce que la boucle
  a vu.

## 6. Tableau de bord

```bash
vrsi serve STORE                 # prints http://127.0.0.1:PORT/   log in there (a new dashboard: admin / admin)
vrsi serve STORE --port 8765
```

* `401 log in first`, ou la page de connexion au lieu du tableau de bord : connectez-vous avec votre nom d'utilisateur
  et votre mot de passe (nouveau tableau de bord : `admin` / `admin` ; changez les deux sous *Compte*). Redémarrer le
  serveur met fin à toutes les connexions.
* `421 Misdirected Request` : l'en-tête `Host` n'est ni `127.0.0.1`, ni `localhost`, ni `[::1]`. Utilisez l'un d'eux ; à
  travers un tunnel SSH, utilisez `http://127.0.0.1:LOCALPORT/`.
* Le bon mot de passe est refusé, et le serveur a affiché `dashboard locked after N failed authentication attempts`
  (mode zero trust, 10 échecs) : redémarrez le serveur. Hors zero trust, cinq mots de passe erronés de suite bloquent ce
  nom d'utilisateur pendant une minute.
* Retour à la page de connexion après une longue session : une connexion dure 8 heures ; reconnectez-vous. Mot de
  passe oublié : arrêtez le serveur, supprimez `<store>/keys/dashboard-users.json` et redémarrez ; la connexion
  redevient `admin` / `admin`.
* Le mode zero trust échoue en mode fermé : si la vérification échoue, le tableau de bord affiche l'erreur au lieu des
  données.
* Rien ne se charge et la console du navigateur mentionne CSP : quelque chose a tenté de charger une ressource externe ;
  les pages de vRSI ne le font pas, vérifiez donc les extensions du navigateur.
* La liaison à `0.0.0.0` ou à une adresse du réseau local est refusée par conception. Utilisez un tunnel SSH pour la
  consultation à distance.

### L'interrupteur de débogage non sécurisé

Pour de courtes sessions de débogage où la connexion gêne (par exemple pour scripter `curl` sur les points d'accès JSON) :

```bash
vrsi serve STORE --insecure-debug-no-auth
```

Cela désactive la connexion et la vérification de Host, et affiche un grand avertissement sur stderr au démarrage :

```
################################################################################
#  WARNING: vRSI dashboard started with --insecure-debug-no-auth               #
#  Login and Host checks are OFF. Any local process or any web page open in a  #
#  browser on this machine (via DNS rebinding) can read this dashboard.        #
...
```

Il ne se lie toujours qu'à la boucle locale et reste en lecture seule. Il est refusé en combinaison avec `--zero-trust`.
Ne l'utilisez pas sur des machines partagées.

## 7. Mode zero trust

```bash
vrsi zerotrust status [STORE]     # what is always on, what strict mode adds, anchor key location, permission problems
vrsi --zero-trust verify STORE    # verify with anchors and permissions enforced
VRSI_ZERO_TRUST=1 python train.py # strict mode for the Recorder via environment
```

Si le mode strict est trop lent sur de très longs journaux, gardez-le activé pour `verify` et pour le tableau de bord, et
désactivez `verify_reads` pour l'enregistreur en passant une politique explicite (`Recorder(..., zero_trust=vrsi.security.zerotrust.Policy.strict(verify_reads=False))`), et documentez ce choix.

## 8. Signaler un bogue

Exécutez `vrsi doctor --json` et `vrsi verify STORE --json`, et joignez les deux sorties. **Ne joignez pas le magasin
lui-même, les fichiers de clés ni les charges utiles** ; ils peuvent contenir des données personnelles. L'idéal est une
reproduction minimale avec les données de `vrsi demo`. Les problèmes de sécurité passent par le canal privé indiqué dans
[SECURITY.md](../../SECURITY.md), pas par les tickets publics.

### Rapports de plantage (désactivés par défaut)

Un bogue de vRSI termine une commande par un traceback Python au lieu d'un message `error:` d'une ligne. Pour le
conserver pour un rapport de bogue, activez les rapports de plantage et relancez la commande :

```bash
VRSI_CRASH_DUMP=1 vrsi verify STORE     # or: vrsi --crash-dump verify STORE
                                        # Windows PowerShell: $env:VRSI_CRASH_DUMP=1; vrsi verify STORE
vrsi crash-report list                  # newest first
vrsi crash-report show                  # the newest, exactly as it is on disk; or give a name from the list
vrsi crash-report delete NAME           # or --all
```

- **Local uniquement.** Le rapport est un fichier JSON dans `VRSI_CRASH_DIR`, sinon dans `~/.local/state/vrsi/crash/`
  (`%LOCALAPPDATA%\vrsi\crash\` sous Windows, un dossier propre à l'utilisateur), lisible par le seul propriétaire
  sous Linux et macOS. Rien n'est envoyé ; vous décidez de ce que vous joignez à un ticket. Les 20 rapports les plus
  récents sont gardés, les plus anciens supprimés.
- **Ce qu'il contient :** les versions de vRSI, du format de données et de Python, le système d'exploitation et le
  processeur, les mots et options de la commande, les noms des variables `VRSI_*` définies (valeurs seulement pour
  `VRSI_LANG`, `VRSI_ZERO_TRUST`, `VRSI_DEBUG`, `VRSI_CRASH_DUMP`, `VRSI_LOG_LEVEL`, `VRSI_LOG_FORMAT`) et l'erreur avec ses causes et son traceback
  (fichier, ligne, fonction ; la ligne de code seulement pour les fichiers propres à vRSI et à Python).
- **Ce qu'il ne contient pas :** enregistrements du journal, payloads, prompts, clés, phrases secrètes ou mots de
  passe. Le nom de la machine, le nom d'utilisateur et chaque chemin absolu (dossier personnel, répertoire de travail,
  magasins, fichiers passés à la commande) sont remplacés par `<host>`, `<user>` et `<path>` ; les répertoires propres
  à vRSI et à Python par `<vrsi>` et `<python>`. Les messages d'erreur sont coupés à 500 caractères.
- **Lisez-le avant de le partager.** Un message d'erreur levé avec du texte de vos données pourrait encore en porter
  une partie ; `vrsi crash-report show` affiche exactement ce qui serait partagé.
- Seules les erreurs qui sont des bogues écrivent un rapport. Les erreurs d'utilisation, les messages `error:` d'une
  ligne (magasin absent, mauvaise clé, ...) et Ctrl+C non. Les plantages de l'interpréteur Python lui-même (une erreur
  de segmentation) et les erreurs dans votre propre programme qui utilise vRSI comme bibliothèque ne sont pas couverts.

## 9. Tracer un nombre et retrouver où une exécution a été enregistrée

Chaque nombre du tableau de bord et du rapport est calculé à partir d'enregistrements du journal. Les nombres
soulignés sont cliquables : un panneau liste les enregistrements derrière le nombre, chacun avec son fichier et son
numéro de ligne, le SHA-256 de cette ligne, son chaînage à la ligne précédente, son origine (observé, déduit,
importé), les champs calculés par vRSI lui-même, et un recalcul de la valeur stockée à partir des résultats par item
(« 40 / 60 = 0.667. Enregistré : 0.667. Concorde. »). La même chose en ligne de commande :

```bash
vrsi trace STORE 0193c1a2            # record id, unique id prefix (8+ characters) or seq number
vrsi trace STORE 412 --json          # the same as JSON
vrsi env STORE                       # host, user, directories, command line, runtime of every session
vrsi env STORE --no-host             # runtime facts only
vrsi env STORE --erase               # delete the local context files
```

```python
rec = vrsi.Recorder("store", run="exp-1", source="obs", context="host")   # the defaults
rec.eval(cand, dev, results, metric="acc", src="inf", inferred=["seed"])  # this record: seed was reconstructed
vrsi.Recorder("store", run="old-run", source="imp", context="off")        # importing finished logs
```

Ce que vous pouvez vérifier à la main : la ligne *N* du fichier de segment indiqué est l'enregistrement, et le
`sha256sum` de cette ligne (sans son saut de ligne) est l'empreinte affichée.

**Origine.** `src` indique comment un enregistrement a été capturé : `obs` pris en direct dans la boucle, `inf`
reconstruit par un adaptateur, `imp` chargé depuis des journaux après l'exécution. `inferred` nomme les champs
reconstruits un par un. La carte « D'où viennent les données » compte les enregistrements d'une exécution par origine
et liste ce que l'exécution n'a pas enregistré (décisions sans base, évaluations sans graine, aucune partition de
réserve, ...). Une valeur non enregistrée est affichée « – » ; vRSI ne la complète jamais. vRSI enregistre ce que la
boucle ou son adaptateur rapporte ; il ne peut pas vérifier que la boucle elle-même a évalué honnêtement.

**Environnement d'exécution.** À chaque ouverture du magasin, un enregistreur écrit un enregistrement `env` (système
d'exploitation, architecture CPU, versions de Python, de vRSI et des paquets de ML, nombre de CPU, identifiant de
processus, commit git, nom d'hôte sous pseudonyme) et, au niveau par défaut `host`, un fichier local
`STORE/context/<hex>.json` avec le nom d'hôte, le nom d'utilisateur, le répertoire de travail, le chemin du magasin,
le chemin du script, le chemin de l'interpréteur, la ligne de commande et quelques variables d'environnement
(`CUDA_VISIBLE_DEVICES`, `OMP_NUM_THREADS`, `SLURM_JOB_ID`, ...). Les valeurs des options dont le nom contient key,
token, secret, pass, auth ou cred, et les arguments qui ressemblent à des identifiants, sont remplacés par `***` ;
c'est un meilleur effort, ne passez donc pas de secrets en ligne de commande. Choisissez le niveau avec
`Recorder(context=...)` ou `VRSI_CONTEXT` : `host` (par défaut), `basic` (l'enregistrement `env` seul, sans
pseudonyme d'hôte ni fichier), `off`. Les fichiers locaux sont affichés par `vrsi env` et par le tableau de bord en
direct, et sont omis des exports et des rapports sauf si vous passez `vrsi report --include-host`. Les magasins
chiffrés ne reçoivent pas de fichier de contexte.

## 10. Synoptique de la boucle

La vue d'une exécution, dans le tableau de bord et dans le rapport, commence par un synoptique : une boîte par étape
de la boucle, avec les décomptes lus dans les enregistrements de cette étape, et des flèches pour les données passées
d'une étape à l'autre. Il est tracé uniquement à partir des enregistrements de l'exécution.

| étape | enregistrements |
|---|---|
| `propose` | `model_call`, `role` = `proposer` |
| `candidate` | `artifact` |
| `evaluate` | `eval`; `model_call`, `role` = `evaluator` / `judge` |
| `compare` | `stats` |
| `decide` | `decision` |
| `accepted` | `decision`, `verdict` = `accept` |
| `reuse` | `read` |
| `model_other` | `model_call`, `role` = `other` / — |

* Le synoptique **suit la boucle**. Candidats, évaluer, comparer, décider et acceptés sont toujours tracés, car tous
  les types de boucle partagent ces enregistrements. Proposer, requêtes de réutilisation et autres appels au modèle
  ne reçoivent une boîte que si l'exécution a de tels enregistrements ou déclare l'étape (une exécution en mode
  `reuse` déclare les requêtes de réutilisation) ; sinon ils sont nommés dans une ligne sous le synoptique. Un type
  d'enregistrement sans étape propre (aujourd'hui `latent`) reçoit une boîte portant le nom du type dès que
  l'exécution en contient un, si bien que les nouveaux types apparaissent sans modifier le tableau de bord. La
  disposition est calculée à partir des boîtes et des flèches présentes.
* Lorsque l'exécution porte une **déclaration d'adaptateur** (un enregistrement `adapter`, écrit par
  `vrsi.sdk.Adapter` ou `Recorder.declare_adapter`), une boîte vide indique lequel de deux cas se présente :
  l'adaptateur signale ce type d'enregistrement et n'a rien signalé (« non enregistré » ; un type déclaré reçoit sa
  boîte avant son premier enregistrement), ou le type est hors de ce que signale l'adaptateur (boîte en points,
  « hors de portée de l'adaptateur » : la boucle peut avoir l'étape, vRSI ne peut pas la voir). La ligne sous le
  synoptique nomme l'adaptateur et les types déclarés. Sans déclaration, on ne sait ni l'un ni l'autre et la boîte
  indique seulement « non enregistré ».
* Une **boîte en pointillés** n'a aucun enregistrement. vRSI ne peut pas savoir si la boucle a sauté cette étape ou
  l'a exécutée sans la signaler, et le synoptique n'affirme ni l'un ni l'autre.
* Les nombres d'une **flèche** sont les liens enregistrés sur le total, par exemple `20 / 21` : 20 artefacts sur 21
  ont au moins une évaluation. La différence est ce que le journal ne relie pas. Une flèche en pointillés n'a aucun
  lien.
* La **boîte mise en évidence** a écrit l'enregistrement le plus récent de l'exécution. Dans une boucle qui n'avance
  plus, c'est la dernière étape à avoir signalé quelque chose.
* **Cliquez sur une boîte** pour ouvrir ses derniers enregistrements avec fichier, numéro de ligne et empreinte
  (section 9).
* Les types d'enregistrement qui ne décrivent aucune étape (`run`, `item_index`, `env`, ...) sont comptés sous le
  synoptique : les boîtes plus cette ligne donnent tous les enregistrements de l'exécution.
* Dans le tableau de bord en direct, le synoptique est relu (`GET /api/v1/flow?run=...`) dès que le serveur signale de nouveaux enregistrements (`GET /api/v1/events`, un flux qui transporte la taille du journal et rien des enregistrements).
  Les tableaux en dessous ne le font pas ; lorsqu'ils sont en retard, la page le signale et propose une
  actualisation. Le synoptique est en lecture seule.

## 11. Machine à états de l'exécution

Au-dessus du synoptique, la vue d'une seule exécution montre l'exécution comme une machine à états
(`vrsi.dashboard.machine`). Elle est lue dans le journal de l'exécution, dans l'ordre du journal, et nulle part
ailleurs.

* Un **état** est une étape. Pour une exécution configurée d'après un modèle, les états sont les étapes de cette
  version exacte du modèle, aux positions du modèle et avec les chiffres du modèle. Un enregistrement est dans chaque
  étape dont il satisfait le type d'enregistrement et le `where` ; celui qui en satisfait plusieurs (une `decision`
  d'acceptation dans les modèles intégrés) les traverse dans l'ordre du modèle. Un type d'enregistrement qu'aucune
  étape du modèle ne contient reçoit sa propre boîte, marquée *hors modèle*. Pour une exécution sans modèle, ou quand
  cette machine ne détient pas la version enregistrée, les états sont les étapes de la section 10 qui ont des
  enregistrements, dans l'ordre de leur première apparition.
* Une **flèche** de A vers B porte un compte : combien de fois un enregistrement dans B a suivi directement un
  enregistrement dans A dans le journal de cette exécution. Elle dit ce que le journal contient côte à côte. Elle ne
  dit pas que A a causé B : deux écrivains qui journalisent en même temps (un entraîneur et un évaluateur)
  apparaissent comme des allers-retours entre leurs étapes.
* Un enregistrement dans l'état où l'exécution se trouve déjà est un **maintien**, pas un passage. Une boîte montre
  combien de fois l'exécution y est entrée ; son infobulle donne aussi le nombre de maintiens. Si le modèle dessine
  une flèche d'une étape vers elle-même, les maintiens sont comptés sur cette flèche.
* Avec un modèle, chaque flèche dit si **le modèle la dessine**. Une flèche du modèle que le journal n'a jamais
  montrée est en tirets et porte `0`. Un passage qui a eu lieu et que le modèle ne dessine pas est tracé en trait
  mixte avec les mots *hors modèle*. Les deux sont des faits sur le journal et le modèle. vRSI ne qualifie ni l'un ni
  l'autre de juste ou de faux.
* La **boîte mise en évidence** (*actuel*) est l'état du dernier enregistrement. Dans le tableau de bord en direct,
  elle se déplace quand de nouveaux enregistrements arrivent.
* **Cliquez sur une boîte ou une flèche** pour voir ses derniers enregistrements avec fichier, numéro de ligne et
  hash (section 9). Pour une flèche, ce sont les enregistrements arrivés dans B.
* **Retour en arrière.** Le curseur et les deux boutons de pas montrent la machine à états telle qu'elle était après
  les *n* premiers enregistrements de l'exécution (`GET /api/v1/flow?run=...&upto=n`) ; *Suivre le journal* revient à
  la vue en direct. Les pas sont des enregistrements, pas des tours : le format de données n'a aucun champ qui dise à
  quel tour de la boucle appartient un enregistrement (un `artifact` peut porter `gen` et une `decision` peut porter
  `family`, les autres enregistrements ne portent ni l'un ni l'autre) ; vRSI ne découpe donc pas le journal en tours.
  Le rapport hors ligne fige un instant et n'a pas de curseur. Le synoptique de la section 10 montre toujours
  l'exécution entière.
* Les enregistrements qui décrivent l'exécution elle-même (`run`, `env`, `template`, ...) ne sont dans aucun état,
  sauf si une étape du modèle les contient.
* **Couleurs.** Deux sortes de marques sont tenues séparées. Les *faits enregistrés* sont colorés pour ce qu'ils
  sont : les verdicts des décisions dans un état, les enregistrements dont l'`outcome` n'est pas `ok` (`error` en
  rouge, les autres en ambre), les passages et les types d'enregistrement que le modèle n'a pas (ambre), une
  vérification du journal qui a échoué (rouge, sous le diagramme) et le temps écoulé depuis le dernier enregistrement
  (texte simple ; aucun seuil ne lui est appliqué). Les *règles de l'auteur du modèle* sont listées sous le diagramme
  avec le nombre que chacune a lu ; une règle qui est vraie pose une barre et un drapeau à la couleur de son niveau
  sur son étape, ou colore sa flèche. vRSI n'a aucune règle à lui et une règle n'agit jamais sur la boucle
  ([templates.md](templates.md), section 4.1).

## 12. Le même item d'une évaluation à l'autre

Une boucle qui s'améliore elle-même se lit item par item : la même question, d'abord mal répondue puis bien, ou
l'inverse. Un enregistrement `eval` contient un résultat par item ; le parcours de chaque item est donc dans le
journal. La carte « Le même item d'une évaluation à l'autre » et la commande `vrsi items` alignent ces résultats.

```
vrsi items STORE --metric acc                      # split dev, the latest 40 evaluations, 200 items
vrsi items STORE --metric acc --lineage sha256:... # only this candidate and its ancestors
vrsi items STORE --metric acc --path wrong_right   # only the items that were wrong first and right last
vrsi items STORE --metric acc --item q017 --evals 0 --limit 0 --json
```

* Les **colonnes** sont les enregistrements `eval` de l'exécution, du split et de la métrique choisis, dans l'ordre
  du journal. Chacune porte son id d'enregistrement ; sur la page, le numéro de colonne ouvre la ligne du journal avec
  fichier, numéro de ligne et hash (section 9), et la moyenne recalculée à partir des résultats par item stockés.
* Les **lignes** sont des items, appariés par id d'item à travers tous les index d'items que ces évaluations nomment,
  dans l'ordre de première apparition. Une cellule est ce que cette évaluation a enregistré pour l'item : juste ou
  faux pour des résultats binaires, le nombre de succès pour des comptes, le score sinon ; vide quand l'évaluation
  n'a pas de résultat pour l'item (absent de son index, ou écarté par son `mask`).
* Les **groupes** n'existent que si chaque évaluation montrée est binaire. Un groupe nomme le premier et le dernier
  résultat enregistré d'un item et dit si un résultat intermédiaire diffère : `wrong_right`, `right_wrong`,
  `right_back`, `wrong_back`, `right`, `wrong`, `none`. C'est une description de la ligne, pas un jugement, et elle
  porte sur les évaluations montrées, pas sur des évaluations antérieures qui ont été coupées.
* **Entre deux évaluations voisines**, la commande et l'infobulle de la colonne donnent combien d'items ont un
  résultat dans les deux et combien d'entre eux ont monté ou baissé (en nombres ; pour une métrique où plus bas est
  mieux, la baisse est l'amélioration).
* **Tentatives et indices.** Une boucle peut enregistrer qu'une évaluation est une tentative ultérieure sur les mêmes
  items, quelle tentative elle suit et ce qui a été montré au système entre-temps (`eval.attempt`, `after`,
  `feedback` ; [data-format.md](data-format.md), section 6.2, `Recorder.eval(..., attempt=2, after=first_id,
  feedback="hint", hints={item: text})`). Une telle colonne est marquée ↻ et donne, par rapport à la tentative
  qu'elle suit, combien d'items ont monté ou baissé. Un item auquel quelque chose a été montré avant la tentative a
  une barre au-dessus de sa cellule (`*` dans la commande), avec le hash de ce qui lui a été montré ; le texte
  lui-même n'est jamais stocké. Ainsi « faux, indice montré, juste » se lit sur une seule ligne, et chaque partie
  ouvre sa ligne du journal.
* Quand l'écrivain n'enregistre pas de tentatives, une colonne n'est marquée que si elle évalue **le même candidat
  que la colonne précédente** ; la vue ne peut alors pas distinguer « corrigé après un indice » de « évalué de
  nouveau ». Il n'y a pas de numéro de tour dans le format. La vue montre ce qui est enregistré et rien d'autre.
* **Évaluateurs différents.** Chaque comparaison de deux évaluations indique si leurs champs `evaluator` diffèrent
  (`evaluator_differs`, avec les deux valeurs). Si c'est le cas, vRSI affiche un avertissement : sur la page au-dessus
  du tableau des items, du tableau du premier et du dernier artefact et du tableau des décisions, avec ⚠ sur le numéro
  de colonne ou sur la variation ; dans `vrsi items` sur une ligne sous la colonne ; dans `vrsi compare` et `vrsi
  evidence` sur la sortie d'erreur standard, pour que la sortie standard reste un seul document JSON. L'avertissement
  ne sert qu'à l'affichage : les chiffres, la décision enregistrée, l'enregistrement `stats` et le niveau de preuve
  sont les mêmes que sans lui, et vRSI ne refuse pas la comparaison. Savoir si deux identifiants d'évaluateur
  désignent le même évaluateur revient au lecteur ; vRSI compare les chaînes.
* La page et le rapport hors ligne contiennent les 40 dernières évaluations et les 200 premiers items ; la commande
  lit tout. Les ids d'items apparaissent tels qu'ils sont dans le journal (des pseudonymes par défaut). La vue ne
  fait pas partie des métriques envoyées à un nœud central ni de `vrsi metrics`.
