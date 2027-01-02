# Registrar el entrenamiento y las llamadas a herramientas

[English](../adapters.md) · [简体中文](../zh-CN/adapters.md) · [日本語](../ja/adapters.md) · [한국어](../ko/adapters.md) · **Español** · [Deutsch](../de/adapters.md) · [Français](../fr/adapters.md)

Además de candidatos, evaluaciones y decisiones, vRSI registra otras dos partes de un bucle RSI: cómo se entrenaron los pesos y qué herramientas llamó un agente. Los dos adaptadores solo leen. Guardan los hechos tal como se informan, nunca el contenido, y un problema de registro nunca detiene el entrenamiento ni al agente. Formato de los registros: [formato de datos §6.2](data-format.md).

## 1. Entrenamiento: ajuste fino completo, LoRA, QLoRA

### 1.1 `Trainer` de Hugging Face, registrado en vivo

```python
import vrsi
from vrsi.adapters.hf import trainer_callback

rec = vrsi.Recorder("./vrsi-store", run="sft-1")
base = rec.artifact(hash="sha256:...", kind="weights")   # optional
cb = trainer_callback(rec, base=base)
trainer = Trainer(model=model, args=args, train_dataset=ds, callbacks=[cb])
trainer.train()
model.save_pretrained("out/adapter")
cb.record_output("out/adapter")
rec.close()
```

El mismo callback funciona con `SFTTrainer` (TRL) y con las herramientas que usan un `Trainer`. Escribe:

* Un registro `train` al empezar el entrenamiento: ajustes del adaptador leídos de `model.peft_config` (método, rango, alpha, dropout, módulos objetivo), cuantización leída de `model.config.quantization_config`, hiperparámetros, número de ejemplos, parámetros totales y entrenables, dispositivo, versión de la biblioteca.
* Un registro `train_log` cada vez que el entrenador registra valores: pérdida, tasa de aprendizaje, norma del gradiente, métricas de evaluación. Un valor NaN o infinito se conserva por su nombre en `nonfinite`.
* Un registro `artifact` por cada checkpoint guardado que sea un único archivo de pesos (tipo `adapter` o `weights`), enlazado al entrenamiento por su campo `train`.
* Un registro `train_end` cuando el entrenamiento termina. Un entrenamiento que lanza una excepción no lo escribe, y el panel lo muestra como entrenamiento sin registro de fin.

### 1.2 Un directorio de adaptador ya entrenado

```bash
vrsi import-adapter STORE path/to/adapter --run sft-1 [--quant-bits 4] [--base sha256:...] [--label NAME]
```

Lee `adapter_config.json`, calcula el hash del archivo de pesos e importa la curva de pérdida de `trainer_state.json` si la herramienta lo dejó. No necesita ninguna biblioteca de entrenamiento, así que cubre los adaptadores escritos por PEFT, LLaMA-Factory, Axolotl, Unsloth y otras herramientas que usan la estructura de PEFT. Todo lo que escribe queda marcado como importado (`src` = `imp`). `training_args.bin` es un pickle y nunca se abre.

**QLoRA.** Un directorio de adaptador no dice si el modelo base estaba cuantizado durante el entrenamiento: un adaptador QLoRA es igual a uno LoRA. vRSI registra la cuantización solo cuando el callback la observa en vivo o cuando usted pasa `--quant-bits`. Sin ninguna de las dos cosas, el campo `quant` no existe, lo que significa «no registrado», no «sin cuantizar».

### 1.3 Un directorio de ajuste fino completo ya terminado

```bash
vrsi import-train STORE path/to/output --run sft-1 [--base-model NAME] [--base sha256:...] [--label NAME]
```

Para un entrenamiento que actualizó todos los pesos (sin adaptador). Calcula el hash del archivo de pesos (`model.safetensors` o `pytorch_model.bin`) e importa la curva de pérdida de `trainer_state.json`. El `Trainer` de Hugging Face escribe ese archivo en cada directorio `checkpoint-<step>`; por eso, cuando el directorio indicado no lo tiene, se lee el estado del punto de control con el número más alto y el comando dice qué archivo leyó. El directorio no nombra el modelo base: pase `--base-model`. Las versiones antiguas de transformers escribían en `config.json` la ruta desde la que se cargó el modelo; si está ahí y no pasa ningún nombre, se usa y se marca como inferida. Un directorio con `adapter_config.json` se rechaza: use `import-adapter` para él.

### 1.4 Un registro de números por paso (JSONL o CSV)

```bash
vrsi import-scalars STORE train_log.jsonl --run sft-1 [--step iteration] [--epoch epoch] [--columns loss,lr]
                    [--trainer megatron-lm] [--base-model NAME] [--train ID]
```

