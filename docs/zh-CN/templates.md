# 模板：接入并显示一类 RSI 循环

[English](../templates.md) · **简体中文** · [日本語](../ja/templates.md) · [한국어](../ko/templates.md) · [Español](../es/templates.md) · [Deutsch](../de/templates.md) · [Français](../fr/templates.md)

RSI 循环各不相同：有的改写提示词，有的训练权重，有的是调用工具的智能体框架。**模板**描述一类循环：由哪些适配器上报，组态图有哪些环节。它就是一个 CSV 文件，只含数据：没有代码，没有公式，也不含任何一台机器的信息。选用模板不改变循环本身；vRSI 仍然只是如实记录和显示循环上报的内容。

## 1. 使用模板

```bash
vrsi template list                               # built-in templates and yours
vrsi template show hf-lora                       # sources, adapters on this machine, stages
vrsi template use hf-lora ./store --run exp-1    # record the template for the run
```

`vrsi template use` 在运行中写入一条 `template` 记录（模板标识符及其内容的 SHA-256）；对于自己调用记录接口的数据源，还写入一条 `adapter` 记录，内容是模板声明它会上报什么。随后逐个数据源打印下一步该做什么。模板从不安装或下载适配器：

| 显示为 | 含义 |
|---|---|
| 内置 | 适配器随 vRSI 提供；该行给出要运行的命令或 Python 调用 |
| 已安装 | 你安装的某个包注册了该适配器。只有你点名时才加载它的代码：`vrsi.attach(..., allow=["name"])` |
| 没有适配器 | 本机没有任何东西上报该数据源。该行给出 `vrsi adapter new ...` 命令，用[适配器 SDK](adapter-sdk.md)开始编写。本次运行仍会记录其余数据源上报的内容 |

在 Python 中，`vrsi.attach` 做同样的事，并返回记录器和适配器对象：

```python
import vrsi

with vrsi.attach("hf-lora", "./store", run="exp-1") as run:
    trainer.add_callback(run.adapter("trainer"))   # trainer: your transformers.Trainer
    trainer.train()

with vrsi.attach("generic", "./store", run="exp-2") as run:
    a = run.rec.artifact("prompt v1", kind="prompt")   # run.rec is a vrsi.Recorder in observe mode
```

对于按模板设置的运行，仪表盘按该模板绘图：方框、箭头、位置和图标都来自模板，数字来自运行的记录（`vrsi serve`、`vrsi report`）。它只用运行所记录的那个确切版本；本机没有该版本时会明确说明，不会拿别的版本来画。只从记录推导出的组态图仍显示在它下方。

## 2. 内置模板

| 模板 | 循环 | 适配器 | 状态 |
|---|---|---|---|
| `generic` | 自己调用记录接口的循环：提出、候选、评测、比较、决定、已接受 | `record-api` | `experimental` |
| `selftrain` | 训练出自己下一版权重的循环；训练环节可选，经 Hugging Face 回调上报 | `record-api`, `hf-trainer` | `experimental` |
| `hf-lora` | 用 Hugging Face Trainer 和 LoRA / QLoRA 的一次训练；也可导入已完成的适配器目录 | `hf-trainer`, `peft-dir` | `experimental` |
| `claude-code` | 一次 Claude Code 会话的工具调用，按结果分类 | `claude-code` | `experimental` |
| `sft-data` | 每轮一个数据配方的监督微调：数据、训练、权重、评测、决定；训练和评测可以从文件导入 | `record-api`, `hf-trainer`, `train-dir`, `scalar-log`, `lm-eval-samples` | `experimental` |
| `kernel-opt` | 算子优化：算子版本、每个测试形状上的正确性和延迟、决定、holdout 形状上的正确性（[指南](kernel-optimisation.md)） | `record-api` | `experimental` |

