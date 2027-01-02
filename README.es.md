# vRSI — Automejora recursiva visible y verificable

**Un flujo de datos local, sin dependencias, a prueba de manipulaciones y visual para bucles de IA que se mejoran a sí mismos.**

[English](README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · **Español** · [Deutsch](README.de.md) · [Français](README.fr.md)

[Guía rápida](docs/es/quickstart.md) · [Instalación](docs/es/installation.md) · [Formato de datos](docs/es/data-format.md) · [Entrenamiento y herramientas](docs/es/adapters.md) ·
[SDK de adaptadores](docs/es/adapter-sdk.md) ·
[Asistentes de programación](docs/es/coding-tools.md) ·
[Plantillas](docs/es/templates.md) · [Optimización de kernels](docs/es/kernel-optimisation.md) ·
[Nodo central](docs/es/center.md) ·
[Depuración](docs/es/debugging.md) · [Seguridad y confianza cero](docs/es/security.md) · [RGPD](docs/es/gdpr.md) ·
[Entorno de pruebas](docs/es/test-environment.md) ·
[Verificar un paquete](docs/es/verify-package.md) · [Ingeniería](docs/es/engineering.md) ·
[Ficha de producto](docs/es/spec-card.md) · [Preguntas frecuentes](docs/es/faq.md)

> Estado: **0.1.0a7 (alfa)**. El formato de datos `vrsi/0.1` es un borrador; las versiones menores solo añaden campos opcionales.

**Contenido:** [Descripción](#descripción) · [Qué puede hacer vRSI y qué no](#qué-puede-hacer-vrsi-y-qué-no) ·
[Requisitos](#requisitos) · [Instalación](#instalación) · [Instrucciones de uso](#instrucciones-de-uso) ·
[Información del código](#información-del-código) · [Información sobre los datos](#información-sobre-los-datos) ·
[Metodología](#metodología) · [Niveles de evidencia](#niveles-de-evidencia) · [CLI](#cli) · [Desarrollo](#desarrollo) ·
[Cita](#cita) · [Licencia y contribución](#licencia-y-contribución)

## Descripción

Un bucle de automejora recursiva (RSI) propone un candidato (un prompt, una memoria, una habilidad, una configuración, un
adaptador...), lo evalúa elemento por elemento y lo acepta o lo rechaza. vRSI registra ese bucle como un registro de solo
anexado encadenado por hashes y responde a dos preguntas en las que todo bucle acaba equivocándose tarde o temprano:

1. **¿Qué ocurrió exactamente?** Cada evaluación se conserva ítem por ítem, de modo que cada decisión se muestra con los hechos
   que la respaldan: puntuaciones en todas las particiones lado a lado, ítems ganados y perdidos, valores p. vRSI registra y
   comunica estos hechos fielmente; no juzga si el modelo mejoró. Los niveles de evidencia E0 a E4 son una interpretación
   opcional, claramente señalada, y están desactivados por defecto.
2. **¿Puede el bucle reutilizar su propio historial sin engañarse?** Un modo de reutilización opcional atiende consultas
   solo de extracción y ligadas a una instantánea (caché de evaluaciones, selección de padres que tiene en cuenta la
   incertidumbre, elementos arreglados/rotos, guardia de regresión) bajo reglas de fuga específicas de cada partición; el
   holdout solo está disponible a través de una puerta de aprobado/suspenso con presupuesto.

## Qué puede hacer vRSI y qué no

Válido para 0.1.0a7. La misma tabla está en la [ficha del producto](docs/es/spec-card.md), sección 8.

**Puede, hoy**

* Registrar un bucle de automejora de cualquier duración como un registro verificable: candidatos con su linaje,
  evaluaciones ítem por ítem, decisiones, llamadas a modelos (solo recuentos de tokens), entrenamientos y llamadas a
  herramientas. El formato no fija un número de rondas ni un punto final.
* Trabajar con cualquier modelo que llame por una API (OpenAI, Anthropic, un servidor local, cualquier otro). vRSI
  nunca llama a un modelo y no necesita GPU, modelo local ni clave de API: su bucle hace las llamadas y entrega los
  resultados.
* Mostrar el bucle: un panel local y un informe HTML sin conexión con puntuaciones en cada partición, el mismo ítem a
  lo largo de las evaluaciones (primero mal, después bien), una máquina de estados de la ejecución y cada número
  rastreable hasta sus líneas del registro.
* Registrar por igual modelos de texto y de visión y lenguaje, cuando se evalúan sobre un conjunto de ítems y el bucle
  cambia después un prompt, una memoria, una skill, una configuración o los pesos.
* Registrar entrenamientos (ajuste fino completo, LoRA, QLoRA) e importar directorios de entrenamiento terminados,
  registros de números por paso y resultados de lm-evaluation-harness ([guía](docs/es/adapters.md)).
* Registrar una búsqueda de GEPA en curso mediante sus callbacks e importar el registro de experimentos de un bucle
  autoresearch ([guía](docs/es/adapters.md), secciones 4 y 5).
* Registrar la optimización de kernels: cada versión del kernel con su corrección y su latencia por forma de prueba,
  mediante la plantilla `kernel-opt` ([guía](docs/es/kernel-optimisation.md)). vRSI no compila, ejecuta ni cronometra kernels.
* Comprobar un almacén (`vrsi verify`), exportarlo (JSON Lines, CSV, SQLite, Parquet, Grafana) y enviar solo métricas
  a un nodo central con el paquete aparte `vrsi-center`.

**Encaja mejor**

En bucles con una evaluación acotada: un conjunto fijo de ítems y una puntuación. El panel, la vista por ítem y las
comparaciones están construidos en torno a "evaluar sobre un conjunto fijo de ítems".

**No puede, hoy**

| | estado |
|---|---|
| Robots, modelos corporeizados de visión, lenguaje y acción, dispositivos de borde | **Solo interfaces reservadas, nada implementado.** Un modelo así puede anotarse con el tipo `other` y sus propios campos `x` con espacio de nombres, pero no hay adaptador para él, y no se registran trayectorias de acción, datos de sensores ni episodios en robots reales |
| Bucles abiertos (sin evaluación fija; guiados por la novedad o por un archivo) | El proceso se puede registrar, pero el panel **no tiene vista** de novedad, cobertura del archivo ni diversidad de comportamiento |
| Adaptador listo para llamadas de los SDK de OpenAI o Anthropic | Ninguno: usted añade una línea, `rec.model_call(...)`, después de cada llamada |
| Ejecuciones muy grandes en el panel | El panel mantiene todo el almacén en memoria, unos 35 KB por candidato (unos 3.5 GB con 100,000 candidatos). El registro y `vrsi verify` no se ven afectados |
| Juzgar, decidir, controlar | Nunca. vRSI no juzga si el modelo mejoró, no acepta ni rechaza por su bucle, y el panel no tiene botones de control. Es así por diseño y así seguirá |
| Servicio alojado, telemetría | Ninguno. vRSI no es un servicio alojado, ni un framework de agentes, ni un optimizador |

vRSI no es asesoramiento jurídico: usted sigue siendo el responsable de sus datos.

## Principios

* **Local por defecto.** Sin telemetría ni comprobaciones de actualización. El panel del almacén se enlaza solo a
  `127.0.0.1` / `::1`. No se envía nada a ningún sitio a menos que usted inicie `vrsi-center uplink`, que envía solo números
  al nodo central que usted indica.
* **No intrusivo.** El modo de observación (predeterminado) nunca devuelve nada al bucle; el envoltorio del evaluador
  devuelve exactamente lo que devolvió su evaluador; los fallos de registro pueden hacerse no fatales.
* **Minimización de datos por defecto.** El texto en bruto nunca se registra. Los identificadores de elementos son
  seudónimos HMAC por defecto. Almacén de cargas útiles opcional con claves por interesado y borrado criptográfico para la
  supresión. Un registro del art. 30 del RGPD generado automáticamente.
* **Verificable.** Líneas JSON canónicas según RFC 8785, cadena SHA-256 a través de los segmentos, puntos de control, un
  JSON Schema y una suite de conformidad que las implementaciones en Python y en JavaScript superan byte a byte.
* **Portable.** Biblioteca estándar de Python pura, Python 3.8 a 3.15 (CPython; PyPy debería funcionar, pero aún no se ha probado), x86-64 y ARM64 (Raspberry Pi, RK3588,
  Jetson), Linux, macOS y Windows. Extras opcionales: `crypto` (cifrado), `parquet` (exportación para Spark/Hive).
* **Confianza cero, cuando la quiera.** Un modo estricto (desactivado por defecto, para que depurar siga siendo fácil)
  vuelve a verificar en cada lectura, ancla el historial con una clave guardada fuera del almacén, impone el mínimo
  privilegio y falla de forma cerrada.

## Requisitos

| | |
|---|---|
| Python | CPython 3.8 a 3.15. PyPy debería funcionar, pero no está probado |
| Paquetes de Python obligatorios | **ninguno**: el núcleo usa solo la biblioteca estándar |
| Paquetes de Python opcionales | `cryptography>=49` (`>=47` en Python 3.8) para el cifrado en reposo, extra `crypto`; `pyarrow>=14.0.1` para la exportación Parquet, extra `parquet`; `pyyaml>=6.0.1` para leer un marcador de PenguinHarness, extra `yaml`; el paquete aparte `vrsi-center` para el nodo central |
| Node.js (opcional) | 18 o posterior, solo para el paquete npm `@vrsi/vrsi` (un segundo verificador independiente); no tiene dependencias |
| Sistema operativo | Linux, macOS, Windows; x86-64 y ARM64 |
| Hardware | sin GPU, sin red, sin modelo y sin clave de API; un núcleo de CPU y unos 25 MiB de memoria para un proceso que registra; 1.4 MB en disco más el almacén (cifras medidas: [ficha del producto](docs/es/spec-card.md)) |
| Desarrollo | `pip install -e ".[dev]"` añade pytest, pytest-cov, ruff, mypy, build, twine, bandit y pip-audit |

## Instalación

```bash
pip install --pre vrsi                    # core: no dependencies (--pre because the version is an alpha)
uv pip install --prerelease=allow vrsi    # the same with uv
pip install --pre "vrsi[crypto]"          # + optional at-rest encryption (cryptography)
pip install --pre "vrsi[parquet]"         # + Parquet export (pyarrow)
pip install --pre "vrsi[yaml]"            # + reading YAML files such as a PenguinHarness scoreboard (PyYAML)
npm install @vrsi/vrsi                    # Node.js verifier + CLI front-end (forwards to Python)
```

Primeros pasos en cinco minutos: [docs/es/quickstart.md](docs/es/quickstart.md).
Detalles, instalaciones sin conexión y dispositivos de borde: [docs/es/installation.md](docs/es/installation.md).

## Instrucciones de uso

Un recorrido más largo, incluido el caso de varios procesos que escriben en un mismo almacén, está en [docs/es/quickstart.md](docs/es/quickstart.md).

### 1. Pruébelo sin GPU, sin modelo y sin clave de API

```bash
vrsi demo ./demo-store          # a simulated RSI run (synthetic data, labelled simulated=true)
vrsi verify ./demo-store        # check chain, schema, sequence, checkpoints
vrsi serve ./demo-store         # local read-only dashboard; open the printed URL and log in (new: admin / admin)
vrsi report ./demo-store --out report.html   # self-contained offline HTML report
vrsi report ./demo-store --aggregate-only --out overview.html   # cross-run counts only, no hashes
# dashboard, report and command line speak en, zh-CN, ja, ko, es, de, fr: switch in the page, or set --lang / VRSI_LANG
```

El panel, el informe y la salida de la línea de comandos están disponibles en en, zh-CN, ja, ko, es, de y fr: cambie el
idioma en la página, o use `--lang` o la variable de entorno `VRSI_LANG`.

### 2. Úselo en su bucle

```python
import vrsi

with vrsi.Recorder("./vrsi-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                 # ids are pseudonymised (HMAC) by default
    parent = rec.artifact(prompt_v1, kind="prompt")       # only the SHA-256 is stored, never the text
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)   # list[bool] -> bitset; ints -> counts; floats -> scores

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)
    rec.model_call("openai", "gpt-x", response=api_response)  # token usage only, never messages

    dev_facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # per split: n, scores, gained, lost, p, ci
    accept = dev_facts["effect"] > 0 and dev_facts["p"] < 0.05           # the loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

### 3. Envuelva un evaluador existente sin cambiar su comportamiento

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

### 4. Modo de reutilización (se activa expresamente, por función)

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

### 5. Cargar los datos registrados

Un almacén es un directorio de archivos JSON Lines sencillos (`log/NNNNNN.jsonl`, un registro por línea) y se puede leer
con cualquier lector de JSON. Para leerlo con comprobaciones o pasarlo a otras herramientas:

```bash
vrsi verify ./vrsi-store --json                        # integrity check first (exit code 1 on failure)
vrsi cat ./vrsi-store --type eval                      # the records of one type
vrsi export ./vrsi-store --format csv --out ./export   # also jsonl, sqlite, parquet, grafana; with SQL table definitions
vrsi metrics ./vrsi-store --out metrics.csv            # numbers only, one table
```

```python
import csv, glob                                       # any tool that reads CSV works the same way
for path in sorted(glob.glob("export/eval-*.csv")):    # one file per record type and range of sequence numbers
    with open(path, newline="", encoding="utf-8-sig") as f:
        evals = list(csv.DictReader(f))
```

Los campos de cada tipo de registro se especifican en [docs/es/data-format.md](docs/es/data-format.md) y en el JSON Schema
[schema/vrsi-0.1.schema.json](schema/vrsi-0.1.schema.json).

### 6. Importar lo que un framework ya escribió

Los directorios de entrenamientos terminados, las muestras de lm-evaluation-harness, los registros de autoresearch, los
marcadores de PenguinHarness, los checkpoints de OpenEvolve, las bases de datos de ShinkaEvolve y los archivos de
validación de verl se leen con las órdenes `vrsi import-*` de la tabla [CLI](#cli) ([guía](docs/es/adapters.md)).

## Niveles de evidencia

Los niveles de evidencia son **la interpretación de vRSI** de los hechos registrados, no forman parte de ellos y están
**desactivados por defecto**: el registro, el panel y el informe contienen entonces solo hechos (veredictos, puntuaciones por
partición, ítems ganados y perdidos, valores p). Se activan con `Recorder(..., interpret=True)` (guarda el nivel con cada
decisión), el interruptor «Mostrar la interpretación de vRSI» del panel, `vrsi serve --interpretation` /
`vrsi report --interpretation` o `vrsi evidence`. Allí donde se muestra un nivel, se señala como interpretación de vRSI.

| nivel | significado |
|---|---|
| E0 | el candidato tiene una evaluación (solo estimación puntual) |
| E1 | ganancia pareada positiva en una partición que no es holdout; decide la partición con más ítems, de modo que una ganancia en un minilote que un conjunto mayor contradice se queda en E0 |
| E2 | la ganancia en dev es significativa: prueba exacta de signos (binaria) o t pareada (continua), p < α e IC por encima de 0 (p ajustado cuando se declara una familia de candidatos). Para una métrica declarada `exact` basta una ganancia positiva |
| E3 | ≥ 2 réplicas en dev con semillas distintas, cada una positiva, resultado combinado significativo |
| E4 | significativa en el holdout, dentro del presupuesto de holdout declarado |

Cada resultado de evidencia enumera **por qué no se alcanza el nivel siguiente**, de modo que el panel puede decirle
exactamente qué ejecutar a continuación.

## CLI

| comando | finalidad |
|---|---|
| `vrsi init STORE [--encrypt]` | crear un almacén |
| `vrsi verify STORE [--json]` | verificar cadena, forma canónica, esquema, secuencia, segmentos y puntos de control (código de salida 1 si falla) |
| `vrsi cat STORE [--type T] [--since N] [--until N]` | imprimir registros |
| `vrsi items STORE --metric M` | el mismo ítem a lo largo de las evaluaciones: su resultado registrado en cada una, en el orden del registro |
| `vrsi compare STORE --cand H --base H --metric M` | hechos registrados de un candidato frente a una base, con todas las particiones lado a lado |
| `vrsi evidence STORE --cand H --base H --metric M` | los mismos hechos más la interpretación de vRSI (nivel de evidencia) |
| `vrsi export STORE --format jsonl\|csv\|sqlite\|parquet\|grafana --out DIR [--incremental]` | archivos para MySQL, Postgres, Hive/Spark, Grafana |
| `vrsi serve STORE` / `vrsi report STORE` | panel local / informe HTML sin conexión |
| `vrsi import-adapter STORE DIR --run R [--quant-bits 4]` | importa un directorio de adaptador PEFT (LoRA, QLoRA): ajustes, curva de pérdida, hash del archivo de pesos |
| `vrsi import-train STORE DIR --run R [--base-model NAME]` | importa el directorio de salida de un ajuste fino completo: curva de pérdida, hash del archivo de pesos |
| `vrsi import-scalars STORE FILE --run R [--step COLUMN] [--train ID]` | importa un registro de entrenamiento con números por paso desde un archivo JSONL o CSV |
| `vrsi import-lm-eval STORE FILE --run R --artifact ID --split SPLIT` | importa resultados por documento desde un archivo de muestras de lm-evaluation-harness |
| `vrsi import-autoresearch STORE FILE --run R [--descriptions]` | importar el registro de experimentos de un bucle autoresearch (`results.tsv` o `.auto/log.jsonl`): experimentos, mediciones, conservar o descartar ([guía](docs/es/adapters.md)) |
| `vrsi import-penguin STORE scoreboard.yaml --run R` | importar las evaluaciones de un marcador de PenguinHarness: la puntuación de cada ejecución por caso, sin promedio almacenado; necesita `vrsi[yaml]` ([guía](docs/es/adapters.md)) |
| `vrsi import-openevolve STORE CHECKPOINT --run R [--trace FILE]` | importar los programas de un checkpoint de OpenEvolve: hashes del código, linaje, una puntuación por programa; la traza añade los programas que el checkpoint perdió ([guía](docs/es/adapters.md)) |
| `vrsi import-shinka STORE programs.sqlite --run R` | importar los programas de una base de datos de ShinkaEvolve: hashes del código, linaje, puntuación y corrección por programa ([guía](docs/es/adapters.md)) |
| `vrsi watch STORE openevolve\|shinka PATH --run R` | seguir los archivos de una búsqueda de OpenEvolve o ShinkaEvolve en marcha desde un proceso aparte y registrar lo nuevo; la búsqueda no se modifica ([guía](docs/es/adapters.md)) |
| `vrsi import-verl STORE DIR --run R` | importar los archivos de validación por muestra de un entrenamiento de verl (`<step>.jsonl`): cada muestra a lo largo de los pasos de entrenamiento ([guía](docs/es/adapters.md)) |
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | inicia un adaptador nuevo: una clase de adaptador y su prueba de contrato ([guía](docs/es/adapter-sdk.md)) |
| `vrsi adapter list` | lista los adaptadores registrados por los paquetes instalados |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | lista, muestra, copia, importa, exporta y usa plantillas: un archivo CSV por tipo de bucle RSI ([guía](docs/es/templates.md)) |
| `vrsi skill list\|install\|plugin\|navigator` | escribir `navigator.md`, el único archivo que explica a cualquier asistente de programación cómo usar vRSI, o colocar las skills de vRSI para asistentes de programación (registrar un bucle, escribir un adaptador) donde Codex, Claude Code, WorkBuddy, opencode, VS Code, Trae, Antigravity o Gemini CLI las leen, o escribirlas como plugin ([guía](docs/es/coding-tools.md)) |
| `vrsi metrics STORE [--out FILE]` | las métricas del almacén como una tabla CSV: solo números, nada del contenido de un registro |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | nodo central para muchos subnodos, el emisor en un subnodo y una clave con certificado para el enlace entre ambos ([guía](docs/es/center.md)) |
| `vrsi hook claude-code STORE --settings` | registra las llamadas a herramientas de Claude Code mediante sus hooks ([guía](docs/es/adapters.md)) |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | herramientas de RGPD |
| `vrsi zerotrust status\|harden [STORE]` | estado y refuerzo de confianza cero |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | esquema, DDL de SQL, comprobación del entorno, ejecución simulada |
| `vrsi crash-report list` / `show` / `delete` | leer y borrar volcados de fallos locales (desactivados por defecto; actívelos con `VRSI_CRASH_DUMP=1`, no se envía nada) |

`python -m vrsi ...` funciona en todos los sitios donde funciona `vrsi`. Opciones globales: `--zero-trust`, `--require-encryption`, `--crash-dump`.

## Información del código

vRSI está escrito en Python (solo la biblioteca estándar), con un segundo verificador en JavaScript. Estructura del código fuente:

| ruta | contenido |
|---|---|
| `src/vrsi/core/` | el registrador (`recorder.py`), el almacén de solo anexado encadenado por hashes (`store.py`), JSON canónico según RFC 8785 (`canonical.py`), hashes, seudónimos e identificadores UUIDv7 (`ids.py`), conjuntos de bits de ítems (`bitset.py`), estadística pareada (`stats.py`), hechos registrados por partición (`facts.py`), comprobaciones de esquema (`schema.py`), herramientas RGPD (`gdpr.py`), almacén opcional de contenido (`payload.py`) |
| `src/vrsi/cli/` | la línea de órdenes `vrsi` |
| `src/vrsi/dashboard/` | el servidor local del panel, el diagrama del proceso y su máquina de estados, el informe sin conexión; archivos web en `static/` |
| `src/vrsi/adapters/`, `src/vrsi/hooks/`, `src/vrsi/sdk/` | importadores y adaptadores en vivo para herramientas de entrenamiento y frameworks de RSI, el hook de Claude Code, el SDK de adaptadores y su prueba de contrato |
| `src/vrsi/exporters/`, `src/vrsi/metrics/` | exportación a JSON Lines, CSV, SQLite, Parquet y Grafana; la tabla de métricas |
| `src/vrsi/interpret/`, `src/vrsi/reuse/` | niveles de evidencia opcionales y el modo de reutilización que se activa expresamente, ambos fuera del núcleo |
| `src/vrsi/security/` | inicio de sesión, modo de confianza cero, cifrado opcional |
| `src/vrsi/templates/`, `src/vrsi/icons/`, `src/vrsi/skill/`, `src/vrsi/locale/` | plantillas por tipo de bucle RSI (un archivo CSV cada una), iconos, skills para asistentes de programación, mensajes en 7 idiomas |
| `packages/vrsi-center/` | paquete aparte: nodo central, envío de métricas, certificados para el enlace TLS 1.3 |
| `npm/` | paquete Node.js `@vrsi/vrsi`: lector y verificador, interfaz de línea de órdenes |
| `schema/`, `conformance/` | JSON Schema del formato; batería de conformidad que ambas implementaciones deben superar |
| `examples/` | bucles ejecutables: `live_selftrain` (CPU), `live_llm` (un servidor de modelos local), `kernel_opt` |
| `tests/` | batería de pytest; `tests/adapters/data/` contiene archivos de herramientas reales usados como datos de prueba |
| `tools/` | auditoría de cambios, auditoría de robustez y de consumo, manifiesto y firma de la versión, comprobación de paquetes, reproducción del artículo 1.0 |
| `audit/` | un registro de cambio revisado por cada cambio, y la línea base de todos los archivos auditados |

## Información sobre los datos

vRSI es software, no un conjunto de datos. No incluye datos de entrenamiento ni de evaluación y no recoge ninguno. Los
datos que maneja son el registro que su propio bucle escribe en un almacén local. El repositorio contiene estos archivos
de datos:

| datos | dónde | qué son |
|---|---|---|
| Ejecución simulada | creada por `vrsi demo STORE` | una ejecución RSI sintética (264 registros), cada registro marcado `simulated=true`; solo para probar vRSI |
| Batería de conformidad | `conformance/` | un almacén válido (31 registros en 2 segmentos, su cabeza de cadena final y sus tipos de registro en `valid/basic.expected.json`), seis almacenes cuya verificación debe fallar (campo editado, línea borrada, líneas intercambiadas, línea no canónica, final cortado, checkpoint truncado) y vectores de prueba de canonicalización y de conjuntos de bits; generados por `scripts/make_conformance.py` |
| Datos de prueba de herramientas reales | `tests/adapters/data/` | archivos escritos por herramientas reales (transformers, lm-evaluation-harness, autoresearch, verl, OpenEvolve, ShinkaEvolve, PenguinHarness) o construidos a mano con su forma; el origen, la versión y la licencia de cada archivo están en su [README](tests/adapters/data/README.md) |

Lo que un almacén guarda de su ejecución: hashes SHA-256 de los candidatos (nunca su texto), identificadores de ítems
como seudónimos HMAC (por defecto), el resultado por ítem de cada evaluación, las decisiones, los recuentos de tokens de
las llamadas a modelos, las cifras de los entrenamientos y los metadatos de las llamadas a herramientas. El texto en
bruto nunca se escribe en el registro. El nombre del equipo, el nombre de usuario y los directorios van a un archivo de
contexto local que se puede borrar, fuera del registro. Formato: [docs/es/data-format.md](docs/es/data-format.md);
protección de datos: [docs/es/gdpr.md](docs/es/gdpr.md).

Los resultados de las pruebas presentadas en el artículo de vRSI están archivados aparte en Zenodo:
[doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## Metodología

vRSI registra e informa; no decide. Lo que ocurre con los datos, en orden:

1. **Registro.** El bucle llama al `Recorder` (o lo llama un adaptador). Un candidato se guarda como el SHA-256 de su
   contenido, con sus padres y la operación que lo produjo. Una evaluación se guarda ítem por ítem, alineada con un
   índice de ítems declarado: los booleanos como conjunto de bits, los enteros como recuentos, los decimales como
   puntuaciones. Los identificadores de ítems se sustituyen por seudónimos HMAC con una clave guardada en el directorio
   `keys/` del almacén.
2. **Codificación.** Cada registro es una línea de JSON canónico (RFC 8785, números como en RFC 7493) con un
   identificador UUIDv7, un número de secuencia y `prev`, el SHA-256 de la línea anterior. Las líneas se añaden a
   archivos de segmento, y cada segmento se cierra con un registro de checkpoint. La escritura está bloqueada a un solo
   escritor por almacén.
3. **Verificación.** `vrsi verify` lee cada línea y comprueba, en orden: JSON válido, bytes canónicos, que `prev` sea
   el hash de la línea anterior, números de secuencia, esquema, estructura de segmentos y checkpoints. Se informa de
   cualquier línea editada, borrada, insertada o reordenada, y de un final cortado. Los verificadores de Python y de
   JavaScript están escritos por separado y ambos superan la batería de conformidad byte a byte.
4. **Hechos.** Para un candidato y su base sobre los mismos ítems, vRSI empareja los resultados ítem por ítem e informa,
   por partición: el número de ítems, ambas puntuaciones, los ítems ganados y perdidos, la diferencia media con su
   intervalo del 95 % y un valor p unilateral: la prueba exacta de signos (McNemar) sobre los pares discordantes para
   métricas binarias, la prueba t pareada para las continuas. Cuando el bucle declara una familia de candidatos, se
   muestra también el p ajustado por Benjamini-Hochberg. Las estadísticas se guardan en forma combinable (recuentos y
   sumas), de modo que se pueden combinar los resultados de varias ejecuciones.
5. **Presentación y exportación.** El panel, el informe sin conexión, `vrsi items` y las exportaciones se calculan solo
   a partir del registro; cada número enlaza con las líneas del registro de las que procede. Los niveles de evidencia
   son una lectura opcional de estos hechos y están marcados como interpretación de vRSI.

La regla de decisión del bucle se queda en el bucle: vRSI registra la decisión que tomó, nunca toma una.

## Cómo se desarrolla vRSI

vRSI guarda registros que otros deben poder comprobar, así que su propia ingeniería también es comprobable. Cada
requisito del [manual de ingeniería](docs/es/engineering.md) nombra la prueba o la herramienta que lo hace cumplir, y
una prueba falla si un requisito pierde su comprobación.

* **Cada cambio se audita.** Un cambio solo puede registrarse cuando pasan las pruebas, el lint, la comprobación
  estricta de tipos y un análisis de seguridad; después lo revisa alguien distinto de su autor. El CI y el hook
  pre-push rechazan cualquier archivo del que no dé cuenta un registro de cambio ([`audit/`](audit/),
  `tools/change_audit/`).
* **Cada cambio actualiza la ficha del producto y las notas de versión**, o su registro dice por qué las deja como
  están ([spec-card.md](docs/es/spec-card.md), [CHANGELOG.md](CHANGELOG.md)).
* **Una sola regla de salida.** Un comando imprime su resultado en la salida estándar y sus errores en la salida de
  error estándar; todo lo demás pasa por `logging` de Python en un solo formato, como texto o JSON. Reglas de lint
  impiden llamadas sueltas a `print`.
* **El formato no puede desviarse.** El CI regenera el JSON Schema y la suite de conformidad de registros válidos y
  manipulados, y falla ante cualquier diferencia.
* **Probado tal como lo instalan los usuarios.** Las pruebas se ejecutan contra la wheel construida en Python 3.8 a
  3.14 en Linux (x86-64 y ARM64), macOS y Windows, en Alpine (musl), y las pruebas de JavaScript en Node 18 a 22.
* **El núcleo sigue siendo pequeño y local.** Ninguna dependencia de terceros ni código que llegue a otra máquina en
  el núcleo; una prueba de estructura fija qué paquete puede importar qué.
* **Versiones verificables.** Cada versión viene con un manifiesto firmado; un script que solo necesita la
  biblioteca estándar comprueba que un paquete está completo, sin cambios y procede de los mantenedores
  ([verify-package.md](docs/es/verify-package.md)).
* **Listo para asistentes de programación.** Las skills para las herramientas de programación habituales explican
  cómo usar vRSI y cómo escribir un adaptador ([coding-tools.md](docs/es/coding-tools.md)).

## Desarrollo

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

Consulte [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) y [docs/es/test-environment.md](docs/es/test-environment.md).

## Cita

Si usa vRSI en investigación, cite el archivo del software. Los metadatos de cita están en [CITATION.cff](CITATION.cff)
(GitHub los muestra en «Cite this repository»).

```bibtex
@software{vrsi,
  author    = {{vRSI contributors}},
  title     = {{vRSI: Visible and Verifiable Recursive Self-Improvement}},
  version   = {0.1.0a4},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25225469},
  url       = {https://github.com/gausstang/vRSI}
}
```

Resultados de pruebas publicados con el software: [doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## Licencia y contribución

vRSI se distribuye bajo la Apache License 2.0. Consulte [LICENSE](LICENSE) y [NOTICE](NOTICE).

Las contribuciones son bienvenidas. [CONTRIBUTING.md](CONTRIBUTING.md) explica la preparación del entorno de desarrollo,
las comprobaciones que debe superar un cambio (pruebas, ruff, mypy, bandit) y el registro de cambio que necesita cada
cambio ([docs/es/engineering.md](docs/es/engineering.md)). Informe de errores y pida funciones en el
[gestor de incidencias](https://github.com/gausstang/vRSI/issues); informe de problemas de seguridad en privado, como se
describe en [SECURITY.md](SECURITY.md).