Para herramientas que escriben su propio registro (Megatron-LM, su propio bucle): exporte los números como JSONL (un objeto por línea) o CSV (con fila de encabezado; `.tsv` con tabuladores) e importe el archivo. Una columna contiene el paso (`step`, o la que nombre `--step`). Cualquier otra columna cuyo valor sea un número se convierte en una métrica de un registro `train_log`; el texto, las celdas vacías y los valores anidados se omiten. Una línea sin un número de paso entero de al menos 0 se omite y se cuenta, y el comando imprime la cuenta.

Sin `--train` se escribe primero un nuevo registro `train` con lo que usted declare (`--trainer`, `--base-model`, `--base`, `--label`): el archivo en sí no dice nada sobre los ajustes del entrenamiento. Con `--train ID` los números se añaden a ese entrenamiento, por ejemplo un registro de evaluación junto al de entrenamiento. No se leen los archivos de eventos de TensorBoard ni las ejecuciones de Weights & Biases.

### 1.5 Cualquier otro bucle de entrenamiento

```python
tr = rec.train(base=base, peft={"type": "LORA", "r": 16, "alpha": 32, "targets": ["q_proj", "v_proj"]},
               quant={"bits": 4, "type": "nf4"}, hp={"lr": 2e-4, "batch": 8}, data={"n": len(examples)})
for step, loss in loop():
    rec.train_log(tr, step, {"loss": loss})
rec.train_end(tr, steps=step)
rec.artifact(adapter_bytes, kind="adapter", parents=[base], op="train", train=tr)
```

### 1.6 Límites

* Durante el entrenamiento no se calcula el hash de archivos de pesos de más de 1 GiB, porque el cálculo bloquea el bucle de entrenamiento (`hash_limit` lo cambia). Ese checkpoint no tiene registro de artefacto. Tampoco se calcula el hash de pesos repartidos en varios archivos.
* El hash de los pesos base no se calcula automáticamente. Pase `base=` si los ha registrado.
* De una ruta local de modelo solo se guarda el último componente, de modo que ningún directorio con un nombre de usuario entra en el registro.
* Probado con transformers 5.27 y peft 0.22 en CPU con un entrenamiento LoRA real. La lectura de la cuantización de un modelo bitsandbytes está probada contra su objeto de configuración, todavía no en una GPU.
* `import-train` e `import-scalars` no escriben ningún registro `train_end`: un directorio o un archivo de registro no dice cómo terminó el entrenamiento.
* `import-train` está probado con el directorio de salida de un ajuste fino completo real (transformers 5.27, CPU).
* El panel dibuja la curva de pérdida a partir de la métrica llamada `loss`. Un registro que la llame de otro modo (por ejemplo `lm loss`) se guarda y se cuenta completo, pero su curva no se dibuja.

## 2. Llamadas a herramientas de un harness de agentes

### 2.1 Claude Code

```bash
vrsi hook claude-code STORE --settings [--run NAME]   # creates the store, prints the settings
vrsi hook claude-code STORE --flush  [--run NAME]     # write waiting tool calls into the log now
```

Combine el bloque `hooks` impreso con `.claude/settings.json` (proyecto) o `~/.claude/settings.json`. A partir de entonces:

* `PostToolUse`, `PostToolUseFailure` y `PermissionDenied` producen cada uno un registro `tool_call` con resultado `ok`, `error` o `denied`.
* Un registro contiene el nombre de la herramienta, el servidor MCP, el tipo de agente, el resultado, la duración medida por Claude Code, los tamaños de la entrada y del resultado, y hashes con clave de la entrada, el resultado, el id de sesión y el id de llamada. No se guardan la entrada, el resultado, el directorio de trabajo ni la ruta de la transcripción.
* El proceso del hook solo añade el registro preparado a `spool/` en el almacén (unos 50 ms, en segundo plano). Cuando Claude termina un turno (`Stop`) o acaba la sesión (`SessionEnd`), los registros en espera se escriben en el registro con cadena de hashes en un solo segmento. Hasta entonces no están en el registro, el panel ni las exportaciones; `--flush` los escribe de inmediato.
* El hook no imprime nada, siempre termina con estado 0 y se registra como `async`, así que no puede bloquear ni cambiar una llamada. Un fallo es una línea en `hook-errors.log` en el almacén.

No observable mediante estos eventos de hook y, por tanto, no registrado: una llamada que el usuario canceló mientras se ejecutaba, una llamada que el usuario rechazó en un diálogo de permisos y una llamada rechazada antes de que se ejecutara ningún hook (herramienta desconocida, entrada no válida). El hook no admite almacenes cifrados.

### 2.2 Un bucle de agente en Python u otro harness

```python
@rec.tool(server="local")            # returns and raises exactly what the tool does
def search(query): ...

rec.tool_call("search", harness="my-agent", outcome="ok", session=sid, call=cid,
              args=arguments, result=output, latency_ms=12.5)
```

`args` y `result` se convierten en hash con la clave del almacén, se miden y se descartan. Los datos sin forma JSON canónica no dejan ni hash ni tamaño.

