# Publicación de versiones (mantenedores)

[English](../releasing.md) · [简体中文](../zh-CN/releasing.md) · [日本語](../ja/releasing.md) · [한국어](../ko/releasing.md) · **Español** · [Deutsch](../de/releasing.md) · [Français](../fr/releasing.md)

> **Nada se publica automáticamente.** Publicar en PyPI o npm hace público el código y no se puede deshacer (un número de
> versión de PyPI nunca se puede reutilizar). Cada versión necesita una decisión explícita del mantenedor.

## Lista de comprobación

1. Todos los trabajos de CI en verde en `main`; hechas las comprobaciones manuales en dispositivos de borde de
   [test-environment.md](test-environment.md).
2. `scripts/test-matrix.sh` pasa en local; `python scripts/make_conformance.py && git diff --exit-code conformance/`.
3. Suba la versión en `src/vrsi/_version.py`, en `npm/package.json` **y** en `packages/vrsi-center` (`_version.py` y la
   línea `vrsi==` de su `pyproject.toml`); todas deben coincidir (npm escribe una versión preliminar a su manera:
   `0.1.0a1` de Python es `0.1.0-alpha.1` en `npm/package.json`; una prueba y el flujo Release lo comprueban); mueva
   «Unreleased» de `CHANGELOG.md` a la nueva versión con la fecha. Ponga la documentación en japonés, coreano, español,
   alemán y francés al día con las páginas en inglés (entre dos publicaciones solo se mantienen al día el inglés y el
   chino simplificado, véase [engineering.md](engineering.md)); los bloques de código son idénticos en todos los
   idiomas. Ponga la nueva versión y la fecha en la ficha de producto ([spec-card.md](spec-card.md)) y vuelva a medir
   sus cifras (`python tools/audit/footprint.py`). Poner la nueva versión en los dos lugares de `src/vrsi/skill/navigator.md` que la nombran (una prueba comprueba ambos).
4. Compile y compruebe:
   ```bash
   python -m build && python -m build --outdir dist packages/vrsi-center && python -m twine check dist/*
   (cd npm && npm pack --dry-run)
   ```
5. Etiqueta: `git tag -s v0.1.0a1 -m "vRSI 0.1.0a1" && git push origin v0.1.0a1`.
6. Ejecute manualmente el flujo de trabajo **Release** (Actions → Release → Run workflow) con la etiqueta. Compila el
   sdist, el wheel y el tarball de npm, genera un SBOM y sumas de comprobación, y los sube como artefactos del flujo de
   trabajo. Los trabajos de publicación solo se ejecutan cuando la entrada `publish` es `true` **y** un mantenedor aprueba
   el entorno protegido `pypi` / `npm`.

## Configuración única (cuando el mantenedor decida publicar)

* **PyPI**: cree el proyecto con un [Trusted Publisher](https://docs.pypi.org/trusted-publishers/) para
  `gausstang/vRSI`, flujo de trabajo `release.yml`, entorno `pypi`. No se guarda ningún token de API en GitHub.
* **npm**: configure la publicación de confianza de npm para el paquete `@vrsi/vrsi` con el mismo repositorio y flujo de
  trabajo, o añada un token de automatización como secreto `NPM_TOKEN` del entorno `npm`. La publicación usa
  `--provenance`.
* En la configuración del repositorio, cree los entornos `pypi` y `npm` con «Required reviewers» puesto en el mantenedor.
* Pruebe primero con TestPyPI (`repository-url: https://test.pypi.org/legacy/`).

Tenga en cuenta que la procedencia de npm y las atestaciones de PyPI exigen que el repositorio de código sea público en
el momento de publicar; decida la visibilidad del repositorio antes de la primera versión.

## Auditoría de cambios, manifiesto y firma

Los clientes comprueban los paquetes con un manifiesto firmado ([verify-package.md](verify-package.md)).

* Antes de construir: `python tools/change_audit/change_audit.py check --release` debe pasar ([engineering.md](engineering.md)).
* Después de construir: `python tools/release/make_release.py manifest dist` escribe `dist/vrsi-<version>.manifest.json`. El flujo Release hace lo mismo.
* En la máquina del propio mantenedor: `python tools/release/make_release.py sign dist/vrsi-<version>.manifest.json vrsi-release.key` escribe el archivo `.sig`. Se niega cuando el manifiesto indica
  problemas en la auditoría de cambios. Entregue el manifiesto y el archivo `.sig` junto con los paquetes.
* Una sola vez: `python tools/release/make_release.py keygen vrsi-release.key vrsi-release.pub` crea la clave de versión (necesita `vrsi[crypto]`). Guarde `vrsi-release.key` y su frase de
  paso fuera de línea, con una copia de seguridad, nunca en el repositorio ni en CI. Publique `vrsi-release.pub` y
  su huella en al menos dos lugares. Una clave perdida o filtrada obliga a crear una nueva y a avisar a cada cliente.
