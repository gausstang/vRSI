# Guide RGPD

[English](../gdpr.md) · [简体中文](../zh-CN/gdpr.md) · [日本語](../ja/gdpr.md) · [한국어](../ko/gdpr.md) · [Español](../es/gdpr.md) · [Deutsch](../de/gdpr.md) · **Français**

> Cette page explique comment vRSI est conçu pour faciliter la conformité au RGPD. Ce n'est **pas un conseil juridique**.
> Vous (l'organisation qui exploite vRSI) êtes le responsable du traitement des données que vous enregistrez ; associez
> votre délégué à la protection des données ou un avocat.

## 1. Rôles

vRSI est un logiciel qui s'exécute entièrement sur vos machines et ne transmet jamais de données. Les auteurs de vRSI ne
reçoivent donc aucune donnée personnelle et ne sont ni responsable du traitement ni sous-traitant pour votre usage. Le
responsable du traitement, c'est vous. Si vous transférez des exports vers d'autres systèmes (un entrepôt de données, un
bucket cloud), vous construisez et encadrez ce transfert vous-même ; vRSI n'a délibérément aucune fonction de transfert.

## 2. Ce que vRSI enregistre par défaut (minimisation des données, art. 5(1)(c), art. 25)

| donnée | stockée sous forme de | donnée personnelle ? |
|---|---|---|
| identifiants des éléments d'évaluation | **pseudonymes HMAC-SHA256** avec une clé par magasin (`pd: "pseudo"`) | les données pseudonymisées restent des données personnelles (lignes directrices 01/2025 du CEPD) si les éléments se rapportent à des personnes |
| artefacts (prompts, compétences, configurations, adaptateurs) | le hachage SHA-256 seulement, jamais le contenu ; `private=True` utilise HMAC à la place | le hachage seul n'est pas lisible, mais un contenu de faible entropie peut être deviné : utilisez `private=True` pour tout ce qui est sensible |
| résultats par élément | bits, comptes ou nombres | en général non, sauf s'ils peuvent être reliés à une personne via les identifiants d'éléments |
| appels de modèle | fournisseur, modèle, nombres de jetons, latence, coût | aucun message ni aucune réponse n'est journalisé |
| entraînement (ajustement fin complet, LoRA, QLoRA) | réglages de l'adaptateur, hyperparamètres, nombre d'exemples, valeurs journalisées, nom du modèle de base (d'un chemin local, seulement le dernier composant) | aucun exemple d'entraînement n'est journalisé |
| appels d'outils d'un harness d'agent | noms d'outil, de serveur et d'agent, résultat, durée, tailles ; entrée, résultat, id de session et id d'appel sous forme de **pseudonymes HMAC-SHA256** (`pd: "pseudo"`) | arguments, résultats, répertoire de travail et chemin de la transcription ne sont pas journalisés ; les noms d'outil que vous choisissez ne doivent pas contenir de données personnelles |
| latents (embeddings, états cachés) | par défaut, seulement des scalaires dérivés ; les vecteurs uniquement via le magasin de charges utiles | **oui** : les embeddings peuvent être inversés pour retrouver du texte |
| texte brut, entrées, sorties | **non enregistré**, sauf si vous activez le magasin de charges utiles | oui |

Ne mettez jamais de données personnelles dans des champs de texte libre tels que `labels`, les noms d'exécution ou les
champs d'extension `x`. Utilisez des identifiants.

## 3. Magasin de charges utiles (désactivé par défaut)

Si vous devez conserver du contenu brut (par exemple pour déboguer une régression), activez explicitement le magasin de
charges utiles :

```bash
vrsi payload enable STORE
```

```python
ref = rec.payload(content_bytes, subject="customer-123")   # sealed with a per-subject key (AES-GCM with vrsi[crypto])
```

* Chaque personne concernée (ou chaque charge utile, lorsqu'aucune personne n'est indiquée) reçoit sa propre clé. Si
  `vrsi[crypto]` est installé au moment où le magasin de charges utiles est activé, les charges utiles sont scellées avec
  AES-256-GCM ; sans lui, elles sont stockées sous forme de fichiers en clair et l'effacement se réduit à la suppression
  du fichier ; installez donc d'abord l'extra.
* Le journal ne contient que la référence opaque, jamais le contenu.
* L'effacement détruit la clé (**effacement cryptographique**), supprime le fichier et ajoute un enregistrement `erase`,
  de sorte que le journal montre que cela a eu lieu et quand, sans révéler ce qui a été effacé.

## 4. Droits des personnes concernées

| droit | comment |
|---|---|
| accès / portabilité (art. 15, 20) | `vrsi cat STORE --run R` ou `vrsi export --format jsonl` ; pour trouver les éléments d'une personne, calculez le pseudonyme avec la clé du magasin (`vrsi.Store(path).pseudonymizer()(item_id)`) et filtrez |
| effacement (art. 17) | `vrsi gdpr erase STORE --subject ID` (toutes les charges utiles d'une personne concernée) ou `--ref REF` (une charge utile) |
| effacement de segments entiers | magasins chiffrés uniquement : `vrsi gdpr shred-segment STORE N --yes` détruit la clé du segment ; la chaîne reste vérifiable |
| limitation / opposition | cessez d'enregistrer les éléments de la personne concernée ; l'enveloppe d'évaluateur accepte n'importe quel sous-ensemble |

Le journal d'événements lui-même est en ajout seul et, par conception, ne contient aucun contenu personnel brut. Si un
identifiant d'élément pseudonymisé doit cesser d'être reliable, faites tourner ou détruisez `keys/pseudonym.key` après
avoir exporté ce dont vous avez encore besoin ; les pseudonymes deviennent alors irréversibles pour tout le monde, vous
compris.

## 5. Limitation de la conservation (art. 5(1)(e))

Fixez une durée de conservation par exécution et appliquez-la régulièrement (par exemple depuis cron) :

```python
vrsi.Recorder("STORE", run="exp-1", retention_days=90)
```

```bash
vrsi gdpr retention STORE       # erases payloads older than their run's retention period
```

## 6. Registre des activités de traitement (art. 30)

```bash
vrsi gdpr record STORE          # Markdown, fill in controller and DPO
vrsi gdpr record STORE --json
```

Il énumère les catégories de données que le magasin contient réellement, la pseudonymisation, le chiffrement, la
conservation, l'activation ou non du magasin de charges utiles, et « aucun destinataire, aucun transfert » (vRSI lui-même
ne transfère rien).

## 7. Sécurité du traitement (art. 32)

Voir [security.md](security.md) : conception exclusivement locale, chiffrement au repos facultatif, protection de
l'intégrité, mode strict zero trust, permissions de fichiers réservées au propriétaire.

## 8. Liste de contrôle pour un déploiement

1. Déterminez la finalité et la base juridique des données d'évaluation que vous enregistrez.
2. Gardez la pseudonymisation activée (`pseudonymize_items=True`, la valeur par défaut) et utilisez `private=True` pour
   les artefacts sensibles.
3. Laissez le magasin de charges utiles désactivé sauf nécessité ; s'il est activé, utilisez des personnes concernées et
   des durées de conservation.
4. Activez le chiffrement (`--encrypt`) pour les magasins qui contiennent quoi que ce soit de personnel ; conservez les
   phrases secrètes dans un gestionnaire de secrets ou dans le trousseau de l'OS.
5. Générez et archivez le registre de l'art. 30.
6. Restreignez les exports : l'export d'un magasin chiffré exige `--allow-plaintext`, et vous êtes responsable de leur
   destination.
7. Planifiez `vrsi gdpr retention`.

## 9. Environnement d'exécution et fichiers de contexte locaux

Pour que les ingénieurs puissent retrouver la machine, le répertoire et la commande d'une exécution, vRSI enregistre
l'environnement d'exécution à deux endroits :

* L'enregistrement `env` du journal contient des données d'exécution qui n'identifient pas une personne (système
  d'exploitation, architecture CPU, versions logicielles, nombre de CPU, identifiant de processus, commit git) et le
  nom d'hôte **uniquement sous forme de pseudonyme à clé**.
* Un fichier local `context/<hex>.json` dans le répertoire du magasin contient en clair le nom d'hôte, le nom
  d'utilisateur, les répertoires et la ligne de commande. Un nom d'hôte ou d'utilisateur peut identifier une personne ;
  ce fichier est donc une donnée personnelle. Il ne fait pas partie du journal en ajout seul, n'est jamais exporté,
  est omis des rapports sauf si `--include-host` est donné, et n'est affiché que par `vrsi env` et par le tableau de
  bord local, après connexion.
* `vrsi-center uplink` (éteint tant que vous ne le démarrez pas) envoie le tableau d'indicateurs au nœud central que vous
  indiquez : des comptages et des nombres par étape, avec les noms des exécutions, modèles, étapes et champs. Si un tel
  nom identifie une personne, c'est une donnée personnelle et le nœud central en est destinataire ; choisissez des
  noms sans données personnelles. Rien du contenu d'un enregistrement n'est envoyé. Voir [Nœud central](center.md).

Effacement : `vrsi env STORE --erase` supprime les fichiers et ajoute un enregistrement `erase` par fichier ; le
journal ne garde que le pseudonyme. Minimisation : définissez `VRSI_CONTEXT=basic` (ni fichier ni pseudonyme d'hôte)
ou `off` (rien) lorsque les détails de l'hôte ne sont pas nécessaires. `vrsi gdpr record` liste les deux dans le
registre des activités de traitement.
