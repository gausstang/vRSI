# Guía rápida

[English](../quickstart.md) · [简体中文](../zh-CN/quickstart.md) · [日本語](../ja/quickstart.md) · [한국어](../ko/quickstart.md) · **Español** · [Deutsch](../de/quickstart.md) · [Français](../fr/quickstart.md)

Cinco minutos, en cualquier portátil. Necesita Python 3.8 o posterior y nada más: ni GPU, ni modelo local, ni clave
de API. vRSI nunca llama a un modelo. Su bucle llama al modelo, por una API o de cualquier otra forma, y entrega los
resultados a vRSI.

Cada comando de esta página se ejecutó con vRSI 0.1.0a5 en Linux con Python 3.13 el 2026-12-17.

## 1. Instalar

Elija una opción. La versión es una alfa, así que hay que indicar a pip y a uv que acepten una versión preliminar.

```bash
pip install --pre vrsi
uv pip install --prerelease=allow vrsi
```

Opcional, para usuarios de Node.js: `npm install @vrsi/vrsi` ofrece un verificador y el mismo comando `vrsi`
(ejecútelo como `npx vrsi ...`). Su `verify` se ejecuta en Node.js; los demás comandos se pasan al paquete de Python,
que también debe estar instalado.

Compruebe la instalación:

```bash
vrsi doctor
```

Muestra la versión, la plataforma y `ok` al final.

## 2. Ver una ejecución simulada

```bash
vrsi demo ./demo-store
vrsi verify ./demo-store
```

`demo` escribe una ejecución simulada de un bucle que mejora un prompt (datos sintéticos, marcados como simulados).
`verify` comprueba la cadena de hashes y muestra `OK: 264 records in 1 segments, head ...`.

## 3. Abrir el panel

```bash
vrsi serve ./demo-store
```

Abra la dirección mostrada (`http://127.0.0.1:PORT/`) en un navegador de la misma máquina e inicie sesión con el
usuario `admin` y la contraseña `admin`. **Cambie ambos enseguida** en *Cuenta*, al final de la página; la nueva
contraseña necesita al menos 8 caracteres. La página y el terminal avisan hasta que lo haga. El panel solo escucha en
esta máquina y no cambia ningún dato. Deténgalo con Ctrl+C.

## 4. Escribir un informe sin conexión

```bash
vrsi report ./demo-store --out report.html
```

Un archivo HTML que se abre sin servidor y sin red.

## 5. Seguir el mismo ítem a lo largo de las evaluaciones

```bash
vrsi items ./demo-store --metric acc
```

Para cada evaluación, en el orden del registro: el candidato, su media, la decisión y cuántos ítems subieron o bajaron
respecto a la evaluación anterior. Debajo: los ítems agrupados por su primer y su último resultado, por ejemplo
"primero mal, al final bien". `--metric` es obligatorio en esta versión; `acc` es la métrica de la demo.

## 6. Registrar su propio bucle

Guárdelo como `loop.py` y ejecútelo. Las dos listas de resultados representan lo que devuelve su propio evaluador.

```python
import vrsi

item_ids = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]
prompt_v1, prompt_v2 = "Answer briefly.", "Think step by step, then answer."
results_v1 = [True, False, False, True, False, True, False, False]   # one result per item, from YOUR evaluator
results_v2 = [True, True, False, True, True, True, False, True]

with vrsi.Recorder("./my-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                     # ids are stored as pseudonyms, never as text
    parent = rec.artifact(prompt_v1, kind="prompt")           # only the SHA-256 is stored, never the prompt
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)

    facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # n, scores, gained, lost, p, ci
    accept = facts["effect"] > 0                              # your loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

```bash
python loop.py
vrsi verify ./my-store
vrsi items ./my-store --metric acc
vrsi serve ./my-store
```

`items` informa de dos evaluaciones y "3 primero mal, al final bien".

Si su bucle llama a un modelo por una API, añada una línea después de cada llamada, dentro del bloque `with`. Solo se
guardan el proveedor, el nombre del modelo y los recuentos de tokens, nunca los mensajes:

```python
response = client.messages.create(...)                  # your own call, here with the Anthropic SDK
rec.model_call("anthropic", "your-model-name", response=response)

