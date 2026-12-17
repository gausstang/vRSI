# Modèles : raccorder et afficher un type de boucle RSI

[English](../templates.md) · [简体中文](../zh-CN/templates.md) · [日本語](../ja/templates.md) · [한국어](../ko/templates.md) · [Español](../es/templates.md) · [Deutsch](../de/templates.md) · **Français**

Les boucles RSI diffèrent : l'une réécrit des prompts, l'autre entraîne des poids, une autre est un harnais d'agent qui appelle des outils. Un **modèle** (template) décrit un type de boucle : quels adaptateurs la rapportent et quelles étapes comporte son diagramme. C'est un seul fichier CSV qui ne contient que des données : ni code, ni formule, ni rien sur une machine donnée. Choisir un modèle ne change rien à la boucle ; vRSI se borne toujours à enregistrer et à montrer ce que la boucle rapporte.

## 1. Utiliser un modèle

```bash
vrsi template list                               # built-in templates and yours
vrsi template show hf-lora                       # sources, adapters on this machine, stages
vrsi template use hf-lora ./store --run exp-1    # record the template for the run
```

`vrsi template use` écrit dans l'exécution un enregistrement `template` (l'identifiant du modèle et le SHA-256 de son contenu) et, pour les sources qui appellent elles-mêmes l'enregistreur, un enregistrement `adapter` avec ce que le modèle dit qu'elles rapportent. Il affiche ensuite, par source, quoi faire. Un modèle n'installe ni ne télécharge jamais d'adaptateur :