六个模板都标为 `experimental`：它们用到的适配器已经测试过（见[记录训练过程与工具调用](adapters.md)），但还没有哪个模板针对某个具体框架版本完整跑通。只有在 `tested_with` 写明该版本后，模板才标为 `verified`。

## 3. 你自己的模板

```bash
vrsi template new my-loop --from generic         # your copy, version 1
vrsi template export my-loop my-loop.csv         # edit this file in a spreadsheet or an editor
vrsi template validate my-loop.csv               # lists every problem, saves nothing
vrsi template import my-loop.csv                 # saved as version 2
vrsi template show my-loop --store ./store --run exp-1   # the stages with the numbers of a run
```

你的模板保存在你自己的目录里（`VRSI_TEMPLATES`，否则是配置目录下的 `vrsi/templates`；单条命令可用 `--library DIR`）。保存从不覆盖：每次导入都是一个新文件 `<id>/<number>-<hash>.csv`，编号最大的是当前版本。内置模板只读；要修改，先用新标识符复制一份。分享模板就是发送这一个 CSV 文件。

## 4. 文件

只有一个单元格且内容为 `[name]` 的行开始一个分节，下一行是该分节的表头，其后各行是数据。分隔符可以是逗号、分号或制表符，可带也可不带字节序标记，因此在任何区域设置的表格软件里另存后仍可读取。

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

| 分节 | 列 | 含义 |
|---|---|---|
| `[template]` | `key,value` | `format`、`id`、`name`（一个标签键）；可选 `family`、`status`、`tested_with` |
| `[sources]` | `source,adapter,via,required,observes,roles` | 循环的每个观测点一行：适配器名称、接入方式、模板是否必需它、它上报的记录类型（以及模型调用的角色） |
| `[params]` | `source,param,type,required,default` | 数据源的可选设置：`str`、`int`、`float`、`bool` 或 `path`。`path` 没有默认值，因为它属于某一台机器 |
| `[stages]` | `stage,label,record_type,where,expected,icon,x,y,group` | 组态图中的方框：方框包含的记录类型、可选的筛选条件、是否预期循环会上报、位置 |
| `[edges]` | `from,to,kind,label` | 方框之间的箭头：`flow`、`feedback` 或 `about` |
| `[tiles]` | `stage,metric,field,unit,order` | 方框中显示的数字：`count`，或某个数值字段的 `latest`、`mean`、`min`、`max`、`sum` |
| `[labels]` | `key,en,zh-CN,ja,ko,es,de,fr` | 所有显示的文字，最多七种语言；英文必填，其他语言为空时显示英文 |
| `[icons]` | `icon,path` | 你自己的环节图片：名称，以及你机器上 PNG 或 JPEG 文件的路径 |
| `[alerts]` | `alert,label,level,on,stage,from,to,metric,field,is,op,value` | 你自己的规则：何时在面板上标出某个环节或箭头（见 4.1 节） |

vRSI 自带一套图标；对内置模板执行 `vrsi template show`，可在 `icon` 列看到它们的名称。要用自己的图标，在 `[icons]` 中加一行，写上名称和 PNG 或 JPEG 文件的路径（最大 256 KiB；相对路径从你的模板库目录算起），再在 `[stages]` 中使用这个名称。vRSI 只读取该文件；无法显示的图片会在页面上指出，并改用默认图标。

### 4.1 你自己的规则：`[alerts]`

vRSI 只记录和展示；它没有任何“什么情况算出问题”的规则，内置模板里也没有。如果你希望面板标出某种情况，就自己把规则写在模板的 `[alerts]` 段里。运行的状态机（[debugging.md](debugging.md) 第 11 节）会列出每条规则和它读到的数，并给规则成立的环节或箭头上色。页面会注明这些是模板作者的规则。规则只改变显示，绝不停止、拦截或改变你的循环。

一条规则从本次运行的记录里读**一个数**，和**一个固定值**比较，并指定一个级别。