**Llamadas a herramientas desde código (programmatic tool calling).** Cuando el modelo escribe un programa que llama a
sus herramientas (por ejemplo, el programmatic tool calling de la API de Claude), cada llamada vuelve igualmente a su
código para ejecutarse. Regístrela donde la ejecuta, con el llamador que indica la API:

```python
for block in response.content:
    if block.type == "server_tool_use":          # e.g. code_execution: the code run, its code as a keyed hash
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, via="direct")
    elif block.type == "tool_use":
        output = run_tool(block.name, block.input)
        from_code = block.caller.type != "direct"
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, result=output,
                      via="code" if from_code else "direct",
                      parent=block.caller.tool_id if from_code else None)
```

Las llamadas de una misma ejecución de código comparten entonces `parent`, que es igual al `call` del registro de esa
ejecución de código. El panel las cuenta por herramienta en la columna «Desde código»: sus resultados fueron al
programa, no al contexto del modelo. El decorador `@rec.tool` no puede saber cómo se hizo una llamada y omite `via`.

### 2.3 Límites

* Solo Claude Code tiene un adaptador de hook listo para usar. Otros harness llaman a `rec.tool_call` desde su propio hook o plugin.
* El hook de Claude Code ve cada llamada a herramienta que ejecuta Claude Code. Cuando un script que Claude ejecuta con Bash llama por sí mismo a programas o servicios, el hook registra una llamada `Bash`; lo que el script hizo dentro no está en el registro.
* Un almacén tiene un solo escritor a la vez. Apunte el hook a su propio almacén, no a uno en el que escribe un bucle en ejecución; una escritura que encuentra el almacén ocupado deja el spool para la siguiente.
* Los nombres de herramienta se guardan tal cual. No ponga datos personales en los nombres de herramienta que defina.

## 3. Resultados de evaluación

### 3.1 lm-evaluation-harness

```bash
lm_eval --model ... --tasks TASK --output_path out --log_samples
vrsi import-lm-eval STORE out/.../samples_TASK_<time>.jsonl --run sft-1 --artifact sha256:... --split dev
                    [--filter NAME] [--scores] [--task NAME]
```

Escribe un registro `eval` por métrica, con el resultado de cada documento, para el artefacto que usted nombre: los pesos o el adaptador evaluados. Debe estar ya registrado en la ejecución, por ejemplo mediante `import-train`. De cada línea solo se leen `doc_id`, el nombre del filtro y los valores de las métricas. Los documentos, los prompts y las respuestas no entran en el registro, y los id de documento se guardan como hashes con clave, igual que todos los id de elemento.

* `--split` es obligatorio: el archivo no puede decir si estos documentos se usaron para seleccionar (`dev`) o se reservaron (`holdout`).
* Una métrica cuyos valores son todos 0 o 1 se registra como aprobado o fallado por documento; cualquier otra, como una puntuación por documento. `--scores` mantiene todas las métricas como puntuaciones.
* Una métrica bajo un filtro de lm-eval distinto de `none` se registra como `metric@filter`.
* Una métrica sin un único número por documento (`bleu`, `perplexity`) se omite y se nombra en la salida. Los valores a nivel de corpus están en el `results_*.json` de lm-eval, que no se lee.
* Comprobado con archivos escritos por lm-eval 0.4.13.

### 3.2 Límites

* Los directorios de resultados de OpenCompass aún no se leen. Cualquier evaluador puede registrar mediante `rec.eval`.

## 4. Registros de experimentos de un bucle

### 4.1 Bucles autoresearch

Un bucle autoresearch deja que un agente de programación cambie un programa, ejecute un benchmark y conserve el cambio cuando el número mejoró. Su registro se importa a posteriori:

```bash
vrsi import-autoresearch STORE results.tsv     --run NAME [--metric COLUMN] [--higher-is-better] [--descriptions]
vrsi import-autoresearch STORE .auto/log.jsonl --run NAME [--descriptions]
```

* `results.tsv` es el archivo que `program.md` de karpathy/autoresearch indica al agente que escriba: columnas `commit`, la métrica (`val_bpb`), `memory_gb`, `status` (`keep`, `discard`, `crash`) y `description`. El archivo no dice qué columna es la métrica ni qué dirección es mejor: se toma la primera columna que no sea `commit`, `status` ni `description`, y un número menor cuenta como mejor, salvo que usted indique otra cosa.
* `.auto/log.jsonl` es el registro de pi-autoresearch. Nombra él mismo su métrica y su dirección. Una línea `config` inicia un nuevo segmento de línea base, como en la herramienta.

Lo que se escribe, todo marcado como importado:

