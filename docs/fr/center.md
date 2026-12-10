# Nœud central : plusieurs processus RSI sur une page

[English](../center.md) · [简体中文](../zh-CN/center.md) · [日本語](../ja/center.md) · [한국어](../ko/center.md) · [Español](../es/center.md) · [Deutsch](../de/center.md) · **Français**

Un tableau de bord montre un magasin. Pour surveiller plusieurs processus RSI à la fois, chaque machine garde son tableau de bord (un **sous-nœud**) et envoie ses nombres à un **nœud central**, un programme distinct avec sa propre page. Le nœud central ne montre que des nombres. Les enregistrements, artefacts et journaux ne quittent jamais le sous-nœud.

## 1. Ce qu'un sous-nœud envoie

Un tableau, celui que `vrsi metrics` affiche et que les deux pages exportent en CSV (format `vrsi-metrics/1`) :

```
store,snapshot,run,template,stage,metric,field,value,of
01a25545-8bc1-751a-970b-ed3106b7af55,54,,,,verified,,1,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,count,,120,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,latest,loss,0.41,120
```

* `store` est l'identifiant aléatoire du magasin, `snapshot` le nombre d'enregistrements lus.
* La première ligne dit si le magasin passe la vérification (`verified` : 1 ou 0).
* Une exécution configurée à partir d'un [modèle](templates.md) a une ligne `count` par étape et une ligne par tuile du modèle (`latest`, `mean`, `min`, `max`, `sum` d'un champ numérique ; `of` = combien d'enregistrements avaient le champ). Toute autre exécution a une ligne `count` par type d'enregistrement.
* Rien d'autre n'existe dans le format. Le nœud central lit chaque cellule strictement : un nombre là où un nombre est attendu, un indicateur de la liste ci-dessus, des noms de 128 caractères au plus sans caractères de contrôle. Une ligne de journal, une autre colonne ou un texte plus long est refusé en bloc.

**Les noms quittent le sous-nœud** : les noms des exécutions, modèles, étapes et champs sont envoyés tels qu'ils sont écrits. N'y mettez pas de données personnelles.

```bash
vrsi metrics ./store --out metrics.csv           # the same table from the command line
```

## 2. Mise en place

Le nœud central et l'émetteur forment un paquet à part, `vrsi-center`, avec la commande `vrsi-center`. Installez-le sur la machine du nœud central et sur chaque sous-nœud qui envoie. `vrsi` lui-même n'a aucun code qui écoute au-delà de sa propre machine ou qui se connecte à une autre ; une machine sans `vrsi-center` ne peut rien envoyer.

```bash
python -m pip install vrsi-center                # brings vrsi in the same version
```

Chaque côté crée une clé et un certificat et donne le certificat à l'autre côté. `vrsi-center cert` nécessite le paquet optionnel (`pip install "vrsi[crypto]"`) ; sans lui, la commande affiche la ligne `openssl` équivalente. Les certificats de vos propres outils conviennent aussi, tant que la clé est à courbe elliptique (P-256 ou Ed25519).

```bash
# on the machine or in the container of the centre
vrsi-center cert center --out /srv/vrsi-center          # center.key (stays here) and center.pem
mkdir /srv/vrsi-center/nodes

# on every sub-node
vrsi-center cert gpu-box-1 --out ~/.vrsi-link           # gpu-box-1.key (stays here) and gpu-box-1.pem

# exchange the .pem files (they are not secret):
#   gpu-box-1.pem  ->  centre:   /srv/vrsi-center/nodes/gpu-box-1.pem
#   center.pem     ->  sub-node: ~/.vrsi-link/center.pem
```

Démarrez le nœud central. Par défaut il écoute sur toutes les adresses de sa machine (`--host` pour en choisir une), car recevoir d'autres machines est sa raison d'être. Le nom de fichier dans `nodes/` est le nom affiché par la page ; ajouter ou retirer un sous-nœud demande un redémarrage.

```bash
vrsi-center serve /srv/vrsi-center --port 8766         # https://<address of the centre>:8766/
```

Démarrez l'envoi sur le sous-nœud. C'est un processus à part, éteint tant que vous ne le démarrez pas, et il n'envoie qu'à l'adresse que vous donnez.

```bash
vrsi-center uplink ./store --center centre.example:8766 \
    --cert ~/.vrsi-link/gpu-box-1.pem --key ~/.vrsi-link/gpu-box-1.key \
    --center-cert ~/.vrsi-link/center.pem        # every 30 s; --interval N, --once
vrsi serve ./store                               # the sub-node's own dashboard, as before
```

## 3. Connexion

Les deux pages demandent une connexion : le tableau de bord du sous-nœud (`vrsi serve`) et le nœud central.

