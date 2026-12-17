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

> Estado: **0.1.0a5 (alfa)**. El formato de datos `vrsi/0.1` es un borrador; las versiones menores solo añaden campos opcionales.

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

Válido para 0.1.0a5. La misma tabla está en la [ficha del producto](docs/es/spec-card.md), sección 8.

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

## Instalación

```bash
pip install --pre vrsi                    # core: no dependencies (--pre because the version is an alpha)
uv pip install --prerelease=allow vrsi    # the same with uv
pip install --pre "vrsi[crypto]"          # + optional at-rest encryption (cryptography)
pip install --pre "vrsi[parquet]"         # + Parquet export (pyarrow)
npm install @vrsi/vrsi                    # Node.js verifier + CLI front-end (forwards to Python)
```

Primeros pasos en cinco minutos: [docs/es/quickstart.md](docs/es/quickstart.md).
Detalles, instalaciones sin conexión y dispositivos de borde: [docs/es/installation.md](docs/es/installation.md).

## Pruébelo sin GPU, sin modelo y sin clave de API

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

## Úselo en su bucle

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

Envuelva un evaluador existente sin cambiar su comportamiento:

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

Modo de reutilización (opcional, función por función):

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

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
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | inicia un adaptador nuevo: una clase de adaptador y su prueba de contrato ([guía](docs/es/adapter-sdk.md)) |
| `vrsi adapter list` | lista los adaptadores registrados por los paquetes instalados |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | lista, muestra, copia, importa, exporta y usa plantillas: un archivo CSV por tipo de bucle RSI ([guía](docs/es/templates.md)) |
| `vrsi skill list\|install\|plugin` | colocar las skills de vRSI para asistentes de programación (registrar un bucle, escribir un adaptador) donde las leen Codex, Claude Code, WorkBuddy, opencode, VS Code, Trae, Antigravity o Gemini CLI, o escribirlas como plugin ([guía](docs/es/coding-tools.md)) |
| `vrsi metrics STORE [--out FILE]` | las métricas del almacén como una tabla CSV: solo números, nada del contenido de un registro |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | nodo central para muchos subnodos, el emisor en un subnodo y una clave con certificado para el enlace entre ambos ([guía](docs/es/center.md)) |
| `vrsi hook claude-code STORE --settings` | registra las llamadas a herramientas de Claude Code mediante sus hooks ([guía](docs/es/adapters.md)) |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | herramientas de RGPD |
| `vrsi zerotrust status\|harden [STORE]` | estado y refuerzo de confianza cero |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | esquema, DDL de SQL, comprobación del entorno, ejecución simulada |
| `vrsi crash-report list` / `show` / `delete` | leer y borrar volcados de fallos locales (desactivados por defecto; actívelos con `VRSI_CRASH_DUMP=1`, no se envía nada) |

`python -m vrsi ...` funciona en todos los sitios donde funciona `vrsi`. Opciones globales: `--zero-trust`, `--require-encryption`, `--crash-dump`.

## Desarrollo

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

Consulte [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) y [docs/es/test-environment.md](docs/es/test-environment.md).

## Licencia

Apache License 2.0. Consulte [LICENSE](LICENSE) y [NOTICE](NOTICE). Si usa vRSI en investigación, consulte [CITATION.cff](CITATION.cff).