* Un `artifact` de tipo `code` por experimento. **El registro no contiene el código, así que el id del artefacto es el hash de un nombre, no del código**: del id del commit cuando la fila tiene un commit propio; si no, del nombre de la ejecución y su número (pi-autoresearch solo hace commit de lo que conserva). La etiqueta dice cuál. El padre es el experimento conservado en último lugar antes de la fila; el registro no lo indica, así que `parents` se marca como inferido.
* Un `eval` por fila que contiene una medición: el único número que dio el benchmark, sobre un índice de elementos con un elemento. Una ejecución que se bloqueó no tiene medición y no recibe `eval`.
* Una `decision` por fila: `keep` como aceptación, cualquier otro estado como rechazo, con el número de ejecución y el estado en el motivo. La comparación registrada con una decisión es el par de mediciones únicas, así que indica `n` = 1. Una fila que volvió a medir el código conservado añade una segunda evaluación del mismo artefacto.

Lo que esto muestra y el registro solo no: `vrsi items STORE --metric val_bpb` lista cada medición en orden, cada decisión nombra las dos evaluaciones en que se basa, y cada una de ellas es una medición frente a una medición. vRSI no añade ninguna estimación del ruido.

### 4.2 Límites

* `results.tsv` se ejecutó sobre un archivo escrito por una sesión real: karpathy/autoresearch en el commit `228791fb`, conducido por opencode 2.6.7 el 2026-12-22 en una RTX 5070 Ti con 16 GB, una línea base y cuatro experimentos (tres conservados, dos descartados). `train.py` se cambió antes de la línea base para que funcionara en esa GPU: un lote más pequeño, y la atención de PyTorch en lugar del kernel precompilado, que no tiene compilación para ella. Los cinco valores guardados y las cinco decisiones coinciden con el archivo. No está en ese archivo: un experimento bloqueado. El lector se escribió según `program.md` de karpathy/autoresearch (a 2026-12-20).
* `.auto/log.jsonl` es experimental: escrito según el código fuente de pi-autoresearch 2.4.0 y probado con un archivo de registro construido a mano con la forma que escribe ese código. **Todavía no se ha ejecutado sobre un registro escrito por pi-autoresearch en una sesión real.**
* La importación es un registro hecho a posteriori. La cadena de hashes protege lo importado desde el momento de la importación; no puede mostrar si el archivo de registro se editó antes.
* La descripción de una fila es texto libre que escribió el agente; solo se guarda con `--descriptions`, en la etiqueta del artefacto, recortada a 200 caracteres.
* La `confidence` de pi-autoresearch es su propio número. Se copia en el motivo de la decisión y se nombra como tal; vRSI no la recalcula.
* No se importan: el uso de memoria, los tiempos, las métricas secundarias, las líneas de hooks, los motivos que dio el agente y la hora de cada experimento (los registros llevan la hora de la importación). La salida nombra lo que se omitió.
* En el modo de pi-autoresearch con varios objetivos solo se importa el número de `metric`.
* Un retroceso manual de la rama no se ve en ninguno de los dos registros; el padre inferido es entonces incorrecto para las filas siguientes.
* Se rechaza un registro en el que un mismo nombre de métrica es «menor es mejor» en una parte y «mayor es mejor» en otra.

## 5. Una búsqueda en curso

### 5.1 GEPA

GEPA (`gepa.optimize`, `optimize_anything`, el optimizador GEPA de DSPy) llama a los objetos de su lista `callbacks` en cada paso. El adaptador de vRSI es uno de esos objetos:

```python
from vrsi.adapters.gepa import GepaAdapter

with GepaAdapter("./vrsi-store", run="gepa-1") as adapter:      # kind="prompt" by default; "code", "skill" ...
    result = gepa.optimize(seed_candidate=..., trainset=..., valset=..., callbacks=[adapter], ...)
```

Solo escucha: nada de lo que hace llega a la búsqueda, y GEPA misma captura lo que lance un callback. Mientras la búsqueda se ejecuta se escribe:

* Un `artifact` por candidato y por propuesta, **también para una propuesta que GEPA rechaza**. El id es el SHA-256 del JSON canónico del candidato (nombre del componente y texto); el texto nunca se guarda. El propio archivo de estado de GEPA no conserva el texto de una propuesta rechazada, así que su hash solo existe si la ejecución se registró en vivo.
* Por propuesta: las puntuaciones del padre y de la propuesta sobre el mismo minilote, elemento por elemento (partición `search`), y la decisión de GEPA con el motivo que dio GEPA, por ejemplo «New subsample score 1.0 not better than old score 3.0» o «Passed acceptance ... but was not selected by the selection strategy».
* Por candidato añadido al conjunto de GEPA: su puntuación en cada elemento de validación en que se evaluó (partición `dev`).
* Por fusión: el candidato fusionado con ambos padres, y si se añadió.
* Al final: el candidato que GEPA devuelve como mejor frente a la semilla, con todos los demás candidatos puntuados en validación como familia de esa selección, y un registro `run_end`: resultado `done`, ese candidato, y las llamadas a la métrica y las iteraciones que usó GEPA. Cuando un error termina la búsqueda (el evento de error de GEPA dice que no continuará), `run_end` dice `error` con el nombre de la clase de la excepción.

