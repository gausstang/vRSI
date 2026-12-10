# Modèle de sécurité et zero trust

[English](../security.md) · [简体中文](../zh-CN/security.md) · [日本語](../ja/security.md) · [한국어](../ko/security.md) · [Español](../es/security.md) · [Deutsch](../de/security.md) · **Français**

[Signaler une vulnérabilité](../../SECURITY.md) · [RGPD](gdpr.md) · [Format de données](data-format.md)

vRSI est une bibliothèque locale. Elle ne contient **aucun code client réseau** : ni télémétrie, ni vérification de mise
à jour, ni journalisation distante, ni « appel à la maison ». La seule socket qu'elle ouvre est celle du tableau de bord
facultatif, et uniquement sur la boucle locale.

## 1. Deux couches

| | socle | mode strict zero trust |
|---|---|---|
| par défaut | **toujours actif**, impossible à désactiver | **désactivé**, pour ne pas ralentir le débogage quotidien |
| comment l'activer | | `Recorder(..., zero_trust=True)`, `vrsi --zero-trust <cmd>` ou `VRSI_ZERO_TRUST=1` |
| réseau | le tableau de bord du magasin ne se lie qu'à `127.0.0.1` / `::1`. Deux parties utilisent le réseau, toutes deux éteintes tant que vous ne les démarrez pas et toutes deux en TLS 1.3 uniquement : `vrsi-center uplink` envoie le tableau d'indicateurs au nœud central que vous indiquez, `vrsi-center serve` reçoit des tableaux et sert sa page ([Nœud central](center.md)) | identique |
| télémétrie | aucune | aucune |
| effet sur la boucle RSI | mode observation (lecture seule) par défaut ; le mode de réutilisation s'active fonction par fonction | identique |
| accès au tableau de bord | connexion par nom d'utilisateur et mot de passe (sur disque, seulement le hachage scrypt ; connexion initiale `admin` / `admin`, avec un avertissement tant qu'elle n'est pas changée) → cookie de session HttpOnly `SameSite=Strict`, 8 h ; `Host` doit être un nom de boucle locale (bloque le DNS rebinding) ; routes de données en GET/HEAD uniquement, POST seulement pour les formulaires de connexion et seulement depuis la page elle-même ; CSP stricte ; aucune ressource externe | + le tableau de bord se verrouille après 10 connexions échouées |
| intégrité | chaîne de hachage + points de contrôle, vérifiés à la demande par `vrsi verify` | + l'écrivain vérifie tout le magasin avant d'ajouter ; les requêtes de réutilisation et le tableau de bord revérifient dès que le journal a changé et **échouent en mode fermé** |
| validation | à l'écriture | + chaque enregistrement est revalidé à la lecture |
| résistance à l'altération face à un attaquant capable de réécrire tout le magasin | non couverte (une réécriture cohérente de tous les segments passe `verify`) | les segments fermés sont **ancrés** : un HMAC sur le point de contrôle avec une clé conservée **hors** du magasin (`~/.config/vrsi/anchor.key` ou `VRSI_ANCHOR_KEY`) |
| permissions | les fichiers de secrets sont créés en 0600 | tous les fichiers en 0600 / répertoires en 0700 ; les magasins dont les fichiers sont accessibles au groupe ou à tous sont refusés (POSIX) |
| chiffrement | facultatif (`init --encrypt`) | facultatif ; `--require-encryption` refuse les magasins en clair |

La politique est toujours fournie par l'appelant (code, option de la CLI, variable d'environnement). Elle n'est **jamais
lue dans le magasin**, car le magasin est précisément ce à quoi nous ne faisons pas confiance.

Vérifier ce qui est actif : `vrsi zerotrust status [STORE]`. Corriger les permissions : `vrsi zerotrust harden STORE`.

### Interrupteur de débogage pour la connexion au tableau de bord

La connexion et la vérification de `Host` font partie du socle. Pour de courtes sessions de débogage, elles peuvent être
désactivées par une option au nom explicite :

```bash
vrsi serve STORE --insecure-debug-no-auth
```

Elle affiche un grand avertissement au démarrage, conserve la liaison à la seule boucle locale et l'accès en lecture
seule, et est refusée en combinaison avec `--zero-trust`. Il n'existe aucun équivalent en variable d'environnement ni en
fichier de configuration ; elle ne peut donc pas rester activée par inadvertance.

## 2. Modèle de menaces

Dans le périmètre :

* **Exposition accidentelle** de données d'expérience : rien n'est envoyé tant que vous ne démarrez pas `vrsi-center uplink`,
  et alors seulement le tableau d'indicateurs (des nombres et les noms des exécutions et des étapes) au nœud central
  que vous indiquez ; tableau de bord du magasin en boucle locale uniquement ; minimisation des données (hachages et
  pseudonymes HMAC au lieu de texte brut) ; chiffrement au repos facultatif.
* **D'autres pages web locales** qui liraient le tableau de bord (CSRF, DNS rebinding) : connexion + vérification de
  `Host` + `SameSite=Strict` + CSP ; l'API de données est en GET uniquement, et les formulaires de connexion ne sont
  acceptés que depuis la page elle-même (vérification de `Origin`).
