# Preguntas frecuentes

[English](../faq.md) · [简体中文](../zh-CN/faq.md) · [日本語](../ja/faq.md) · [한국어](../ko/faq.md) · **Español** · [Deutsch](../de/faq.md) · [Français](../fr/faq.md)

## Mi programa ejecuta varios procesos. ¿Cuál integra vRSI y cómo evito conflictos?

Solo registra el proceso que decide: el bucle de control que crea un candidato, reúne sus resultados y lo acepta o lo
rechaza. Los workers, los subprocesos de evaluación y los servidores de modelos no abren el almacén; devuelven sus
resultados al proceso de control, que los registra con `rec.eval(...)` y `rec.model_call(...)`. Los hilos dentro del
proceso de control pueden compartir su único `Recorder`. Un `Recorder` solo escribe en el proceso que lo abrió: un
hijo creado con `fork` lo hereda, pero una escritura a través de esa copia se rechaza con `StoreLocked` (contada en
`rec.errors` y anotada en el log, o lanzada con `strict=True`), de modo que la cadena de hashes queda intacta.

Los bucles independientes (dos experimentos, un bucle por GPU) usan cada uno su propio directorio de almacén. Para ver
varios almacenes en una sola página, envíe cada uno a un [nodo central](center.md). Esta versión no admite que varios
procesos escriban en un mismo almacén.

Ejemplo y detalles: [Guía rápida, sección 7](quickstart.md#7-si-su-programa-ejecuta-varios-procesos).

## ¿Qué pasa si un segundo proceso abre el mismo almacén?

Se rechaza de inmediato; no se escribe nada y no se fusiona nada:

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` es una subclase de `vrsi.StoreError`. Lo mismo le ocurre a un segundo `Recorder` en el mismo proceso. El
bloqueo se libera cuando se cierra el primer `Recorder` o termina su proceso, también tras un fallo. Los comandos que
solo leen (`vrsi serve`, `verify`, `report`, `items`, `metrics`, `vrsi-center uplink`) funcionan mientras el bucle
escribe.
