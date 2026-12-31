# SDK d'adaptateurs : brancher votre boucle sur vRSI

[English](../adapter-sdk.md) · [简体中文](../zh-CN/adapter-sdk.md) · [日本語](../ja/adapter-sdk.md) · [한국어](../ko/adapter-sdk.md) · [Español](../es/adapter-sdk.md) · [Deutsch](../de/adapter-sdk.md) · **Français**

Un adaptateur se tient à côté d'une boucle RSI et rapporte ce que la boucle a fait. Il ne participe jamais à la boucle. Avec ce SDK, un adaptateur est une petite classe : vous déclarez ce qu'il peut voir, vous écrivez une méthode par événement de votre boucle, et un kit de test vérifie qu'il respecte les règles. Les adaptateurs livrés avec vRSI sont décrits dans [Enregistrer l'entraînement et les appels d'outils](adapters.md).

## 1. Démarrer en deux commandes

```bash
vrsi adapter new my-loop          # writes my_loop_adapter.py and test_my_loop_adapter.py
python test_my_loop_adapter.py    # or: pytest test_my_loop_adapter.py
```

```text
declaration              pass
loop_repeatable          pass
same_result              pass
no_errors                pass
log_valid                pass
declared_types           pass
numbers_match            pass
survives_write_failure   pass
survives_missing_store   pass
no_network               pass
```

Le test passe tel qu'il est généré, avec une petite boucle de substitution. Ce qu'il reste à faire : remplacer cette boucle par un appel à la vôtre, et remplir les hooks avec ce que votre boucle rapporte.

## 2. La classe d'adaptateur

```python
from vrsi.sdk import Adapter

class MyLoopAdapter(Adapter):
    name = "my-loop"
    via = "callback"                              # callback | files | protocol | api
    observes = ("artifact", "eval", "decision")   # what this adapter can report

    def on_start(self, item_ids):
        self.dev = self.rec.item_index("dev", item_ids)

    def on_candidate(self, text, parent_text, results, accepted):
        parent = self.rec.artifact(parent_text, kind="prompt")
        cand = self.rec.artifact(text, kind="prompt", parents=[parent])
        self.rec.eval(cand, self.dev, results, metric="acc")
        self.rec.decide(cand, "accept" if accepted else "reject", base=parent, metric="acc")
```

Dans un hook, `self.rec` est un `vrsi.Recorder` : tous les appels d'enregistrement de la bibliothèque sont disponibles. Les arguments nommés de l'adaptateur sont transmis à l'enregistreur (`run`, `name`, `metrics`, `labels`, `seed`, `background`, `encrypt`, etc.).

| attribut | signification |
|---|---|
| `name` | identifiant court, écrit dans le journal |
| `via` | où l'adaptateur se branche : `callback` (un callback du framework), `files` (des fichiers que la boucle écrit), `protocol` (le trafic entre la boucle et un service), `api` (des appels que la boucle fait elle-même) |
| `observes` | types d'enregistrement qu'il rapporte : `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` |
| `roles` | facultatif, avec `model_call` : `proposer`, `evaluator`, `judge`, `other` |
| `version` | texte de version facultatif |
| `source` | `"obs"` (par défaut) pour un adaptateur qui observe une boucle en cours ; `"imp"` pour un adaptateur qui lit ce qu'une boucle terminée a laissé |

## 3. Le contrat

- **Dérivation uniquement.** L'adaptateur enregistre en mode observe ; le mode reuse est refusé. Chaque méthode `on_...` renvoie `None`, quoi que renvoie son corps : rien ne revient donc dans la boucle.
- **Une défaillance n'atteint jamais la boucle.** Une exception dans une méthode `on_...`, un disque plein ou un magasin impossible à ouvrir sont journalisés et comptés dans `adapter.errors` ; la boucle continue. Avec `strict=True`, l'exception est levée ; à utiliser pendant le développement.
- **Portée déclarée.** `observes` est écrit dans le journal sous la forme d'un enregistrement `adapter` ([format de données §6.2](data-format.md)). Une étape que l'adaptateur ne liste pas est hors de sa portée ; une étape listée sans enregistrement n'a rien eu à rapporter. Le tableau de bord distingue les deux cas et n'a jamais à deviner.
- Les hooks sont des méthodes ordinaires : `async def` et les générateurs sont refusés à la définition de la classe. Les méthodes qui ne s'appellent pas `on_...` sont des méthodes normales, sans cette protection.

## 4. Le brancher sur la boucle

**La boucle a des callbacks ou vous pouvez la modifier :** appelez les hooks.

```python
adapter = MyLoopAdapter("./vrsi-store", run="exp-1")
adapter.on_start(item_ids)
for ... in my_loop:
    adapter.on_candidate(text, parent_text, results, accepted)
adapter.close()
```

**La boucle n'a pas de callbacks :** enveloppez une fonction de la boucle. L'enveloppe renvoie le résultat de la fonction sans le modifier, puis le rapporte. Une exception de la fonction passe telle quelle et n'est pas rapportée.