Los eventos de GEPA no incluyen su presupuesto (`max_metric_calls` y las demás condiciones de parada). Para registrarlo, páselo con el adaptador: `GepaAdapter(store, run=..., budget={"evals": 500})`. La vista general muestra entonces qué parte de él usó la ejecución.

El seguimiento de GEPA con W&B y MLflow muestra estos números; aquí cada uno es una línea de un registro encadenado por hashes que cualquiera puede recalcular: `vrsi verify`, `vrsi compare`, `vrsi items STORE --metric score`.

Para una ejecución terminada que no se registró en vivo, `tools/replay/import_gepa_state.py` lee el `gepa_state.bin` de GEPA; un candidato recibe el mismo id de artefacto por ambos caminos.

### 5.2 Límites

* Ejecutado con GEPA 0.1.4 con una búsqueda real de `gepa.optimize` sobre una tarea de juguete sin modelo de lenguaje: una propuesta por iteración, varias propuestas por iteración con una estrategia de selección, y fusiones. Las puntuaciones de validación, el linaje y el mejor candidato del almacén coinciden con lo que devuelve GEPA (`tests/adapters/test_gepa_live.py`; la CI lo ejecuta en los trabajos con los extras `all`, que instalan GEPA 0.1.4; en otros lugares se ejecuta donde GEPA esté instalada). **Todavía no se ha ejecutado con un modelo de lenguaje, mediante `optimize_anything` ni dentro de DSPy.**
* No se registran: prompts, salidas del modelo, trayectorias, el conjunto de datos reflexivo, el coste de tokens y el presupuesto, una evaluación de minilote tras la que GEPA no hizo propuesta, ni las puntuaciones de minilote de una fusión.
* Las puntuaciones de una iteración se leen del propio registro que GEPA hace de ella (`state.full_program_trace`) cuando la iteración termina. Si ese registro y los eventos de la iteración no concuerdan, no se escribe nada de la iteración y el fallo se cuenta en `adapter.errors`.
* Dos candidatos con el mismo texto son un solo artefacto; conserva los padres con los que se registró por primera vez.
* Los id de los ejemplos de entrenamiento y validación se guardan como hashes con clave; `public_ids=True` los guarda en claro.
* Un ejemplo que se extrae dos veces en un minilote se registra una vez (su primera puntuación), como en el importador del archivo de estado.

## 6. Un archivo de evaluaciones

### 6.1 Marcador de PenguinHarness

PenguinHarness mantiene un `scoreboard.yaml` por Benchmark. Cada entrada es una evaluación de una versión de Agent State: el modelo en que se ejecutó y, por Case, la puntuación de cada Run (0 a 100) junto a promedios que escribió el modelo. PenguinHarness muestra esos promedios tal como están escritos; su lector indica que nada los recalcula. El archivo se importa a posteriori:

```bash
pip install "vrsi[yaml]"                                  # reading YAML needs PyYAML
vrsi import-penguin STORE scoreboard.yaml --run NAME [--agent ID] [--model PROVIDER/MODEL_ID@THINKING] [--split dev]
```

Una ejecución del almacén recoge las evaluaciones de un agente con una configuración de modelo, porque las puntuaciones de distintos agentes o modelos no miden lo mismo. Cuando el archivo contiene varios, la orden se detiene y los lista; elija con `--agent` y `--model`.

Lo que se escribe, todo marcado como importado:

* Un `artifact` de tipo `other` por versión de Agent State. **El marcador no contiene ningún contenido de una versión, así que el id del artefacto es el hash de un nombre** (id del agente y versión); la etiqueta lo dice. El padre es la versión distinta evaluada en último lugar antes de la primera evaluación de la versión; el archivo no lo indica, así que `parents` se marca como inferido.
* Un índice de elementos por cada lista distinta de id de Case.
* Por evaluación, un `eval` por posición de Run, con la puntuación de ese Run para cada Case que la tenga. `seed` contiene la posición del Run en la lista del Case (1, 2, ...): PenguinHarness no tiene semillas, y la posición es lo que distingue los Runs de una evaluación. `evaluator` contiene la configuración del modelo.

**No se guarda ningún promedio del archivo.** Cada media del almacén se calcula a partir de las puntuaciones de los Runs, así que `vrsi items STORE --metric score` y `vrsi compare` se basan en números que cualquiera puede recalcular. La orden también imprime cuántos promedios del archivo difieren del promedio de las puntuaciones que representan en más del redondeo que prescribe PenguinHarness (dos decimales): la puntuación de un Case frente a sus Runs, la puntuación de una evaluación frente a las puntuaciones de sus Cases. Cuenta; no rechaza ni corrige nada.

### 6.2 Límites