* **Quelqu'un sur le réseau entre le sous-nœud et le nœud central** : TLS 1.3 avec le certificat de l'autre côté
  épinglé des deux côtés, pas de RSA ; le nœud central n'accepte qu'un tableau qui passe un contrôle strict cellule
  par cellule et ne détient que des nombres.
* **La connexion par défaut** `admin` / `admin` est de notoriété publique. Tant que vous ne la changez pas, quiconque
  peut atteindre la page peut se connecter ; la page et la sortie de démarrage le rappellent à chaque fois.
* **Modifications silencieuses** du journal (par un outil, un script, une personne ou une boucle boguée) : la chaîne de
  hachage, la vérification de la forme canonique, les numéros de séquence sans trou, les points de contrôle et les
  fichiers annexes détectent l'insertion, la suppression, le déplacement, la troncature et la modification.
* **Réécriture complète** du magasin par quelqu'un qui peut écrire dans le magasin mais n'a pas la clé d'ancrage :
  détectée en mode strict.
* **La boucle RSI qui triche avec sa propre évaluation** : les résultats du holdout ne sont accessibles que par une porte
  réussite/échec à usage compté, avec un budget déclaré ; E4 exige le respect du budget ; chaque réponse de réutilisation
  est journalisée.
* **Chaîne d'approvisionnement** : zéro dépendance à l'exécution pour le cœur ; les extras facultatifs sont bien connus
  (`cryptography`, `pyarrow`) ; aucun script d'installation dans le paquet npm ; les publications sont prévues avec PyPI
  Trusted Publishing et la provenance npm.

Hors périmètre (il vous faut pour cela des contrôles au niveau de l'OS) :

* Un attaquant disposant de votre compte utilisateur ou de root sur la machine (il peut lire les clés en mémoire ou sur
  le disque).
* Un attaquant qui détient à la fois le magasin et la clé d'ancrage.
* La disponibilité : quiconque peut écrire dans le répertoire du magasin peut le supprimer. Faites des sauvegardes.
* Les canaux auxiliaires, ainsi que la sécurité de votre boucle RSI, de vos modèles et de vos évaluateurs eux-mêmes.

## 3. Chiffrement au repos (facultatif)

Désactivé par défaut ; `pip install "vrsi[crypto]"`, puis `vrsi init STORE --encrypt` ou `Recorder(..., encrypt=True)`.

* AEAD par ligne : AES-256-GCM (par défaut) ou ChaCha20-Poly1305. Aucun RSA nulle part.
* Nonce = numéro de segment (4 octets) ‖ numéro de séquence (8 octets) : unique par construction, jamais aléatoire.
* AAD = l'enveloppe extérieure canonique, de sorte que le texte chiffré ne peut pas être déplacé à une autre position.
* Une nouvelle clé de données par segment, enveloppée par une clé de chiffrement de clés dérivée avec Argon2id (t=3, p=4,
  m=64 MiB) ou, lorsque la compilation d'OpenSSL ne fournit pas Argon2id, avec scrypt (N=2^17, r=8, p=1) ; ou un fichier
  de clé brute de 32 octets.
* La chaîne de hachage est calculée sur le texte chiffré ; `vrsi verify` (et le vérificateur npm) peut donc contrôler
  l'intégrité sans la clé.
* Détruire la clé enveloppée d'un segment (`vrsi gdpr shred-segment`) rend ce segment illisible tandis que la chaîne reste
  vérifiable (effacement cryptographique).
* Une phrase secrète perdue ne peut pas être récupérée. C'est voulu.

Avant de distribuer des versions avec chiffrement dans certaines juridictions (par exemple en raison de déclarations
d'exportation ou d'exigences nationales en matière d'algorithmes en Chine), prenez un avis juridique.

## 4. Secrets sur le disque

| fichier | contenu | qui le crée |
|---|---|---|
| `STORE/keys/pseudonym.key` | clé HMAC pour les pseudonymes d'identifiants d'éléments | le premier `Recorder` sur le magasin |
| `STORE/keys/NNNNNN.dek` | clés de données de segment enveloppées (chiffrées) | magasins chiffrés |
| `STORE/keys/payload/...` | clés de charges utiles par personne concernée / par élément | magasin de charges utiles, s'il est activé |
| `~/.config/vrsi/anchor.key` | clé d'ancrage zero trust | mode strict, première utilisation |

Tous sont créés avec `O_EXCL` et le mode 0600. Tenez-les hors de la gestion de versions (le `.gitignore` du dépôt exclut
les magasins nommés `*-store/`, `keys/`, `payload/`, `*.key`). Sauvegardez la clé d'ancrage séparément des magasins.

## 5. Recommandations

* Exécutez les longues expériences avec le mode strict activé ; désactivez-le lorsque vous devez manipuler des fichiers à
  la main.
* Consultez les tableaux de bord distants via `ssh -L`, jamais en exposant des ports.
* Laissez le stockage des charges utiles désactivé, sauf si vous devez conserver du contenu brut ; voir
  [gdpr.md](gdpr.md).
* Vérifiez avant de vous fier aux chiffres exportés : `vrsi --zero-trust verify STORE && vrsi export ...`.
