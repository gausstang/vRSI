# Manual de ingeniería

[English](../engineering.md) · [简体中文](../zh-CN/engineering.md) · [日本語](../ja/engineering.md) · [한국어](../ko/engineering.md) · **Español** · [Deutsch](../de/engineering.md) · [Français](../fr/engineering.md)

vRSI se desarrolla de arriba abajo. Cada nivel existe porque lo pide el nivel superior y se comprueba contra él. Un
cambio que no puede nombrar el nivel superior que lo pide no se hace.

## 1. Los niveles

| # | nivel | qué fija | dónde está escrito | quién decide |
|---|---|---|---|---|
| 1 | Misión | una comunidad segura de monitorización de RSI y de flujo de datos RSI general; vRSI registra y muestra fielmente, no juzga y no participa en el bucle | [README](../../README.es.md) | responsable del proyecto |
| 2 | Requisitos | lo que debe cumplirse siempre (sección 2) | este archivo | responsable del proyecto |
| 3 | Arquitectura | los paquetes y cuál puede importar a cuál; el formato de datos | [CONTRIBUTING](../../CONTRIBUTING.md), [data-format.md](data-format.md) | mantenedores; el responsable para el formato |
| 4 | Cambio | el motivo, los archivos, el efecto visible para el usuario | un registro de cambio en `audit/changes/`, `CHANGELOG.md` | autor |
| 5 | Código y pruebas | la implementación y la prueba de que funciona | `src/`, `tests/` | autor |
| 6 | Verificación | los controles de calidad (sección 4) | resultados dentro del registro de cambio | herramientas |
| 7 | Revisión | una segunda persona acepta el cambio | la revisión dentro del registro de cambio | revisor |
| 8 | Versión | qué archivos de paquete forman la versión | manifiesto firmado ([releasing.md](releasing.md)) | responsable del proyecto |
| 9 | Cliente | el paquete recibido es el paquete publicado | [verify-package.md](verify-package.md) | cliente |

## 2. Requisitos

| id | requisito | lo comprueba |
|---|---|---|
| R1 | El cumplimiento primero (RGPD): sin contenido en bruto por defecto; los datos personales permanecen en local y se pueden borrar | `tests/dashboard/test_gdpr_dashboard_cli.py`, `docs/gdpr.md` |
| R2 | Registro fiel y que delata la manipulación: se detecta cualquier cambio en un registro | `tests/core/test_store.py`, `tests/core/test_conformance.py` |
| R3 | Sin telemetría; la red solo se usa cuando el usuario la inicia, y entonces con TLS 1.3 y certificados fijados | `tests/test_layout.py`, `packages/vrsi-center/tests/test_center.py` |
| R4 | Los dos paneles exigen inicio de sesión; las contraseñas se guardan como hashes scrypt con sal | `tests/security/test_accounts.py` |
| R5 | El núcleo no tiene dependencias de terceros y funciona en Python 3.8 y posteriores, también en ARM | `pyproject.toml`, `scripts/test-matrix.sh` |
| R6 | El formato de datos es estricto y tiene versión: los tipos desconocidos se rechazan | `tests/core/test_schema.py`, `docs/data-format.md` |
| R7 | Cada número mostrado se puede rastrear hasta los registros en bruto | `tests/core/test_trace.py` |
| R8 | Código organizado por responsabilidad; un paquete solo importa lo que su regla permite | `tests/test_layout.py` |
| R9 | Interfaz, línea de comandos y documentación en siete idiomas | `tests/test_i18n.py` |
| R10 | Ningún código muerto, inválido o que no se pueda explicar | `pyproject.toml` (reglas de lint), lista de revisión de la sección 3 |
| R11 | Todo cambio se registra, se comprueba y se revisa | `tools/change_audit/change_audit.py`, `tests/tools/test_change_audit.py` |
| R12 | Un cliente puede comprobar que un paquete está completo, sin cambios y procede de los mantenedores | `tools/verify/vrsi_verify.py`, `tests/tools/test_verify_package.py` |
| R13 | No se publica nada sin la decisión del responsable del proyecto | `docs/releasing.md`, `.github/workflows/release.yml` |
| R14 | Cada cambio actualiza la ficha del producto y las notas de la versión, o su registro dice por qué no las toca | `tools/change_audit/change_audit.py`, `docs/spec-card.md` |
| R15 | Una sola regla de salida: un comando imprime su resultado en la salida estándar y sus errores en la salida de error; toda otra salida pasa por `logging.getLogger(__name__)` con un único formato (`docs/debugging.md`, «El registro») | reglas de ruff `T20`, `TID251`, `LOG`, `G` (`pyproject.toml`), `tests/test_logging.py` |

Un requisito nuevo recibe el siguiente id y una comprobación. Un requisito cuya comprobación es débil figura en la
sección 7.

## 3. La vida de un cambio

1. **Motivo.** Un requisito de arriba, un hallazgo (por ejemplo, un id de un informe de auditoría) o una decisión
   del responsable del proyecto. Se escribe en el registro de cambio.
2. **Un solo cambio lógico.** Lo bastante pequeño para que un revisor lo lea entero.
3. **Pruebas con el cambio.** Una corrección trae una prueba que falla sin ella.
4. **Documentación** en los siete idiomas y una entrada en `CHANGELOG.md` cuando los usuarios pueden ver el cambio.
5. **Registro.** `python tools/change_audit/change_audit.py record --id 20261208-short-name --title ... --reason ... --author ...`
   ejecuta los controles de calidad y escribe el registro. Si un control falla, no se registra nada.