* Experimental: escrito según el formato de marcador de `@penguinharness/rsi-workbench` 0.2.0 (su lector `scoreboard.ts` y sus Skills) y probado con el marcador del Benchmark de ejemplo que trae ese paquete, que su propio texto llama datos de ejemplo, y con archivos construidos a mano. **Todavía no se ha ejecutado sobre un marcador escrito por una evaluación real de PenguinHarness.**
* No se escribe ninguna `decision`. El archivo contiene evaluaciones, no decisiones: si una versión fue aceptada no consta en él, y un candidato que PenguinHarness rechazó nunca entra en él.
* La importación es un registro hecho a posteriori. La cadena de hashes protege lo importado desde el momento de la importación; no puede mostrar si el archivo se editó antes.
* Importar de nuevo el mismo archivo añade sus evaluaciones una segunda vez. Importe un marcador una sola vez, en una ejecución nueva.
* No se importan: coste, duración, id de sesión, resúmenes ni la hora de cada evaluación (los registros llevan la hora de la importación; se conserva el orden del archivo).
* Una entrada que el propio lector de PenguinHarness descarta por no tener la forma correcta se omite con las mismas reglas, igual que una entrada que lista un Case dos veces. La orden imprime cuántas.
* El emparejamiento del Run 1 con el Run 1 en una comparación de dos versiones sigue la posición en el archivo; los Runs son repeticiones independientes, así que otro emparejamiento es igual de válido.

## 7. Programas de una búsqueda evolutiva

OpenEvolve y ShinkaEvolve guardan lo que produjo una búsqueda como un conjunto de programas: cada uno con un id, su código, el id de su padre y los números que devolvió su evaluación. Ambos se importan a posteriori, en los mismos registros.

```bash
vrsi import-openevolve STORE out/checkpoints/checkpoint_100 --run NAME [--trace out/evolution_trace.jsonl] [--metric combined_score] [--lower-is-better]
vrsi import-shinka     STORE results/programs.sqlite        --run NAME
```

Lo que se escribe, todo marcado como importado:

* Un `artifact` de tipo `code` por programa. **El id es el SHA-256 del código del programa**, que ambos frameworks guardan. Dos programas con el mismo código son un solo artefacto. El padre es el que anotó el framework.
* Un `eval` por programa y métrica: el número que guardó el framework, sobre un índice de elementos con un elemento. **Estos frameworks guardan un número por programa, no un resultado por caso de prueba**, así que una comparación de dos programas se basa en una medición por lado (`n` = 1). vRSI no añade ninguna estimación del ruido.
* Un programa cuya evaluación **falló antes de obtener una puntuación** recibe un `eval` de la métrica principal con su `outcome` (`error` o `timeout`; el tipo de error donde los archivos lo nombran) y sin número, de modo que se cuenta como fallido y nunca como una puntuación de 0.
* Una `decision` para el programa que el framework sigue como su mejor (`best_program_id`), frente al antepasado más antiguo de él que contienen los archivos.

Ninguno de los dos frameworks escribe en estos archivos su presupuesto (iteraciones, generaciones, límite de coste de la API) ni cómo terminó la ejecución, así que para ellos no se registra ni `run.budget` ni `run_end`.

### 7.1 OpenEvolve

Un directorio de checkpoint contiene los programas **que están en la población en ese momento**. Un programa que el límite de población eliminó ya no está, y un programa del checkpoint puede nombrar a un padre que ya no está; la orden imprime cuántos lo hacen.

Si la ejecución tenía `evolution_trace.enabled: true`, pase su `evolution_trace.jsonl` con `--trace`. Cada una de sus líneas nombra un padre, un hijo y las métricas de ambos, así que los programas que el checkpoint perdió vuelven con sus puntuaciones y su lugar en el linaje. La traza contiene su código solo cuando la ejecución fijó `include_code: true`; sin ello, ese programa se registra por su id (el id del artefacto es entonces el hash de un nombre, y la etiqueta lo dice).

Se importa una métrica, `combined_score`, salvo que nombre otra con `--metric`. OpenEvolve ordena por `combined_score` y un valor mayor es mejor; para otra métrica los archivos no dicen qué dirección es mejor, así que indíquelo con `--lower-is-better` cuando corresponda.

OpenEvolve guarda `{"error": 0.0}` para un programa cuya evaluación lanzó una excepción, con `"timeout": true` cuando se quedó sin tiempo. Ese programa se registra como fallido (`outcome` `error` o `timeout`). Donde los artefactos del evaluador están activados, `error_type` en el `artifacts_json` del programa da el tipo de error (el nombre de la clase de una excepción, o `crash`, `memory_limit` ...); el mensaje de error no se lee.

### 7.2 ShinkaEvolve

`programs.sqlite` guarda todos los programas de la ejecución, correctos o no. Por programa se importan dos métricas tal como están guardadas: `combined_score` y `correct` (si el programa superó la validación de la tarea). La copia del primer programa que ShinkaEvolve hace para otra isla es el mismo código y no se evaluó de nuevo; no añade artefacto ni medición. La base de datos se abre en solo lectura.

ShinkaEvolve también escribe qué programas puso en el prompt junto al padre (`archive_inspiration_ids`, `top_k_inspiration_ids`). Se convierten en la lista `shown` del artefacto: lo que se mostró al modelo, además del padre, cuando escribió el programa. Solo se enumeran programas ya registrados, nunca el propio programa ni su padre; cuando dos programas tienen el mismo código, son un solo artefacto y se enumeran una vez.

