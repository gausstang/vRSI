# Ficha de producto

[English](../spec-card.md) · [简体中文](../zh-CN/spec-card.md) · [日本語](../ja/spec-card.md) · [한국어](../ko/spec-card.md) · **Español** · [Deutsch](../de/spec-card.md) · [Français](../fr/spec-card.md)

**vRSI 0.1.0a7** (alfa, publicado el 2027-01-02) · ficha del 2027-01-02 · se actualiza con cada cambio
([engineering.md](engineering.md), R14) · qué cambió: [CHANGELOG](../../CHANGELOG.md)

«Medido» significa abajo: `python tools/audit/footprint.py` en una máquina en la nube (4 núcleos virtuales Intel Xeon 2.30 GHz,
16 GB, Ubuntu 24.04, Python 3.13.18, disco local). Otras máquinas dan otras cifras; ejecute el script en la suya.

## 1. Sistemas y procesadores

| | estado |
|---|---|
| Linux x86-64, CPython 3.8 a 3.14 | **probado**: toda la batería de pruebas el 2026-12-10 (3.13 con cada cambio) |
| CPython 3.15 (versión preliminar) | núcleo probado el 2026-12-10; el cifrado **no** (sus pruebas se omiten allí: `cryptography` no se carga en 3.15) |
| Linux ARM64, macOS (Apple silicon), Windows, Alpine (musl) | **probados**: todo el conjunto de pruebas en la ejecución de pruebas alojada del 2026-12-10 |
| Windows 11 (un PC) | instalado y `vrsi skill install` usado el 2026-12-09; batería de pruebas no ejecutada |
| ARM de 32 bits, RISC-V, otros procesadores, PyPy | **no probados**. `vrsi` no tiene código compilado, así que no se conoce nada que lo impida |
| Dispositivos de borde y robots | no probados; solo interfaces reservadas |

## 2. Configuración mínima

| | |
|---|---|
| Python | CPython 3.8 o posterior |
| Paquetes necesarios | ninguno (solo biblioteca estándar) |
| Opcional | `cryptography` (cifrado en reposo), `pyarrow` (exportación Parquet), `pyyaml` (lectura de un marcador de PenguinHarness), `vrsi-center` (nodo central), Node.js 18 (lector npm) |
| Procesador | no se indica mínimo; un núcleo basta para las cifras de la sección 5 |
| Memoria | unos 25 MiB para un proceso que registra (sección 4); el panel necesita más a medida que crece el almacén |
| Disco | 1.5 MB instalado, más el almacén (sección 6) |
| Red, GPU | no hacen falta |

## 3. Seguridad

| | |
|---|---|
| Red | `vrsi` no se conecta a ninguna otra máquina y no tiene telemetría; el panel escucha solo en `127.0.0.1` / `::1` |
| Panel | inicio de sesión obligatorio (contraseña guardada como hash scrypt con sal); muestra datos, no cambia ninguno; acceso inicial `admin` / `admin` **hasta que usted lo cambie** |
| Integridad | registro con cadena de hashes; `vrsi verify` encuentra toda edición, eliminación, inserción y reordenación de líneas del registro |
| Datos personales (RGPD) | sin contenido en bruto por defecto (hashes y seudónimos); comandos de borrado y de retención; nombres de máquina y de usuario guardados en un archivo local borrable, no en el registro |
| Cifrado en reposo | opcional, desactivado por defecto (AES-256-GCM o ChaCha20-Poly1305) |
| Modo estricto de confianza cero | opcional, desactivado por defecto |
| Registro (log) | un solo formato para todo el paquete: los comandos lo escriben en la salida de error estándar (hora UTC, nivel, logger, mensaje; `VRSI_LOG_FORMAT=json` para un objeto JSON por línea); sin cargas útiles, prompts, claves, contraseñas ni direcciones de clientes ([debugging.md](debugging.md), «El registro») |
| Volcados de fallos | opcional, desactivado por defecto; un archivo JSON local por cada error inesperado, solo para el propietario, sin nombre del equipo, nombre de usuario, rutas, registros del log ni secretos; se conservan los 20 más recientes; nunca se envían ([debugging.md](debugging.md), sección 8) |
| Nodo central (`vrsi-center`) | paquete aparte; TLS 1.3 con certificados fijados; recibe solo la tabla de métricas, nunca el registro en bruto |
| Auditoría | auditoría de seguridad del 2026-12-08: todos los hallazgos corregidos salvo dos, que siguen abiertos: el acceso por defecto (decisión del responsable del proyecto) y las acciones de compilación fijadas por etiqueta, no por hash |
| Límites conocidos | el origen de un paquete solo se puede comprobar con el manifiesto firmado de su publicación, que no va dentro del paquete (adjunto a la publicación en GitHub); fuera del modo estricto no se detecta una reescritura del almacén entero; el manifiesto `vrsi.json` queda fuera de la cadena de hashes |

