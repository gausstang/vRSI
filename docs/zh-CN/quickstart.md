# 快速上手

[English](../quickstart.md) · **简体中文** · [日本語](../ja/quickstart.md) · [한국어](../ko/quickstart.md) · [Español](../es/quickstart.md) · [Deutsch](../de/quickstart.md) · [Français](../fr/quickstart.md)

五分钟，任何一台笔记本都行。只需要 Python 3.8 或更高版本，别的都不用：不需要 GPU，不需要本地模型，也不需要 API 密钥。
vRSI 自己从不调用模型。模型由你的循环去调用（通过 API 或其他方式），再把结果交给 vRSI。

本页每条命令都在 2026-12-17 用 vRSI 0.1.0a5 在 Linux、Python 3.13 上实际运行过。

## 1. 安装

任选一种。当前版本是 alpha 版，所以要告诉 pip 或 uv 接受预发布版本。

```bash
pip install --pre vrsi
uv pip install --prerelease=allow vrsi
```

可选，给 Node.js 用户：`npm install @vrsi/vrsi` 提供一个校验器和同名的 `vrsi` 命令（用 `npx vrsi ...` 运行）。其中
`verify` 在 Node.js 里运行，其余命令会转给 Python 包，所以 Python 包也要装。

检查安装：

```bash
vrsi doctor
```

它会打印版本和平台，最后一行是 `ok`。

## 2. 看一次模拟运行

```bash
vrsi demo ./demo-store
vrsi verify ./demo-store
```

`demo` 写入一次模拟的提示词改进循环（合成数据，标注为模拟）。`verify` 校验哈希链，并打印
`OK: 264 records in 1 segments, head ...`。

## 3. 打开面板

```bash
vrsi serve ./demo-store
```

在同一台机器的浏览器里打开打印出来的地址（`http://127.0.0.1:PORT/`），用用户名 `admin`、密码 `admin` 登录。
**请马上在页面底部的“账户”里把两者都改掉**，新密码至少 8 个字符；改之前页面和终端都会一直提示。面板只在本机监听，不改任何数据。按 Ctrl+C 停止。

## 4. 生成离线报告

```bash
vrsi report ./demo-store --out report.html
```

一个 HTML 文件，不需要服务器，也不需要网络就能打开。

## 5. 跟踪同一道题在历次评测中的结果

```bash
vrsi items ./demo-store --metric acc
```

按日志顺序列出每次评测：候选、均值、决策，以及和上一次评测相比有多少道题变好或变差。下面是按第一次和最后一次结果分组的题目，
例如“先错后对”。本版本必须写 `--metric`；`acc` 是演示数据的指标。

## 6. 记录你自己的循环

保存为 `loop.py` 并运行。两个结果列表代表你自己的评测器返回的内容。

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

`items` 会报告两次评测，以及 3 道“先错后对”的题。

如果你的循环通过 API 调用模型，在每次调用后、`with` 块之内加一行。只保存提供方、模型名和 token 数，绝不保存消息内容：

```python
response = client.messages.create(...)                  # your own call, here with the Anthropic SDK
rec.model_call("anthropic", "your-model-name", response=response)

response = client.chat.completions.create(...)          # or with the OpenAI SDK
rec.model_call("openai", "your-model-name", response=response)
```

## 7. 程序有多个进程时

**一个存储，一个写入者。** 同一时间只能有一个 `Recorder` 以写入方式打开一个存储。vRSI 用存储目录里的 `.lock`
文件加锁来保证这一点，因为每条记录都要拿到同一条无间隙序号（`seq`）的下一个号，并带上前一条记录的哈希。两个写入者会把同一个号写两次。

**由哪个进程记录：做决定的那个。** 也就是控制循环：生成候选、收集结果、决定接受或拒绝的那个进程。工作进程、评测子进程和模型服务都不打开存储。
它们把结果（每题一个结果、token 数）交回控制进程，由控制进程用 `rec.eval(...)` 和 `rec.model_call(...)` 记录。
控制进程内部的多个线程可以共用它的那一个 `Recorder`。

```python
from concurrent.futures import ProcessPoolExecutor
import vrsi

ITEMS = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]

def score(job):                       # 在工作进程里运行：这里不用 vRSI
    prompt, item = job
    return my_evaluator(prompt, item)  # 你自己的评测器，返回 True 或 False

def evaluate(pool, prompt):
    return list(pool.map(score, [(prompt, item) for item in ITEMS]))

if __name__ == "__main__":            # 控制进程：唯一做记录的进程
    with ProcessPoolExecutor() as pool, \
         vrsi.Recorder("./my-store", run="exp-1",
                       metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
        dev = rec.item_index("dev", ITEMS)
        base = rec.artifact("Answer briefly.", kind="prompt")
        rec.eval(base, dev, evaluate(pool, "Answer briefly."), metric="acc", seed=1)
        # ……新的候选、rec.eval(...)、rec.decide(...)，与第 6 节相同
```

**第二个写入者会被拒绝，绝不会被合并。** 在同一个存储上再开一个 `Recorder`，无论在另一个进程还是同一个进程里，都会立即失败：

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` 是 `vrsi.StoreError` 的子类。不会写入任何内容。第一个 `Recorder` 关闭或其进程结束（包括崩溃）时，锁就释放；
之后可以重新打开这个存储，新记录接着同一条序号往下写。读不算写：`vrsi serve`、`verify`、`report`、`items`、`metrics`
和 `vrsi-center uplink` 可以在循环还在写入时读取存储。

**`Recorder` 只在打开它的进程里写入。** 在 Linux 上，`multiprocessing` 默认用 `fork` 启动工作进程，fork 出来的子进程会连同锁一起继承父进程已打开的
`Recorder`。子进程通过这个副本写入会被拒绝，否则两个进程会写出相同的序号，把哈希链弄断：

```
vrsi.core.store.StoreLocked: this store writer belongs to process 4101; process 4117 cannot write through it. ...
```

和任何写不进去的记录一样，`Recorder` 会把它计入 `rec.errors`、写进日志，然后让循环继续；设了 `strict=True` 则抛出这个错误。
存储里什么也不会写入；子进程关闭这个副本也不会动父进程的锁和记录。请在控制进程里记录，就像上面的例子。

**多个互相独立的循环：各用一个存储。** 两个实验，或每块 GPU 一个循环，各用自己的目录：`vrsi.Recorder("./store-a", ...)` 和
`vrsi.Recorder("./store-b", ...)`。要在一个页面上同时看，给每个存储启动一个 `vrsi-center uplink`，再加一个中心节点
（[说明](center.md)）；中心节点把每个存储的数字并排显示。

本版本不支持多个进程写入同一个存储。

## 本版本不能做的

* 机器人、具身视觉语言动作模型和边缘设备：只预留了接口，没有实现。
* 没有固定评测的开放式循环可以记录，但面板没有为它专门做的视图。
* 面板把整个存储放在内存里，每个候选约 35 KB。
* vRSI 从不评判，也从不替你的循环做决定。

完整列表见 [README](../../README.zh-CN.md#vrsi-能做什么不能做什么)。

## 接下来

[安装详解](installation.md) · [训练与工具调用](adapters.md) · [模板](templates.md) ·
[编程助手技能](coding-tools.md) · [调试](debugging.md) · [安全](security.md) · [产品规格卡](spec-card.md) · [常见问题](faq.md)
