# Démarrage rapide

[English](../quickstart.md) · [简体中文](../zh-CN/quickstart.md) · [日本語](../ja/quickstart.md) · [한국어](../ko/quickstart.md) · [Español](../es/quickstart.md) · [Deutsch](../de/quickstart.md) · **Français**

Cinq minutes, sur n'importe quel portable. Il vous faut Python 3.8 ou plus récent et rien d'autre : ni GPU, ni modèle
local, ni clé d'API. vRSI n'appelle jamais de modèle lui-même. Votre boucle appelle le modèle, par une API ou de toute
autre façon, et remet les résultats à vRSI.

Chaque commande de cette page a été exécutée avec vRSI 0.1.0a3 sous Linux avec Python 3.13 le 2026-12-14.

## 1. Installer

Choisissez une variante. La version est une alpha : il faut donc dire à pip et à uv d'accepter une préversion.

```bash
pip install --pre vrsi
uv pip install --prerelease=allow vrsi
```

En option, pour les utilisateurs de Node.js : `npm install @vrsi/vrsi` fournit un vérificateur et la même commande
`vrsi` (à lancer comme `npx vrsi ...`). Son `verify` s'exécute dans Node.js ; les autres commandes sont transmises au
paquet Python, qui doit aussi être installé.

Vérifier l'installation :

```bash
vrsi doctor
```

La commande affiche la version, la plateforme et `ok` à la fin.

## 2. Regarder une exécution simulée

```bash
vrsi demo ./demo-store
vrsi verify ./demo-store
```

`demo` écrit une exécution simulée d'une boucle qui améliore un prompt (données synthétiques, marquées comme
simulées). `verify` vérifie la chaîne de hachage et affiche `OK: 264 records in 1 segments, head ...`.

## 3. Ouvrir le tableau de bord

```bash
vrsi serve ./demo-store
```

Ouvrez l'adresse affichée (`http://127.0.0.1:PORT/`) dans un navigateur de la même machine et connectez-vous avec
l'utilisateur `admin` et le mot de passe `admin`. **Changez les deux tout de suite** sous *Compte*, en bas de la page ;
le nouveau mot de passe doit compter au moins 8 caractères. La page et le terminal avertissent tant que ce n'est pas
fait. Le tableau de bord n'écoute que sur cette machine et ne modifie aucune donnée. Arrêtez-le avec Ctrl+C.

## 4. Écrire un rapport hors ligne

```bash
vrsi report ./demo-store --out report.html
```

Un fichier HTML qui s'ouvre sans serveur et sans réseau.

## 5. Suivre le même item d'une évaluation à l'autre

```bash
vrsi items ./demo-store --metric acc
```

Pour chaque évaluation, dans l'ordre du journal : le candidat, sa moyenne, la décision, et combien d'items ont monté
ou baissé par rapport à l'évaluation précédente. En dessous : les items groupés selon leur premier et leur dernier
résultat, par exemple « faux d'abord, juste à la fin ». `--metric` est obligatoire dans cette version ; `acc` est la
métrique de la démo.

## 6. Enregistrer votre propre boucle

Enregistrez sous `loop.py` et lancez-le. Les deux listes de résultats représentent ce que renvoie votre propre
évaluateur.

```python
import vrsi

item_ids = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]
prompt_v1, prompt_v2 = "Answer briefly.", "Think step by step, then answer."
results_v1 = [True, False, False, True, False, True, False, False]   # one result per item, from YOUR evaluator
results_v2 = [True, True, False, True, True, True, False, True]

with vrsi.Recorder("./my-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                     # ids are stored as pseudonyms, never as text
    parent = rec.artifact(prompt_v1, kind="prompt")           # only the SHA-256 is stored, never the prompt
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)

    facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # n, scores, gained, lost, p, ci
    accept = facts["effect"] > 0                              # your loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

```bash
python loop.py
vrsi verify ./my-store
vrsi items ./my-store --metric acc
vrsi serve ./my-store
```

`items` signale deux évaluations et « 3 faux d'abord, juste à la fin ».

Si votre boucle appelle un modèle par une API, ajoutez une ligne après chaque appel, dans le bloc `with`. Seuls le
fournisseur, le nom du modèle et les nombres de jetons sont enregistrés, jamais les messages :

```python
response = client.messages.create(...)                  # your own call, here with the Anthropic SDK
rec.model_call("anthropic", "your-model-name", response=response)

