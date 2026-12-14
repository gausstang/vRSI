# 常见问题

[English](../faq.md) · **简体中文** · [日本語](../ja/faq.md) · [한국어](../ko/faq.md) · [Español](../es/faq.md) · [Deutsch](../de/faq.md) · [Français](../fr/faq.md)

## 我的程序有多个进程，应该在哪个进程里接入 vRSI？怎样避免冲突？

只有做决定的进程记录：也就是生成候选、收集结果、决定接受或拒绝的控制循环。工作进程、评测子进程和模型服务都不打开存储；
它们把结果交回控制进程，由控制进程用 `rec.eval(...)` 和 `rec.model_call(...)` 记录。控制进程内部的多个线程可以共用它的那一个
`Recorder`。`Recorder` 只在打开它的进程里写入：用 `fork` 启动的子进程会继承它，但通过这个副本写入会以 `StoreLocked` 被拒绝（计入 `rec.errors` 并写进日志，
设了 `strict=True` 则抛出），哈希链因此保持完整。

互相独立的循环（两个实验、每块 GPU 一个循环）各用自己的存储目录。要在一个页面上看多个存储，把每个存储发送到[中心节点](center.md)。
本版本不支持多个进程写入同一个存储。

示例和细节：[快速上手第 7 节](quickstart.md#7-程序有多个进程时)。

## 第二个进程打开同一个存储会怎样？

立即被拒绝，不写入任何内容，也不会合并：

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` 是 `vrsi.StoreError` 的子类。同一进程里再开第二个 `Recorder` 也一样。第一个 `Recorder` 关闭或其进程结束（包括崩溃）时，
锁就释放。只读的命令（`vrsi serve`、`verify`、`report`、`items`、`metrics`、`vrsi-center uplink`）在循环写入时照常可用。
