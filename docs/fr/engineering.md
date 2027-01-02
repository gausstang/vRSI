# Manuel d'ingénierie

[English](../engineering.md) · [简体中文](../zh-CN/engineering.md) · [日本語](../ja/engineering.md) · [한국어](../ko/engineering.md) · [Español](../es/engineering.md) · [Deutsch](../de/engineering.md) · **Français**

vRSI est développé de haut en bas. Chaque niveau existe parce que le niveau au-dessus le demande, et il est vérifié
par rapport à lui. Un changement qui ne peut pas nommer le niveau supérieur qui le demande n'est pas fait.

## 1. Les niveaux

| # | niveau | ce qu'il fixe | où c'est écrit | qui décide |
|---|---|---|---|---|
| 1 | Mission | une communauté sûre de surveillance du RSI et de flux de données RSI général ; vRSI enregistre et montre fidèlement, ne juge pas et ne participe pas à la boucle | [README](../../README.fr.md) | responsable du projet |
| 2 | Exigences | ce qui doit toujours être vrai (section 2) | ce fichier | responsable du projet |
| 3 | Architecture | les paquets et lequel peut importer lequel ; le format de données | [CONTRIBUTING](../../CONTRIBUTING.md), [data-format.md](data-format.md) | mainteneurs ; le responsable pour le format |
| 4 | Changement | la raison, les fichiers, l'effet visible pour l'utilisateur | une fiche de changement dans `audit/changes/`, `CHANGELOG.md` | auteur |
| 5 | Code et tests | l'implémentation et la preuve qu'elle fonctionne | `src/`, `tests/` | auteur |
| 6 | Vérification | les contrôles de qualité (section 4) | résultats dans la fiche de changement | outils |
| 7 | Revue | une deuxième personne accepte le changement | la revue dans la fiche de changement | relecteur |
| 8 | Version | quels fichiers de paquet constituent la version | manifeste signé ([releasing.md](releasing.md)) | responsable du projet |
| 9 | Client | le paquet reçu est le paquet publié | [verify-package.md](verify-package.md) | client |

## 2. Exigences

| id | exigence | vérifiée par |
|---|---|---|
| R1 | La conformité d'abord (RGPD) : pas de contenu brut par défaut ; les données personnelles restent en local et peuvent être effacées | `tests/dashboard/test_gdpr_dashboard_cli.py`, `docs/gdpr.md` |
| R2 | Enregistrement fidèle et révélant toute altération : tout changement d'un journal est détecté | `tests/core/test_store.py`, `tests/core/test_conformance.py` |
| R3 | Pas de télémétrie ; le réseau n'est utilisé que lorsque l'utilisateur le lance, alors en TLS 1.3 avec des certificats épinglés | `tests/test_layout.py`, `packages/vrsi-center/tests/test_center.py` |
| R4 | Les deux tableaux de bord exigent une connexion ; les mots de passe sont stockés sous forme de hachés scrypt salés | `tests/security/test_accounts.py` |
| R5 | Le cœur n'a aucune dépendance tierce et fonctionne avec Python 3.8 et suivants, y compris sur ARM | `pyproject.toml`, `scripts/test-matrix.sh` |
| R6 | Le format de données est strict et versionné : les types inconnus sont refusés | `tests/core/test_schema.py`, `docs/data-format.md` |
| R7 | Chaque nombre affiché peut être retracé jusqu'aux enregistrements bruts | `tests/core/test_trace.py` |
| R8 | Code organisé par responsabilité ; un paquet n'importe que ce que sa règle autorise | `tests/test_layout.py` |
| R9 | Interface, ligne de commande et documentation en sept langues | `tests/test_i18n.py` |
| R10 | Aucun code mort, invalide ou inexplicable | `pyproject.toml` (règles de lint), liste de revue de la section 3 |
| R11 | Chaque changement est enregistré, contrôlé et relu | `tools/change_audit/change_audit.py`, `tests/tools/test_change_audit.py` |
| R12 | Un client peut vérifier qu'un paquet est complet, inchangé et vient des mainteneurs | `tools/verify/vrsi_verify.py`, `tests/tools/test_verify_package.py` |
| R13 | Rien n'est publié sans la décision du responsable du projet | `docs/releasing.md`, `.github/workflows/release.yml` |
| R14 | Chaque changement met à jour la fiche produit et les notes de version, ou son enregistrement dit pourquoi il n'y touche pas | `tools/change_audit/change_audit.py`, `docs/spec-card.md` |
| R15 | Une seule règle de sortie : une commande écrit son résultat sur la sortie standard et ses erreurs sur la sortie d’erreur ; toute autre sortie passe par `logging.getLogger(__name__)` dans un seul format (`docs/debugging.md`, « Le journal ») | règles ruff `T20`, `TID251`, `LOG`, `G` (`pyproject.toml`), `tests/test_logging.py` |

Une nouvelle exigence reçoit l'id suivant et un contrôle. Une exigence dont le contrôle est faible figure à la
section 7.

## 3. La vie d'un changement

1. **Raison.** Une exigence ci-dessus, un constat (par exemple un id d'un rapport d'audit) ou une décision du
   responsable du projet. Elle est écrite dans la fiche de changement.
2. **Un seul changement logique.** Assez petit pour qu'un relecteur le lise en entier.
3. **Des tests avec le changement.** Une correction vient avec un test qui échoue sans elle.
4. **Documentation** dans les sept langues et une entrée dans `CHANGELOG.md` quand les utilisateurs voient le
   changement.