Detalles: [security.md](security.md), [gdpr.md](gdpr.md), [verify-package.md](verify-package.md).

## 4. Memoria (medida)

Un candidato = un artefacto + una evaluación de 200 ítems de verdadero/falso + una decisión = 4 registros.

| | 1,000 candidatos | 10,000 | 100,000 |
|---|---|---|---|
| `import vrsi` | 17 MiB (el intérprete de Python solo: 11 MiB) | igual | igual |
| Proceso que registra, pico | 25 MiB | 68 MiB | 507 MiB |
| `vrsi verify`, pico | 23 MiB | 68 MiB | 200 MiB |
| Panel con el resumen cargado, pico | 62 MiB | 380 MiB | 3,572 MiB |

La memoria crece con la ejecución: unos 5 KB por candidato en el proceso que registra y unos 35 KB por candidato en el
panel, que mantiene todos los registros en memoria. Un panel para ejecuciones de más de unas decenas de miles de candidatos necesita una
máquina dimensionada para ello. Cada comprobación de inicio de sesión ocupa unos 32 MiB por un momento (scrypt); como máximo se ejecutan dos a la vez.

**Límite de esta versión alfa.** El panel mantiene todo el almacén en memoria y no carga los detalles bajo demanda: calcule
unos 35 KB por candidato, es decir, unos 3.5 GB con 100,000 candidatos. El registro y `vrsi verify` no se ven afectados.

## 5. Procesador (medido)

| | 1,000 candidatos | 10,000 | 100,000 |
|---|---|---|---|
| Registro, por candidato | 0.4 ms | 0.4 ms | 0.4 ms |
| `vrsi verify` | 0.2 s | 2 s | 20 s |
| Panel, primer resumen | 0.5 s | 4 s | 50 s |
| Panel inactivo durante 30 s | menos de 0.01 s | 0.02 s | 0.15 s |

El registro se ejecuta dentro del proceso del bucle, en un núcleo, sin hilo propio salvo que se pida
`background=True`. `import vrsi` tarda unos 30 ms.

## 6. Almacenamiento (medido)

| | |
|---|---|
| `vrsi` instalado | 1.51 MB, 120 archivos (wheel: 0.51 MB) |
| `vrsi-center` instalado | 0.07 MB, 23 archivos |
| Almacén | 2.2 KB por candidato según se define en la sección 4 (unos 0.55 KB por registro): 2.2 MB, 22 MB y 221 MB para los tres tamaños |
| Crecimiento | líneas JSON de solo anexado en segmentos de 64 MB; sin comprimir; no se borra nada salvo que usted ejecute los comandos de borrado o de retención |

## 7. No medido

Uso de memoria y de procesador de `vrsi-center`, del cifrado y de las exportaciones; cualquier máquina distinta de la
de arriba; cifras de Windows, macOS y ARM; bucles reales con llamadas a modelos (el bucle medido registra resultados
preparados).

## 8. Alcance: qué hace y qué no hace