| affiché comme | signification |
|---|---|
| intégré | l'adaptateur est livré avec vRSI ; la ligne montre la commande à exécuter ou l'appel Python |
| installé | un paquet que vous avez installé enregistre l'adaptateur. Son code n'est chargé que si vous le nommez : `vrsi.attach(..., allow=["name"])` |
| aucun adaptateur | rien sur cette machine ne rapporte cette source. La ligne montre la commande `vrsi adapter new ...` qui en démarre un avec le [SDK d'adaptateurs](adapter-sdk.md). L'exécution enregistre toujours ce que les autres sources rapportent |

En Python, `vrsi.attach` fait de même et renvoie l'enregistreur et les objets adaptateurs :

```python
import vrsi

with vrsi.attach("hf-lora", "./store", run="exp-1") as run:
    trainer.add_callback(run.adapter("trainer"))   # trainer: your transformers.Trainer
    trainer.train()

with vrsi.attach("generic", "./store", run="exp-2") as run:
    a = run.rec.artifact("prompt v1", kind="prompt")   # run.rec is a vrsi.Recorder in observe mode
```

Le tableau de bord dessine avec son modèle toute exécution configurée d'après un modèle : ses boîtes, flèches, positions et icônes, avec les chiffres des enregistrements de l'exécution (`vrsi serve`, `vrsi report`). Il utilise exactement la version que l'exécution a enregistrée ; si cette machine ne la possède pas, il le dit et ne dessine rien d'après une autre. Le diagramme déduit des seuls enregistrements reste en dessous.

## 2. Modèles intégrés

| modèle | boucle | adaptateurs | statut |
|---|---|---|---|
| `generic` | une boucle qui appelle elle-même l'enregistreur : proposer, candidats, évaluer, comparer, décider, acceptés | `record-api` | `experimental` |
| `selftrain` | une boucle qui entraîne ses propres poids suivants ; étapes d'entraînement facultatives, via le callback Hugging Face | `record-api`, `hf-trainer` | `experimental` |
| `hf-lora` | un entraînement avec Hugging Face Trainer et LoRA / QLoRA ; un répertoire d'adaptateur terminé peut être importé | `hf-trainer`, `peft-dir` | `experimental` |
| `claude-code` | appels d'outils d'une session Claude Code, par résultat | `claude-code` | `experimental` |
| `sft-data` | affinage supervisé avec une recette de données par tour : données, entraînement, poids, évaluation, décision ; l'entraînement et l'évaluation peuvent être importés depuis des fichiers | `record-api`, `hf-trainer`, `train-dir`, `scalar-log`, `lm-eval-samples` | `experimental` |
| `kernel-opt` | optimisation de noyaux : versions du noyau, exactitude et latence par forme de test, décision, exactitude sur les formes de holdout ([guide](kernel-optimisation.md)) | `record-api` | `experimental` |

Les six sont marqués `experimental` : leurs adaptateurs ont été testés (voir [Enregistrer l'entraînement et les appels d'outils](adapters.md)), mais aucun modèle n'a encore été exécuté de bout en bout contre une version nommée d'un framework. Un modèle ne devient `verified` que lorsque `tested_with` nomme cette version.

## 3. Vos propres modèles

```bash
vrsi template new my-loop --from generic         # your copy, version 1
vrsi template export my-loop my-loop.csv         # edit this file in a spreadsheet or an editor
vrsi template validate my-loop.csv               # lists every problem, saves nothing
vrsi template import my-loop.csv                 # saved as version 2
vrsi template show my-loop --store ./store --run exp-1   # the stages with the numbers of a run
```

Vos modèles sont conservés dans un répertoire à vous (`VRSI_TEMPLATES`, sinon `vrsi/templates` sous votre répertoire de configuration ; `--library DIR` pour une seule commande). L'enregistrement n'écrase jamais : chaque import est un nouveau fichier `<id>/<number>-<hash>.csv`, et le numéro le plus élevé est la version actuelle. Les modèles intégrés sont en lecture seule ; copiez-en un sous un nouvel identifiant pour le modifier. Partager un modèle, c'est envoyer ce seul fichier CSV.

## 4. Le fichier

Une ligne dont l'unique cellule est `[name]` ouvre une section, la ligne suivante est son en-tête et les lignes d'après sont ses données. La virgule, le point-virgule et la tabulation sont acceptés comme séparateur, avec ou sans marque d'ordre d'octets, de sorte que le fichier survit à un tableur dans n'importe quels paramètres régionaux.

```
[template]
key,value
format,vrsi-template/1
id,my-loop
name,t_name

[sources]
source,adapter,via,required,observes,roles
loop,record-api,api,yes,artifact eval decision,

[stages]
stage,label,record_type,where,expected,icon,x,y,group
candidate,s_candidate,artifact,,yes,,0,0,
accepted,s_accepted,decision,verdict=accept,optional,,1,0,

[edges]
from,to,kind,label
candidate,accepted,flow,

[tiles]
stage,metric,field,unit,order
candidate,count,,,1

[labels]
key,en,zh-CN,ja,ko,es,de,fr
t_name,My loop,,,,,,
s_candidate,Candidates,,,,,,
s_accepted,Accepted,,,,,,
```

| section | colonnes | signification |
|---|---|---|
| `[template]` | `key,value` | `format`, `id`, `name` (une clé de libellé) ; facultatifs `family`, `status`, `tested_with` |
| `[sources]` | `source,adapter,via,required,observes,roles` | une ligne par endroit où la boucle est observée : nom de l'adaptateur, mode de raccordement, si le modèle en a besoin, les types d'enregistrement (et rôles d'appels de modèle) qu'il rapporte |
| `[params]` | `source,param,type,required,default` | réglages facultatifs d'une source : `str`, `int`, `float`, `bool` ou `path`. Un `path` n'a pas de valeur par défaut, car il appartient à une machine |
| `[stages]` | `stage,label,record_type,where,expected,icon,x,y,group` | boîtes du diagramme : le type d'enregistrement que contient la boîte, un filtre facultatif, si la boucle est censée le rapporter, la position |
| `[edges]` | `from,to,kind,label` | flèches entre boîtes : `flow`, `feedback` ou `about` |
| `[tiles]` | `stage,metric,field,unit,order` | chiffres affichés dans une boîte : `count`, ou `latest`, `mean`, `min`, `max`, `sum` d'un champ numérique |
| `[labels]` | `key,en,zh-CN,ja,ko,es,de,fr` | tous les textes affichés, en sept langues au plus ; l'anglais est obligatoire, les autres s'y rabattent |
| `[icons]` | `icon,path` | vos propres images pour les étapes : un nom et le chemin d'un fichier PNG ou JPEG sur votre machine |
| `[alerts]` | `alert,label,level,on,stage,from,to,metric,field,is,op,value` | vos propres règles pour marquer une étape ou une flèche sur le tableau de bord (section 4.1) |

vRSI fournit un jeu d'icônes ; `vrsi template show` d'un modèle intégré montre leurs noms dans la colonne `icon`. Pour une icône à vous, ajoutez à `[icons]` une ligne avec un nom et le chemin d'un fichier PNG ou JPEG (256 Kio au plus ; un chemin relatif part de votre bibliothèque de modèles) et utilisez ce nom dans `[stages]`. vRSI se contente de lire le fichier ; celui qu'il ne peut pas afficher est signalé sur la page et remplacé par l'icône par défaut.

### 4.1 Vos propres règles : `[alerts]`

vRSI enregistre et montre ; il n'a aucune règle qui dise quand une exécution est en difficulté, et ses modèles
intégrés n'en ont aucune. Si vous voulez que le tableau de bord marque quelque chose, vous écrivez la règle vous-même
dans la section `[alerts]` de votre modèle. La machine à états de l'exécution ([debugging.md](debugging.md), section
11) liste alors chaque règle avec le nombre qu'elle a lu, et colore l'étape ou la flèche d'une règle qui est vraie.
La page indique que ce sont les règles de l'auteur du modèle. Une règle ne change que ce qui est affiché. Elle
n'arrête, ne conditionne ni ne modifie jamais votre boucle.

Une règle lit **un nombre** dans les enregistrements de l'exécution, le compare à **une valeur fixe** et nomme un
niveau.

| colonne | signification |
|---|---|
| `alert` | nom de la règle, unique dans le fichier |
| `label` | clé dans `[labels]` : le texte affiché pour la règle |
| `level` | `info`, `warn` ou `alarm` : bleu, ambre ou rouge. C'est vous qui choisissez ; vRSI n'y attache aucun sens |
| `on` | ce que lit la règle : `stage`, `move`, `quiet` ou `streak` (ci-dessous) |
| `op`, `value` | la comparaison : `lt` <, `le` ≤, `gt` >, `ge` ≥, `eq` =, `ne` ≠, et le nombre auquel comparer |

| `on` | lit | cellules utilisées |
|---|---|---|
| `stage` | un nombre d'une étape, exactement comme une tuile le montre | `stage`, `metric` (`count`, `latest`, `mean`, `min`, `max`, `sum`), `field` (pas pour `count`) |
| `move` | combien de fois le journal est passé directement d'une étape à une autre | `from`, `to` |
| `quiet` | secondes écoulées depuis le dernier enregistrement de l'exécution, ou d'une étape | `stage` (facultatif) |
| `streak` | combien des derniers enregistrements d'une étape, à la suite, ont un texte donné dans un champ ; `!text` signifie tout sauf ce texte | `stage`, `field`, `is` |

Les cellules qu'un genre de règle n'utilise pas restent vides. Exemple :

```
[alerts]
alert,label,level,on,stage,from,to,metric,field,is,op,value
low,a_low,warn,stage,evaluate,,,latest,mean,,lt,0.6
rej,a_rej,alarm,streak,decide,,,,verdict,!accept,ge,3
back,a_back,info,move,,evaluate,candidate,,,,gt,0
quiet,a_quiet,alarm,quiet,,,,,,,gt,600
```

La première règle est vraie tant que la dernière évaluation a une moyenne inférieure à 0,6 ; la deuxième quand les
trois dernières décisions n'étaient pas `accept` ; la troisième dès qu'une évaluation a été directement suivie d'un
nouveau candidat ; la quatrième quand aucun enregistrement n'est arrivé depuis dix minutes.

* Une règle dont le nombre n'existe pas encore (une moyenne sur aucun enregistrement) est affichée comme *rien à lire
  pour l'instant*. Elle n'est ni vraie ni fausse.
* Une règle `quiet` n'est évaluée que par le tableau de bord en direct : elle a besoin de l'heure de lecture. Le
  rapport hors ligne et le curseur de retour en arrière ne l'évaluent pas. Pour elle, la page en direct relit la
  machine à états toutes les 30 secondes.
* Il n'y a pas de règle par tour (« pas d'amélioration depuis N tours ») : le format de données ne nomme pas les
  tours. `streak` sur les décisions est ce que les enregistrements permettent de plus proche.
