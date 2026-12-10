# Fiche produit

[English](../spec-card.md) · [简体中文](../zh-CN/spec-card.md) · [日本語](../ja/spec-card.md) · [한국어](../ko/spec-card.md) · [Español](../es/spec-card.md) · [Deutsch](../de/spec-card.md) · **Français**

**vRSI 0.1.0a1** (alpha, non publié) · fiche du 2026-12-10 · mise à jour à chaque modification
([engineering.md](engineering.md), R14) · ce qui a changé : [CHANGELOG](../../CHANGELOG.md)

« Mesuré » signifie ci-dessous : `python tools/audit/footprint.py` sur une machine cloud (4 cœurs virtuels Intel Xeon 2.30 GHz,
16 GB, Ubuntu 24.04, Python 3.13.18, disque local). D'autres machines donnent d'autres chiffres ; lancez le script sur la vôtre.

## 1. Systèmes et processeurs

| | état |
|---|---|
| Linux x86-64, CPython 3.8 à 3.14 | **testé** : toute la suite de tests le 2026-12-10 (3.13 à chaque modification) |
| CPython 3.15 (préversion) | cœur testé le 2026-12-10 ; chiffrement **non** (ses tests y sont sautés : `cryptography` ne se charge pas sous 3.15) |
| Linux ARM64, macOS (Apple silicon), Windows, Alpine (musl) | testés uniquement par l'exécution de tests hébergée du 2026-12-08 ; les modifications faites depuis n'y ont **pas** été exécutées |
| Windows 11 (un PC) | installé et `vrsi skill install` utilisé le 2026-12-09 ; suite de tests non exécutée |
| ARM 32 bits, RISC-V, autres processeurs, PyPy | **non testés**. Aucun code compilé dans `vrsi`, donc rien de connu ne s'y oppose |
| Appareils embarqués et robots | non testés ; interfaces réservées seulement |

## 2. Configuration minimale

| | |
|---|---|
| Python | CPython 3.8 ou plus récent |
| Paquets requis | aucun (bibliothèque standard seulement) |
| Facultatif | `cryptography` (chiffrement au repos), `pyarrow` (export Parquet), `vrsi-center` (nœud central), Node.js 18 (lecteur npm) |
| Processeur | aucun minimum indiqué ; un cœur suffit pour les chiffres de la section 5 |
| Mémoire | environ 25 MiB pour un processus qui enregistre (section 4) ; le tableau de bord en demande davantage à mesure que le magasin grandit |
| Disque | 1.3 MB installé, plus le magasin (section 6) |
| Réseau, GPU | pas nécessaires |

## 3. Sécurité

| | |
|---|---|
| Réseau | `vrsi` ne se connecte à aucune autre machine et n'a pas de télémétrie ; le tableau de bord n'écoute que sur `127.0.0.1` / `::1` |
| Tableau de bord | connexion obligatoire (mot de passe stocké sous forme de hash scrypt salé) ; montre des données, n'en modifie aucune ; identifiants initiaux `admin` / `admin` **jusqu'à ce que vous les changiez** |
| Intégrité | journal à chaîne de hachage ; `vrsi verify` trouve toute modification, suppression, insertion et réordonnancement de lignes du journal |
| Données personnelles (RGPD) | pas de contenu brut par défaut (hashes et pseudonymes) ; commandes d'effacement et de conservation ; noms de machine et d'utilisateur gardés dans un fichier local effaçable, pas dans le journal |
| Chiffrement au repos | facultatif, désactivé par défaut (AES-256-GCM ou ChaCha20-Poly1305) |
| Mode strict zero trust | facultatif, désactivé par défaut |
| Nœud central (`vrsi-center`) | paquet séparé ; TLS 1.3 avec certificats épinglés ; ne reçoit que la table des métriques, jamais le journal brut |
| Audit | audit de sécurité du 2026-12-08 : tous les constats corrigés sauf deux, qui restent ouverts : les identifiants par défaut (décision du responsable du projet) et les actions de build épinglées par tag, pas par hash |
| Limites connues | la clé de signature des publications existe depuis le 2026-12-10, mais aucun paquet n'a encore été signé avec elle ; d'ici là, un paquet peut être vérifié pour son intégrité mais pas pour son origine ; hors mode strict, une réécriture du magasin entier n'est pas détectée ; le manifeste `vrsi.json` est hors de la chaîne de hachage |

Détails : [security.md](security.md), [gdpr.md](gdpr.md), [verify-package.md](verify-package.md).

## 4. Mémoire (mesurée)

Un candidat = un artefact + une évaluation de 200 items vrai/faux + une décision = 4 enregistrements.

| | 1,000 candidats | 10,000 | 100,000 |
|---|---|---|---|
| `import vrsi` | 17 MiB (l'interpréteur Python seul : 11 MiB) | idem | idem |
| Processus qui enregistre, pic | 25 MiB | 68 MiB | 507 MiB |
| `vrsi verify`, pic | 23 MiB | 68 MiB | 200 MiB |
| Tableau de bord avec le résumé chargé, pic | 62 MiB | 380 MiB | 3,572 MiB |

La mémoire croît avec l'exécution : environ 5 KB par candidat dans le processus qui enregistre et environ 35 KB par candidat dans le
tableau de bord, qui garde chaque enregistrement en mémoire. Un tableau de bord pour des exécutions au-delà de quelques dizaines de milliers de candidats demande une
machine dimensionnée pour cela. Chaque vérification de connexion prend environ 32 MiB pendant un instant (scrypt) ; deux au plus tournent à la fois.

**Limite de cette version alpha.** Le tableau de bord garde tout le magasin en mémoire et ne charge pas les détails à la demande : comptez
environ 35 KB par candidat, soit environ 3.5 GB pour 100,000 candidats. L'enregistrement et `vrsi verify` ne sont pas concernés.
Charger les détails à la demande est la première amélioration prévue pour la prochaine version.

## 5. Processeur (mesuré)

| | 1,000 candidats | 10,000 | 100,000 |
|---|---|---|---|
| Enregistrement, par candidat | 0.4 ms | 0.4 ms | 0.4 ms |
| `vrsi verify` | 0.2 s | 2 s | 20 s |
| Tableau de bord, premier résumé | 0.5 s | 4 s | 50 s |
| Tableau de bord laissé inactif 30 s | moins de 0.01 s | 0.02 s | 0.15 s |

L'enregistrement s'exécute dans le processus de la boucle, sur un cœur, sans thread propre sauf si `background=True` est
demandé. `import vrsi` prend environ 30 ms.

## 6. Stockage (mesuré)

| | |
|---|---|
| `vrsi` installé | 1.27 MB, 108 fichiers (wheel : 0.42 MB) |
| `vrsi-center` installé | 0.07 MB, 23 fichiers |
| Magasin | 2.2 KB par candidat tel que défini en section 4 (environ 0.55 KB par enregistrement) : 2.2 MB, 22 MB et 221 MB pour les trois tailles |
| Croissance | lignes JSON en ajout seul, dans des segments de 64 MB ; non compressé ; rien n'est supprimé sauf si vous lancez les commandes d'effacement ou de conservation |

## 7. Non mesuré

Mémoire et processeur utilisés par `vrsi-center`, par le chiffrement et par les exports ; toute machine autre que
celle ci-dessus ; chiffres pour Windows, macOS et ARM ; vraies boucles avec appels de modèle (la boucle mesurée
enregistre des résultats préparés).