| | estado en esta versión |
|---|---|
| Bucles con una evaluación acotada (un conjunto fijo de ítems, una puntuación) | **admitido**; el panel, la vista por ítem y las comparaciones están hechos para esto |
| Modelos llamados por una API; modelos de texto y de visión y lenguaje evaluados sobre ítems | **admitido**; vRSI no llama a ningún modelo y no necesita GPU, modelo local ni clave de API |
| Entrenamiento (ajuste fino completo, LoRA, QLoRA) y llamadas a herramientas | **admitido**, registrado en vivo o importado; una llamada a herramienta puede indicar si la pidió el modelo o la hizo un programa que escribió el modelo (programmatic tool calling), y qué ejecución de código fue |
| Optimización de kernels (corrección y latencia de cada versión del kernel por forma de prueba) | **admitido** mediante la plantilla `kernel-opt` ([guía](kernel-optimisation.md)); vRSI no compila, ejecuta ni cronometra kernels y no necesita ninguna biblioteca de GPU |
| Registros de experimentos de bucles autoresearch (`results.tsv` de karpathy/autoresearch, `.auto/log.jsonl` de pi-autoresearch) | **importados a posteriori** ([guía](adapters.md), sección 4): `results.tsv` ejecutado sobre el archivo de una sesión real (karpathy/autoresearch en el commit `228791fb`, opencode 2.6.7, 2026-12-22); `.auto/log.jsonl` experimental, aún no ejecutado sobre un registro escrito por pi-autoresearch; el registro no contiene código, así que los id de artefacto son hashes de id de commit o de números de ejecución |
| Una búsqueda de GEPA en curso | **registrada en vivo** mediante los `callbacks` de GEPA ([guía](adapters.md), sección 5); ejecutado con GEPA 0.1.4 sobre una tarea de juguete sin modelo de lenguaje, aún no con un modelo de lenguaje ni dentro de DSPy |
| Evaluaciones de un `scoreboard.yaml` de PenguinHarness | **importadas a posteriori, experimental** ([guía](adapters.md), sección 6): la puntuación de cada ejecución por caso, sin promedio guardado; probado con el marcador de ejemplo que trae `@penguinharness/rsi-workbench` 0.2.0, aún no ejecutado sobre un marcador escrito por una evaluación real; sin decisiones (el archivo no contiene ninguna) |
| Programas de un checkpoint de OpenEvolve (y de su traza de evolución) y de un `programs.sqlite` de ShinkaEvolve | **importados a posteriori** ([guía](adapters.md), sección 7): hashes del código, linaje, un número por programa y métrica, el mejor programa del framework; ejecutado con OpenEvolve 0.4.1 y ShinkaEvolve 0.0.8 sobre una tarea de juguete con un sustituto del modelo de lenguaje, aún no con un modelo de lenguaje real ni una tarea real. **También se sigue mientras la búsqueda se ejecuta** (`vrsi watch`, un proceso aparte que lee los mismos archivos y no cambia nada en la búsqueda): ejecutado junto a una búsqueda de OpenEvolve 0.4.1 en marcha con la tarea de juguete; ShinkaEvolve solo en pruebas |
| Archivos de validación por muestra de un entrenamiento de verl (`validation_data_dir`) | **importados a posteriori** ([guía](adapters.md), sección 8): cada muestra a lo largo de los pasos de entrenamiento, sin curvas; ejecutado sobre los archivos de un entrenamiento de verl 0.11.0.dev (commit `531dd74a`, 2026-12-22) en el que verl puntuó cada muestra con 0, y comprobado el emparejamiento de puntuación y muestra en los mismos archivos puntuados de nuevo con el propio evaluador de verl |
| Bucles abiertos (sin evaluación fija; guiados por la novedad o por un archivo) | se pueden registrar; el panel **no tiene vista** de novedad, cobertura del archivo ni diversidad de comportamiento |
| Robots, modelos corporeizados de visión, lenguaje y acción, dispositivos de borde | **solo interfaces reservadas**, nada implementado: no hay adaptador; no se registran trayectorias de acción, datos de sensores ni episodios en robots reales |
| Adaptador listo para llamadas de los SDK de OpenAI o Anthropic | no hay; una línea `rec.model_call(...)` después de cada llamada |
| Juzgar, decidir por el bucle, controlarlo | nunca, por diseño |

Primeros pasos: [guía rápida](quickstart.md).
