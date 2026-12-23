# Instalación de vRSI

[English](../installation.md) · [简体中文](../zh-CN/installation.md) · [日本語](../ja/installation.md) · [한국어](../ko/installation.md) · **Español** · [Deutsch](../de/installation.md) · [Français](../fr/installation.md)

vRSI **no tiene dependencias obligatorias**. El núcleo funciona solo con la biblioteca estándar de Python, así que se
instala igual en un portátil, un ejecutor de CI, un servidor aislado de la red o una placa ARM de borde.

## 1. Requisitos

| | mínimo | notas |
|---|---|---|
| Python | **3.8** | probado de 3.8 a 3.14; núcleo probado en 3.15 (preliminar). Véase «Por qué 3.8» más abajo. |
| módulo `sqlite3` | opcional | solo para `vrsi export --format sqlite`. Algunas compilaciones mínimas de Python lo omiten. |
| SO | Linux, macOS, Windows | el bloqueo de archivos usa `fcntl` (POSIX) o `msvcrt` (Windows). |
| CPU | cualquiera | Python puro, sin código compilado. Probado en x86-64 y ARM64 (aarch64); ARM de 32 bits, RISC-V y PyPy **no están probados** (véase la [ficha de producto](spec-card.md)). |
| Node.js | 18 | solo para el paquete npm opcional. |

Extras opcionales:

| extra | instala | le aporta | nota de plataforma |
|---|---|---|---|
| `vrsi[crypto]` | `cryptography>=49` (`>=47` en Python 3.8) | cifrado en reposo (AES-256-GCM / ChaCha20-Poly1305, Argon2id o scrypt) | wheels para x86-64 y aarch64 en Linux (glibc y musl), macOS y Windows |
| `vrsi[parquet]` | `pyarrow>=14.0.1` | exportación Parquet con particiones Hive para Spark/Hive/Trino | las versiones recientes de pyarrow necesitan Python ≥ 3.10 (pyarrow 26 necesita ≥ 3.11); existen wheels para aarch64 |
| `vrsi[yaml]` | `pyyaml>=6.0.1` | lectura de un `scoreboard.yaml` de PenguinHarness (`vrsi import-penguin`) | alternativa en Python puro donde no hay wheel |
| `vrsi[all]` | los tres | | |

El nodo central y el comando con el que un subnodo envía sus métricas son un paquete aparte, `vrsi-center`
(`python -m pip install vrsi-center`, [Nodo central](center.md)). Sin él, `vrsi` no tiene código que se conecte a otra
máquina.

### Por qué 3.8 y no «cualquier Python 3»

Python 3.0 a 3.7 han llegado al final de su vida útil (3.7 desde junio de 2023); las versiones actuales de `pip`,
`setuptools`, `hatchling` y las herramientas de subida a PyPI ya no funcionan en ellos, y la CI alojada en GitHub ya no
los ofrece. Un paquete que afirmara ser compatible con 3.0 no se podría compilar, instalar con un pip moderno ni probar
allí, así que la afirmación sería falsa. 3.8 es la versión más antigua que podemos instalar y probar de principio a fin, y
el código evita toda sintaxis más reciente para que siga siendo así. `requires-python = ">=3.8"` hace que pip, en un
intérprete más antiguo, rechace la instalación limpiamente en lugar de fallar al importar.

## 2. Desde PyPI (cuando se publique)

> vRSI está publicado en PyPI y npm como versión alfa. pip solo instala una versión preliminar si se le pide: añada `--pre`
> a los comandos de abajo o indique la versión (`vrsi==0.1.0a6`).

```bash
python -m pip install vrsi              # core
python -m pip install "vrsi[crypto]"    # + encryption
python -m pip install "vrsi[parquet]"   # + Parquet
python -m pip install "vrsi[yaml]"      # + reading YAML files
vrsi doctor                             # check the environment
```

Instalaciones aisladas de la CLI:

```bash
pipx install vrsi
uv tool install vrsi
```

En un proyecto gestionado con uv o Poetry: `uv add vrsi` / `poetry add vrsi`.
Conda: todavía no hay paquete en conda-forge; dentro de un entorno conda use `python -m pip install vrsi` (no hay código
compilado, así que es seguro).

## 3. Desde el repositorio Git

El repositorio es público, así que no hace falta cuenta ni credencial de GitHub.

```bash
python -m pip install "git+https://github.com/gausstang/vRSI.git"
python -m pip install "vrsi[crypto] @ git+https://github.com/gausstang/vRSI.git@main"
```

Instalación editable para desarrollo:

```bash
git clone git@github.com:gausstang/vRSI.git && cd vRSI
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m pytest
```

## 4. Instalación sin conexión / aislada de la red

Compile una vez en una máquina conectada, copie los archivos e instale sin índice:

