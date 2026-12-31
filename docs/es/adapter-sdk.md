# SDK de adaptadores: conecte su bucle a vRSI

[English](../adapter-sdk.md) · [简体中文](../zh-CN/adapter-sdk.md) · [日本語](../ja/adapter-sdk.md) · [한국어](../ko/adapter-sdk.md) · **Español** · [Deutsch](../de/adapter-sdk.md) · [Français](../fr/adapter-sdk.md)

Un adaptador se sitúa junto a un bucle de RSI e informa de lo que hizo el bucle. Nunca participa en él. Con este SDK, un adaptador es una clase pequeña: usted declara lo que puede ver, escribe un método por cada evento de su bucle, y un kit de pruebas comprueba que cumple las reglas. Los adaptadores incluidos en vRSI se describen en [Registro del entrenamiento y de las llamadas a herramientas](adapters.md).

## 1. Empezar con dos comandos

```bash
vrsi adapter new my-loop          # writes my_loop_adapter.py and test_my_loop_adapter.py
python test_my_loop_adapter.py    # or: pytest test_my_loop_adapter.py
```

```text
declaration              pass
loop_repeatable          pass
same_result              pass
no_errors                pass
log_valid                pass
declared_types           pass
numbers_match            pass
survives_write_failure   pass
survives_missing_store   pass
no_network               pass
```

La prueba pasa tal como se genera, con un pequeño bucle de sustitución. Lo que queda: reemplazar ese bucle por una llamada al suyo y rellenar los hooks con lo que su bucle comunica.

## 2. La clase del adaptador

```python
from vrsi.sdk import Adapter

class MyLoopAdapter(Adapter):
    name = "my-loop"
    via = "callback"                              # callback | files | protocol | api
    observes = ("artifact", "eval", "decision")   # what this adapter can report

    def on_start(self, item_ids):
        self.dev = self.rec.item_index("dev", item_ids)

    def on_candidate(self, text, parent_text, results, accepted):
        parent = self.rec.artifact(parent_text, kind="prompt")
        cand = self.rec.artifact(text, kind="prompt", parents=[parent])
        self.rec.eval(cand, self.dev, results, metric="acc")
        self.rec.decide(cand, "accept" if accepted else "reject", base=parent, metric="acc")
```

Dentro de un hook, `self.rec` es un `vrsi.Recorder`: están disponibles todas las llamadas de registro de la biblioteca. Los argumentos con nombre del adaptador se pasan al registrador (`run`, `name`, `metrics`, `labels`, `seed`, `background`, `encrypt`, etc.).

| atributo | significado |
|---|---|
| `name` | identificador corto; se escribe en el registro |
| `via` | dónde se conecta el adaptador: `callback` (un callback del framework), `files` (archivos que escribe el bucle), `protocol` (tráfico entre el bucle y un servicio), `api` (llamadas que hace el propio bucle) |
| `observes` | tipos de registro que comunica: `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` |
| `roles` | opcional, con `model_call`: `proposer`, `evaluator`, `judge`, `other` |
| `version` | texto de versión opcional |
| `source` | `"obs"` (por defecto) para un adaptador que observa un bucle en ejecución; `"imp"` para uno que lee lo que dejó un bucle terminado |

## 3. El contrato

- **Solo derivación.** El adaptador registra en modo observe; el modo reuse se rechaza. Todo método `on_...` devuelve `None`, devuelva lo que devuelva su cuerpo, así que nada vuelve al bucle.
- **Un fallo nunca llega al bucle.** Una excepción dentro de un método `on_...`, un disco lleno o un almacén que no se puede abrir se anotan en el log y se cuentan en `adapter.errors`; el bucle continúa. Con `strict=True` se lanza la excepción; úselo durante el desarrollo.
- **Alcance declarado.** `observes` se escribe en el registro como un registro `adapter` ([formato de datos §6.2](data-format.md)). Una etapa que el adaptador no enumera queda fuera de su alcance; una etapa enumerada sin registros no tuvo nada que comunicar. El panel puede distinguir ambos casos y nunca tiene que adivinar.
- Los hooks son métodos normales: `async def` y los generadores se rechazan al definir la clase. Los métodos que no se llaman `on_...` son métodos corrientes sin esta protección.

## 4. Conectarlo al bucle

**El bucle tiene callbacks o usted puede editarlo:** llame a los hooks.

```python
adapter = MyLoopAdapter("./vrsi-store", run="exp-1")
adapter.on_start(item_ids)
for ... in my_loop:
    adapter.on_candidate(text, parent_text, results, accepted)
adapter.close()
```

**El bucle no tiene callbacks:** envuelva una función del bucle. El envoltorio devuelve el resultado de la función sin cambios y después lo comunica. Una excepción de la función pasa tal cual y no se comunica.

