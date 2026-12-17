# Plantillas: conectar y mostrar un tipo de bucle RSI

[English](../templates.md) · [简体中文](../zh-CN/templates.md) · [日本語](../ja/templates.md) · [한국어](../ko/templates.md) · **Español** · [Deutsch](../de/templates.md) · [Français](../fr/templates.md)

Los bucles RSI son distintos: uno reescribe prompts, otro entrena pesos, otro es un arnés de agente que llama herramientas. Una **plantilla** describe un tipo de bucle: qué adaptadores lo informan y qué etapas tiene su diagrama. Es un solo archivo CSV y contiene únicamente datos: ni código, ni fórmulas, ni nada sobre una máquina concreta. Elegir una plantilla no cambia nada en el bucle; vRSI sigue limitándose a registrar y mostrar lo que el bucle informa.

## 1. Usar una plantilla

```bash
vrsi template list                               # built-in templates and yours
vrsi template show hf-lora                       # sources, adapters on this machine, stages
vrsi template use hf-lora ./store --run exp-1    # record the template for the run
```

`vrsi template use` escribe en la ejecución un registro `template` (el identificador de la plantilla y el SHA-256 de su contenido) y, para las fuentes que llaman ellas mismas al registrador, un registro `adapter` con lo que la plantilla dice que informan. Después imprime, por fuente, qué hacer a continuación. Una plantilla nunca instala ni descarga un adaptador:

| se muestra como | significado |
|---|---|
| integrado | el adaptador viene con vRSI; la línea muestra la orden que ejecutar o la llamada en Python |
| instalado | un paquete que usted instaló registra el adaptador. Su código solo se carga cuando usted lo nombra: `vrsi.attach(..., allow=["name"])` |
| sin adaptador | nada en esta máquina informa de esa fuente. La línea muestra la orden `vrsi adapter new ...` que inicia uno con el [SDK de adaptadores](adapter-sdk.md). La ejecución sigue registrando lo que informan las demás fuentes |

En Python, `vrsi.attach` hace lo mismo y devuelve el registrador y los objetos adaptador:

```python
import vrsi

with vrsi.attach("hf-lora", "./store", run="exp-1") as run:
    trainer.add_callback(run.adapter("trainer"))   # trainer: your transformers.Trainer
    trainer.train()

with vrsi.attach("generic", "./store", run="exp-2") as run:
    a = run.rec.artifact("prompt v1", kind="prompt")   # run.rec is a vrsi.Recorder in observe mode
```

El panel dibuja con su plantilla toda ejecución configurada desde una: sus cajas, flechas, posiciones e iconos, con las cifras de los registros de la ejecución (`vrsi serve`, `vrsi report`). Usa exactamente la versión que la ejecución registró; si esta máquina no la tiene, lo dice y no dibuja nada a partir de otra. El diagrama deducido solo de los registros sigue debajo.

## 2. Plantillas integradas

| plantilla | bucle | adaptadores | estado |
|---|---|---|---|
| `generic` | un bucle que llama él mismo al registrador: proponer, candidatos, evaluar, comparar, decidir, aceptados | `record-api` | `experimental` |
| `selftrain` | un bucle que entrena sus propios pesos siguientes; etapas de entrenamiento opcionales, mediante el callback de Hugging Face | `record-api`, `hf-trainer` | `experimental` |
| `hf-lora` | un entrenamiento con Hugging Face Trainer y LoRA / QLoRA; se puede importar un directorio de adaptador terminado | `hf-trainer`, `peft-dir` | `experimental` |
| `claude-code` | llamadas a herramientas de una sesión de Claude Code, por resultado | `claude-code` | `experimental` |
| `sft-data` | ajuste fino supervisado con una receta de datos por ronda: datos, entrenamiento, pesos, evaluación, decisión; el entrenamiento y la evaluación se pueden importar desde archivos | `record-api`, `hf-trainer`, `train-dir`, `scalar-log`, `lm-eval-samples` | `experimental` |
| `kernel-opt` | optimización de kernels: versiones del kernel, corrección y latencia por forma de prueba, decisión, corrección en formas de holdout ([guía](kernel-optimisation.md)) | `record-api` | `experimental` |

Las seis están marcadas `experimental`: sus adaptadores se probaron (véase [Registro del entrenamiento y de las llamadas a herramientas](adapters.md)), pero ninguna plantilla se ha ejecutado aún de principio a fin contra una versión concreta de un framework. Una plantilla pasa a `verified` solo cuando `tested_with` nombra esa versión.

## 3. Sus propias plantillas

