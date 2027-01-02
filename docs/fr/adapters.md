# Enregistrer l'entraînement et les appels d'outils

[English](../adapters.md) · [简体中文](../zh-CN/adapters.md) · [日本語](../ja/adapters.md) · [한국어](../ko/adapters.md) · [Español](../es/adapters.md) · [Deutsch](../de/adapters.md) · **Français**

En plus des candidats, des évaluations et des décisions, vRSI enregistre deux autres parties d'une boucle RSI : comment les poids ont été entraînés et quels outils un agent a appelés. Les deux adaptateurs ne font que lire. Ils stockent les faits tels qu'ils sont rapportés, jamais le contenu, et un problème d'enregistrement n'arrête jamais l'entraînement ni l'agent. Format des enregistrements : [format de données §6.2](data-format.md).

## 1. Entraînement : ajustement fin complet, LoRA, QLoRA

### 1.1 `Trainer` de Hugging Face, enregistré en direct

```python
import vrsi
from vrsi.adapters.hf import trainer_callback

rec = vrsi.Recorder("./vrsi-store", run="sft-1")
base = rec.artifact(hash="sha256:...", kind="weights")   # optional
cb = trainer_callback(rec, base=base)
trainer = Trainer(model=model, args=args, train_dataset=ds, callbacks=[cb])
trainer.train()
model.save_pretrained("out/adapter")
cb.record_output("out/adapter")
rec.close()
```

Le même callback fonctionne avec `SFTTrainer` (TRL) et avec les outils qui pilotent un `Trainer`. Il écrit :

* Un enregistrement `train` au début de l'entraînement : réglages de l'adaptateur lus dans `model.peft_config` (méthode, rang, alpha, dropout, modules cibles), quantification lue dans `model.config.quantization_config`, hyperparamètres, nombre d'exemples, nombres de paramètres total et entraînables, appareil, version de la bibliothèque.
* Un enregistrement `train_log` à chaque journalisation de l'entraîneur : perte, taux d'apprentissage, norme du gradient, métriques d'évaluation. Une valeur NaN ou infinie est conservée par son nom dans `nonfinite`.
* Un enregistrement `artifact` par checkpoint sauvegardé constitué d'un seul fichier de poids (type `adapter` ou `weights`), relié à l'entraînement par son champ `train`.
* Un enregistrement `train_end` quand l'entraînement se termine. Un entraînement qui lève une exception n'en écrit pas, et le tableau de bord le signale comme entraînement sans enregistrement de fin.

### 1.2 Un répertoire d'adaptateur déjà entraîné

```bash
vrsi import-adapter STORE path/to/adapter --run sft-1 [--quant-bits 4] [--base sha256:...] [--label NAME]
```

La commande lit `adapter_config.json`, calcule le hachage du fichier de poids et importe la courbe de perte depuis `trainer_state.json` si l'outil en a laissé un. Elle n'a besoin d'aucune bibliothèque d'entraînement et couvre donc les adaptateurs écrits par PEFT, LLaMA-Factory, Axolotl, Unsloth et les autres outils qui utilisent la structure PEFT. Tout ce qu'elle écrit est marqué comme importé (`src` = `imp`). `training_args.bin` est un pickle et n'est jamais ouvert.

**QLoRA.** Un répertoire d'adaptateur ne dit pas si le modèle de base était quantifié pendant l'entraînement : un adaptateur QLoRA ressemble à un adaptateur LoRA. vRSI n'enregistre la quantification que si le callback l'observe en direct ou si vous passez `--quant-bits`. Sans l'un ni l'autre, le champ `quant` est absent, ce qui signifie « non enregistré » et non « non quantifié ».

### 1.3 Un répertoire d'affinage complet terminé

```bash
vrsi import-train STORE path/to/output --run sft-1 [--base-model NAME] [--base sha256:...] [--label NAME]
```

Pour un entraînement qui a mis à jour tous les poids (sans adaptateur). La commande hache le fichier de poids (`model.safetensors` ou `pytorch_model.bin`) et importe la courbe de perte depuis `trainer_state.json`. Le `Trainer` de Hugging Face écrit ce fichier dans chaque répertoire `checkpoint-<step>` ; quand le répertoire indiqué n'en contient pas, l'état du point de contrôle au numéro le plus élevé est donc lu, et la commande dit quel fichier elle a lu. Le répertoire ne nomme pas le modèle de base : passez `--base-model`. Les anciennes versions de transformers écrivaient dans `config.json` le chemin depuis lequel le modèle avait été chargé ; s'il s'y trouve et que vous ne passez aucun nom, il est utilisé et marqué comme inféré. Un répertoire contenant `adapter_config.json` est refusé : utilisez `import-adapter` pour celui-ci.

### 1.4 Un journal de nombres par pas (JSONL ou CSV)

```bash
vrsi import-scalars STORE train_log.jsonl --run sft-1 [--step iteration] [--epoch epoch] [--columns loss,lr]
                    [--trainer megatron-lm] [--base-model NAME] [--train ID]
```