Un programa cuya evaluación falló se guarda con `combined_score` 0.0 y `correct` false. Las versiones recientes lo marcan en los metadatos del programa (`evaluation_failed`); ese programa se registra como fallido (`outcome` `error`) en lugar de con esos dos números. Una propuesta que no produjo ningún programa (el `attempt_log` de ShinkaEvolve) no tiene candidato que registrar y no se lee.

### 7.3 Seguir una búsqueda en marcha: `vrsi watch`

`vrsi watch` lee los mismos archivos **mientras la búsqueda se ejecuta**, desde un proceso propio a su lado, y registra lo nuevo unos segundos después de que el framework lo escriba:

```bash
vrsi watch STORE openevolve out                     --run NAME [--interval 5] [--metric combined_score] [--lower-is-better]
vrsi watch STORE shinka     results/programs.sqlite --run NAME [--interval 5]
```

* **La búsqueda no se modifica.** No se importa nada en ella, no se añade nada a su configuración y no se escribe nada en su directorio. El observador lee los archivos cada `--interval` segundos (5 por defecto); la base de datos se abre en solo lectura. Deténgalo con Ctrl+C (o SIGTERM): se detiene entre dos lecturas y cierra el almacén limpiamente. `--once` lee una vez y se detiene.
* **Ve estados que el framework elimina después.** En OpenEvolve lee cada `checkpoints/checkpoint_<N>` según aparece, el más antiguo primero, en cuanto su `metadata.json` está completo (OpenEvolve escribe ese archivo el último). Un programa que un checkpoint posterior ya no contiene se registra igualmente, con su código y su lugar en el linaje; leer solo el último checkpoint tras la ejecución lo pierde. También se lee `evolution_trace.jsonl` cuando existe. En una ejecución de OpenEvolve 0.4.1 con la tarea de juguete (30 iteraciones, un checkpoint cada 3, límite de población 6, traza desactivada) el observador registró 27 de los 31 programas y 7 cambios del mejor programa; el último checkpoint solo contiene 6 programas.
* **Cada cambio del mejor programa es una decisión**, con el momento en que se vio: una `decision` cada vez que cambia el programa que el framework sigue como mejor, frente a su ancestro registrado más antiguo (puerta `<framework>-best-program`).
* **Los registros se marcan como `obs`** (tomados mientras la ejecución continuaba), no `imp`; el registro `adapter` dice que llegaron a través de archivos (`via` = `files`).
* **No guarda ningún archivo de estado.** El registro dice lo que está registrado: una medición solo se escribe cuando la ejecución aún no tiene tantas mediciones de ese código y esa métrica como dan los archivos. Un observador detenido puede iniciarse de nuevo con el mismo comando y solo escribe lo nuevo; lo mismo vale para `vrsi import-openevolve` y `vrsi import-shinka` ejecutados otra vez sobre los mismos archivos.
* Mientras se ejecuta, el observador tiene el bloqueo de escritura del almacén, como cualquier `Recorder`; dele un almacén propio (o al menos una ejecución propia). El panel y otros lectores funcionan al mismo tiempo.

### 7.4 Límites

* Ejecutado con OpenEvolve 0.4.1 y ShinkaEvolve 0.0.8 (PyPI `shinka-evolve`): una búsqueda real con cada uno sobre una tarea de juguete, 12 iteraciones con `openevolve-run` y 10 generaciones con `ShinkaEvolveRunner`, con un sustituto local del modelo de lenguaje que responde a cada petición con una edición fija. El checkpoint, la traza y la base de datos que escribieron esas ejecuciones son los datos de prueba (`tests/adapters/data`). **Todavía no se ha ejecutado sobre la salida de una búsqueda con un modelo de lenguaje real o una tarea real.** En ShinkaEvolve estaban desactivados los embeddings, las metarrecomendaciones y la evolución de prompts.
* La importación es un registro hecho a posteriori. La cadena de hashes protege lo importado desde el momento de la importación; no puede mostrar si los archivos se editaron antes. `vrsi watch` reduce ese hueco a un intervalo; no lo cierra.
* Importar u observar de nuevo los mismos archivos no escribe nada nuevo. Un archivo que el framework cambia en el sitio después de leerlo (una fila de programa actualizada más tarde) no se vuelve a leer: se mantiene lo registrado primero.
* `vrsi watch` se ejecutó junto a una búsqueda de OpenEvolve 0.4.1 en marcha con la tarea de juguete de arriba. ShinkaEvolve solo se observó en pruebas que añaden filas a una copia de la base de datos de la ejecución real, no junto a un `ShinkaEvolveRunner` en marcha.
* No se escribe ninguna decisión por programa: ninguno de los dos frameworks acepta o rechaza un programa concreto, añade cada programa evaluado a su población. La única decisión registrada es la elección del mejor programa por parte del framework.
* No se importan: prompts, respuestas del modelo, descripciones y diffs de los cambios, artefactos y comentarios de texto del evaluador, embeddings, islas, archivos y rejillas de características, nombres de modelos, uso de tokens, coste ni tiempos. En ShinkaEvolve tampoco las métricas públicas y privadas, que son mapas libres que define la tarea. En OpenEvolve, ninguna métrica salvo la elegida.
* La traza de OpenEvolve se lee como JSONL sin comprimir; no se leen sus formas JSON, HDF5 y comprimida ni su archivo de iteraciones fallidas.
* Un programa cuyo código es igual al de su padre es el mismo artefacto que el padre.