```bash
vrsi template new my-loop --from generic         # your copy, version 1
vrsi template export my-loop my-loop.csv         # edit this file in a spreadsheet or an editor
vrsi template validate my-loop.csv               # lists every problem, saves nothing
vrsi template import my-loop.csv                 # saved as version 2
vrsi template show my-loop --store ./store --run exp-1   # the stages with the numbers of a run
```

Sus plantillas se guardan en un directorio suyo (`VRSI_TEMPLATES`; si no, `vrsi/templates` bajo su directorio de configuración; `--library DIR` para una sola orden). Guardar nunca sobrescribe: cada importación es un archivo nuevo `<id>/<number>-<hash>.csv`, y el número más alto es la versión actual. Las plantillas integradas son de solo lectura; cópielas con un identificador nuevo para cambiarlas. Compartir una plantilla es enviar ese único archivo CSV.

## 4. El archivo

Una fila cuya única celda es `[name]` inicia una sección, la fila siguiente es su encabezado y las filas posteriores son sus datos. Se aceptan coma, punto y coma y tabulador como separador, con o sin marca de orden de bytes, de modo que el archivo sobrevive a una hoja de cálculo en cualquier configuración regional.

```
[template]
key,value
format,vrsi-template/1
id,my-loop
name,t_name

[sources]
source,adapter,via,required,observes,roles
loop,record-api,api,yes,artifact eval decision,

[stages]
stage,label,record_type,where,expected,icon,x,y,group
candidate,s_candidate,artifact,,yes,,0,0,
accepted,s_accepted,decision,verdict=accept,optional,,1,0,

[edges]
from,to,kind,label
candidate,accepted,flow,

[tiles]
stage,metric,field,unit,order
candidate,count,,,1

[labels]
key,en,zh-CN,ja,ko,es,de,fr
t_name,My loop,,,,,,
s_candidate,Candidates,,,,,,
s_accepted,Accepted,,,,,,
```

| sección | columnas | significado |
|---|---|---|
| `[template]` | `key,value` | `format`, `id`, `name` (una clave de etiqueta); opcionales `family`, `status`, `tested_with` |
| `[sources]` | `source,adapter,via,required,observes,roles` | una fila por cada punto donde se observa el bucle: nombre del adaptador, cómo se conecta, si la plantilla lo necesita, los tipos de registro (y roles de llamadas al modelo) que informa |
| `[params]` | `source,param,type,required,default` | ajustes opcionales de una fuente: `str`, `int`, `float`, `bool` o `path`. Un `path` no tiene valor predeterminado, pues pertenece a una máquina |
| `[stages]` | `stage,label,record_type,where,expected,icon,x,y,group` | cajas del diagrama: el tipo de registro que contiene la caja, un filtro opcional, si se espera que el bucle lo informe, la posición |
| `[edges]` | `from,to,kind,label` | flechas entre cajas: `flow`, `feedback` o `about` |
| `[tiles]` | `stage,metric,field,unit,order` | cifras mostradas en una caja: `count`, o `latest`, `mean`, `min`, `max`, `sum` de un campo numérico |
| `[labels]` | `key,en,zh-CN,ja,ko,es,de,fr` | todos los textos mostrados, en hasta siete idiomas; el inglés es obligatorio y los demás recurren a él |
| `[icons]` | `icon,path` | sus propias imágenes para las etapas: un nombre y la ruta de un archivo PNG o JPEG en su máquina |
| `[alerts]` | `alert,label,level,on,stage,from,to,metric,field,is,op,value` | sus propias reglas para marcar una etapa o una flecha en el panel (sección 4.1) |

vRSI incluye un conjunto de iconos; `vrsi template show` de una plantilla integrada muestra sus nombres en la columna `icon`. Para un icono propio, añada una fila a `[icons]` con un nombre y la ruta de un archivo PNG o JPEG (256 KiB como máximo; una ruta relativa parte de su biblioteca de plantillas) y use ese nombre en `[stages]`. vRSI solo lee el archivo; el que no pueda mostrar se indica en la página y se sustituye por el icono predeterminado.

### 4.1 Sus propias reglas: `[alerts]`

vRSI registra y muestra; no tiene ninguna regla que diga cuándo una ejecución está en problemas, y sus plantillas
integradas tampoco. Si quiere que el panel marque algo, escriba usted la regla en la sección `[alerts]` de su
plantilla. La máquina de estados de la ejecución ([debugging.md](debugging.md), sección 11) lista entonces cada regla
con el número que leyó, y colorea la etapa o la flecha de una regla que se cumple. La página dice que son las reglas
del autor de la plantilla. Una regla solo cambia lo que se muestra. Nunca detiene, condiciona ni modifica su bucle.