5. **Fiche.** `python tools/change_audit/change_audit.py record --id 20261208-short-name --title ... --reason ... --author ...`
   lance les contrôles de qualité et écrit la fiche. Si un contrôle échoue, rien n'est enregistré.
6. **Revue** par quelqu'un d'autre que l'auteur, d'abord les fichiers marqués à haut risque, puis
   `python tools/change_audit/change_audit.py review ID --reviewer NAME --notes ...`.
7. **Remettre** seulement quand `change_audit.py check` réussit ; **publier** seulement quand `check --release`
   réussit.

Le relecteur vérifie que :

* la raison tient et le changement ne fait pas plus que ce qu'elle demande ;
* chaque ligne ajoutée s'exécute dans un cas au moins, et son but ressort du code ou d'un commentaire ;
* pas de nouvelle dépendance, pas de nouvel usage du réseau, pas de contenu brut dans les enregistrements, pas de
  données personnelles dans les journaux ;
* les erreurs sont traitées là où elles surviennent, avec un message qui dit quoi faire ;
* les tests vérifient le comportement (ils échoueraient si le code était faux) ;
* la documentation dit ce que fait le code.

## 4. Contrôles de qualité

| contrôle | commande | quand |
|---|---|---|
| les quatre ci-dessous, puis l'audit des changements | `python tools/change_audit/change_audit.py gates` | avant une pull request (les mêmes contrôles qu'un enregistrement et que la CI) |
| tests, avec un seuil de couverture des branches (`fail_under` dans `pyproject.toml`) | `python -m pytest -q --cov` | à chaque enregistrement ; CI sur chaque Python et système pris en charge (couverture dans un job) |
| lint, avec règles de sécurité | `ruff check src tests scripts tools examples packages` | à chaque fiche ; CI |
| types | `mypy` | à chaque fiche ; CI |
| analyse de sécurité | `bandit -q -r src/vrsi packages/vrsi-center/src -ll` | à chaque fiche ; CI, qui lance aussi `pip-audit` |
| organisation | `tests/test_layout.py` | avec les tests |
| conformité du format | `python scripts/make_conformance.py` et aucune différence dans `conformance/` | CI ; à la main quand le magasin ou la forme canonique change |
| Python 3.8 à 3.15 | `scripts/test-matrix.sh` | avant une version |
| robustesse et performance | scripts de `tools/audit/` | avant une version |
| audit des changements | `python tools/change_audit/change_audit.py check` | CI ; `tools/hooks/pre-push` ; `--release` avant une version |

## 5. Audit des changements

```
audit/baseline.json     l'état de départ audité : SHA-256 de chaque fichier
audit/changes/ID.json   une fiche par changement
```

Une fiche contient : id, titre, raison, nature, auteur, heure, le commit sur lequel le travail a été fait, chaque
fichier modifié avec son SHA-256 avant et après, les fichiers marqués à haut risque (sécurité, cœur, nœud central,
format, outils de version et d'audit, CI), le résultat de chaque contrôle de qualité et la revue (relecteur, heure,
notes et le haché de la fiche telle qu'elle a été relue).

`check` prouve que :

* chaque fichier est exactement dans l'état auquel mènent l'état de départ et les fiches ; aucun fichier n'a donc
  été modifié, ajouté ou supprimé en dehors d'une fiche ;
* les fiches se suivent sans trou ;
* une fiche relue n'a pas été modifiée ensuite ;
* avec `--release` : chaque fiche est approuvée par quelqu'un d'autre que son auteur.

`check` ne prouve pas que le relecteur a lu avec soin, ni qui a saisi un nom. L'identité vient de la signature de la
version ([verify-package.md](verify-package.md)). Il fonctionne sans git et sans service d'hébergement ; avec git,
activez le hook une fois : `git config core.hooksPath tools/hooks`.

Les fiches contiennent les noms des auteurs et des relecteurs. Ce sont des données personnelles que le projet
conserve pour rendre compte de ses changements ; un contributeur peut utiliser un pseudonyme.

## 6. Version

Étapes et clé de version : [releasing.md](releasing.md). Ce que les clients font du résultat :
[verify-package.md](verify-package.md).

## 7. Lacunes connues (2026-12-29)

* Il existe une clé de publication (depuis le 2026-12-10, empreinte dans [verify-package.md](verify-package.md)) ;
  chaque version depuis 0.1.0a1 est signée avec elle. Elle se trouve sur la machine du responsable du projet ; il n'y
  a pas de second signataire ni de procédure pour la remplacer.
* Les noms dans les fiches de changement sont saisis, pas signés.
* `pip-audit` (avis connus sur les dépendances) a besoin du réseau et ne tourne qu'en CI.
* Deux fonctions sont bien plus complexes que les autres (`_semantic`, `verify_store`) ; R10 y est difficile à
  relire.
* Entre deux publications, la documentation en japonais, coréen, espagnol, allemand et français peut être en retard
  sur les pages anglaises et chinoises (décision du responsable du projet, 2026-12-08). Aucun contrôle ne compare le
  contenu des traductions ; les mettre à jour est une étape de la liste de contrôle de publication.
* La CI hébergée ne tourne à chaque push vers le dépôt public que depuis le 2026-12-10. Avant cette date, les
  contrôles ne s'exécutaient que lorsqu'un changement était enregistré.
* Les GitHub Actions sont épinglées sur un commit (la version figure dans un commentaire à côté) ; Dependabot propose
  les mises à jour. Les scripts de robustesse et de performance de `tools/audit/` sont lancés à la main avant une
  version, pas dans la CI.
