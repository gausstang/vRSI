# Registrar un bucle de optimización de kernels

[English](../kernel-optimisation.md) · [简体中文](../zh-CN/kernel-optimisation.md) · [日本語](../ja/kernel-optimisation.md) · [한국어](../ko/kernel-optimisation.md) · **Español** · [Deutsch](../de/kernel-optimisation.md) · [Français](../fr/kernel-optimisation.md)

Un bucle de optimización de kernels escribe un kernel candidato (a mano, con un modelo de lenguaje o con una búsqueda), mide su corrección y su velocidad, lo conserva si es mejor y vuelve a empezar desde el kernel conservado. Es el mismo bucle que la optimización de prompts o de habilidades, así que vRSI lo registra con los registros que ya tiene. Esta página dice qué registro guarda cada hecho y da las líneas que hay que añadir a su propio arnés de benchmark. Un ejemplo completo que se ejecuta en una CPU o en una GPU NVIDIA está en [examples/kernel_opt](../../examples/kernel_opt/README.md).

vRSI no compila, no ejecuta, no cronometra ni comprueba ningún kernel, y no añade dependencia de PyTorch, Triton ni CUDA. Su arnés mide; vRSI registra lo que midió, para que cada número pueda rastrearse más tarde hasta una forma de prueba y comprobarse con la cadena de hashes.

## 1. Qué registro guarda cada hecho

| hecho | registro | notas |
|---|---|---|
| los casos de prueba (forma, tipo de datos, rango de entrada) | `item_index`, uno por partición | un id público por caso, p. ej. `M4096_N4096_K4096_bf16`; `public=True` guarda los ids en claro |
| los casos que la búsqueda usa para elegir | partición `dev` | |
| casos que la búsqueda nunca usa para elegir | partición `holdout` | el presupuesto de holdout y las reglas de fuga de vRSI se aplican como en cualquier otro bucle |
| una versión del kernel | `artifact`, `kind="code"` | el contenido es el código fuente del kernel y sus opciones de compilación; solo se guardan su SHA-256 y su tamaño, nunca el código. `parents` nombra la versión de la que procede, `op` el cambio |
| correcto o no, por caso | `eval`, métrica `correct` | una lista de booleanos alineada con el índice |
| error numérico, por caso | `eval`, métrica `max_abs_err` | opcional; registre solo los casos con un valor finito (una correspondencia de id de caso a valor) |
| velocidad, por caso | `eval`, métrica `latency_us` | declárela `lower_is_better`, para que las comparaciones cuenten un tiempo menor como mejora |
| quién midió | `evaluator` de cada `eval` | un id para el arnés y la máquina: hash del script de benchmark + GPU + controlador + versiones de las bibliotecas |
| conservar o descartar | `decision` | el veredicto y el motivo de su bucle; con `base` y `metric` vRSI también registra la comparación pareada con el padre |

Un registro `eval` contiene una métrica, así que una evaluación de un kernel da dos o tres registros `eval`.

## 2. Las líneas que hay que añadir al arnés

```python
import vrsi

METRICS = [{"name": "correct", "lower_is_better": False, "score_type": "binary"},
           {"name": "latency_us", "lower_is_better": True, "score_type": "continuous"}]
CASES = ["M1024_N1024_K1024_bf16", "M4096_N4096_K4096_bf16", "M8192_N1024_K4096_bf16"]
EVALUATOR = "gemm-bench-3f9a1c2e|RTX 5070 Ti|570.153|torch 2.9|triton 3.5"   # your harness + machine

with vrsi.attach("kernel-opt", "./store", run="gemm-search-1", metrics=METRICS) as run:
    rec = run.rec
    dev = rec.item_index("dev", CASES, public=True)
    start = rec.artifact(start_source, kind="code")
    for source, parent, change in my_search():                  # your proposer
        h = rec.artifact(source, kind="code", parents=[parent], op=change)
        ok, latency = my_bench(source, CASES)                   # your harness: lists aligned with CASES
        rec.eval(h, dev, ok, metric="correct", evaluator=EVALUATOR)
        rec.eval(h, dev, latency, metric="latency_us", evaluator=EVALUATOR)
        keep = all(ok) and my_gate(latency)                     # your rule, not vRSI's
        rec.decide(h, "accept" if keep else "reject", base=parent, metric="latency_us",
                   gate="correct-and-faster", reason="your reason in words")
```

`vrsi.attach("kernel-opt", ...)` registra que la ejecución usa la plantilla integrada `kernel-opt`, así que el panel dibuja su diagrama: versiones del kernel, corrección y latencia en los casos dev, comparación, decisión, aceptados y rechazados, y corrección en los casos de holdout. Sin plantilla, cree un `vrsi.Recorder` con las mismas `metrics`; los registros son los mismos.

Cuando el código fuente no debe pasar por vRSI en absoluto, calcule usted mismo el hash y pase `rec.artifact(hash="sha256:<hex>", kind="code", ...)`.

## 3. Lo que se ve

- **Un kernel más rápido en promedio pero incorrecto en un caso.** `vrsi items STORE --metric correct` lista cada caso de cada evaluación; la tabla de ítems del panel hace lo mismo. Una aceleración media no oculta un caso que pasó de correcto a incorrecto.
- **Más rápido en los casos dev, no en los de holdout.** Evalúe el kernel inicial y el que conserva en la partición de holdout; `vrsi items STORE --metric latency_us --split holdout` y la comparación de ambos lo muestran caso por caso.
- **Un cambio de arnés o de máquina.** Cuando dos evaluaciones comparadas nombran evaluadores distintos, vRSI avisa en el panel, el informe, `vrsi compare` y `vrsi items`. Un script de benchmark editado durante la búsqueda, o una ejecución trasladada a otra GPU u otro controlador, aparece entonces en lugar de pasar por una aceleración. Esto solo funciona si el id del evaluador cambia cuando cambian el script o la máquina, así que constrúyalo con el hash del script y el dispositivo, como arriba.
- **El linaje de cada kernel**: de qué versión procede, con qué cambio, con su corrección y su velocidad.

## 4. Límites

- vRSI registra lo que su arnés informa. Que una medición sea sólida (calentamiento, frecuencia fija, caché de entradas, tolerancia de la comprobación de corrección) es responsabilidad de su arnés.
- La latencia se registra porque en este bucle es la puntuación que el bucle optimiza. vRSI no observa el rendimiento de un sistema de entrenamiento o de servicio.
- La plantilla está marcada `experimental`: se ejecutó con el ejemplo de `examples/kernel_opt`, aún no con un framework de búsqueda de kernels concreto.
