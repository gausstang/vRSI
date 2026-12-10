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

### 2.3 Límites

* Solo Claude Code tiene un adaptador de hook listo para usar. Otros harness llaman a `rec.tool_call` desde su propio hook o plugin.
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
