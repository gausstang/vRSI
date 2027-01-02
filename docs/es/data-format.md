# Especificación del formato de datos de vRSI, `vrsi/0.1`

[English](../data-format.md) · [简体中文](../zh-CN/data-format.md) · [日本語](../ja/data-format.md) · [한국어](../ko/data-format.md) · **Español** · [Deutsch](../de/data-format.md) · [Français](../fr/data-format.md)

Estado: **borrador, normativo para vRSI 0.1.x**. Las palabras clave MUST, MUST NOT, SHOULD y MAY se usan como en RFC 2119.
Este documento es una traducción. Si difiere de la [versión en inglés](../data-format.md), prevalece el texto en inglés.

El esquema legible por máquina es [`schema/vrsi-0.1.schema.json`](../../schema/vrsi-0.1.schema.json) (JSON Schema draft 2020-12),
generado a partir de `src/vrsi/core/schema.py`. La suite de conformidad, independiente del lenguaje, está en [`conformance/`](../../conformance).

## 1. Objetivos

El formato registra el flujo de datos de un bucle de automejora recursiva (RSI): candidatos (artefactos), su linaje,
resultados de evaluación por elemento, estadísticas pareadas, decisiones de aceptación/rechazo, metadatos de llamadas a
modelos y las lecturas que hace un bucle cuando reutiliza los datos. Está diseñado para ser:

* **Con detección de manipulaciones**: un registro de solo anexado encadenado por hashes; cualquier edición, borrado,
  reordenación o truncamiento es detectable.
* **Mínimo y compatible con el RGPD**: sin texto en bruto por defecto; los identificadores que podrían referirse a una
  persona son seudónimos con clave.
* **Portable**: líneas JSON en UTF-8 en la forma canónica de RFC 8785; sin orden de bytes de la máquina, sin pickle, sin
  codificaciones propias de ninguna biblioteca. Un registro escrito en una placa ARM se verifica byte a byte en x86 y en
  cualquier lenguaje que tenga SHA-256.
* **Combinable**: cada estadística de resumen es una suma, así que los datos de muchas ejecuciones o máquinas se agregan
  con `GROUP BY ... SUM()`.
* **Neutral respecto a modelos y proveedores**: las llamadas a modelos se describen con metadatos normalizados que se
  corresponden con los nombres de OpenTelemetry GenAI.

## 2. Estructura del almacén

Un *almacén* es un directorio:

```
vrsi.json                store manifest (no secrets)
log/000001.jsonl         segment 1 (one record per line)
log/000001.ckpt          sidecar written when segment 1 is closed
log/000002.jsonl         ...
keys/                    secrets, owner-only, NEVER exported or committed
  pseudonym.key          32-byte HMAC key for pseudonyms
  000001.dek             wrapped data key of segment 1 (encrypted stores only)
  payload/<subject>.key  payload keys (payload store only)
payload/                 optional payload store, absent unless enabled
context/                 local debugging context files (§6.2 `env`); not part of the log, never exported
spool/                   llamadas a herramientas que un hook ha comunicado y aún no están en el registro (docs/es/adapters.md)
hook-errors.log          una línea por cada llamada de hook fallida: hora, evento, clase de excepción
.lock                    single-writer lock file
.gitignore               ignores keys/, payload/, index files, .lock
```

Los nombres de los archivos de segmento son seis dígitos decimales que empiezan en `000001`, sin huecos. Se abre un
segmento nuevo cuando el actual supera `segment_max_bytes` (64 MiB por defecto) y cada vez que arranca un escritor (un
escritor nunca anexa a un segmento que no ha creado él).

### 2.1 Manifiesto `vrsi.json`

| clave | tipo | significado |
|---|---|---|
| `format` | cadena | `"vrsi/0.1"` |
| `store` | cadena UUIDv7 | identificador del almacén, escrito también en cada registro `seg` |
| `created` | cadena de marca de tiempo | hora de creación (§3.4) |
| `writer` | cadena | software que creó el almacén |
| `segment_max_bytes` | entero | umbral de rotación |
| `enc` | objeto o `null` | configuración de cifrado (§8); `null` si no está cifrado |
| `payload` | objeto | `{"enabled": bool, "encrypted": bool}` |

El manifiesto es configuración, no evidencia. Los verificadores no deben (MUST NOT) fiarse de él para decisiones de
integridad (véase §9).

### 2.2 Archivo auxiliar de punto de control `NNNNNN.ckpt`

Objeto JSON que se escribe al cerrar un segmento: `seg`, `lines` (número de líneas, incluido el registro de punto de
control), `bytes`, `last` (SHA-256 en hexadecimal de la última línea del segmento), `next_seq` y, en modo de confianza
cero, `mac` (§9). Un verificador debe (MUST) informar de un error cuando existe un archivo auxiliar y su `last` o su
`lines` no concuerdan con el segmento. También debería (SHOULD) informar de un archivo auxiliar que no sea un objeto
JSON o cuyo `seg`, `bytes` o `next_seq` no concuerden con el segmento.

## 3. Líneas y codificación

### 3.1 JSON canónico

Cada línea es un objeto JSON serializado con el **JSON Canonicalization Scheme, RFC 8785**, codificado en UTF-8 y seguido
de un único `\n` (0x0A). No hay BOM ni `\r`. En consecuencia:

* las claves de los objetos se ordenan por unidades de código UTF-16; no se emite ningún espacio en blanco;
* las cadenas solo escapan `"`, `\` y U+0000-U+001F (formas cortas `\b \f \n \r \t`; en los demás casos `\u00xx` con
  hexadecimal en minúsculas);
* los números usan la forma de `Number.prototype.toString` de ECMAScript (`1`, `0.1`, `1e+21`, `5e-324`; `-0` se escribe
  `0`).

Un verificador debe (MUST) volver a serializar cada línea analizada y rechazarla si los bytes difieren. Los analizadores
deben (MUST) rechazar las claves duplicadas.

### 3.2 Números (I-JSON, RFC 7493)

* Los enteros deben (MUST) cumplir `|n| <= 2^53 - 1`. Los enteros mayores deben (MUST) codificarse como cadenas decimales
  (como ocurre con `tns`). Esto incluye los valores enteros en `(2^53-1, 1e21)`, que RFC 8785 imprimiría como dígitos sin más.
* `NaN`, `Infinity` y `-Infinity` no deben (MUST NOT) aparecer.
* Los no enteros son binary64 de IEEE 754.

### 3.3 Hashes e identificadores

| forma | patrón | uso |
|---|---|---|
| hash de contenido | `sha256:` + 64 hexadecimales en minúsculas | SHA-256 sin clave de contenido no personal: código, plantillas de prompt, configuraciones, pesos |
| seudónimo | `hmac:` + 64 hexadecimales en minúsculas | HMAC-SHA256 con la `keys/pseudonym.key` del almacén; para todo lo que pueda referirse a una persona |
| hash de cadena | 64 hexadecimales en minúsculas | SHA-256 de una línea en bruto (`prev`, `last`) |
| identificador de registro | UUIDv7 (RFC 9562), en minúsculas, con guiones | único globalmente, ordenado en el tiempo; clave de idempotencia para las exportaciones |

Los datos seudonimizados siguen siendo datos personales (Directrices 01/2025 del CEPD). La clave de seudónimos no debe
(MUST NOT) escribirse en el registro, en las exportaciones ni en los informes. `run.pkey` lleva una huella
(`sha256("vrsi-pkey-fp|" || key)`) para que los consumidores puedan saber si dos almacenes comparten un dominio de
seudónimos sin conocer la clave.

### 3.4 Tiempo

`ts` es UTC en la forma exacta `YYYY-MM-DDTHH:MM:SS.nnnnnnnnnZ` (nanosegundos, siempre 9 dígitos). `tns` es el mismo
instante como nanosegundos enteros desde la época Unix, escrito como **cadena** decimal (supera 2^53). Deben (MUST)
coincidir.

### 3.5 Bitsets

Los resultados binarios por elemento son bitsets. El elemento *i* (posición con base 0 en el índice de elementos) es el
bit `i mod 8` (primero el bit menos significativo) del byte `floor(i / 8)`. La cadena de bytes tiene `ceil(n / 8)` bytes;
los bits de relleno más allá de `n` deben (MUST) ser cero. En el formato de intercambio es base64 estándar con relleno
(RFC 4648 §4). Ejemplo: `n = 10`, elementos {0, 3, 8} activados: bytes `09 01`, base64 `CQE=`.

## 4. Cadena de hashes y números de secuencia

* `seq` es un contador global y sin huecos sobre todo el almacén, que empieza en 0. Sirve también de **instantánea**: «el
  almacén en la instantánea *s*» significa todos los registros con `seq < s`. Como el registro es de solo anexado, una
  instantánea nunca cambia.
* `prev` es el SHA-256 (hexadecimal) de los **bytes en bruto de la línea anterior** (sin su salto de línea), también a
  través de los límites de segmento. La primera línea del almacén tiene `prev` = 64 ceros.
* El hash se calcula sobre la línea exactamente como está almacenada: en los registros cifrados, sobre el sobre de texto
  cifrado (§8).

Un verificador debe (MUST) comprobar, en el orden de las líneas: objeto JSON válido; bytes canónicos; `prev` igual al hash
de la línea anterior; `seq` igual al contador esperado; validez respecto al esquema (§6); `id` único; estructura de
segmentos (§5).

## 5. Estructura de los segmentos

* La línea 1 de cada segmento debe (MUST) ser un registro `seg` cuyo `seg` sea igual al número del archivo y cuyo `store`
  sea igual al identificador del manifiesto.
* Un segmento cerrado termina con un registro `checkpoint`; ningún registro puede seguirle en ese segmento. `count` es el
  número de líneas del segmento antes del punto de control; `last` es el hash de la línea anterior a él (igual al `prev`
  del punto de control).
* Un segmento sin punto de control es o bien el segmento activo (el último) o bien lo dejó un escritor que se interrumpió.
  Este último caso se notifica como advertencia, no como error, porque la cadena sigue demostrando su contenido.
* **Cola truncada**: si un escritor se interrumpió en mitad de una línea, los últimos bytes del último segmento no tienen
  salto de línea. Nunca llegaron a confirmarse. El siguiente escritor los trunca y anota `{"seg", "bytes", "sha256"}` de
  los bytes eliminados en el campo `torn` del nuevo registro `seg`. Antes de la reparación, un verificador notifica la cola
  truncada como error.

## 6. Registros

### 6.1 Sobre (todos los registros)

| campo | tipo | obligatorio | significado |
|---|---|---|---|
| `v` | `"vrsi/0.1"` | sí | versión del formato |
| `t` | cadena | sí | tipo de registro (§6.2) |
| `id` | UUIDv7 | sí | identificador único del registro |
| `run` | nombre | sí (excepto `seg`, `checkpoint`) | identificador de la ejecución; `[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}` |
| `seq` | entero | sí | número de secuencia global (§4) |
| `ts`, `tns` | cadena | sí | tiempo (§3.4) |
| `prev` | hex64 | sí | hash de cadena (§4) |
| `pd` | `none` / `pseudo` / `ref` | sí | clase de datos personales: ninguno; contiene seudónimos; contiene referencias a cargas útiles |
| `src` | `obs` / `inf` / `imp` | sí | procedencia: observado en vivo; inferido por un adaptador; importado a posteriori |
| `x` | objeto | no | extensiones, claves `namespace/name` (p. ej. `org.example/notes`), 32 como máximo |
| `inferred` | lista de nombres de campo | no | campos de este registro que el adaptador infirió en lugar de observarlos; cada uno DEBE ser un campo presente en el registro, excluidos los campos del sobre |

**Rigor.** Los campos desconocidos son errores. Los valores desconocidos se **omiten**, nunca se rellenan con valores
predeterminados (no escriba `tok.cache_r` en lugar de escribir `0` cuando un proveedor no lo informa). Los registros son
inmutables; las correcciones son registros nuevos.

Reglas de `pd`: un registro que contenga algún valor `hmac:` debe (MUST) tener `pd` = `pseudo` (o `ref`); un registro que
contenga una referencia a una carga útil debe (MUST) tener `pd` = `ref`.

### 6.2 Tipos de registro

#### `seg` — cabecera de segmento (la escribe el almacén)
| campo | tipo | oblig. | significado |
|---|---|---|---|
| `seg` | entero ≥ 1 | sí | número de segmento |
| `store` | UUIDv7 | sí | identificador del almacén |
| `writer` | cadena ≤128 | sí | software escritor y entorno de ejecución |
| `enc` | `{alg, kid, dek}` | no | presente en almacenes cifrados: algoritmo, identificador de clave, SHA-256 del archivo de clave envuelta |
| `anchored` | booleano | no | confianza cero: el punto de control de este segmento lleva un MAC de anclaje |
| `torn` | `{seg, bytes, sha256}` | no | bytes no confirmados eliminados del segmento anterior |

#### `run` — declaración de ejecución
| campo | tipo | oblig. | significado |
|---|---|---|---|
| `mode` | `observe` / `reuse` | sí | observe = vRSI nunca devuelve nada al bucle; reuse = consultas solo de extracción activadas |
| `name` | cadena ≤256 | no | etiqueta legible |
| `framework` | `{name, version}` | no | el sistema RSI que se observa |
| `reuse` | lista de funciones | no | funciones de reutilización activadas (§7); debe (MUST) estar vacía en modo observe |
| `metrics` | lista de `{name, lower_is_better, score_type, min?, max?, exact?}` | no | declaraciones de métricas; `score_type` ∈ binary, continuous, levels. `exact: true` declara que la puntuación es determinista y que los ítems de dev son el objetivo completo, no una muestra (por ejemplo, una única instancia de optimización); una ganancia positiva en dev da entonces E2 sin prueba de significación, y E2 es el nivel más alto |
| `holdout_budget` | entero | no | número de usos medidos del holdout permitidos (§7.3) |
| `budget` | objeto | no | lo que se dio al bucle al empezar: cualquiera de `usd`, `tokens`, `evals`, `secs`, `iterations` (al menos uno); véase `run_end` |
| `retention_days` | entero | no | plazo de conservación de las cargas útiles |
| `seed` | entero | no | semilla de la ejecución |
| `config` | hash de contenido | no | hash de la configuración de la ejecución |
| `pkey` | hash de contenido | no | huella de la clave de seudónimos (§3.3) |
| `labels` | mapa nombre→cadena ≤256 | no | etiquetas libres (no ponga aquí datos personales) |
| `latents` | lista de `{space, dtype, shape, encoder, layer?, pooling?}` | no | declaraciones de espacios latentes (§6.3) |

#### `item_index` — lista ordenada de elementos de una partición
| campo | tipo | oblig. | significado |
|---|---|---|---|
| `split` | `[a-z][a-z0-9_-]{0,31}` | sí | `search`, `dev` y `holdout` tienen reglas de fuga definidas (§7.2); se permiten otras |
| `ver` | entero ≥ 1 | sí | versión dentro de (run, split) |
| `n` | entero | sí | número de elementos; debe (MUST) ser igual a `len(items)` |
| `items` | lista | sí | identificadores de elementos: seudónimos por defecto, o identificadores públicos cuando `pd` = `none` |
| `hash` | hash de contenido | sí | SHA-256 del JSON canónico de `items` |

El bit *i* de todo resultado que haga referencia a este índice es el elemento `items[i]`.

#### `artifact` — candidato
| campo | tipo | oblig. | significado |
|---|---|---|---|
| `hash` | hash de contenido o seudónimo | sí | dirección por contenido del candidato; el contenido en sí nunca se almacena |
| `kind` | prompt, memory, skill, config, code, weights, adapter, workflow, data, other | sí | |
| `parents` | lista de identificadores (≤64) | sí | aristas de linaje; no debe (MUST NOT) contener `hash` |
| `op` | nombre | no | operador que lo produjo (mutation, crossover, reflect, ...) |
| `gen` | entero | no | generación |
| `ctx` | hash de contenido | no | hash del contexto del proponente |
| `label` | cadena ≤200 | no | etiqueta legible |
| `size` | entero | no | tamaño del contenido en bytes |
| `train` | UUIDv7 | no | id del registro `train` del entrenamiento que produjo este artefacto |
| `shown` | lista de ids (≤64) | no | otros artefactos registrados que se mostraron al proponente cuando hizo este, **además de sus padres**: inspiraciones, ejemplos tomados de un archivo o de una lista de los mejores candidatos. NO DEBE contener `hash` ni un id de `parents`; los ids son únicos. Ausente = el escritor no lo dice |

#### `eval` — una evaluación de un artefacto sobre un índice de elementos
| campo | tipo | oblig. | significado |
|---|---|---|---|
| `artifact` | identificador | sí | artefacto evaluado |
| `evaluator` | cadena ≤256 | sí | identificador del evaluador (se recomienda un hash de contenido); los lectores avisan cuando dos evaluaciones emparejadas nombran evaluadores distintos ([debugging.md](debugging.md) sección 12) |
| `split`, `index` | partición, UUIDv7 | sí | nombre de la partición e `id` del registro `item_index` |
| `metric` | nombre | sí | |
| `n` | entero | sí | igual al `n` del índice |
| `k` | entero ≥ 1 | sí | muestras por elemento |
| `bits` / `counts` / `scores` | | exactamente uno, salvo si falló | resultados por ítem: bitset (requiere `k` = 1); recuentos de aciertos 0..k; números. Ausentes cuando la evaluación falló |
| `mask` | bitset | no | elementos realmente evaluados; ausente = todos |
| `seed` | entero | no | semilla de la réplica (el nivel de evidencia E3 necesita ≥2 semillas distintas) |
| `mean` | número | sí, salvo si falló | media sobre los ítems evaluados (recuentos: aciertos / (k · ítems)). Ausente cuando la evaluación falló |
| `cost` | `{usd, secs, tok_in, tok_out}` | no | |
| `outcome` | `ok` / `error` / `timeout` / `invalid` / `infra` | no | cómo terminó la evaluación; ausente = `ok`. Cualquier otro valor significa que el candidato **no obtuvo puntuación** |
| `error` | nombre de clase ≤128 | no | clase o tipo del error que terminó una evaluación fallida (`ZeroDivisionError`, `TimeoutError`); nunca el mensaje. Solo con un `outcome` distinto de `ok` |
| `attempt` | int ≥ 1 | no | qué intento sobre estos ítems registra esta evaluación; 1 = el primero. Ausente = el escritor no lo dice |
| `after` | UUIDv7 | no | `id` del registro `eval` del intento al que sigue este; solo con `attempt` ≥ 2 |
| `feedback` | `{kind, items?, hints?}` | no | qué se le mostró al sistema evaluado sobre el intento anterior antes de que lo intentara de nuevo; solo con `attempt` ≥ 2 |

**Intentos y retroalimentación.** Un bucle que deja al sistema responder un ítem, le muestra algo y le deja responder
otra vez escribe un `eval` por intento: el mismo `artifact` y el mismo índice de ítems, `attempt` 1, 2, ..., y cada
intento posterior nombra al anterior en `after`. `feedback.kind` es uno de `none` (se preguntó de nuevo, no se mostró
nada), `verdict` (solo se le dijo si acertó), `error` (un mensaje de error o la salida del comprobador), `hint` (una
pista), `reference` (la respuesta de referencia), `critique` (una revisión hecha por un modelo o una persona), `other`.
`feedback.items` es un bitset de los ítems a los que se mostró algo; ausente = el escritor no dice a cuáles.
`feedback.hints` da, exactamente para esos ítems en el orden del índice, el hash de contenido (o el seudónimo, y
entonces `pd` = `pseudo`) de lo que se mostró a cada uno. El texto de una pista nunca se almacena. Estos campos son
hechos que el bucle informa; vRSI no deriva nada de ellos y compara los intentos solo por los resultados registrados.

**Fallida antes de una puntuación.** Un candidato cuya evaluación terminó sin resultado se registra como un `eval` con
un `outcome` distinto de `ok`: `error` (lanzó un error o salió con error), `timeout` (se quedó sin tiempo), `invalid`
(una comprobación lo rechazó antes de puntuarlo; por ejemplo, no compiló o una guarda lo rechazó) o `infra` (falló la
máquina o un servicio, no el candidato). Ese registro no tiene `bits`, `counts`, `scores`, `mask` ni `mean`: una
puntuación que el framework escribió solo para representar «sin resultado» (por ejemplo 0.0) no se registra como
puntuación. `error` nombra la clase o el tipo del error; el mensaje nunca se guarda, porque puede contener datos
personales o el contenido del candidato. Los lectores mantienen las evaluaciones fallidas separadas de las
puntuadas: las cuentan (cuántos candidatos fallaron y cómo) y las dejan fuera de toda media, comparación y
estadística. Un fallo de ítems sueltos dentro de una evaluación que sí produjo resultados queda en los resultados tal
como lo puntuó el evaluador. Una propuesta que no produjo ningún candidato no tiene `artifact` que evaluar y no es un
`eval`; cuenta en `family_size` (§ `decision`).

#### `stats` — estadísticas pareadas combinables, `d_i = cand_i − base_i`
`base`, `cand`, `split`, `metric`, `index`, `n`, `sum_d` (Σd), `sum_d2` (Σd²), `n10` (la base acierta, el candidato falla),
`n01` (el candidato acierta, la base falla), opcionalmente `log_e` (logaritmo del e-valor), `e_n`, `evals` (identificadores de la evaluación de la base y de la del candidato utilizadas, en ese orden; los registros antiguos solo enumeran la del candidato). En las métricas en las que menor es mejor se invierte el signo de la
diferencia, de modo que positivo siempre significa «el candidato es mejor». `base` debe (MUST) ser distinto de `cand`;
`n10 + n01 ≤ n`. Todos los campos excepto `log_e` se suman componente a componente al combinar.
Un registro `stats` referenciado por una `decision` describe una única comparación pareada sobre el único `index` que
nombra; las réplicas combinadas para el nivel de evidencia E3 no se escriben en él.

#### `decision`
`artifact`, `verdict` (accept / reject / hold), `by` (rsi / human / gate), opcionalmente `base`, `gate`, `evidence` (E0–E4),
`stats` (identificador del registro `stats`), `reason` (≤500 caracteres; sin datos personales), `holdout_left`, `family`,
`family_size`, `p_adj`. vRSI registra la decisión del bucle; no la toma.

`evidence` es **la interpretación de vRSI** de los hechos registrados, no un hecho registrado. Por defecto no está presente: un
escritor NO DEBE (MUST NOT) escribirlo salvo que la interpretación se haya activado explícitamente (`Recorder(interpret=True)`).
Los lectores NO DEBEN (MUST NOT) exigirlo y DEBEN (MUST) presentarlo como una interpretación, aparte de los hechos (`verdict`,
`stats`, `p_adj`, los registros `eval`). Un lector puede calcular un nivel a partir de los hechos cuando se le pida; usa entonces
su propio `alpha` (0.05 por defecto), que puede diferir del empleado para un nivel almacenado.

**Varios candidatos por paso.** Cuando un bucle prueba varios candidatos contra la misma base en un paso (una ronda del
proponente, un lote), las decisiones de ese paso comparten un nombre de `family`. `family_size` (≥ 1) es el número de
hipótesis del paso, **incluidas las propuestas que no produjeron ningún candidato** (cuentan como p = 1), de modo que la
corrección puede recalcularse solo a partir del registro. `p_adj` es el valor p unilateral en dev de `artifact`, ajustado
por Benjamini–Hochberg dentro de la familia. Cuando `p_adj` está presente, el nivel de evidencia E2 exige `p_adj ≤ alpha`
(el nivel propio del bucle, p. ej. su `q` de BH) en lugar del `p < alpha` de una prueba única; sin familia, E2 es una
prueba única y sobrestima la evidencia cuando se prueban muchos candidatos.

**Selección sobre toda una ejecución.** Cuando el bucle elige al final su mejor candidato en la partición dev, registre
esa elección como una decisión más (el mejor candidato frente al artefacto inicial) cuya `family` contenga todos los
candidatos puntuados en esa partición. E2 para la elección final usa entonces el valor p ajustado por la selección.

**Ganancias contradichas.** E1 necesita una ganancia pareada positiva en una partición que no sea holdout. Cuando varias
de esas particiones tienen una comparación pareada, decide la que tiene más ítems (dev gana en caso de empate). Una
ganancia en una partición menor (por ejemplo, un minilote de 3 ítems) que la partición mayor no confirma se queda en E0,
y el resultado de evidencia lleva `contradicted: true`.

#### `model_call` — metadatos de una llamada a un LLM
| campo | atributo de OTel GenAI | significado |
|---|---|---|
| `provider` | `gen_ai.provider.name` | normalizado: openai, anthropic, gcp.gemini, deepseek, mistral_ai, local, ... |
| `model` / `model_resp` | `gen_ai.request.model` / `gen_ai.response.model` | modelo solicitado y modelo real |
| `tok.in` | `gen_ai.usage.input_tokens` | **incluye** la entrada en caché (`input_tokens` de Anthropic + lectura de caché + escritura de caché) |
| `tok.out` | `gen_ai.usage.output_tokens` | |
| `tok.cache_r` / `tok.cache_w` | `gen_ai.usage.cache_read.input_tokens` / `cache_creation.input_tokens` | |
| `tok.reason` | `gen_ai.usage.reasoning.output_tokens` | |
| `params` | atributos de la solicitud | temperature, top_p, top_k, max_tokens, seed, reasoning_effort |
| `finish`, `latency_ms` | atributos de la respuesta | |
| `msgs_ref` | (mensajes) | solo referencia a carga útil; el texto de los mensajes nunca está en el registro |
| `engine`, `weights_hash`, `role`, `artifact`, `cost` | — | motor de inferencia, hash de los pesos locales, proponente/evaluador/juez, artefacto relacionado |

#### `train` — inicio de un entrenamiento (ajuste fino completo, LoRA, QLoRA ...)
Todos los campos son opcionales: un campo ausente no se observó. vRSI no guarda ninguna etiqueta de método. Un objeto `peft` indica que se entrenó un adaptador; `peft.type` `LORA` junto con un objeto `quant` es lo que suele llamarse QLoRA.

| campo | tipo | significado |
|---|---|---|
| `base` | id | id del artefacto de los pesos de partida |
| `base_model` | string ≤256 | nombre del modelo base tal como lo dio la herramienta de entrenamiento; de una ruta local solo el último componente |
| `base_rev` | string ≤128 | revisión del modelo base |
| `trainer` | {name, version} | biblioteca de entrenamiento |
| `peft` | object | ajustes del adaptador: `type` (obligatorio, p. ej. `LORA`), `r`, `alpha`, `dropout`, `targets` (módulos objetivo), `bias`, `task`, `dora`, `rslora`, `save` (modules_to_save), `config` (SHA-256 de `adapter_config.json`) |
| `quant` | object | cuantización del modelo base durante el entrenamiento: `bits` (obligatorio), `type` (p. ej. `nf4`), `double`, `compute`, `lib` |
| `hp` | object | hiperparámetros: `lr`, `epochs`, `max_steps`, `batch`, `grad_accum`, `weight_decay`, `warmup`, `optimizer`, `scheduler`, `max_grad_norm`, `precision`, `seed` |
| `data` | object | datos de entrenamiento: `n` (número de ejemplos), `fingerprint`, `artifact` (id de un artefacto `data` registrado); nunca los ejemplos |
| `params` | object | número de parámetros: `total`, `trainable` |
| `steps` | int | pasos de optimización previstos |
| `device` | string ≤64 | dispositivo en el que estaba el modelo |
| `label` | string ≤200 | etiqueta humana |

#### `train_log` — valores que un entrenamiento registró en un paso
| campo | tipo | significado |
|---|---|---|
| `train` | UUIDv7 | id del registro `train` |
| `step` | int | paso de optimización |
| `epoch` | number | época (puede ser fraccionaria) |
| `metrics` | {name: number} | valores registrados por nombre (`loss`, `learning_rate`, `grad_norm`, `eval_loss`, ...) |
| `nonfinite` | list of names | nombres de los valores que eran NaN o infinitos; JSON no puede contener tal número, así que se conserva el nombre |

#### `train_end` — un entrenamiento informó de su fin
Un registro `train` sin registro `train_end` no informó de su fin: falló, fue interrumpido o sigue en curso.

| campo | tipo | significado |
|---|---|---|
| `train` | UUIDv7 | id del registro `train` |
| `outcome` | enum | `ok` o `error` |
| `steps` | int | pasos de optimización realizados |
| `epoch` | number | época (puede ser fraccionaria) |
| `secs` | number | segundos de reloj |
| `error` | string ≤128 | nombre de la clase de la excepción cuando `outcome` es `error`; nunca el mensaje |

#### `tool_call` — una llamada a herramienta de un harness de agentes
Los argumentos y los resultados nunca se guardan. `args`, `result`, `session`, `call` y `parent` son seudónimos HMAC (§3.3), así que `pd` es `pseudo` cuando alguno de ellos está presente. Valores iguales de `args` significan entradas iguales.

**Llamadas hechas desde código (programmatic tool calling).** Un modelo puede escribir un programa que llame a herramientas, por ejemplo con el programmatic tool calling de la API de Claude, donde cada bloque `tool_use` de una llamada así nombra la ejecución de código en `caller.tool_id`. El programa recibe los resultados; solo su propia salida entra en el contexto del modelo. `via` `code` marca una llamada así y `parent` contiene el hash con clave del id de la ejecución de código, de modo que `parent` es igual al `call` del propio registro de esa ejecución cuando el harness la registra con su id. Sin `via`, el registro no dice cómo se hizo la llamada.

| campo | tipo | significado |
|---|---|---|
| `harness` | name | nombre del harness, p. ej. `claude-code` |
| `tool` | string ≤256 | nombre de la herramienta según el harness |
| `server` | string ≤128 | servidor MCP que ofrece la herramienta |
| `agent` | string ≤128 | tipo de agente o subagente que hizo la llamada |
| `outcome` | enum | `ok` (se ejecutó y devolvió), `error` (se ejecutó y falló), `denied` (rechazada antes de ejecutarse) |
| `interrupt` | bool | el fallo fue una interrupción, no un error informado por la herramienta |
| `session` | pseudonym | seudónimo del id de sesión del harness |
| `call` | pseudonym | seudónimo del id de llamada del harness |
| `args`, `args_size` | pseudonym, int | seudónimo y tamaño en bytes de los argumentos serializados |
| `result`, `result_size` | pseudonym, int | seudónimo y tamaño en bytes del resultado serializado |
| `latency_ms` | number | duración medida por el harness |
| `artifact` | id | candidato que el agente estaba ejecutando, si se conoce |
| `via` | enum | `direct` (el modelo pidió la llamada) o `code` (un programa que escribió el modelo hizo la llamada; su resultado fue a ese programa, no al contexto del modelo) |
| `parent` | seudónimo | seudónimo del id, según el harness, de la ejecución de código que hizo la llamada; solo con `via` `code` |
| `at` | string (ns) | tiempo Unix en ns en que el harness informó de la llamada, cuando el registro se escribió más tarde (spool del hook) |

#### `run_end` — el bucle informó de cómo terminó la ejecución
Una ejecución sin registro `run_end` no informó de su final: falló, se terminó a la fuerza, sigue en marcha o su framework no lo dice. El registro se escribe solo cuando el bucle dice que la ejecución terminó (`Recorder.end(...)` o un adaptador que ve el evento de fin del framework), nunca porque se cerró un recorder. Una ejecución que se reanuda y vuelve a terminar escribe otro `run_end`; cuenta el último.

| campo | tipo | significado |
|---|---|---|
| `outcome` | enum | `done` (la propia regla de parada del bucle), `budget` (el bucle dice que se agotó un presupuesto), `stopped` (detenida desde fuera) o `error` |
| `error` | string ≤128 | nombre de la clase de la excepción cuando `outcome` es `error`; nunca el mensaje |
| `best` | id de artefacto | el artefacto que el bucle eligió al final, cuando nombra uno |
| `used` | objeto | lo que usó la ejecución, en las unidades de `run.budget`: `usd`, `tokens`, `evals`, `secs`, `iterations` (al menos uno) |
| `budget` | objeto | un presupuesto que el bucle solo nombra al final, mismas unidades; uno conocido al empezar va en `run.budget` |

vRSI no juzga si se respetó un presupuesto: la vista general muestra la parte usada junto al resultado del que informó el bucle.

#### `latent` — referencia a un vector o tensor
`hash` (SHA-256 de los bytes), `space` (hash que identifica los pesos del codificador, la capa, el pooling, la
normalización, la dimensión y el tokenizador), `dtype` (f16, bf16, f32, f64, i8, u8), `shape`, opcionalmente `store`
(referencia a carga útil), `artifact`, `item`. Los vectores calculados a partir de datos personales son datos personales
(la inversión de embeddings es viable en la práctica), así que los bytes solo viven en el almacén de cargas útiles. Los
vectores con valores de `space` distintos no deben (MUST NOT) compararse.

#### `read` — una consulta de reutilización (§7)
`query`, `snapshot` (seq), `outcome` (ok, timeout, error, denied, budget_exhausted), `latency_ms`, opcionalmente `split`,
`result` (SHA-256 de la respuesta canónica, solo cuando es ok), `budget_left`.

#### `env` — dónde y con qué se escribió una parte del registro
Un registro cada vez que un grabador abre el almacén (una *sesión*). Todos los campos salvo `level` son opcionales y se
omiten cuando no se pueden leer.

| campo | tipo | significado |
|---|---|---|
| `level` | `basic` / `host` | `host`: existe un archivo de contexto local para esta sesión |
| `host` | seudónimo | seudónimo con clave del nombre del host: distingue «la misma máquina» de «otra máquina» |
| `os` | `{system, release, machine}` | sistema operativo y arquitectura de CPU |
| `py` | `{impl, version}` | implementación y versión de Python |
| `vrsi` | cadena | versión de vRSI |
| `cpus`, `pid` | entero | número de CPU, identificador de proceso |
| `pkgs` | mapa nombre→versión | versiones de paquetes de ML conocidos que el proceso ya había importado |
| `git` | hexadecimal | commit activo en el directorio de trabajo |
| `detail` | seudónimo | hash con clave (HMAC-SHA256 con la clave de seudónimos) del archivo de contexto local |

**Archivo de contexto local.** El nombre del host, el nombre de usuario, el directorio de trabajo, la ruta del almacén,
la ruta del script, la ruta del intérprete, la línea de comandos (los secretos probables se sustituyen por `***`) y una
lista permitida de variables de entorno se escriben en `context/<hex de detail>.json` dentro del directorio del
almacén, nunca en el registro. El archivo no está cubierto por la cadena de hashes, NO DEBE exportarse y PUEDE borrarse
en cualquier momento; su borrado se anota como un registro `erase` con `target` = `context` y `ref` = el valor de
`detail`. Un lector NO DEBE mostrar un archivo de contexto cuyo hash con clave difiera de `detail`. Los escritores NO
DEBEN crear un archivo de contexto para un almacén cifrado. Un registro con `host` o `detail` DEBE tener `pd` =
`pseudo`. La recogida es pasiva: sin subprocesos, sin red, sin consultas DNS.

#### `adapter` — lo que un adaptador puede observar
Un registro por adaptador y ejecución, escrito cuando el adaptador arranca. Es la declaración del propio adaptador sobre su alcance, no una medición. Un lector lo usa para distinguir una parte del bucle que el adaptador no puede ver de una parte que sí puede ver pero para la que no existe ningún registro. Una ejecución sin registro `adapter` no declara nada.

| campo | tipo | significado |
|---|---|---|
| `name` | nombre | identificador del adaptador |
| `version` | cadena, opcional | versión del adaptador |
| `via` | `callback` / `files` / `protocol` / `api` | dónde se conecta el adaptador al bucle |
| `observes` | lista | tipos de registro que comunica el adaptador, entre `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` |
| `roles` | lista, opcional | para `model_call`: los roles cuyas llamadas comunica el adaptador. Ausente: cualquier rol |

#### `template` — con qué plantilla se configuró una ejecución
Se escribe cuando una ejecución se configura desde una plantilla ([Plantillas](templates.md)). Indica qué descripción del bucle se eligió, no algo que el bucle hiciera. La misma plantilla y el mismo hash se escriben una vez por ejecución; una ejecución configurada de nuevo con una plantilla modificada recibe otro registro, y el más reciente es el vigente. Una ejecución sin registro `template` no se configuró desde una plantilla.

| campo | tipo | significado |
|---|---|---|
| `template` | identificador de plantilla | identificador de la plantilla: minúsculas, dígitos, `_` o `-`, empezando por una letra, 64 caracteres como máximo |
| `hash` | 64 dígitos hexadecimales | SHA-256 del contenido de la plantilla, tal como lo imprime `vrsi template show`. El archivo de la plantilla no está en el log |

#### `erase` — evento de supresión
`target` (payload, subject, segment_key, context), `ref` (referencia a carga útil, seudónimo del interesado o `segment:NNNNNN`),
`reason` (retention, request, other), `key_destroyed`.

#### `checkpoint` — cierre de segmento (lo escribe el almacén)
`count`, `last`, opcionalmente `mac` (anclaje de confianza cero, §9).

### 6.3 Reglas semánticas que no se pueden expresar en JSON Schema

1. `item_index.n == len(items)`; `eval.n` es igual al `n` del índice referenciado; las longitudes de los bitsets coinciden con `n`.
2. `eval` tiene exactamente uno de `bits`, `counts`, `scores`; `bits` requiere `k == 1`; todo recuento ≤ `k`.
3. Un `eval` contiene exactamente uno de `bits`, `counts`, `scores` y un `mean`, salvo que su `outcome` sea distinto de `ok`, en cuyo caso no contiene ninguno de ellos ni `mask`; `error` solo con un resultado así. `stats.n10 + stats.n01 ≤ stats.n`; `base ≠ cand`; `decision.base ≠ decision.artifact`; un artefacto no es su propio padre; `artifact.shown` contiene ids únicos, ni `hash` ni un padre, y `pd` es `pseudo` cuando uno de ellos es un seudónimo.
4. Coherencia de `pd` (§6.1); `run.reuse` vacío en modo observe; `ts` y `tns` coinciden.
5. `train_log` tiene `metrics` o `nonfinite`, y ningún nombre en ambos; `train_end.error` solo con `outcome` `error`; `train.params.trainable ≤ total`; `run_end.error` solo con `outcome` `error`, y `pd` es `pseudo` cuando `run_end.best` es un seudónimo; un `tool_call` con `session`, `call`, `args`, `result` o `parent` tiene `pd` `pseudo`, y `parent` solo aparece con `via` `code`.
6. `adapter.observes` y `adapter.roles` no contienen ningún valor dos veces; `roles` solo cuando `observes` incluye `model_call`.
7. `eval.after` y `eval.feedback` solo con `attempt` ≥ 2; `after` no es el `id` del propio registro; `feedback.items`
   tiene longitud `n`; `feedback.hints` necesita `feedback.items` y tiene una entrada por cada ítem marcado en él.

## 7. Semántica de la reutilización

### 7.1 Garantías

El modo de reutilización se activa por ejecución y por función. vRSI solo responde a consultas de **extracción** hechas por
el bucle RSI; nunca llama al bucle, ni le envía nada, ni lo modifica. Cada consulta lee una instantánea inmutable y se
registra como un registro `read` con la instantánea y un hash de la respuesta, de modo que cualquier respuesta puede
reproducirse. En caso de tiempo agotado o de error, la respuesta es «sin consejo» y el bucle continúa con su propio valor
predeterminado.

Funciones: `eval_cache`, `parent_select`, `contrast`, `regression_guard`, `holdout_gate`, `advise`.

### 7.2 Reglas de fuga por partición

| partición | qué puede devolver una consulta |
|---|---|
| `search` | detalle por elemento, incluidos los identificadores de elementos |
| `dev` | solo posiciones y si son correctos (sin identificadores de elementos) |
| `holdout` | solo `{"pass": bool}` de `holdout_gate`, que gasta presupuesto |
| otras | se tratan como `dev` |

### 7.3 Medición del holdout

`run.holdout_budget` limita el uso adaptativo de la partición holdout. Cada `holdout_gate` respondido gasta una unidad
(registros `read` con `query = holdout_gate` y `outcome = ok`). Cuando el presupuesto se ha gastado, las consultas devuelven
`budget_exhausted` y el nivel de evidencia E4 deja de estar disponible para los candidatos posteriores.

## 8. Cifrado en reposo (opcional, desactivado por defecto)

* Los registros cifrados se escriben como un sobre `{"v","t":"enc","seq","prev","kid","ct"}`; `seg` y `checkpoint` quedan
  en claro (no contienen datos personales). `ct` es el base64 de AEAD(texto en claro = registro interior canónico).
* Algoritmos: AES-256-GCM (predeterminado) o ChaCha20-Poly1305. Sin RSA.
* Nonce: número de segmento de 4 bytes big-endian || `seq` de 8 bytes big-endian. Cada segmento tiene una clave de datos
  nueva de 256 bits, así que un nonce nunca se reutiliza con una misma clave.
* Datos asociados: JSON canónico del sobre sin `ct` (liga la versión, seq, prev y el identificador de clave).
* Jerarquía de claves: frase de contraseña → KEK mediante Argon2id (t=3, p=4, m=64 MiB; segunda opción recomendada de
  RFC 9106) o scrypt (N=2^17, r=8, p=1) donde Argon2id no está disponible, o un archivo de clave en bruto de 32 bytes. Las
  claves de datos por segmento se envuelven con la KEK (AES-256-GCM, AAD `vrsi-dek|store|seg|alg`) en `keys/NNNNNN.dek`,
  fuera de la cadena; `seg.enc.dek` contiene el hash del archivo.
* El `seq` y el `prev` del registro interior deben (MUST) ser iguales a los del sobre.
* Borrar un archivo `.dek` destruye criptográficamente su segmento: la cadena sigue verificándose y el contenido es
  ilegible.
* El cifrado oculta el contenido, no el número de registros, los tamaños ni los tiempos.

## 9. Anclaje de confianza cero (opcional, desactivado por defecto)

Una cadena de hashes sin clave demuestra la coherencia interna, pero un atacante que pueda reescribir todo el directorio
puede recalcularla. En el modo estricto de confianza cero, el `checkpoint.mac` de cada segmento cerrado es
`HMAC-SHA256(anchor_key, "vrsi-anchor|" || store_id || "|" || seg || "|" || last)` (hexadecimal), y el archivo auxiliar lleva
el mismo MAC sobre la cabeza final. La clave de anclaje debe (MUST) guardarse fuera del almacén (por defecto
`~/.config/vrsi/anchor.key`). Un verificador que tenga la clave debe (MUST) notificar una discrepancia como error; un
verificador estricto debe (MUST) notificar como error un segmento cerrado sin MAC. El segmento activo (aún no cerrado) solo
está protegido por la cadena hasta que se cierra.

## 10. Exportaciones

| formato | estructura | notas |
|---|---|---|
| JSONL | `records-<since>-<until>.jsonl` | registros canónicos, descifrados |
| CSV | `<type>-<since>-<until>.csv` + `schema.{mysql,postgres,sqlite,hive}.sql` | una tabla por tipo; los objetos anidados se aplanan como `parent_child`; las listas, como texto JSON |
| SQLite | `vrsi.sqlite` | incremental; `vrsi_meta.until` registra el avance |
| Parquet | `<type>/run=<run>/date=<YYYY-MM-DD>/part-<since>-<until>.parquet` | particionado Hive para Spark/Hive/Trino; necesita `vrsi[parquet]` |
| Grafana | `grafana-dashboard.json` | para la fuente de datos SQLite de Grafana; vRSI nunca ejecuta Grafana ni se conecta a él |

Cada exportación escribe `_manifest.json` con el rango de instantáneas. Volver a importar es idempotente por `id`. Las
claves y las cargas útiles nunca se exportan. Exportar un almacén cifrado requiere un `--allow-plaintext` explícito.

## 11. Versionado

* Las versiones menores (`vrsi/0.x` → `0.y`) solo pueden añadir campos opcionales, tipos de registro o valores de
  enumeración (por ejemplo, un nuevo `artifact.kind`); nunca renombran, cambian de tipo ni eliminan.
* La validación sigue siendo estricta dentro de una versión: un valor de enumeración que la versión no define es un
  error. Hasta que se añada un valor, los escritores deben (MUST) usar el valor definido más cercano (`other` para
  `artifact.kind`) y pueden (MAY) poner el tipo preciso en el mapa de extensiones, p. ej. `"x": {"org.example/kind": "policy_checkpoint"}`.
* Los lectores deben (MUST) rechazar un `v` que no conozcan en lugar de adivinar.
* Cada versión incluye su JSON Schema y su suite de conformidad. Añadidos respecto al borrador 0.1 comentado en las notas
  de diseño: el registro de cabecera `seg`, el `seq` global, el mapa de extensiones `x`, `latent` y los campos de
  confianza cero `mac`/`anchored`.
* Añadidos a `vrsi/0.1` el 2026-12-10, todos opcionales: `eval.attempt`, `eval.after`, `eval.feedback`. Un registro
  que no los usa queda igual y es válido. Un lector construido antes de esa fecha rechaza un registro que los usa.
* Añadidos a `vrsi/0.1` el 2026-12-30, ambos opcionales: `tool_call.via` y `tool_call.parent` (llamadas hechas desde
  código, programmatic tool calling). Un registro sin ellos no cambia y es válido. Un lector construido antes de esa
  fecha rechaza un registro que los use.
* Añadido a `vrsi/0.1` el 2026-12-30, opcional: `artifact.shown` (lo que se mostró al proponente además de los
  padres). Un registro sin él no cambia y es válido. Un lector construido antes de esa fecha rechaza un registro que
  lo use.
* Añadidos a `vrsi/0.1` el 2026-12-31, opcionales: `eval.outcome` y `eval.error` (una evaluación que falló antes de
  una puntuación); con un `outcome` distinto de `ok`, los resultados y `mean` están ausentes. Un registro sin ellos no
  cambia y es válido. Un lector construido antes de esa fecha rechaza un registro que los use.
* Añadidos a `vrsi/0.1` el 2026-12-31, opcionales: `run.budget` y el tipo de registro `run_end` (cómo terminó una
  ejecución, su mejor artefacto y lo que usó). Un registro sin ellos no cambia y es válido. Un lector construido antes
  de esa fecha rechaza un registro que los use.

## 12. Ejemplo comentado

Dos líneas consecutivas de `conformance/valid/basic/log/000001.jsonl` (cada una es una sola línea física en disco):

```json
{"gen":1,"hash":"sha256:fe221f023205bf17e3047ff94eed1ff70e5c7b1367f43550bca4d081d5aa77ab","id":"019b76da-a812-700a-8000-00000000000b","kind":"prompt","op":"append","parents":["sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882"],"pd":"none","prev":"95821d0606e55fcf3a0451bff7a8bae9d22e6e25537eb6f70a584c8e968b8302","run":"conformance","seq":5,"size":33,"src":"obs","t":"artifact","tns":"1767225600016500000","ts":"2026-01-01T00:00:00.016500000Z","v":"vrsi/0.1"}
{"artifact":"sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882","bits":"SQE=","cost":{"secs":1.25},"evaluator":"exact-match@1","id":"019b76da-a815-700c-8000-00000000000d","index":"019b76da-a809-7004-8000-000000000005","k":1,"mean":0.4444444444444444,"metric":"acc","n":9,"pd":"none","prev":"8624a9ab7f33251e0a9ab54f482cc29054376c2c1652fb13272c5577ec551040","run":"conformance","seed":1,"seq":6,"split":"dev","src":"obs","t":"eval","tns":"1767225600019500000","ts":"2026-01-01T00:00:00.019500000Z","v":"vrsi/0.1"}
```

En la línea `eval`, `bits` = `SQE=` = bytes `49 01` = elementos {0, 3, 6, 8} resueltos de `n` = 9, así que `mean` = 4/9.
El `prev` de la segunda línea es el SHA-256 de los bytes de la primera línea.
