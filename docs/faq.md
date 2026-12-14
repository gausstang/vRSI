# Frequently asked questions

**English** · [简体中文](zh-CN/faq.md) · [日本語](ja/faq.md) · [한국어](ko/faq.md) · [Español](es/faq.md) · [Deutsch](de/faq.md) · [Français](fr/faq.md)

## My program runs several processes. Which one integrates vRSI, and how do I avoid conflicts?

Only the process that decides records: the control loop that makes a candidate, collects its results and accepts or
rejects it. Workers, evaluation subprocesses and model servers do not open the store; they return their results to the
control process, which records them with `rec.eval(...)` and `rec.model_call(...)`. Threads inside the control process
may share its one `Recorder`. A `Recorder` writes only in the process that opened it: a child started with `fork`
inherits it, but a write through that copy is refused with `StoreLocked` (counted in `rec.errors` and logged, or raised
with `strict=True`), so the hash chain stays intact.

Independent loops (two experiments, one loop per GPU) each use their own store directory. To watch several stores on
one page, send each one to a [centre node](center.md). Several processes writing into one store is not supported in
this version.

Example and details: [Quickstart, section 7](quickstart.md#7-if-your-program-runs-several-processes).

## What happens if a second process opens the same store?

It is refused at once, nothing is written and nothing is merged:

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` is a subclass of `vrsi.StoreError`. The same happens to a second `Recorder` in the same process. The lock
is released when the first `Recorder` is closed or its process ends, also after a crash. Commands that only read
(`vrsi serve`, `verify`, `report`, `items`, `metrics`, `vrsi-center uplink`) work while the loop is writing.
