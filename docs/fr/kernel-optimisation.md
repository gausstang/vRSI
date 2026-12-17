# Enregistrer une boucle d'optimisation de noyaux

[English](../kernel-optimisation.md) · [简体中文](../zh-CN/kernel-optimisation.md) · [日本語](../ja/kernel-optimisation.md) · [한국어](../ko/kernel-optimisation.md) · [Español](../es/kernel-optimisation.md) · [Deutsch](../de/kernel-optimisation.md) · **Français**

Une boucle d'optimisation de noyaux écrit un noyau candidat (à la main, avec un modèle de langage ou par une recherche), le teste pour son exactitude et sa vitesse, le garde s'il est meilleur, et repart du noyau gardé. C'est la même boucle que l'optimisation de prompts ou de compétences, donc vRSI l'enregistre avec les enregistrements qu'il a déjà. Cette page dit quel enregistrement contient quel fait et donne les lignes à ajouter à votre propre harnais de benchmark. Un exemple complet qui s'exécute sur un CPU ou un GPU NVIDIA se trouve dans [examples/kernel_opt](../../examples/kernel_opt/README.md).

vRSI ne compile, n'exécute, ne chronomètre ni ne vérifie aucun noyau, et n'ajoute aucune dépendance à PyTorch, Triton ou CUDA. Votre harnais mesure ; vRSI enregistre ce qu'il a mesuré, pour que chaque nombre puisse ensuite être ramené à une forme de test et vérifié par la chaîne de hachage.

## 1. Quel enregistrement contient quel fait

| fait | enregistrement | remarques |
|---|---|---|
| les cas de test (forme, type de données, plage d'entrée) | `item_index`, un par partition | un identifiant public par cas, par ex. `M4096_N4096_K4096_bf16` ; `public=True` stocke les identifiants en clair |
| les cas que la recherche utilise pour choisir | partition `dev` | |
| les cas que la recherche n'utilise jamais pour choisir | partition `holdout` | le budget de holdout et les règles de fuite de vRSI s'appliquent comme pour toute autre boucle |
| une version du noyau | `artifact`, `kind="code"` | le contenu est le source du noyau et ses options de compilation ; seuls son SHA-256 et sa taille sont stockés, jamais le source. `parents` nomme la version dont il provient, `op` la modification |
| correct ou non, par cas | `eval`, métrique `correct` | une liste de booléens alignée sur l'index |
| erreur numérique, par cas | `eval`, métrique `max_abs_err` | facultatif ; n'enregistrez que les cas ayant une valeur finie (une correspondance de l'identifiant du cas à la valeur) |
| vitesse, par cas | `eval`, métrique `latency_us` | déclarez-la `lower_is_better`, pour que les comparaisons comptent un temps plus court comme un gain |
| qui a mesuré | `evaluator` de chaque `eval` | un identifiant pour le harnais et la machine : hachage du script de benchmark + GPU + pilote + versions des bibliothèques |
| garder ou écarter | `decision` | le verdict et la raison de votre boucle ; avec `base` et `metric`, vRSI enregistre aussi la comparaison appariée avec le parent |

Un enregistrement `eval` contient une métrique, donc une évaluation d'un noyau donne deux ou trois enregistrements `eval`.

## 2. Les lignes à ajouter à votre harnais

```python
import vrsi

METRICS = [{"name": "correct", "lower_is_better": False, "score_type": "binary"},
           {"name": "latency_us", "lower_is_better": True, "score_type": "continuous"}]
CASES = ["M1024_N1024_K1024_bf16", "M4096_N4096_K4096_bf16", "M8192_N1024_K4096_bf16"]
EVALUATOR = "gemm-bench-3f9a1c2e|RTX 5070 Ti|570.153|torch 2.9|triton 3.5"   # your harness + machine

with vrsi.attach("kernel-opt", "./store", run="gemm-search-1", metrics=METRICS) as run:
    rec = run.rec
    dev = rec.item_index("dev", CASES, public=True)
    start = rec.artifact(start_source, kind="code")
    for source, parent, change in my_search():                  # your proposer
        h = rec.artifact(source, kind="code", parents=[parent], op=change)
        ok, latency = my_bench(source, CASES)                   # your harness: lists aligned with CASES
        rec.eval(h, dev, ok, metric="correct", evaluator=EVALUATOR)
        rec.eval(h, dev, latency, metric="latency_us", evaluator=EVALUATOR)
        keep = all(ok) and my_gate(latency)                     # your rule, not vRSI's
        rec.decide(h, "accept" if keep else "reject", base=parent, metric="latency_us",
                   gate="correct-and-faster", reason="your reason in words")
```

`vrsi.attach("kernel-opt", ...)` enregistre que l'exécution utilise le modèle intégré `kernel-opt`, si bien que le tableau de bord dessine son diagramme : versions du noyau, exactitude et latence sur les cas dev, comparaison, décision, acceptés et rejetés, et exactitude sur les cas de holdout. Sans modèle, créez un `vrsi.Recorder` avec les mêmes `metrics` ; les enregistrements sont les mêmes.

Lorsque le source ne doit pas du tout passer par vRSI, calculez vous-même le hachage et passez `rec.artifact(hash="sha256:<hex>", kind="code", ...)`.

## 3. Ce que cela montre

- **Un noyau plus rapide en moyenne mais faux sur un cas.** `vrsi items STORE --metric correct` liste chaque cas de chaque évaluation ; la table des éléments du tableau de bord fait de même. Une accélération moyenne ne cache pas un cas passé de juste à faux.
- **Plus rapide sur les cas dev, pas sur les cas de holdout.** Évaluez le noyau de départ et le noyau gardé sur la partition de holdout ; `vrsi items STORE --metric latency_us --split holdout` et la comparaison des deux le montrent cas par cas.
- **Un changement de harnais ou de machine.** Quand deux évaluations comparées nomment des évaluateurs différents, vRSI avertit dans le tableau de bord, le rapport, `vrsi compare` et `vrsi items`. Un script de benchmark modifié pendant la recherche, ou une exécution déplacée vers un autre GPU ou un autre pilote, apparaît alors au lieu de passer pour une accélération. Cela ne fonctionne que si l'identifiant de l'évaluateur change quand le script ou la machine change ; construisez-le donc à partir du hachage du script et du périphérique, comme ci-dessus.
- **La lignée de chaque noyau** : de quelle version, par quelle modification, avec son exactitude et sa vitesse.

## 4. Limites

- vRSI enregistre ce que votre harnais rapporte. La solidité d'une mesure (préchauffage, fréquence verrouillée, mise en cache des entrées, tolérance du contrôle d'exactitude) relève de votre harnais.
- La latence est enregistrée parce que, dans cette boucle, c'est le score que la boucle optimise. vRSI n'observe pas les performances d'un système d'entraînement ou de service.
- Le modèle est marqué `experimental` : il a été exécuté avec l'exemple de `examples/kernel_opt`, pas encore avec un framework de recherche de noyaux nommé.