```bash
# connected machine
python -m pip install build
python -m build                      # -> dist/vrsi-0.1.0a6-py3-none-any.whl and dist/vrsi-0.1.0a6.tar.gz
# optional extras for the TARGET platform, e.g. an aarch64 board with Python 3.12:
python -m pip download "cryptography>=49" -d wheelhouse \
    --only-binary=:all: --platform manylinux_2_28_aarch64 --python-version 3.12
# target machine
python -m pip install --no-index --find-links ./dist --find-links ./wheelhouse "vrsi[crypto]"
```

El wheel del núcleo es `py3-none-any`: un único archivo para todos los SO, CPU y Python ≥ 3.8.

## 5. Dispositivos ARM de borde

El núcleo no necesita nada más que Python y no tiene código compilado. Linux ARM64 se prueba en la ejecución de pruebas alojada; las placas de abajo **no** se probaron ellas mismas (véase la [ficha de producto](spec-card.md)). Notas sobre las placas a las que nos dirigimos:

| dispositivo | SO habitual | Python | notas |
|---|---|---|---|
| NVIDIA Jetson AGX Thor | JetPack 7 (Ubuntu 24.04, aarch64) | 3.12 | wheels disponibles para el núcleo, crypto y parquet |
| NVIDIA Jetson Orin | JetPack 6 (Ubuntu 22.04) | 3.10 | igual que arriba |
| NVIDIA DGX Spark / GB10 | DGX OS (Ubuntu 24.04, aarch64) | 3.12 | igual que arriba |
| placas Rockchip RK3588 | Debian 12 / Ubuntu 22.04 del fabricante, aarch64 | 3.11 / 3.10 | igual que arriba; en entornos de usuario de 32 bits use solo el núcleo |
| Raspberry Pi 4/5 | Raspberry Pi OS de 64 bits (Debian 12) | 3.11 | igual que arriba |
| imágenes Alpine / musl | | | `cryptography` y `pyarrow` publican wheels musllinux |

Recomendaciones para el uso en el borde:

* Escriba el almacén en la memoria flash local, no en un recurso compartido de red. El valor predeterminado
  `fsync="segment"` vuelca cada registro al SO y hace fsync al rotar y al cerrar; en placas que pierden la alimentación de
  golpe use `Recorder(..., fsync="always")`. Una última línea truncada se repara y se anota (`seg.torn`) en la siguiente
  apertura.
* En almacenamiento muy lento use `Recorder(..., background=True)` para que el registro nunca bloquee el bucle, y
  `on_full="drop"` si prefiere perder registros antes que detenerse (los descartes se cuentan).
* Ejecute el panel en el dispositivo y acceda a él por un túnel SSH (`ssh -L 8765:127.0.0.1:8765 board`), nunca
  enlazándolo a una interfaz pública (vRSI lo rechaza de todos modos).
* Use `vrsi export --incremental` y copie los archivos con sus propias herramientas; vRSI no envía nada por la red,
  salvo la tabla de métricas de `vrsi-center uplink` cuando usted lo inicia ([Nodo central](center.md)).

## 6. Paquete de Node.js / npm

El paquete npm `@vrsi/vrsi` es un pequeño complemento en JavaScript sin dependencias. **No instala Python** y **no tiene scripts
de instalación**.

```bash
npm install @vrsi/vrsi            # library: JCS, store reader, chain verifier, bitsets
npm install -g @vrsi/vrsi         # CLI
```

* `vrsi verify|cat|info` se ejecutan de forma nativa en Node (almacenes sin cifrar; los almacenes cifrados se verifican a
  nivel de texto cifrado).
* Cualquier otro comando se reenvía a `python -m vrsi`. Defina `VRSI_PYTHON=/path/to/python` si el `python3`/`python` de
  `PATH` no es el que tiene vRSI instalado.
* Requiere Node.js 18 o posterior. Ambos paquetes leen los mismos archivos y superan la misma suite de conformidad.

## 7. Verificar la instalación

```bash
vrsi --version
vrsi doctor             # Python, platform, optional modules, Argon2id support
vrsi demo /tmp/vrsi-demo && vrsi verify /tmp/vrsi-demo
python -c "import vrsi; print(vrsi.__version__)"
```

`vrsi doctor` muestra `cryptography: BROKEN` cuando el paquete está instalado pero sus enlaces compilados no se cargan
(visto en versiones preliminares de Python); en ese caso el cifrado se desactiva y todo lo demás sigue funcionando.

## 8. Desinstalar

```bash
python -m pip uninstall vrsi
```

Los almacenes son directorios normales; bórrelos usted mismo. Recuerde que la clave de anclaje de confianza cero está
fuera del almacén, en `~/.config/vrsi/anchor.key` (o `VRSI_ANCHOR_KEY`).
