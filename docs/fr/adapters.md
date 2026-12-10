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

### 2.3 Limites

* Seul Claude Code dispose d'un adaptateur de hook prêt à l'emploi. Les autres harness appellent `rec.tool_call` depuis leur propre hook ou plugin.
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