```python
loop.evaluate = adapter.watch(loop.evaluate, adapter.on_evaluated)
# on_evaluated(result, *args, **kwargs) is called after each loop.evaluate(*args, **kwargs)
```

**La boucle est terminée et a laissé des fichiers :** définissez `via = "files"` et `source = "imp"`, lisez les fichiers et appelez les hooks ; chaque enregistrement est alors marqué comme importé.

**Plusieurs adaptateurs dans une même exécution** partagent un enregistreur ; chacun écrit sa propre déclaration.

```python
with vrsi.Recorder("./vrsi-store", run="exp-1") as rec:
    loop_adapter = MyLoopAdapter(rec)
    trainer_cb = vrsi.adapters.hf.trainer_callback(rec)
```

## 5. Le kit de test

```python
from vrsi.sdk.testing import check_adapter

def run_loop(adapter):                 # adapter is None or a started MyLoopAdapter
    return my_loop(seed=0, adapter=adapter)        # the loop's own outcome, plain data

def expected(outcome):                 # optional: what the log must hold
    return {"records": {"eval": len(outcome)},
            "verdicts": {"accept": sum(1 for o in outcome if o.accepted)},
            "means": [o.score for o in outcome]}

def test_my_adapter():
    check_adapter(MyLoopAdapter, run_loop, expect=expected).assert_ok()
```

`run_loop` doit être reproductible (graine fixe), car le kit compare des exécutions. Il exécute la boucle sans l'adaptateur, avec lui, avec toutes les écritures en échec, avec des écritures en échec à partir du milieu de l'exécution, et avec un magasin impossible à ouvrir.

| contrôle | ce qui doit être vrai |
|---|---|
| `declaration` | les attributs de la classe forment une déclaration valide |
| `loop_repeatable` | deux exécutions sans l'adaptateur renvoient des résultats égaux |
| `same_result` | l'exécution avec l'adaptateur renvoie le même résultat |
| `no_errors` | l'adaptateur a démarré et n'a compté aucune défaillance |
| `log_valid` | le magasin écrit passe `vrsi verify` |
| `declared_types` | il a écrit chaque type d'enregistrement et chaque rôle d'appel de modèle qu'il déclare, et aucun qu'il ne déclare pas |
| `numbers_match` | le journal contient les nombres et les moyennes que la boucle rapporte elle-même (seulement avec `expect`) |
| `survives_write_failure` | avec des écritures en échec : même résultat, aucune exception, défaillances comptées |
| `survives_missing_store` | avec un magasin impossible à ouvrir : même résultat |
| `no_network` | l'adaptateur n'ajoute aucune connexion ni résolution de nom qui sorte de la machine |

`print(report)` affiche le tableau du §1 et la durée d'une exécution de la boucle avec et sans l'adaptateur. `workdir=` conserve les magasins écrits pour inspection.

## 6. Distribuer un adaptateur dans son propre paquet

Un adaptateur n'a pas à vivre dans le dépôt vRSI. Enregistrez la classe dans le groupe de points d'entrée `vrsi.adapters` :

```toml
[project.entry-points."vrsi.adapters"]
my-loop = "my_package.adapter:MyLoopAdapter"
```

```bash
vrsi adapter list                 # reads package metadata; runs no adapter code
```

```python
from vrsi import sdk
sdk.installed()                   # [{"name": "my-loop", "target": "...", "package": "...", ...}]
cls = sdk.load("my-loop")         # imports the package that registered it
```

Le listage ne lit que les métadonnées des paquets. `sdk.load()` importe le paquet ; ne l'appelez donc que pour un paquet que vous avez choisi d'installer.

## 7. Lire les déclarations

```python
from vrsi.sdk import declared
declared(view, run)
# {"adapters": [...], "observes": ["artifact", "decision", "eval"], "roles": None}   or None
```

Pour les visionneuses et les outils. `None` signifie que l'exécution n'a aucune déclaration : on ne sait rien de sa portée. `roles` vaut `None` quand un adaptateur rapporte des appels de modèle sans nommer de rôles. Le résumé du tableau de bord contient le même objet sous `adapters`.

## 8. Limites

- Un environnement fermé, sans callbacks, sans fichiers, sans protocole standard et sans code que l'on puisse envelopper, ne peut pas être observé. La seule voie est d'appeler l'API d'enregistrement depuis l'intérieur.
- Le kit montre que l'adaptateur n'a pas modifié la boucle dans les exécutions qu'il a faites. C'est un test, pas une preuve.
- `no_network` compte les connexions et les résolutions de noms faites par le module `socket` de Python dans le même processus. Le trafic d'un processus enfant ou d'une bibliothèque native n'est pas vu.
- Les adaptateurs livrés avec vRSI (`hf-trainer`, `peft-dir`, `claude-code`) écrivent leur déclaration, mais ne sont pas encore des sous-classes de `Adapter`.