response = client.chat.completions.create(...)          # or with the OpenAI SDK
rec.model_call("openai", "your-model-name", response=response)
```

## 7. Si votre programme lance plusieurs processus

**Un magasin, un écrivain.** Un seul `Recorder` à la fois peut avoir un magasin ouvert en écriture. vRSI l'impose par
un verrou sur le fichier `.lock` dans le magasin, car chaque enregistrement reçoit le numéro suivant d'une séquence
unique sans trou (`seq`) et le hachage de l'enregistrement précédent. Deux écrivains produiraient deux fois les mêmes
numéros.

**Quel processus enregistre : celui qui décide.** C'est la boucle de contrôle : le processus qui crée un candidat,
rassemble ses résultats et l'accepte ou le rejette. Les workers, les sous-processus d'évaluation et les serveurs de
modèles n'ouvrent pas le magasin. Ils renvoient leurs résultats (un résultat par item, nombres de jetons) au processus
de contrôle, qui les enregistre avec `rec.eval(...)` et `rec.model_call(...)`. Les threads du processus de contrôle
peuvent partager son unique `Recorder`.

```python
from concurrent.futures import ProcessPoolExecutor
import vrsi

ITEMS = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]

def score(job):                       # runs in a worker process: no vRSI here
    prompt, item = job
    return my_evaluator(prompt, item)  # YOUR evaluator, returns True or False

def evaluate(pool, prompt):
    return list(pool.map(score, [(prompt, item) for item in ITEMS]))

if __name__ == "__main__":            # the control process: the only one that records
    with ProcessPoolExecutor() as pool, \
         vrsi.Recorder("./my-store", run="exp-1",
                       metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
        dev = rec.item_index("dev", ITEMS)
        base = rec.artifact("Answer briefly.", kind="prompt")
        rec.eval(base, dev, evaluate(pool, "Answer briefly."), metric="acc", seed=1)
        # ... new candidates, rec.eval(...), rec.decide(...) as in section 6
```

**Un second écrivain est refusé, jamais fusionné.** Un second `Recorder` sur le même magasin, dans un autre processus
ou dans le même, échoue aussitôt avec

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` est une sous-classe de `vrsi.StoreError`. Rien n'est écrit. Le verrou est libéré quand le premier
`Recorder` est fermé ou quand son processus se termine, y compris après un plantage ; le magasin peut alors être
rouvert et les nouveaux enregistrements poursuivent la même séquence. Lire n'est pas écrire : `vrsi serve`, `verify`,
`report`, `items`, `metrics` et `vrsi-center uplink` lisent un magasin pendant que la boucle y écrit encore.

**Un `Recorder` n'écrit que dans le processus qui l'a ouvert.** Sous Linux, `multiprocessing` lance par défaut les
workers avec `fork`, et un processus enfant ainsi créé hérite du `Recorder` ouvert du parent avec son verrou. Une
écriture de l'enfant par cette copie est refusée, car sinon les deux processus écriraient les mêmes numéros de
séquence et casseraient la chaîne de hachage :

```
vrsi.core.store.StoreLocked: this store writer belongs to process 4101; process 4117 cannot write through it. ...
```

Comme pour tout enregistrement qui ne peut pas être écrit, le `Recorder` le compte dans `rec.errors`, le journalise et
laisse la boucle continuer ; avec `strict=True`, l'erreur est levée. Rien n'atteint le magasin, et fermer la copie
dans l'enfant laisse intacts le verrou et les enregistrements du parent. Enregistrez dans le processus de contrôle,
comme dans l'exemple ci-dessus.

**Plusieurs boucles indépendantes : un magasin chacune.** Deux expériences, ou une boucle par GPU, reçoivent chacune
leur propre répertoire : `vrsi.Recorder("./store-a", ...)` et `vrsi.Recorder("./store-b", ...)`. Pour les suivre sur
une seule page, lancez un `vrsi-center uplink` par magasin et un nœud central ([guide](center.md)) ; le nœud central
montre côte à côte les chiffres de chaque magasin.

Plusieurs processus écrivant dans un même magasin ne sont pas pris en charge dans cette version.

## Ce que cette version ne fait pas

* Robots, modèles incarnés vision-langage-action et appareils en périphérie : interfaces réservées seulement, rien
  d'implémenté.
* Les boucles ouvertes sans évaluation fixe peuvent être enregistrées, mais le tableau de bord n'a pas de vue conçue
  pour elles.
* Le tableau de bord garde tout le magasin en mémoire, environ 35 KB par candidat.
* vRSI ne juge jamais et ne décide jamais à la place de votre boucle.

La liste complète est dans le [README](../../README.fr.md#ce-que-vrsi-sait-faire-et-ne-sait-pas-faire).

## Pour continuer

[Installation en détail](installation.md) · [Entraînement et appels d'outils](adapters.md) · [Modèles](templates.md) ·
[Skills pour assistants de programmation](coding-tools.md) · [Débogage](debugging.md) · [Sécurité](security.md) ·
[Fiche produit](spec-card.md) · [FAQ](faq.md)
