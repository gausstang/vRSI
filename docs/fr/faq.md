# Questions fréquentes

[English](../faq.md) · [简体中文](../zh-CN/faq.md) · [日本語](../ja/faq.md) · [한국어](../ko/faq.md) · [Español](../es/faq.md) · [Deutsch](../de/faq.md) · **Français**

## Mon programme lance plusieurs processus. Lequel intègre vRSI, et comment éviter les conflits ?

Seul le processus qui décide enregistre : la boucle de contrôle qui crée un candidat, rassemble ses résultats et
l'accepte ou le rejette. Les workers, les sous-processus d'évaluation et les serveurs de modèles n'ouvrent pas le
magasin ; ils renvoient leurs résultats au processus de contrôle, qui les enregistre avec `rec.eval(...)` et
`rec.model_call(...)`. Les threads du processus de contrôle peuvent partager son unique `Recorder`. Un `Recorder`
n'écrit que dans le processus qui l'a ouvert : un enfant lancé avec `fork` en hérite, mais une écriture par cette copie
est refusée avec `StoreLocked` (comptée dans `rec.errors` et journalisée, ou levée avec `strict=True`), si bien que la
chaîne de hachage reste intacte.

Les boucles indépendantes (deux expériences, une boucle par GPU) utilisent chacune leur propre répertoire de magasin.
Pour suivre plusieurs magasins sur une seule page, envoyez chacun à un [nœud central](center.md). Plusieurs processus
écrivant dans un même magasin ne sont pas pris en charge dans cette version.

Exemple et détails : [Démarrage rapide, section 7](quickstart.md#7-si-votre-programme-lance-plusieurs-processus).

## Que se passe-t-il si un second processus ouvre le même magasin ?

Il est refusé aussitôt ; rien n'est écrit et rien n'est fusionné :

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` est une sous-classe de `vrsi.StoreError`. Il en va de même pour un second `Recorder` dans le même
processus. Le verrou est libéré quand le premier `Recorder` est fermé ou que son processus se termine, y compris après
un plantage. Les commandes qui ne font que lire (`vrsi serve`, `verify`, `report`, `items`, `metrics`,
`vrsi-center uplink`) fonctionnent pendant que la boucle écrit.
