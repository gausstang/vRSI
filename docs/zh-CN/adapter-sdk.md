# 适配器 SDK：把你的循环接到 vRSI

[English](../adapter-sdk.md) · **简体中文** · [日本語](../ja/adapter-sdk.md) · [한국어](../ko/adapter-sdk.md) · [Español](../es/adapter-sdk.md) · [Deutsch](../de/adapter-sdk.md) · [Français](../fr/adapter-sdk.md)

适配器站在 RSI 循环旁边，如实汇报循环做了什么，从不参与循环。有了这套 SDK，写一个适配器就是写一个很小的类：声明它能看到什么，为循环的每个事件写一个方法，再用测试套件检查它是否守规矩。vRSI 自带的适配器见[记录训练过程与工具调用](adapters.md)。

## 1. 两条命令起步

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

生成的测试用自带的替身循环即可通过。剩下要做的：把替身循环换成对你自己循环的调用，并在钩子里写上你的循环汇报的内容。

## 2. 适配器类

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

在钩子里，`self.rec` 是一个 `vrsi.Recorder`，库的所有记录调用都可以用。传给适配器的关键字参数会转给记录器（`run`、`name`、`metrics`、`labels`、`seed`、`background`、`encrypt` 等）。

| 属性 | 含义 |
|---|---|
| `name` | 简短标识，会写入日志 |
| `via` | 适配器接在哪里：`callback`（框架的回调）、`files`（循环写出的文件）、`protocol`（循环与某个服务之间的通信）、`api`（循环自己发起的调用） |
| `observes` | 它汇报的记录类型：`artifact`、`eval`、`decision`、`model_call`、`latent`、`train`、`train_log`、`train_end`、`tool_call`、`run_end` |
| `roles` | 可选，配合 `model_call`：`proposer`、`evaluator`、`judge`、`other` |
| `version` | 可选的版本文字 |
| `source` | `"obs"`（默认）表示旁观正在运行的循环；`"imp"` 表示事后读取循环留下的东西 |

## 3. 契约

- **只做旁路。** 适配器以 observe 模式记录，拒绝 reuse 模式。每个 `on_...` 方法无论方法体返回什么，对外都返回 `None`，因此没有任何东西流回循环。
- **故障绝不传到循环。** `on_...` 方法里的异常、磁盘写满、存储打不开，都只会写日志并计入 `adapter.errors`，循环照常进行。`strict=True` 则改为抛出异常，供开发时使用。
- **声明观测范围。** `observes` 会作为一条 `adapter` 记录写入日志（[数据格式 §6.2](data-format.md)）。没有列出的环节在适配器的观测范围之外；列出了却没有记录的环节，是没有汇报任何内容。面板可以区分这两种情况，不必猜测。
- 钩子必须是普通方法：定义类时会拒绝 `async def` 和生成器。名字不以 `on_...` 开头的方法是普通方法，不受上述保护。

## 4. 接到循环上

**循环有回调，或者你能改它的代码：** 直接调用钩子。

```python
adapter = MyLoopAdapter("./vrsi-store", run="exp-1")
adapter.on_start(item_ids)
for ... in my_loop:
    adapter.on_candidate(text, parent_text, results, accepted)
adapter.close()
```

**循环没有回调：** 包装循环的某个函数。包装后的函数原样返回原函数的结果，然后再汇报。原函数抛出的异常原样传出，不做汇报。

```python
loop.evaluate = adapter.watch(loop.evaluate, adapter.on_evaluated)
# on_evaluated(result, *args, **kwargs) is called after each loop.evaluate(*args, **kwargs)
```

**循环已经结束，只留下了文件：** 设置 `via = "files"` 和 `source = "imp"`，读取文件并调用钩子；这样每条记录都会标记为事后导入。

**同一次运行里有多个适配器：** 共用一个记录器，各自写入自己的声明。

```python
with vrsi.Recorder("./vrsi-store", run="exp-1") as rec:
    loop_adapter = MyLoopAdapter(rec)
    trainer_cb = vrsi.adapters.hf.trainer_callback(rec)
```

## 5. 测试套件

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

`run_loop` 必须可重复（固定种子），因为套件要比较多次运行。它会分别在以下情况下运行循环：不带适配器、带适配器、每次写入都失败、从运行中途开始写入失败、存储打不开。

| 检查项 | 必须成立的条件 |
|---|---|
| `declaration` | 类属性是一份有效的声明 |
| `loop_repeatable` | 不带适配器运行两次，结果相等 |
| `same_result` | 带适配器运行，结果相同 |
| `no_errors` | 适配器成功启动，且没有计入任何故障 |
| `log_valid` | 写出的存储通过 `vrsi verify` |
| `declared_types` | 它声明的每种记录类型和模型调用角色都写了，没声明的都没写 |
| `numbers_match` | 日志里的条数和均值与循环自己汇报的一致（仅在提供 `expect` 时） |
| `survives_write_failure` | 写入失败时：结果相同，没有异常，故障已计数 |
| `survives_missing_store` | 存储打不开时：结果相同 |
| `no_network` | 适配器没有新增任何离开本机的连接或域名查询 |

`print(report)` 会显示第 1 节那张表，以及带和不带适配器时循环运行一次的耗时。`workdir=` 可保留写出的存储以便检查。

## 6. 把适配器作为独立的包发布

适配器不必放在 vRSI 仓库里。把类注册到入口点组 `vrsi.adapters` 即可：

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

列出时只读包的元数据。`sdk.load()` 会导入那个包，所以只对你自己决定安装的包调用它。

## 7. 读取声明

```python
from vrsi.sdk import declared
declared(view, run)
# {"adapters": [...], "observes": ["artifact", "decision", "eval"], "roles": None}   or None
```

供查看器和工具使用。`None` 表示这次运行没有任何声明：对它的观测范围一无所知。如果某个适配器汇报模型调用却没有指明角色，`roles` 为 `None`。面板的汇总数据里同样的对象叫 `adapters`。

## 8. 局限

- 完全封闭的环境，既没有回调、不落文件、不走标准协议，也没有可以包装的代码，就无法观测。唯一的办法是在它内部直接调用记录接口。
- 套件说明的是：在它所做的这几次运行里，适配器没有改变循环。这是测试，不是证明。
- `no_network` 统计的是同一进程内通过 Python `socket` 模块发起的连接和域名查询。子进程或原生库的流量看不到。
- vRSI 自带的适配器（`hf-trainer`、`peft-dir`、`claude-code`）会写入自己的声明，但目前还不是 `Adapter` 的子类。