* Un nouveau tableau de bord commence avec le nom d'utilisateur `admin` et le mot de passe `admin`. **Changez les deux** sous *Compte*, en bas de la page. D'ici là, la page et la sortie de démarrage affichent un avertissement ; la connexion par défaut continue de fonctionner.
* Le mot de passe n'est pas stocké. Le fichier contient, par utilisateur, un sel aléatoire et le hachage scrypt (N=2^15, r=8, p=1) : `<store>/keys/dashboard-users.json` pour un sous-nœud, `<directory>/center-users.json` pour le nœud central, lisibles par leur seul propriétaire.
* Les mots de passe erronés sont comptés par nom d'utilisateur et par adresse d'origine : cinq en une minute bloquent cette paire pendant une minute, de sorte que les erreurs d'un inconnu ne vous bloquent pas depuis votre propre adresse. Deux vérifications de mot de passe au plus s'exécutent à la fois ; une autre connexion à cet instant reçoit `429` et il suffit de la refaire.
* Une connexion est un cookie de session (`HttpOnly`, `SameSite=Strict`, et `Secure` sur le nœud central), valable 8 heures et perdu au redémarrage du serveur. Changer le nom d'utilisateur ou le mot de passe met fin à toutes les autres sessions.
* Mot de passe oublié : arrêtez le serveur, supprimez le fichier des utilisateurs, redémarrez. La connexion redevient `admin` / `admin`.

## 4. Le lien chiffré

* TLS 1.3 uniquement, par la bibliothèque standard de Python. Les versions antérieures et le HTTP en clair ne reçoivent aucune réponse.
* Pas d'autorité de certification ni de noms d'hôte : chaque côté accepte exactement le fichier de certificat qu'on lui a remis (épinglage). Le sous-nœud vérifie le certificat du nœud central, le nœud central celui du sous-nœud.
* Les certificats à clé RSA sont refusés au démarrage.
* La page du nœud central utilise le même certificat. Un navigateur ne le connaît pas et affiche un avertissement tant que vous n'avez pas importé `center.pem` comme certificat de confiance ou placé le nœud central derrière votre propre proxy inverse.
* Au démarrage, le nœud central affiche l'empreinte SHA-256 de son certificat. Avant d'accepter l'avertissement du navigateur, comparez-la avec l'empreinte que montre le navigateur ; sinon quelqu'un entre vous et le nœud central pourrait lire votre mot de passe.
* Les clés privées sont stockées non chiffrées sur le disque, lisibles par leur seul propriétaire. Sous Windows, le mode de fichier est sans effet : protégez le dossier par ses droits d'accès. Un certificat de `vrsi-center cert` est valable cinq ans.
* Pour retirer un sous-nœud, supprimez son fichier dans `nodes/` et redémarrez le nœud central.

## 5. Pas dans le même conteneur

Le nœud central ne doit pas partager un conteneur avec un sous-nœud. Deux contrôles imposent ce qu'un programme peut voir : `vrsi-center uplink` refuse une adresse de nœud central qui est cette machine (boucle locale), et le nœud central refuse un tableau dont l'expéditeur a une adresse de boucle locale ou la propre adresse du nœud central, ce qui est le cas exactement quand les deux s'exécutent dans un même espace de noms réseau. Deux conteneurs sur un même hôte ont des adresses différentes et sont acceptés. Ce contrôle compare des adresses et reste approximatif : un autre conteneur qui utilise le réseau de l'hôte est refusé bien qu'il soit un conteneur différent, et un expéditeur dont l'adresse est réécrite en chemin (NAT) peut passer bien qu'il soit dans le même. Les tenir séparés reste une affaire de déploiement.

## 6. Export

Les deux pages ont un seul export : *Exporter les indicateurs (CSV)*, le tableau ci-dessus (le nœud central ajoute les colonnes `node` et `received`). Ni les pages ni le lien ne peuvent remettre des enregistrements ou du JSONL. `vrsi export` sur la ligne de commande du sous-nœud lui-même ne change pas ; il sert à alimenter vos propres systèmes de données et nécessite l'accès au magasin lui-même. Dans un fichier exporté, un nom qui commence par `=`, `+`, `-`, `@` ou une tabulation est précédé d'une apostrophe, afin qu'un tableur ne le lise pas comme une formule. Ce qu'un sous-nœud envoie n'est pas modifié.

## 7. Limites

* Le nœud central garde le dernier tableau de chaque magasin (`<directory>/metrics/<node>/<store>.csv`), sans historique. Supprimer le dossier d'un nœud efface ce que le nœud central détient de lui.
* La page du nœud central relit toutes les 5 secondes ; un magasin sans nouvelles depuis 2 minutes est signalé.
* Le nœud central ne peut qu'observer. Il n'a aucun code qui ouvre un magasin et aucun moyen d'envoyer quoi que ce soit à un sous-nœud.
* Testé sur une seule machine, les contrôles de même conteneur étant remplacés dans les tests ; pas encore exécuté entre de vrais conteneurs ou machines.
* Le nœud central sert au plus 64 connexions à la fois, garde au plus 64 magasins par sous-nœud et accepte le tableau d'un magasin au plus toutes les 5 secondes (`429` sinon). Un tableau fait au plus 4 Mio et 50 000 lignes.
