# Requisitos del entorno de pruebas

[English](../test-environment.md) · [简体中文](../zh-CN/test-environment.md) · [日本語](../ja/test-environment.md) · [한국어](../ko/test-environment.md) · **Español** · [Deutsch](../de/test-environment.md) · [Français](../fr/test-environment.md)

El núcleo de vRSI es Python puro sin dependencias, así que el entorno de pruebas es pequeño. **No hacen falta GPU, modelo,
clave de API ni acceso a la red** para ninguna prueba; la demostración y las pruebas usan datos simulados.

## 1. Mínimo para un colaborador

| componente | requisito |
|---|---|
| Python | cualquiera de 3.8 – 3.14 (se recomienda 3.12) |
| paquetes pip | `pip install -e ".[dev]"` → pytest, pytest-cov, ruff, mypy (+ `jsonschema`, opcional, para las pruebas de esquema; `gepa`, opcional, para las búsquedas reales de GEPA de `tests/adapters/test_gepa_live.py`; necesita Python 3.10 o posterior) |
| Node.js | 18, 20 o 22 para las pruebas del paquete npm (`cd npm && npm test`), sin dependencias de npm |
| disco / RAM | < 200 MB de disco, < 512 MB de RAM |
| tiempo | alrededor de un minuto para la suite de Python, unos segundos para la de npm |
| SO | Linux, macOS o Windows |

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check src tests scripts
mypy src
(cd npm && npm test)
```

## 2. Matriz completa de publicación

Una versión se prueba en todas las celdas siguientes. La CI (`.github/workflows/ci.yml`) ejecuta la parte alojada en
GitHub; el resto se ejecuta a mano con `scripts/test-matrix.sh` (usa `uv` para obtener los intérpretes).

### Versiones de Python × extras

| Python | núcleo | `[crypto]` | `[parquet]` | estado de 0.1.0 |
|---|---|---|---|---|
| 3.8 | ✔ | ✔ | – (los wheels de pyarrow terminan en versiones antiguas; no es obligatorio) | superado |
| 3.9 | ✔ | ✔ | opcional | superado (núcleo, crypto) |
| 3.10 | ✔ | ✔ | ✔ | superado (núcleo, crypto) |
| 3.11 | ✔ | ✔ | ✔ | superado (núcleo, crypto) |
| 3.12 | ✔ | ✔ | ✔ | superado (núcleo, crypto) |
| 3.13 | ✔ | ✔ | ✔ | superado (núcleo, crypto) |
| 3.14 | ✔ | ✔ | ✔ | superado (núcleo, crypto) |
| 3.15 (preliminar) | ✔ | se permite que falle | se permite que falle | núcleo superado; los enlaces de `cryptography` aún no funcionan, las pruebas de crypto se omiten |
| PyPy 3.10 / 3.11 | ✔ | ✔ | – | **aún no probado** |

Las pruebas de Parquet (`tests/exporters/test_export.py::test_parquet*`) se omiten automáticamente cuando falta `pyarrow`; ejecútelas
al menos en un Python ≥ 3.11 por versión.

### Sistemas operativos × CPU

| plataforma | ejecutor / dispositivo | qué ejecutar |
|---|---|---|
| Linux x86-64 (glibc) | `ubuntu-latest` | matriz completa |
| Linux ARM64 | `ubuntu-24.04-arm` | 3.8, 3.12, 3.14 con crypto |
| macOS ARM64 | `macos-latest` | 3.10, 3.14 |
| Windows x86-64 | `windows-latest` | 3.8, 3.12, 3.14 (ejercita el bloqueo con `msvcrt`, sin permisos POSIX) |
| Linux musl | contenedor `python:3.12-alpine` | núcleo + crypto |
| Borde (manual, antes de una publicación) | NVIDIA Jetson AGX Thor (JetPack 7) o GB10/DGX Spark; una placa RK3588 (Debian 12) | `pytest -q`, `vrsi demo`, `vrsi verify`, `vrsi serve` accedido a través de `ssh -L` |

### Node.js

| Node | qué |
|---|---|
| 18, 20, 22 | `npm test` (suite de conformidad, vectores JCS, verificador) en Linux; 22 también en Windows |

## 3. Qué cubren las suites

* **Pruebas unitarias y de propiedades** (`tests/`): JSON canónico (vectores de RFC 8785), monotonía de UUIDv7, bitsets,
  estadísticas combinables, pruebas exactas, e-proceso, escritura en el almacén / reparación de cola truncada / rotación /
  bloqueo, cifrado (ambos AEAD, ambas KDF, destrucción), esquema, API del registrador, niveles de evidencia E0–E4, reglas
  de fuga de la reutilización y comportamiento de fallo abierto, exportaciones y DDL, herramientas de RGPD, panel (inicio de sesión,
  comprobación de Host, CSP, bloqueo), códigos de salida de la CLI, política de confianza cero.
* **Suite de conformidad** (`conformance/`): un almacén válido determinista y seis almacenes manipulados con sus
  veredictos esperados, más vectores de canonicalización y de bitsets. Las implementaciones en Python y en JavaScript deben
  producir resultados idénticos. Regenérela con `python scripts/make_conformance.py`; el diff debe quedar vacío.
* **Modo de paquete instalado**: `VRSI_TEST_INSTALLED=1 pytest` ejecuta las pruebas contra el wheel compilado en lugar de
  `src/` (lo usa `scripts/test-matrix.sh`), lo que detecta errores de empaquetado.

## 4. Comprobaciones de compilación y empaquetado (antes de una publicación)

```bash
python -m build                       # sdist + wheel
python -m twine check dist/*
python -m pip install dist/vrsi-*.whl && vrsi doctor
(cd npm && npm pack --dry-run)        # check the file list: no tests, no keys, no stores
```

## 5. Hardware para experimentos de investigación (no para las pruebas)

Las suites de pruebas no necesitan nada de esto. Para los experimentos de investigación construidos sobre vRSI, el proyecto
usa una máquina GB10 (128 GB de memoria unificada) y un equipo de escritorio con una RTX 5070 Ti de 16 GB. Los usuarios de
la biblioteca no necesitan ninguno de los dos: vRSI funciona en un portátil solo con CPU o en una placa ARM.
