# Publication des versions (mainteneurs)

[English](../releasing.md) · [简体中文](../zh-CN/releasing.md) · [日本語](../ja/releasing.md) · [한국어](../ko/releasing.md) · [Español](../es/releasing.md) · [Deutsch](../de/releasing.md) · **Français**

> **Rien n'est publié automatiquement.** Publier sur PyPI ou npm rend le code public et ne peut pas être annulé (un numéro
> de version PyPI ne peut jamais être réutilisé). Chaque version exige une décision explicite du mainteneur.

## Liste de contrôle

1. Tous les jobs de CI au vert sur `main` ; les vérifications manuelles sur appareils en périphérie de
   [test-environment.md](test-environment.md) effectuées.
2. `scripts/test-matrix.sh` réussit en local ; `python scripts/make_conformance.py && git diff --exit-code conformance/`.
3. Incrémentez la version dans `src/vrsi/_version.py`, dans `npm/package.json` **et** dans `packages/vrsi-center`
   (`_version.py` et la ligne `vrsi==` de son `pyproject.toml`) ; toutes doivent correspondre (npm écrit une préversion
   à sa manière : `0.1.0a1` en Python s'écrit `0.1.0-alpha.1` dans `npm/package.json` ; un test et le workflow Release
   le vérifient) ; déplacez « Unreleased » de `CHANGELOG.md` vers la nouvelle version, avec la date. Mettez la
   documentation en japonais, coréen, espagnol, allemand et français au niveau des pages anglaises (entre deux
   publications, seuls l'anglais et le chinois simplifié sont tenus à jour, voir [engineering.md](engineering.md)) ; les
   blocs de code restent identiques dans toutes les langues. Inscrivez la nouvelle version et la date sur la fiche
   produit ([spec-card.md](spec-card.md)) et mesurez de nouveau ses chiffres (`python tools/audit/footprint.py`). Mettre la nouvelle version aux deux endroits de `src/vrsi/skill/navigator.md` qui la nomment (un test vérifie les deux).
4. Construisez et vérifiez :
   ```bash
   python -m build && python -m build --outdir dist packages/vrsi-center && python -m twine check dist/*
   (cd npm && npm pack --dry-run)
   ```
5. Étiquette : `git tag -s v0.1.0a1 -m "vRSI 0.1.0a1" && git push origin v0.1.0a1`.
6. Lancez manuellement le workflow **Release** (Actions → Release → Run workflow) avec l'étiquette. Il construit le
   sdist, le wheel et l'archive npm, produit un SBOM et des sommes de contrôle, et les téléverse comme artefacts du
   workflow. Les jobs de publication ne s'exécutent que si l'entrée `publish` vaut `true` **et** qu'un mainteneur approuve
   l'environnement protégé `pypi` / `npm`.

## Configuration initiale (lorsque le mainteneur décide de publier)

* **PyPI** : créez le projet avec un [Trusted Publisher](https://docs.pypi.org/trusted-publishers/) pour
  `gausstang/vRSI`, workflow `release.yml`, environnement `pypi`. Aucun jeton d'API n'est stocké dans GitHub.
* **npm** : configurez la publication de confiance npm pour le paquet `@vrsi/vrsi` avec le même dépôt et le même workflow, ou
  ajoutez un jeton d'automatisation comme secret `NPM_TOKEN` de l'environnement `npm`. La publication utilise
  `--provenance`.
* Dans les paramètres du dépôt, créez les environnements `pypi` et `npm` avec « Required reviewers » réglé sur le
  mainteneur.
* Essayez d'abord TestPyPI (`repository-url: https://test.pypi.org/legacy/`).

Notez que la provenance npm et les attestations PyPI exigent que le dépôt source soit public au moment de la
publication ; décidez de la visibilité du dépôt avant la première version.

## Audit des changements, manifeste et signature

Les clients vérifient les paquets à l'aide d'un manifeste signé ([verify-package.md](verify-package.md)).

* Avant de construire : `python tools/change_audit/change_audit.py check --release` doit réussir ([engineering.md](engineering.md)).
* Après la construction : `python tools/release/make_release.py manifest dist` écrit `dist/vrsi-<version>.manifest.json`. Le workflow Release fait de même.
* Sur la machine du mainteneur lui-même : `python tools/release/make_release.py sign dist/vrsi-<version>.manifest.json vrsi-release.key` écrit le fichier `.sig`. Il refuse quand le manifeste signale des
  problèmes d'audit des changements. Remettez le manifeste et le fichier `.sig` avec les paquets.
* Une seule fois : `python tools/release/make_release.py keygen vrsi-release.key vrsi-release.pub` crée la clé de version (nécessite `vrsi[crypto]`). Gardez `vrsi-release.key` et sa phrase
  secrète hors ligne, avec une sauvegarde, jamais dans le dépôt ni en CI. Publiez `vrsi-release.pub` et son
  empreinte à deux endroits au moins. Une clé perdue ou divulguée impose une nouvelle clé et d'en informer chaque
  client.