Pour les outils qui écrivent leur propre journal (Megatron-LM, votre propre boucle) : exportez les nombres en JSONL (un objet par ligne) ou en CSV (avec ligne d'en-tête ; `.tsv` avec tabulations) et importez le fichier. Une colonne contient le pas (`step`, ou celle que nomme `--step`). Toute autre colonne dont la valeur est un nombre devient une métrique d'un enregistrement `train_log` ; le texte, les cellules vides et les valeurs imbriquées sont laissés de côté. Une ligne sans numéro de pas entier d'au moins 0 est ignorée et comptée, et la commande affiche ce compte.

Sans `--train`, un nouvel enregistrement `train` est d'abord écrit avec ce que vous déclarez (`--trainer`, `--base-model`, `--base`, `--label`) : le fichier lui-même ne dit rien des réglages de l'entraînement. Avec `--train ID`, les nombres sont ajoutés à cet entraînement, par exemple un journal d'évaluation à côté du journal d'entraînement. Les fichiers d'événements TensorBoard et les exécutions Weights & Biases ne sont pas lus.

### 1.5 Toute autre boucle d'entraînement

```python
tr = rec.train(base=base, peft={"type": "LORA", "r": 16, "alpha": 32, "targets": ["q_proj", "v_proj"]},
               quant={"bits": 4, "type": "nf4"}, hp={"lr": 2e-4, "batch": 8}, data={"n": len(examples)})
for step, loss in loop():
    rec.train_log(tr, step, {"loss": loss})
rec.train_end(tr, steps=step)
rec.artifact(adapter_bytes, kind="adapter", parents=[base], op="train", train=tr)
```

### 1.6 Limites

* Pendant l'entraînement, les fichiers de poids de plus de 1 GiB ne sont pas hachés, car le hachage bloque la boucle d'entraînement (`hash_limit` change ce seuil). Un tel checkpoint n'a pas d'enregistrement d'artefact. Les poids répartis sur plusieurs fichiers ne sont pas hachés non plus.
* Les poids de base ne sont pas hachés automatiquement. Passez `base=` si vous les avez enregistrés.
* D'un chemin de modèle local, seul le dernier composant est stocké : aucun répertoire contenant un nom d'utilisateur n'entre dans le journal.
* Testé avec transformers 5.27 et peft 0.22 sur CPU avec un véritable entraînement LoRA. La lecture de la quantification d'un modèle bitsandbytes est testée sur son objet de configuration, pas encore sur un GPU.
* `import-train` et `import-scalars` n'écrivent aucun enregistrement `train_end` : un répertoire ou un fichier journal ne dit pas comment l'entraînement s'est terminé.
* `import-train` est testé avec le répertoire de sortie d'un véritable affinage complet (transformers 5.27, CPU).
* Le tableau de bord trace la courbe de perte à partir de la métrique nommée `loss`. Un journal qui la nomme autrement (par exemple `lm loss`) est stocké et compté en entier, mais sa courbe n'est pas tracée.

## 2. Appels d'outils d'un harness d'agent

### 2.1 Claude Code

```bash
vrsi hook claude-code STORE --settings [--run NAME]   # creates the store, prints the settings
vrsi hook claude-code STORE --flush  [--run NAME]     # write waiting tool calls into the log now
```

Fusionnez le bloc `hooks` affiché dans `.claude/settings.json` (projet) ou `~/.claude/settings.json`. Dès lors :

* `PostToolUse`, `PostToolUseFailure` et `PermissionDenied` produisent chacun un enregistrement `tool_call` avec le résultat `ok`, `error` ou `denied`.
* Un enregistrement contient le nom de l'outil, le serveur MCP, le type d'agent, le résultat, la durée mesurée par Claude Code, les tailles de l'entrée et du résultat, et des hachages à clé de l'entrée, du résultat, de l'id de session et de l'id d'appel. L'entrée, le résultat, le répertoire de travail et le chemin de la transcription ne sont pas stockés.
* Le processus du hook ajoute seulement l'enregistrement préparé à `spool/` dans le magasin (environ 50 ms, en arrière-plan). Quand Claude termine un tour (`Stop`) ou que la session se termine (`SessionEnd`), les enregistrements en attente sont écrits dans le journal chaîné par hachage, en un seul segment. D'ici là, ils ne sont ni dans le journal, ni dans le tableau de bord, ni dans les exports ; `--flush` les écrit tout de suite.
* Le hook n'affiche rien, se termine toujours avec le statut 0 et est enregistré comme `async` : il ne peut ni bloquer ni modifier un appel d'outil. Un échec est une ligne dans `hook-errors.log` dans le magasin.

Non observable par ces événements de hook, et donc non enregistré : un appel que l'utilisateur a annulé pendant son exécution, un appel que l'utilisateur a refusé dans une boîte de dialogue d'autorisation, et un appel rejeté avant l'exécution de tout hook (outil inconnu, entrée invalide). Le hook ne prend pas en charge les magasins chiffrés.

### 2.2 Une boucle d'agent en Python ou un autre harness

```python
@rec.tool(server="local")            # returns and raises exactly what the tool does
def search(query): ...

rec.tool_call("search", harness="my-agent", outcome="ok", session=sid, call=cid,
              args=arguments, result=output, latency_ms=12.5)
```

`args` et `result` sont hachés avec la clé du magasin, mesurés, puis abandonnés. Les données sans forme JSON canonique ne laissent ni hachage ni taille.

**Appels d'outils depuis du code (programmatic tool calling).** Quand le modèle écrit un programme qui appelle vos
outils (par exemple le programmatic tool calling de l'API Claude), chaque appel revient quand même à votre code pour
être exécuté. Enregistrez-le là où vous l'exécutez, avec l'appelant que l'API indique :

```python
for block in response.content:
    if block.type == "server_tool_use":          # e.g. code_execution: the code run, its code as a keyed hash
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, via="direct")
    elif block.type == "tool_use":
        output = run_tool(block.name, block.input)
        from_code = block.caller.type != "direct"
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, result=output,
                      via="code" if from_code else "direct",
                      parent=block.caller.tool_id if from_code else None)
```

Les appels d'une même exécution de code partagent alors `parent`, qui est égal au `call` de l'enregistrement de cette
exécution de code. Le tableau de bord les compte par outil dans la colonne « Depuis le code » : leurs résultats sont
allés au programme, pas dans le contexte du modèle. Le décorateur `@rec.tool` ne peut pas savoir comment un appel a
été fait et omet `via`.

### 2.3 Limites

* Seul Claude Code dispose d'un adaptateur de hook prêt à l'emploi. Les autres harness appellent `rec.tool_call` depuis leur propre hook ou plugin.
* Le hook de Claude Code voit chaque appel d'outil que Claude Code exécute. Quand un script que Claude lance avec Bash appelle lui-même des programmes ou des services, le hook enregistre un appel `Bash` ; ce que le script a fait à l'intérieur n'est pas dans le journal.
* Un magasin n'a qu'un seul écrivain à la fois. Pointez le hook vers son propre magasin, pas vers un magasin dans lequel écrit une boucle en cours ; une écriture qui trouve le magasin occupé laisse le spool pour la suivante.
* Les noms d'outils sont stockés tels quels. Ne mettez pas de données personnelles dans les noms d'outils que vous définissez.

## 3. Résultats d'évaluation

### 3.1 lm-evaluation-harness

```bash
lm_eval --model ... --tasks TASK --output_path out --log_samples
vrsi import-lm-eval STORE out/.../samples_TASK_<time>.jsonl --run sft-1 --artifact sha256:... --split dev
                    [--filter NAME] [--scores] [--task NAME]
```

La commande écrit un enregistrement `eval` par métrique, avec le résultat de chaque document, pour l'artefact que vous nommez : les poids ou l'adaptateur évalués. Il doit déjà être enregistré dans l'exécution, par exemple par `import-train`. De chaque ligne, seuls `doc_id`, le nom du filtre et les valeurs des métriques sont lus. Les documents, les prompts et les réponses n'entrent pas dans le journal, et les id de document sont stockés sous forme de hachages à clé, comme tous les id d'élément.

* `--split` est obligatoire : le fichier ne peut pas dire si ces documents ont servi à la sélection (`dev`) ou ont été mis de côté (`holdout`).
* Une métrique dont les valeurs sont toutes 0 ou 1 est enregistrée comme réussie ou échouée par document, toute autre comme un score par document. `--scores` conserve toutes les métriques comme des scores.
* Une métrique sous un filtre lm-eval autre que `none` est enregistrée comme `metric@filter`.
* Une métrique sans nombre unique par document (`bleu`, `perplexity`) est laissée de côté et nommée dans la sortie. Les valeurs au niveau du corpus sont dans le `results_*.json` de lm-eval, qui n'est pas lu.
* Vérifié avec des fichiers écrits par lm-eval 0.4.13.

### 3.2 Limites

* Les répertoires de résultats d'OpenCompass ne sont pas encore lus. Tout évaluateur peut enregistrer via `rec.eval`.

## 4. Journaux d'expériences d'une boucle

### 4.1 Boucles autoresearch

Une boucle autoresearch laisse un agent de programmation modifier un programme, lancer un benchmark et conserver la modification quand le nombre s'est amélioré. Son journal est importé après coup :

```bash
vrsi import-autoresearch STORE results.tsv     --run NAME [--metric COLUMN] [--higher-is-better] [--descriptions]
vrsi import-autoresearch STORE .auto/log.jsonl --run NAME [--descriptions]
```

* `results.tsv` est le fichier que `program.md` de karpathy/autoresearch demande à l'agent d'écrire : colonnes `commit`, la métrique (`val_bpb`), `memory_gb`, `status` (`keep`, `discard`, `crash`) et `description`. Le fichier ne dit ni quelle colonne est la métrique ni quel sens est meilleur : la première colonne qui n'est pas `commit`, `status` ou `description` est prise, et un nombre plus petit compte comme meilleur, sauf indication contraire de votre part.
* `.auto/log.jsonl` est le journal de pi-autoresearch. Il nomme lui-même sa métrique et son sens. Une ligne `config` commence un nouveau segment de référence, comme dans l'outil.

Ce qui est écrit, le tout marqué comme importé :

* Un `artifact` de type `code` par expérience. **Le journal ne contient pas le code, donc l'id de l'artefact est le hachage d'un nom, pas du code** : de l'id du commit quand la ligne a un commit à elle, sinon du nom de l'exécution et de son numéro (pi-autoresearch ne commite que ce qu'il conserve). L'étiquette dit lequel. Le parent est l'expérience conservée en dernier avant la ligne ; le journal ne l'indique pas, donc `parents` est marqué comme déduit.
* Un `eval` par ligne contenant une mesure : le nombre unique donné par le benchmark, sur un index d'éléments à un élément. Une exécution qui a planté n'a pas de mesure et ne reçoit pas d'`eval`.
* Une `decision` par ligne : `keep` comme acceptation, tout autre statut comme rejet, avec le numéro d'exécution et le statut dans le motif. La comparaison enregistrée avec une décision est la paire de mesures uniques, elle indique donc `n` = 1. Une ligne qui a mesuré de nouveau le code conservé ajoute une seconde évaluation du même artefact.

Ce que cela montre et que le journal seul ne montre pas : `vrsi items STORE --metric val_bpb` liste chaque mesure dans l'ordre, chaque décision nomme les deux évaluations sur lesquelles elle repose, et chacune d'elles est une mesure contre une mesure. vRSI n'ajoute aucune estimation du bruit.

### 4.2 Limites

* `results.tsv` a été exécuté sur un fichier écrit par une session réelle : karpathy/autoresearch au commit `228791fb`, piloté par opencode 2.6.7 le 2026-12-22 sur une RTX 5070 Ti de 16 GB, une référence et quatre expériences (trois conservées, deux rejetées). `train.py` a été modifié avant la référence pour tourner sur ce GPU : un lot plus petit, et l'attention de PyTorch à la place du noyau précompilé, qui n'a pas de build pour lui. Les cinq valeurs stockées et les cinq décisions sont égales au fichier. Absent de ce fichier : une expérience plantée. Le lecteur a été écrit d'après `program.md` de karpathy/autoresearch (état du 2026-12-20).
* `.auto/log.jsonl` est expérimental : écrit d'après le code source de pi-autoresearch 2.4.0 et testé avec un fichier de journal construit à la main sous la forme qu'écrit ce code. **Pas encore exécuté sur un journal que pi-autoresearch a écrit lors d'une session réelle.**
* L'import est un enregistrement fait après coup. La chaîne de hachage protège ce qui a été importé à partir du moment de l'import ; elle ne peut pas montrer si le fichier de journal a été modifié avant.
* La description d'une ligne est un texte libre écrit par l'agent ; elle n'est stockée qu'avec `--descriptions`, dans l'étiquette de l'artefact, coupée à 200 caractères.
* La `confidence` de pi-autoresearch est son propre nombre. Elle est copiée dans le motif de la décision et nommée comme telle ; vRSI ne la recalcule pas.
* Non importés : l'utilisation de la mémoire, les durées, les métriques secondaires, les lignes de hooks, les raisons données par l'agent et l'heure de chaque expérience (les enregistrements portent l'heure de l'import). La sortie nomme ce qui a été laissé de côté.
* Dans le mode de pi-autoresearch à plusieurs objectifs, seul le nombre de `metric` est importé.
* Un retour en arrière manuel de la branche n'est visible dans aucun des deux journaux ; le parent déduit est alors faux pour les lignes qui suivent.
* Un journal dans lequel un même nom de métrique est « plus petit est meilleur » dans une partie et « plus grand est meilleur » dans une autre est refusé.

## 5. Une recherche en cours

### 5.1 GEPA

GEPA (`gepa.optimize`, `optimize_anything`, l'optimiseur GEPA de DSPy) appelle à chaque pas les objets de sa liste `callbacks`. L'adaptateur de vRSI est un tel objet :

```python
from vrsi.adapters.gepa import GepaAdapter

with GepaAdapter("./vrsi-store", run="gepa-1") as adapter:      # kind="prompt" by default; "code", "skill" ...
    result = gepa.optimize(seed_candidate=..., trainset=..., valset=..., callbacks=[adapter], ...)
```

Il ne fait qu'écouter : rien de ce qu'il fait n'atteint la recherche, et GEPA intercepte lui-même ce qu'un callback lève. Pendant que la recherche tourne, sont écrits :

* Un `artifact` par candidat et par proposition, **y compris pour une proposition que GEPA rejette**. L'id est le SHA-256 du JSON canonique du candidat (nom du composant et texte) ; le texte n'est jamais stocké. Le fichier d'état de GEPA ne garde pas le texte d'une proposition rejetée, donc son hachage n'existe que si l'exécution a été enregistrée en direct.
* Par proposition : les scores du parent et de la proposition sur le même mini-lot, élément par élément (partition `search`), et la décision de GEPA avec le motif donné par GEPA, par exemple « New subsample score 1.0 not better than old score 3.0 » ou « Passed acceptance ... but was not selected by the selection strategy ».
* Par candidat ajouté au réservoir de GEPA : son score sur chaque élément de validation sur lequel il a été évalué (partition `dev`).
* Par fusion : le candidat fusionné avec ses deux parents, et s'il a été ajouté.
* À la fin : le candidat que GEPA renvoie comme meilleur face à la graine, avec tous les autres candidats notés en validation comme famille de cette sélection, et un enregistrement `run_end` : résultat `done`, ce candidat, et les appels à la métrique et les itérations que GEPA a utilisés. Quand une erreur met fin à la recherche (l'événement d'erreur de GEPA dit qu'elle ne continuera pas), `run_end` indique `error` avec le nom de classe de l'exception.

Les événements de GEPA ne contiennent pas son budget (`max_metric_calls` et les autres conditions d'arrêt). Pour l'enregistrer, passez-le avec l'adaptateur : `GepaAdapter(store, run=..., budget={"evals": 500})`. La vue d'ensemble montre alors la part que l'exécution en a utilisée.

Le suivi de GEPA avec W&B et MLflow montre ces nombres ; ici chacun d'eux est une ligne d'un journal chaîné par hachage que chacun peut recalculer : `vrsi verify`, `vrsi compare`, `vrsi items STORE --metric score`.

Pour une exécution terminée qui n'a pas été enregistrée en direct, `tools/replay/import_gepa_state.py` lit le `gepa_state.bin` de GEPA ; un candidat reçoit le même id d'artefact par les deux voies.

### 5.2 Limites

* Exécuté avec GEPA 0.1.4 sur une vraie recherche `gepa.optimize` d'une tâche jouet sans modèle de langage : une proposition par itération, plusieurs propositions par itération avec une stratégie de sélection, et des fusions. Les scores de validation, la lignée et le meilleur candidat du magasin sont égaux à ce que renvoie GEPA (`tests/adapters/test_gepa_live.py` ; la CI l'exécute dans les jobs avec les extras `all`, qui installent GEPA 0.1.4 ; ailleurs il s'exécute là où GEPA est installé). **Pas encore exécuté avec un modèle de langage, via `optimize_anything` ni dans DSPy.**
* Non enregistrés : prompts, sorties du modèle, trajectoires, le jeu de données réflexif, coût en tokens et budget, une évaluation de mini-lot après laquelle GEPA n'a fait aucune proposition, et les scores de mini-lot d'une fusion.
* Les scores d'une itération sont lus dans le propre enregistrement que GEPA en fait (`state.full_program_trace`) à la fin de l'itération. Si cet enregistrement et les événements de l'itération divergent, rien de l'itération n'est écrit et l'échec est compté dans `adapter.errors`.
* Deux candidats de même texte sont un seul artefact ; il garde les parents avec lesquels il a été enregistré en premier.
* Les id des exemples d'entraînement et de validation sont stockés sous forme de hachages à clé ; `public_ids=True` les stocke en clair.
* Un exemple tiré deux fois dans un mini-lot est enregistré une fois (son premier score), comme dans l'importateur du fichier d'état.

## 6. Un fichier d'évaluations

### 6.1 Tableau de scores PenguinHarness

PenguinHarness tient un `scoreboard.yaml` par Benchmark. Chaque entrée est une évaluation d'une version d'Agent State : le modèle sur lequel elle a tourné et, par Case, le score de chaque Run (0 à 100) à côté de moyennes écrites par le modèle. PenguinHarness affiche ces moyennes telles qu'écrites ; son lecteur précise que rien ne les recalcule. Le fichier est importé après coup :

```bash
pip install "vrsi[yaml]"                                  # reading YAML needs PyYAML
vrsi import-penguin STORE scoreboard.yaml --run NAME [--agent ID] [--model PROVIDER/MODEL_ID@THINKING] [--split dev]
```

Une exécution du magasin reçoit les évaluations d'un agent sur un réglage de modèle, car les scores d'agents ou de modèles différents ne mesurent pas la même chose. Quand le fichier en contient plusieurs, la commande s'arrête et les liste ; choisissez avec `--agent` et `--model`.

Ce qui est écrit, le tout marqué comme importé :

* Un `artifact` de type `other` par version d'Agent State. **Le tableau de scores ne contient aucun contenu d'une version, donc l'id de l'artefact est le hachage d'un nom** (id de l'agent et version) ; l'étiquette le dit. Le parent est la version différente évaluée en dernier avant la première évaluation de la version ; le fichier ne l'indique pas, donc `parents` est marqué comme déduit.
* Un index d'éléments par liste distincte d'id de Case.
* Par évaluation, un `eval` par position de Run, contenant le score de ce Run pour chaque Case qui en a un. `seed` contient la position du Run dans la liste du Case (1, 2, ...) : PenguinHarness n'a pas de graines, et c'est la position qui distingue les Runs d'une évaluation. `evaluator` contient le réglage du modèle.

**Aucune moyenne du fichier n'est stockée.** Chaque moyenne du magasin est calculée à partir des scores des Runs, de sorte que `vrsi items STORE --metric score` et `vrsi compare` reposent sur des nombres que chacun peut recalculer. La commande affiche aussi combien de moyennes du fichier diffèrent de la moyenne des scores qu'elles représentent de plus que l'arrondi prescrit par PenguinHarness (deux décimales) : le score d'un Case face à ses Runs, le score d'une évaluation face aux scores de ses Cases. Elle compte ; elle ne refuse ni ne corrige rien.

### 6.2 Limites

* Expérimental : écrit d'après le format de tableau de scores de `@penguinharness/rsi-workbench` 0.2.0 (son lecteur `scoreboard.ts` et ses Skills) et testé avec le tableau de scores du Benchmark d'exemple fourni par ce paquet, que son propre texte qualifie de données d'exemple, et avec des fichiers construits à la main. **Pas encore exécuté sur un tableau de scores écrit par une vraie évaluation PenguinHarness.**
* Aucune `decision` n'est écrite. Le fichier contient des évaluations, pas des décisions : qu'une version ait été acceptée n'y figure pas, et un candidat que PenguinHarness a rejeté n'y entre jamais.
* L'import est un enregistrement fait après coup. La chaîne de hachage protège ce qui a été importé à partir du moment de l'import ; elle ne peut pas montrer si le fichier a été modifié avant.
* Importer de nouveau le même fichier ajoute ses évaluations une seconde fois. Importez un tableau de scores une seule fois, dans une nouvelle exécution.
* Non importés : coût, durée, id de session, résumés et heure de chaque évaluation (les enregistrements portent l'heure de l'import ; l'ordre du fichier est conservé).
* Une entrée que le propre lecteur de PenguinHarness écarte comme mal formée est ignorée selon les mêmes règles, de même qu'une entrée qui liste un Case deux fois. La commande affiche combien.
* L'appariement du Run 1 avec le Run 1 dans une comparaison de deux versions suit la position dans le fichier ; les Runs sont des répétitions indépendantes, donc un autre appariement est tout aussi valable.

## 7. Programmes d'une recherche évolutive

OpenEvolve et ShinkaEvolve conservent ce qu'une recherche a produit sous forme d'un ensemble de programmes : chacun avec un id, son code, l'id de son parent et les nombres renvoyés par son évaluation. Les deux sont importés après coup, dans les mêmes enregistrements.

```bash
vrsi import-openevolve STORE out/checkpoints/checkpoint_100 --run NAME [--trace out/evolution_trace.jsonl] [--metric combined_score] [--lower-is-better]
vrsi import-shinka     STORE results/programs.sqlite        --run NAME
```

Ce qui est écrit, le tout marqué comme importé :

* Un `artifact` de type `code` par programme. **L'id est le SHA-256 du code du programme**, que les deux frameworks stockent. Deux programmes de même code sont un seul artefact. Le parent est celui que le framework a noté.
* Un `eval` par programme et par métrique : le nombre stocké par le framework, sur un index d'éléments à un élément. **Ces frameworks gardent un nombre par programme, pas un résultat par cas de test**, donc une comparaison de deux programmes repose sur une mesure de chaque côté (`n` = 1). vRSI n'ajoute aucune estimation du bruit.
* Un programme dont l'évaluation **a échoué avant un score** reçoit un `eval` de la métrique principale avec son `outcome` (`error` ou `timeout` ; le type d'erreur là où les fichiers le nomment) et sans nombre ; il est donc compté comme échoué et jamais comme un score de 0.
* Une `decision` pour le programme que le framework suit comme son meilleur (`best_program_id`), face à son plus ancien ancêtre présent dans les fichiers.

Aucun des deux frameworks n'écrit dans ces fichiers son budget (itérations, générations, plafond de coût de l'API) ni la façon dont l'exécution s'est terminée ; aucun `run.budget` ni `run_end` n'est donc enregistré pour eux.

### 7.1 OpenEvolve

Un répertoire de checkpoint contient les programmes **présents dans la population à ce moment-là**. Un programme que la limite de population a retiré n'y est plus, et un programme du checkpoint peut nommer un parent qui n'y est plus ; la commande affiche combien le font.

Si l'exécution avait `evolution_trace.enabled: true`, passez son `evolution_trace.jsonl` avec `--trace`. Chacune de ses lignes nomme un parent, un enfant et les métriques des deux, si bien que les programmes perdus par le checkpoint reviennent avec leurs scores et leur place dans la lignée. La trace ne contient leur code que si l'exécution avait `include_code: true` ; sinon, un tel programme est enregistré par son id (l'id de l'artefact est alors le hachage d'un nom, et l'étiquette le dit).

Une métrique est importée, `combined_score`, sauf si vous en nommez une autre avec `--metric`. OpenEvolve classe selon `combined_score` et une valeur plus grande est meilleure ; pour une autre métrique, les fichiers ne disent pas quel sens est meilleur, indiquez-le donc avec `--lower-is-better` le cas échéant.

OpenEvolve stocke `{"error": 0.0}` pour un programme dont l'évaluation a levé une exception, avec `"timeout": true` quand il a manqué de temps. Un tel programme est enregistré comme échoué (`outcome` `error` ou `timeout`). Là où les artefacts de l'évaluateur sont activés, `error_type` dans l'`artifacts_json` du programme donne le type d'erreur (le nom de classe d'une exception, ou `crash`, `memory_limit` ...) ; le message d'erreur n'est pas lu.

### 7.2 ShinkaEvolve

`programs.sqlite` garde chaque programme de l'exécution, correct ou non. Deux métriques sont importées par programme telles que stockées : `combined_score` et `correct` (si le programme a réussi la validation de la tâche). La copie du premier programme que ShinkaEvolve fait pour une autre île est le même code et n'a pas été réévaluée ; elle n'ajoute ni artefact ni mesure. La base de données est ouverte en lecture seule.

ShinkaEvolve écrit aussi quels programmes il a mis dans le prompt à côté du parent (`archive_inspiration_ids`, `top_k_inspiration_ids`). Ils deviennent la liste `shown` de l'artefact : ce qui a été montré au modèle, en plus du parent, quand il a écrit le programme. Seuls des programmes déjà enregistrés sont listés, jamais le programme lui-même ni son parent ; quand deux programmes ont le même code, ils forment un seul artefact et sont listés une fois.

Un programme dont l'évaluation a échoué est stocké avec `combined_score` 0.0 et `correct` false. Les versions récentes le marquent dans les métadonnées du programme (`evaluation_failed`) ; un tel programme est enregistré comme échoué (`outcome` `error`) au lieu de ces deux nombres. Une proposition qui n'a produit aucun programme (l'`attempt_log` de ShinkaEvolve) n'a pas de candidat à enregistrer et n'est pas lue.

### 7.3 Suivre une recherche en cours : `vrsi watch`

`vrsi watch` lit les mêmes fichiers **pendant que la recherche tourne**, depuis son propre processus à côté, et enregistre ce qui est nouveau quelques secondes après que le framework l'a écrit :

```bash
vrsi watch STORE openevolve out                     --run NAME [--interval 5] [--metric combined_score] [--lower-is-better]
vrsi watch STORE shinka     results/programs.sqlite --run NAME [--interval 5]
```

* **La recherche n'est pas modifiée.** Rien n'y est importé, rien n'est ajouté à sa configuration et rien n'est écrit dans son répertoire. L'observateur lit les fichiers toutes les `--interval` secondes (5 par défaut) ; la base de données est ouverte en lecture seule. Arrêtez-le avec Ctrl+C (ou SIGTERM) : il s'arrête entre deux lectures et ferme proprement le magasin. `--once` lit une fois et s'arrête.
* **Il voit des états que le framework supprime ensuite.** Pour OpenEvolve, il lit chaque `checkpoints/checkpoint_<N>` dès son apparition, le plus ancien d'abord, une fois son `metadata.json` complet (OpenEvolve écrit ce fichier en dernier). Un programme qu'un checkpoint ultérieur ne contient plus est donc quand même enregistré, avec son code et sa place dans la lignée ; lire seulement le dernier checkpoint après l'exécution le perd. `evolution_trace.jsonl` est lu aussi s'il existe. Dans une exécution d'OpenEvolve 0.4.1 sur la tâche jouet (30 itérations, un checkpoint toutes les 3, limite de population 6, trace désactivée), l'observateur a enregistré 27 des 31 programmes et 7 changements du meilleur programme ; le dernier checkpoint seul contient 6 programmes.
* **Chaque changement du meilleur programme est une décision**, avec le moment où il a été vu : une `decision` chaque fois que change le programme que le framework suit comme meilleur, face à son plus ancien ancêtre enregistré (porte `<framework>-best-program`).
* **Les enregistrements sont marqués `obs`** (pris pendant que l'exécution continuait), pas `imp` ; l'enregistrement `adapter` dit qu'ils sont venus par des fichiers (`via` = `files`).
* **Il ne garde aucun fichier d'état.** Le journal dit ce qui est enregistré : une mesure n'est écrite que si l'exécution ne contient pas encore autant de mesures de ce code et de cette métrique que les fichiers en donnent. Un observateur arrêté peut être relancé avec la même commande et n'écrit que ce qui est nouveau ; il en va de même pour `vrsi import-openevolve` et `vrsi import-shinka` relancés sur les mêmes fichiers.
* Pendant qu'il tourne, l'observateur détient le verrou d'écriture du magasin, comme tout `Recorder` ; donnez-lui un magasin à lui (ou au moins une exécution à lui). Le tableau de bord et les autres lecteurs fonctionnent en même temps.

### 7.4 Limites

* Exécuté avec OpenEvolve 0.4.1 et ShinkaEvolve 0.0.8 (PyPI `shinka-evolve`) : une vraie recherche chacun sur une tâche jouet, 12 itérations avec `openevolve-run` et 10 générations avec `ShinkaEvolveRunner`, avec un substitut local du modèle de langage qui répond à chaque requête par une modification fixe. Le checkpoint, la trace et la base de données écrits par ces exécutions sont les données de test (`tests/adapters/data`). **Pas encore exécuté sur la sortie d'une recherche avec un vrai modèle de langage ou une vraie tâche.** Pour ShinkaEvolve, les embeddings, les méta-recommandations et l'évolution des prompts étaient désactivés.
* L'import est un enregistrement fait après coup. La chaîne de hachage protège ce qui a été importé à partir du moment de l'import ; elle ne peut pas montrer si les fichiers ont été modifiés avant. `vrsi watch` réduit cet écart à un intervalle ; il ne le supprime pas.
* Réimporter ou observer à nouveau les mêmes fichiers n'écrit rien de nouveau. Un fichier que le framework modifie sur place après sa lecture (une ligne de programme mise à jour plus tard) n'est pas relu : ce qui a été enregistré en premier reste.
* `vrsi watch` a tourné à côté d'une recherche OpenEvolve 0.4.1 en cours sur la tâche jouet ci-dessus. ShinkaEvolve n'a été observé que dans des tests qui ajoutent des lignes à une copie de la base de données de l'exécution réelle, pas à côté d'un `ShinkaEvolveRunner` en cours.
* Aucune décision par programme n'est écrite : aucun des deux frameworks n'accepte ni ne rejette un programme isolé, il ajoute chaque programme évalué à sa population. La seule décision enregistrée est le choix du meilleur programme par le framework.
* Non importés : prompts, réponses du modèle, descriptions et diffs des modifications, artefacts et retours textuels de l'évaluateur, embeddings, îles, archives et grilles de caractéristiques, noms de modèles, consommation de tokens, coût et durées. Pour ShinkaEvolve également les métriques publiques et privées, qui sont des tables libres définies par la tâche. Pour OpenEvolve toutes les métriques sauf celle choisie.
* La trace d'OpenEvolve est lue comme JSONL non compressé ; ses formes JSON, HDF5 et compressées ainsi que son fichier des itérations échouées ne sont pas lus.
* Un programme dont le code est égal à celui de son parent est le même artefact que le parent.

## 8. Échantillons de validation au fil des pas d'un entraînement

### 8.1 verl

Avec `trainer.validation_data_dir` défini, verl écrit `<global step>.jsonl` dans ce répertoire à chaque validation : une ligne par échantillon généré avec `input` (le prompt), `output`, `gts`, `score` (la récompense de l'échantillon) et les nombres supplémentaires renvoyés par la fonction de récompense. Le répertoire est importé après coup :

```bash
vrsi import-verl STORE path/to/validation_data_dir --run NAME [--metric score] [--lower-is-better]
vrsi items STORE --run NAME --metric score      # each sample over the steps
```

Ce qu'il donne, c'est le parcours de chaque échantillon de validation au fil de l'entraînement : faux au pas 0, juste à partir du pas 100, de nouveau faux au pas 200. Il n'importe aucune courbe de perte ou de récompense.

Ce qui est écrit, le tout marqué comme importé :

* Les lignes ne portent aucun id qui suive un échantillon d'un pas à l'autre (verl 0.11.0.dev écrit un `uid`, mais c'est une nouvelle valeur à chaque validation), donc **un échantillon est reconnu par son prompt** : l'id d'élément est le SHA-256 du texte de `input`, stocké comme pseudonyme à clé comme tout id d'élément. Le prompt, la sortie et la vérité terrain ne sont jamais stockés. Les fichiers peuvent lister les échantillons dans un ordre différent à chaque pas ; le même ensemble de prompts forme un seul index d'éléments.
* Un `artifact` de type `weights` par pas. **Les fichiers ne contiennent pas de poids, donc l'id de l'artefact est le hachage d'un nom** (nom de l'exécution et pas) ; l'étiquette le dit. Le parent est le pas précédent du répertoire ; les fichiers ne l'indiquent pas, donc `parents` est marqué comme déduit.
* Un `eval` par pas avec le nombre de chaque échantillon. Quand un prompt apparaît plusieurs fois dans un pas (`val_kwargs.n` supérieur à 1, ou un prompt présent deux fois dans les données), chaque occurrence supplémentaire va dans un `eval` supplémentaire, et `seed` contient la position de l'occurrence (1, 2, ...).

### 8.2 Limites

* Exécuté sur des fichiers écrits par un entraînement verl : verl 0.11.0.dev au commit `531dd74a` (2026-12-22), `main_ppo` avec GRPO sur GSM8K, Qwen2.5-0.5B-Instruct, 6 pas d'entraînement sur une RTX 5070 Ti de 16 GB ; quatre fichiers de 100 lignes. Chaque ligne a été lue, et les 400 scores stockés sont égaux aux fichiers ligne par ligne. **Dans cette exécution, verl a noté chaque échantillon 0** : son évaluateur GSM8K n'accepte une réponse que sous la forme `#### number`, que ce petit modèle n'écrit pas. Des zéros égaux ne montrent pas qu'un score est allé au bon échantillon ; cela a donc été vérifié sur les mêmes fichiers avec le champ `score` recalculé par le propre évaluateur GSM8K de verl en mode `flexible` : 162 des 400 scores valent 1, les 400 scores stockés sont égaux aux fichiers, et un appariement décalé d'une ligne différerait en 198 endroits. Non exécuté : un entraînement verl dont les propres scores diffèrent entre échantillons, d'autres fonctions de récompense, `val_kwargs.n` supérieur à 1, les autres trainers de verl. L'importateur a d'abord été écrit d'après le code source de verl 0.9.0 (`RayPPOTrainer._write_generations`).
* Deux échantillons différents de même texte de prompt ne peuvent pas être distingués ; ils sont lus comme deux occurrences d'un même échantillon.
* Un échantillon dont le prompt change d'un pas à l'autre (par exemple un prompt système qui porte la date) est un échantillon différent à chaque pas et n'a pas de parcours.
* Aucune `decision` n'est écrite : verl n'en prend aucune. L'import est un enregistrement fait après coup ; la chaîne de hachage protège ce qui a été importé à partir du moment de l'import.
* Un nombre par échantillon est importé : `score`, ou le champ nommé avec `--metric`. Non importés : la sortie générée, la vérité terrain et les autres champs. Une valeur que verl a écrite sous forme de texte (il le fait pour certains types numériques des extras de la fonction de récompense) n'est pas lue comme un nombre ; ces lignes sont comptées comme ignorées.
* Importer de nouveau le même répertoire ajoute ses mesures une seconde fois. Importez-le une seule fois, dans une nouvelle exécution.