```python
loop.evaluate = adapter.watch(loop.evaluate, adapter.on_evaluated)
# on_evaluated(result, *args, **kwargs) is called after each loop.evaluate(*args, **kwargs)
```

**El bucle terminó y dejó archivos:** defina `via = "files"` y `source = "imp"`, lea los archivos y llame a los hooks; todos los registros quedan marcados como importados.

**Varios adaptadores en una ejecución** comparten un registrador; cada uno escribe su propia declaración.

```python
with vrsi.Recorder("./vrsi-store", run="exp-1") as rec:
    loop_adapter = MyLoopAdapter(rec)
    trainer_cb = vrsi.adapters.hf.trainer_callback(rec)
```

## 5. El kit de pruebas

```python
from vrsi.sdk.testing import check_adapter

def run_loop(adapter):                 # adapter is None or a started MyLoopAdapter
    return my_loop(seed=0, adapter=adapter)        # the loop's own outcome, plain data

def expected(outcome):                 # optional: what the log must hold
    return {"records": {"eval": len(outcome)},
            "verdicts": {"accept": sum(1 for o in outcome if o.accepted)},
            "means": [o.score for o in outcome]}

def test_my_adapter():
    check_adapter(MyLoopAdapter, run_loop, expect=expected).assert_ok()
```

`run_loop` debe ser repetible (semilla fija), porque el kit compara ejecuciones. Ejecuta el bucle sin el adaptador, con él, con todas las escrituras fallando, con las escrituras fallando desde la mitad de la ejecución y con un almacén que no se puede abrir.

| comprobación | lo que debe cumplirse |
|---|---|
| `declaration` | los atributos de la clase son una declaración válida |
| `loop_repeatable` | dos ejecuciones sin el adaptador devuelven resultados iguales |
| `same_result` | la ejecución con el adaptador devuelve el mismo resultado |
| `no_errors` | el adaptador arrancó y no contó ningún fallo |
| `log_valid` | el almacén escrito pasa `vrsi verify` |
| `declared_types` | escribió todos los tipos de registro y roles de llamadas a modelos que declara, y ninguno que no declara |
| `numbers_match` | el registro contiene los recuentos y las medias que comunica el propio bucle (solo con `expect`) |
| `survives_write_failure` | con escrituras que fallan: mismo resultado, ninguna excepción, fallos contados |
| `survives_missing_store` | con un almacén que no se puede abrir: mismo resultado |
| `no_network` | el adaptador no añade ninguna conexión ni resolución de nombres que salga de la máquina |

`print(report)` muestra la tabla del §1 y el tiempo de una ejecución del bucle con y sin el adaptador. `workdir=` conserva los almacenes escritos para inspeccionarlos.

## 6. Distribuir un adaptador como paquete propio

Un adaptador no tiene que vivir en el repositorio de vRSI. Registre la clase en el grupo de puntos de entrada `vrsi.adapters`:

```toml
[project.entry-points."vrsi.adapters"]
my-loop = "my_package.adapter:MyLoopAdapter"
```

```bash
vrsi adapter list                 # reads package metadata; runs no adapter code
```

```python
from vrsi import sdk
sdk.installed()                   # [{"name": "my-loop", "target": "...", "package": "...", ...}]
cls = sdk.load("my-loop")         # imports the package that registered it
```

El listado solo lee los metadatos de los paquetes. `sdk.load()` importa el paquete, así que llámelo solo para un paquete que usted decidió instalar.

## 7. Leer las declaraciones

```python
from vrsi.sdk import declared
declared(view, run)
# {"adapters": [...], "observes": ["artifact", "decision", "eval"], "roles": None}   or None
```

Para visores y herramientas. `None` significa que la ejecución no tiene ninguna declaración: no se sabe nada de su alcance. `roles` es `None` cuando un adaptador comunica llamadas a modelos sin nombrar roles. El resumen del panel lleva el mismo objeto como `adapters`.

## 8. Límites

- Un entorno cerrado sin callbacks, sin archivos, sin protocolo estándar y sin código que se pueda envolver no se puede observar. La única vía es llamar a la API de registro desde dentro.
- El kit muestra que el adaptador no cambió el bucle en las ejecuciones que hizo. Es una prueba, no una demostración.
- `no_network` cuenta las conexiones y las resoluciones de nombres hechas con el módulo `socket` de Python en el mismo proceso. El tráfico de un proceso hijo o de una biblioteca nativa no se ve.
- Los adaptadores incluidos en vRSI (`hf-trainer`, `peft-dir`, `claude-code`) escriben su declaración, pero todavía no son subclases de `Adapter`.