| 列 | 含义 |
|---|---|
| `alert` | 规则名，文件内唯一 |
| `label` | `[labels]` 里的键：规则显示的文字 |
| `level` | `info`、`warn` 或 `alarm`：蓝、琥珀、红。由你选择，vRSI 不赋予它任何含义 |
| `on` | 规则读什么：`stage`、`move`、`quiet` 或 `streak`（见下表） |
| `op`、`value` | 比较方式：`lt` <、`le` ≤、`gt` >、`ge` ≥、`eq` =、`ne` ≠，以及用来比较的数 |

| `on` | 读取 | 用到的单元格 |
|---|---|---|
| `stage` | 某个环节的一个数，和磁贴显示的完全一样 | `stage`、`metric`（`count`、`latest`、`mean`、`min`、`max`、`sum`）、`field`（`count` 不用） |
| `move` | 日志里从一个环节直接转到另一个环节的次数 | `from`、`to` |
| `quiet` | 距本次运行（或某个环节）最新一条记录的秒数 | `stage`（可选） |
| `streak` | 某个环节最新的连续记录中，某字段为指定文字的条数；`!文字` 表示“不是该文字” | `stage`、`field`、`is` |

某类规则不用的单元格留空。示例：

```
[alerts]
alert,label,level,on,stage,from,to,metric,field,is,op,value
low,a_low,warn,stage,evaluate,,,latest,mean,,lt,0.6
rej,a_rej,alarm,streak,decide,,,,verdict,!accept,ge,3
back,a_back,info,move,,evaluate,candidate,,,,gt,0
quiet,a_quiet,alarm,quiet,,,,,,,gt,600
```

第一条在最新一次评测的均分低于 0.6 时成立；第二条在最新三个决定都不是 `accept` 时成立；第三条在某次评测之后紧跟着出现新候选时成立；第四条在十分钟没有新记录时成立。

* 规则要读的数还不存在时（例如对零条记录求均值），显示为“还没有可读取的数”，既不算成立也不算不成立。
* `quiet` 规则只在实时面板里求值，因为它需要读取时的时间。离线报告和回放滑块不对它求值。为此实时页面每 30 秒重新读取一次状态机。
* 没有按轮次的规则（“连续 N 轮没有提升”）：数据格式里没有轮次。对决定使用 `streak` 是记录能支持的最接近的做法。
* 规则是模板版本的一部分：规则不同的模板哈希不同。没有 `[alerts]` 的模板保持这个段出现之前的哈希。
* 规则由持有模板的那台机器的面板读取，不会发送到中心节点。

## 5. 文件规则

- 读取是严格的。未知的分节、列、键、记录类型或字段，或者引用了文件中未定义的环节、数据源或标签，都会使整个文件无效。无效文件不会保存任何内容，每个问题都会连同分节、行和列一并列出。
- 表格软件会当作公式执行的单元格（以 `=`、`+`、`-` 或 `@` 开头，全角形式也算）会被拒绝，而不是转义。只有数值列可以用负号开头。
- `where` 只支持相等比较，且只针对该记录类型的文本字段：`role=proposer`、`verdict=accept`、`kind=adapter`；多个条件用 `;` 连接。
- 方框里的数字是其中记录的原始事实。`field` 是该记录类型的数值字段，或 `map.key` 形式，例如 `metrics.loss`。没有值时该数字为空，绝不显示为 0。
- 内容哈希覆盖的是各行内容，而不是排版：换用其他分隔符、引号或行顺序重新保存，哈希不变。日志中的 `template` 记录带有这个哈希，读取方据此可知某次运行用的是哪个版本。
- 限制：每个文件 1 MiB，500 个环节，2000 条边，每个单元格 2000 个字符。

## 6. 尚未提供

- 页面还不能编辑模板；请用 export 和 import 修改。
- 还没有 GEPA、ACE、OpenEvolve、ShinkaEvolve、LLaMA-Factory 的模板：它们需要的适配器尚不存在。
- 还没有监视循环所写文件目录的命令。