response = client.chat.completions.create(...)          # or with the OpenAI SDK
rec.model_call("openai", "your-model-name", response=response)
```

## 7. Si su programa ejecuta varios procesos

**Un almacén, un escritor.** Solo un `Recorder` a la vez puede tener un almacén abierto para escribir. vRSI lo impone
con un bloqueo sobre el archivo `.lock` dentro del almacén, porque cada registro recibe el siguiente número de una
única secuencia sin huecos (`seq`) y el hash del registro anterior. Dos escritores producirían los mismos números dos
veces.

**Qué proceso registra: el que decide.** Es el bucle de control: el proceso que crea un candidato, reúne sus
resultados y lo acepta o lo rechaza. Los workers, los subprocesos de evaluación y los servidores de modelos no abren
el almacén. Devuelven sus resultados (un resultado por ítem, recuentos de tokens) al proceso de control, y este los
registra con `rec.eval(...)` y `rec.model_call(...)`. Los hilos dentro del proceso de control pueden compartir su único
`Recorder`.

```python
from concurrent.futures import ProcessPoolExecutor
import vrsi

ITEMS = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]

def score(job):                       # runs in a worker process: no vRSI here
    prompt, item = job
    return my_evaluator(prompt, item)  # YOUR evaluator, returns True or False

def evaluate(pool, prompt):
    return list(pool.map(score, [(prompt, item) for item in ITEMS]))

if __name__ == "__main__":            # the control process: the only one that records
    with ProcessPoolExecutor() as pool, \
         vrsi.Recorder("./my-store", run="exp-1",
                       metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
        dev = rec.item_index("dev", ITEMS)
        base = rec.artifact("Answer briefly.", kind="prompt")
        rec.eval(base, dev, evaluate(pool, "Answer briefly."), metric="acc", seed=1)
        # ... new candidates, rec.eval(...), rec.decide(...) as in section 6
```

**Un segundo escritor se rechaza, nunca se fusiona.** Un segundo `Recorder` sobre el mismo almacén, en otro proceso o
en el mismo, falla de inmediato con

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` es una subclase de `vrsi.StoreError`. No se escribe nada. El bloqueo se libera cuando se cierra el
primer `Recorder` o cuando termina su proceso, también tras un fallo; entonces el almacén puede volver a abrirse y los
nuevos registros continúan la misma secuencia. Leer no es escribir: `vrsi serve`, `verify`, `report`, `items`,
`metrics` y `vrsi-center uplink` leen un almacén mientras el bucle sigue escribiendo en él.

**Un `Recorder` solo escribe en el proceso que lo abrió.** En Linux, `multiprocessing` inicia los workers con `fork`
por defecto, y un proceso hijo así creado hereda el `Recorder` abierto del padre junto con su bloqueo. Una escritura
del hijo a través de esa copia se rechaza, porque si no los dos procesos escribirían los mismos números de secuencia y
romperían la cadena de hashes:

```
vrsi.core.store.StoreLocked: this store writer belongs to process 4101; process 4117 cannot write through it. ...
```

Como con cualquier registro que no se puede escribir, el `Recorder` lo cuenta en `rec.errors`, lo anota en el log y
deja que el bucle continúe; con `strict=True` se lanza el error. Nada llega al almacén, y cerrar la copia en el hijo
deja intactos el bloqueo y los registros del padre. Registre en el proceso de control, como en el ejemplo anterior.

**Varios bucles independientes: un almacén cada uno.** Dos experimentos, o un bucle por GPU, reciben cada uno su
propio directorio: `vrsi.Recorder("./store-a", ...)` y `vrsi.Recorder("./store-b", ...)`. Para verlos en una sola
página, inicie un `vrsi-center uplink` por almacén y un nodo central ([guía](center.md)); el nodo central muestra los
números de cada almacén uno junto a otro.

Esta versión no admite que varios procesos escriban en un mismo almacén.

## Lo que esta versión no hace

* Robots, modelos corporeizados de visión, lenguaje y acción y dispositivos de borde: solo interfaces reservadas, nada
  implementado.
* Los bucles abiertos sin una evaluación fija se pueden registrar, pero el panel no tiene una vista hecha para ellos.
* El panel mantiene todo el almacén en memoria, unos 35 KB por candidato.
* vRSI nunca juzga ni decide por su bucle.

La lista completa está en el [README](../../README.es.md#qué-puede-hacer-vrsi-y-qué-no).

## Siguiente

[Instalación en detalle](installation.md) · [Entrenamiento y llamadas a herramientas](adapters.md) ·
[Plantillas](templates.md) · [Skills para asistentes de programación](coding-tools.md) · [Depuración](debugging.md) ·
[Seguridad](security.md) · [Ficha del producto](spec-card.md) · [Preguntas frecuentes](faq.md)