## 8. Muestras de validación a lo largo de los pasos de un entrenamiento

### 8.1 verl

Con `trainer.validation_data_dir` configurado, verl escribe `<global step>.jsonl` en ese directorio en cada validación: una línea por muestra generada con `input` (el prompt), `output`, `gts`, `score` (la recompensa de la muestra) y los números adicionales que devolvió la función de recompensa. El directorio se importa a posteriori:

```bash
vrsi import-verl STORE path/to/validation_data_dir --run NAME [--metric score] [--lower-is-better]
vrsi items STORE --run NAME --metric score      # each sample over the steps
```

Lo que da es el recorrido de cada muestra de validación a lo largo del entrenamiento: mal en el paso 0, bien a partir del paso 100, mal de nuevo en el paso 200. No importa ninguna curva de pérdida ni de recompensa.

Lo que se escribe, todo marcado como importado:

* Las líneas no llevan ningún id que acompañe a una muestra a lo largo de los pasos (verl 0.11.0.dev escribe un `uid`, pero es un valor nuevo en cada validación), así que **una muestra se reconoce por su prompt**: el id del elemento es el SHA-256 del texto de `input`, guardado como seudónimo con clave como todo id de elemento. El prompt, la salida y la respuesta correcta nunca se guardan. Los archivos pueden listar las muestras en distinto orden en cada paso; el mismo conjunto de prompts es un único índice de elementos.
* Un `artifact` de tipo `weights` por paso. **Los archivos no contienen pesos, así que el id del artefacto es el hash de un nombre** (nombre de la ejecución y paso); la etiqueta lo dice. El padre es el paso anterior del directorio; los archivos no lo indican, así que `parents` se marca como inferido.
* Un `eval` por paso con el número de cada muestra. Cuando un prompt aparece varias veces en un paso (`val_kwargs.n` mayor que 1, o un prompt que está dos veces en los datos), cada aparición adicional va a un `eval` adicional, y `seed` contiene la posición de la aparición (1, 2, ...).

### 8.2 Límites

* Ejecutado sobre archivos que escribió un entrenamiento de verl: verl 0.11.0.dev en el commit `531dd74a` (2026-12-22), `main_ppo` con GRPO sobre GSM8K, Qwen2.5-0.5B-Instruct, 6 pasos de entrenamiento en una RTX 5070 Ti con 16 GB; cuatro archivos de 100 líneas. Se leyó cada línea, y las 400 puntuaciones guardadas coinciden con los archivos línea por línea. **En esa ejecución verl puntuó cada muestra con 0**: su evaluador de GSM8K solo acepta una respuesta con la forma `#### number`, que este modelo pequeño no escribe. Ceros iguales no muestran que una puntuación fuera a la muestra correcta, así que eso se comprobó en los mismos archivos con el campo `score` recalculado por el propio evaluador de GSM8K de verl en su modo `flexible`: 162 de las 400 puntuaciones son 1, las 400 puntuaciones guardadas coinciden con los archivos, y un emparejamiento desplazado una línea diferiría en 198 lugares. No ejecutado: un entrenamiento de verl cuyas propias puntuaciones difieran entre muestras, otras funciones de recompensa, `val_kwargs.n` mayor que 1, los demás entrenadores de verl. El importador se escribió primero según el código fuente de verl 0.9.0 (`RayPPOTrainer._write_generations`).
* Dos muestras distintas con el mismo texto de prompt no se pueden distinguir; se leen como dos apariciones de una misma muestra.
* Una muestra cuyo prompt cambia entre pasos (por ejemplo, un prompt de sistema que lleva la fecha) es una muestra distinta en cada paso y no tiene recorrido.
* No se escribe ninguna `decision`: verl no toma ninguna. La importación es un registro hecho a posteriori; la cadena de hashes protege lo importado desde el momento de la importación.
* Se importa un número por muestra: `score`, o el campo nombrado con `--metric`. No se importan: la salida generada, la respuesta correcta ni los demás campos. Un valor que verl escribió como texto (lo hace con algunos tipos numéricos de los extras de la función de recompensa) no se lee como número; esas líneas se cuentan como omitidas.
* Importar de nuevo el mismo directorio añade sus mediciones una segunda vez. Impórtelo una sola vez, en una ejecución nueva.