Una regla lee **un número** de los registros de la ejecución, lo compara con **un valor fijo** y nombra un nivel.

| columna | significado |
|---|---|
| `alert` | nombre de la regla, único en el archivo |
| `label` | clave en `[labels]`: el texto que se muestra para la regla |
| `level` | `info`, `warn` o `alarm`: azul, ámbar o rojo. Usted elige; vRSI no le atribuye ningún significado |
| `on` | qué lee la regla: `stage`, `move`, `quiet` o `streak` (abajo) |
| `op`, `value` | la comparación: `lt` <, `le` ≤, `gt` >, `ge` ≥, `eq` =, `ne` ≠, y el número con el que comparar |

| `on` | lee | celdas que usa |
|---|---|---|
| `stage` | un número de una etapa, exactamente como lo muestra un mosaico | `stage`, `metric` (`count`, `latest`, `mean`, `min`, `max`, `sum`), `field` (no para `count`) |
| `move` | cuántas veces el registro pasó directamente de una etapa a otra | `from`, `to` |
| `quiet` | segundos desde el último registro de la ejecución, o de una etapa | `stage` (opcional) |
| `streak` | cuántos de los últimos registros de una etapa, seguidos, tienen un texto dado en un campo; `!text` significa cualquier cosa menos ese texto | `stage`, `field`, `is` |

Las celdas que un tipo de regla no usa quedan vacías. Ejemplo:

```
[alerts]
alert,label,level,on,stage,from,to,metric,field,is,op,value
low,a_low,warn,stage,evaluate,,,latest,mean,,lt,0.6
rej,a_rej,alarm,streak,decide,,,,verdict,!accept,ge,3
back,a_back,info,move,,evaluate,candidate,,,,gt,0
quiet,a_quiet,alarm,quiet,,,,,,,gt,600
```

La primera regla se cumple mientras la última evaluación tenga una media inferior a 0,6; la segunda, cuando las tres
últimas decisiones no fueron `accept`; la tercera, en cuanto a una evaluación le siguió directamente un nuevo
candidato; la cuarta, cuando no llegó ningún registro durante diez minutos.

* Una regla cuyo número aún no existe (una media sobre ningún registro) se muestra como *nada que leer todavía*. Ni se
  cumple ni deja de cumplirse.
* Una regla `quiet` solo la evalúa el panel en vivo: necesita la hora de lectura. El informe sin conexión y el
  deslizador para mirar atrás no la evalúan. Para ella, la página en vivo vuelve a leer la máquina de estados cada
  30 segundos.
* No hay reglas por ronda («sin mejora en N rondas»): el formato de datos no nombra rondas. `streak` sobre las
  decisiones es lo más cercano que permiten los registros.
* Las reglas forman parte de la versión de la plantilla: una plantilla con otras reglas tiene otro hash. Una
  plantilla sin `[alerts]` conserva el hash que tenía antes de que existiera esta sección.
* Las reglas las lee el panel de la máquina que tiene la plantilla. No se envían al nodo central.

## 5. Reglas del archivo

- La lectura es estricta. Una sección, columna, clave, tipo de registro o campo desconocidos, o una referencia a una etapa, fuente o etiqueta que el archivo no define, invalida todo el archivo. De un archivo no válido no se guarda nada, y cada problema se lista con sección, fila y columna.
- Una celda que una hoja de cálculo ejecutaría como fórmula (empieza por `=`, `+`, `-` o `@`, también en ancho completo) se rechaza, no se escapa. Solo las columnas numéricas pueden empezar con signo menos.
- `where` admite solo igualdad, sobre campos de texto del tipo de registro: `role=proposer`, `verdict=accept`, `kind=adapter`; varias condiciones se unen con `;`.
- Una cifra es un hecho directo de los registros de su caja. `field` es un campo numérico del tipo de registro, o `map.key` como `metrics.loss`. Sin valor, la cifra queda vacía, nunca 0.
- El hash del contenido cubre las filas, no el formato: volver a guardar con otro separador, otras comillas u otro orden de filas no lo cambia. El registro `template` del log lleva este hash, así que un lector puede saber con qué versión se configuró una ejecución.
- Límites: 1 MiB por archivo, 500 etapas, 2000 aristas, 2000 caracteres por celda.

## 6. Lo que aún no existe

- La página aún no puede editar plantillas; cámbielas con export e import.
- Aún no hay plantilla para GEPA, ACE, OpenEvolve, ShinkaEvolve ni LLaMA-Factory: necesitan adaptadores que todavía no existen.
- No hay ninguna orden que vigile un directorio de archivos que escribe un bucle.