6. **Revisión** por alguien distinto del autor, primero los archivos marcados de alto riesgo, y después
   `python tools/change_audit/change_audit.py review ID --reviewer NAME --notes ...`.
7. **Entregar** solo cuando `change_audit.py check` pasa; **publicar** solo cuando `check --release` pasa.

El revisor comprueba que:

* el motivo es válido y el cambio no hace más de lo que el motivo pide;
* cada línea añadida se ejecuta en algún caso y su propósito se entiende por el código o por un comentario;
* no hay dependencias nuevas, ni uso nuevo de la red, ni contenido en bruto en los registros, ni datos personales
  en los registros de actividad;
* los errores se tratan donde ocurren, con un mensaje que dice qué hacer;
* las pruebas comprueban el comportamiento (fallarían si el código estuviera mal);
* la documentación dice lo que el código hace.

## 4. Controles de calidad

| control | comando | cuándo |
|---|---|---|
| las cuatro de abajo y después la auditoría de cambios | `python tools/change_audit/change_audit.py gates` | antes de un pull request (las mismas comprobaciones que un registro y el CI) |
| pruebas, con un mínimo de cobertura de ramas (`fail_under` en `pyproject.toml`) | `python -m pytest -q --cov` | en cada registro; CI en cada Python y sistema compatibles (la cobertura en un trabajo) |
| lint, con reglas de seguridad | `ruff check src tests scripts tools examples packages` | en cada registro; CI |
| tipos | `mypy` | en cada registro; CI |
| análisis de seguridad | `bandit -q -r src/vrsi packages/vrsi-center/src -ll` | en cada registro; CI, que también ejecuta `pip-audit` |
| organización | `tests/test_layout.py` | con las pruebas |
| conformidad del formato | `python scripts/make_conformance.py` y ninguna diferencia en `conformance/` | CI; a mano cuando cambia el almacén o la forma canónica |
| Python 3.8 a 3.15 | `scripts/test-matrix.sh` | antes de una versión |
| robustez y rendimiento | scripts de `tools/audit/` | antes de una versión |
| auditoría de cambios | `python tools/change_audit/change_audit.py check` | CI; `tools/hooks/pre-push`; `--release` antes de una versión |

## 5. Auditoría de cambios

```
audit/baseline.json     el estado inicial auditado: SHA-256 de cada archivo
audit/changes/ID.json   un registro por cambio
```

Un registro contiene: id, título, motivo, clase, autor, hora, el commit sobre el que se hizo, cada archivo cambiado
con su SHA-256 antes y después, los archivos marcados de alto riesgo (seguridad, núcleo, nodo central, formato,
herramientas de versión y de auditoría, CI), el resultado de cada control de calidad y la revisión (revisor, hora,
notas y el hash del registro tal como se revisó).

`check` demuestra que:

* cada archivo está exactamente en el estado al que llevan la línea base y los registros, de modo que ningún archivo
  se cambió, añadió o eliminó fuera de un registro;
* los registros se continúan unos a otros sin huecos;
* un registro revisado no se editó después;
* con `--release`: cada registro está aprobado por alguien distinto de su autor.

`check` no demuestra que el revisor leyera con cuidado ni quién escribió un nombre. La identidad viene de la firma
de la versión ([verify-package.md](verify-package.md)). Funciona sin git y sin servicio de alojamiento; con git,
active el hook una vez: `git config core.hooksPath tools/hooks`.

Los registros contienen los nombres de autores y revisores. Son datos personales que el proyecto conserva para dar
cuenta de sus cambios; un colaborador puede usar un alias.

## 6. Versión

Pasos y clave de versión: [releasing.md](releasing.md). Qué hacen los clientes con el resultado:
[verify-package.md](verify-package.md).

## 7. Carencias conocidas (2026-12-29)

* Hay una clave de publicación (desde el 2026-12-10, huella en [verify-package.md](verify-package.md)); cada versión
  desde 0.1.0a1 está firmada con ella. Está en la máquina del responsable del proyecto; no hay un segundo firmante ni
  un procedimiento para reemplazarla.
* Los nombres de los registros de cambio se escriben a mano, no se firman.
* `pip-audit` (avisos conocidos en las dependencias) necesita la red y solo se ejecuta en CI.
* Dos funciones son mucho más complejas que el resto (`_semantic`, `verify_store`); ahí R10 es difícil de revisar.
* Entre dos publicaciones, la documentación en japonés, coreano, español, alemán y francés puede ir por detrás de las
  páginas en inglés y chino (decisión del responsable del proyecto, 2026-12-08). Ningún control compara el contenido de
  las traducciones; ponerlas al día es un paso de la lista de publicación.
* El CI alojado se ejecuta en cada push al repositorio público solo desde el 2026-12-10. Antes de esa fecha los
  controles se ejecutaban solo al registrar un cambio.
* Las GitHub Actions están fijadas a un commit (la versión está en un comentario al lado); Dependabot propone
  actualizaciones. Los scripts de robustez y rendimiento de `tools/audit/` se ejecutan a mano antes de una versión,
  no en el CI.