* Les règles font partie de la version du modèle : un modèle avec d'autres règles a un autre hash. Un modèle sans
  `[alerts]` garde le hash qu'il avait avant que cette section existe.
* Les règles sont lues par le tableau de bord de la machine qui détient le modèle. Elles ne sont pas envoyées au nœud
  central.

## 5. Règles du fichier

- La lecture est stricte. Une section, une colonne, une clé, un type d'enregistrement ou un champ inconnus, ou une référence à une étape, une source ou un libellé que le fichier ne définit pas, rend tout le fichier non valide. Rien n'est enregistré à partir d'un fichier non valide, et chaque problème est listé avec section, ligne et colonne.
- Une cellule qu'un tableur exécuterait comme formule (elle commence par `=`, `+`, `-` ou `@`, y compris en pleine chasse) est refusée, pas échappée. Seules les colonnes numériques peuvent commencer par un signe moins.
- `where` n'admet que l'égalité, sur des champs texte du type d'enregistrement : `role=proposer`, `verdict=accept`, `kind=adapter` ; plusieurs conditions se joignent par `;`.
- Un chiffre est un fait brut des enregistrements de sa boîte. `field` est un champ numérique du type d'enregistrement, ou `map.key` comme `metrics.loss`. Sans valeur, le chiffre reste vide, jamais 0.
- Le hachage du contenu porte sur les lignes, pas sur la mise en forme : réenregistrer avec un autre séparateur, d'autres guillemets ou un autre ordre de lignes ne le change pas. L'enregistrement `template` du journal porte ce hachage, si bien qu'un lecteur sait avec quelle version une exécution a été configurée.
- Limites : 1 Mio par fichier, 500 étapes, 2000 arêtes, 2000 caractères par cellule.

## 6. Ce qui n'existe pas encore

- La page ne permet pas encore de modifier les modèles ; modifiez-les avec export et import.
- Il n'y a pas encore de modèle pour GEPA, ACE, OpenEvolve, ShinkaEvolve ni LLaMA-Factory : il leur faut des adaptateurs qui n'existent pas encore.
- Aucune commande ne surveille un répertoire de fichiers écrits par une boucle.
