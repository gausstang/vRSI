# vRSI：可见、可验证的递归自改进

**面向自我改进 AI 循环的本地、零依赖、防篡改、可视化的数据流。**

[English](README.md) · **简体中文** · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Deutsch](README.de.md) · [Français](README.fr.md)

[快速上手](docs/zh-CN/quickstart.md) · [安装](docs/zh-CN/installation.md) · [数据格式](docs/zh-CN/data-format.md) · [训练与工具调用](docs/zh-CN/adapters.md) ·
[适配器 SDK](docs/zh-CN/adapter-sdk.md) ·
[编程助手](docs/zh-CN/coding-tools.md) ·
[模板](docs/zh-CN/templates.md) · [算子优化](docs/zh-CN/kernel-optimisation.md) ·
[中心节点](docs/zh-CN/center.md) ·
[调试](docs/zh-CN/debugging.md) · [安全与零信任](docs/zh-CN/security.md) · [GDPR](docs/zh-CN/gdpr.md) ·
[测试环境要求](docs/zh-CN/test-environment.md) ·
[校验软件包](docs/zh-CN/verify-package.md) · [工程手册](docs/zh-CN/engineering.md) ·
[产品规格卡](docs/zh-CN/spec-card.md) · [常见问题](docs/zh-CN/faq.md)

> 状态：**0.1.0a6（alpha 版）**。数据格式 `vrsi/0.1` 仍是草案，小版本只会新增可选字段。
>
> 发布密钥指纹：`4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`（[如何校验软件包](docs/zh-CN/verify-package.md)）。

**目录：**[简介](#简介) · [vRSI 能做什么，不能做什么](#vrsi-能做什么不能做什么) · [环境要求](#环境要求) · [安装](#安装) ·
[使用说明](#使用说明) · [代码说明](#代码说明) · [数据说明](#数据说明) · [方法](#方法) · [证据等级](#证据等级) ·
[命令行](#命令行) · [开发](#开发) · [引用](#引用) · [许可证与贡献](#许可证与贡献)

## 简介

递归自改进（RSI）循环反复做三件事：提出候选（提示词、记忆、技能、配置、适配器等），逐题评测，决定接受还是拒绝。vRSI 把这个循环记成一份只追加、带哈希链的日志，并回答两个循环迟早会搞错的问题：

1. **到底发生了什么？** 每次评测都逐题保存，所以每个决策都能连同背后的事实一起展示：各数据划分的分数并排列出、新做对和新做错的题数、p 值。vRSI 只如实记录和汇报这些事实，不替你判断模型有没有进步。证据等级 E0 到 E4 是可选的、明确标注的解读，默认关闭。
2. **循环能不能复用自己的历史而不自欺？** 可选的复用模式只回答循环主动发起的、绑定快照的查询（评测缓存、考虑不确定性的父代选择、修好和弄坏的题、回归保护），并按划分限制泄漏；留出集只能通过有预算的通过/不通过门控访问。

## vRSI 能做什么，不能做什么

以下针对 0.1.0a6。同一张表也在[产品规格卡](docs/zh-CN/spec-card.md)第 8 节。

**现在能做的**

* 把任意长度的自改进循环记成一份可校验的日志：候选及其谱系、逐题评测、决策、模型调用（只记 token 数）、训练过程和工具调用。
  格式不限定轮数，也不设终点。
* 适用于任何通过 API 调用的模型（OpenAI、Anthropic、本地服务或其他）。vRSI 自己从不调用模型，不需要 GPU、本地模型或 API
  密钥：模型由你的循环去调用，再把结果交给 vRSI。
* 把循环展示出来：本地面板和离线 HTML 报告，包括各数据划分的分数、同一道题在历次评测中的结果（先错后对）、运行的状态机，
  每个数字都能追溯到对应的日志行。
* 文本模型和视觉语言模型都一样记录，只要是在题目集上评测，然后由循环去改提示词、记忆、技能、配置或权重。
* 记录训练（全量微调、LoRA、QLoRA），并导入已完成的训练目录、逐步数值日志和 lm-evaluation-harness
  的结果（[说明](docs/zh-CN/adapters.md)）。
* 通过回调记录运行中的 GEPA 搜索，并导入 autoresearch 类循环的实验日志
  （[说明](docs/zh-CN/adapters.md) 第 4、5 节）。
* 记录算子优化：通过模板 `kernel-opt`，记下每个算子版本在每个测试形状上的正确性和延迟
  （[指南](docs/zh-CN/kernel-optimisation.md)）。vRSI 不编译、不运行、不计时算子。
* 校验一个存储（`vrsi verify`）、导出（JSON 行、CSV、SQLite、Parquet、Grafana），以及用单独的软件包 `vrsi-center`
  只把指标发给中心节点。

**最适合的场景**

有界评测的循环：有固定题目集、有分数。面板、单题视图和对比都是围绕“在固定题目集上评测”设计的。

**现在不能做的**

| | 现状 |
|---|---|
| 机器人、具身视觉语言动作模型、边缘设备 | **只预留了接口，没有实现。** 这类模型可以记成 `other` 类型，再加你自己带命名空间的 `x` 字段，但没有对应的适配器，也不记录动作轨迹、传感器数据和真机回合 |
| 开放式循环（没有固定评测，靠新颖性或存档驱动） | 过程可以记下来，但面板**没有**新颖度、存档覆盖和行为多样性的**视图** |
| 现成的 OpenAI 或 Anthropic SDK 调用适配器 | 没有：每次调用后你自己加一行 `rec.model_call(...)` |
| 在面板里看超大规模的运行 | 面板把整个存储放在内存里，每个候选约 35 KB（100,000 个候选约 3.5 GB）。记录和 `vrsi verify` 不受影响 |
| 评判、决策、控制 | 永远不做。vRSI 不判断模型有没有进步，不替你的循环接受或拒绝，面板没有控制按钮。这是设计原则，不会改变 |
| 托管服务、遥测 | 没有。vRSI 不是托管服务，不是 agent 框架，也不是优化器 |

vRSI 不是法律意见：数据的控制者仍是你。

## 原则

* **默认只在本机运行**：没有遥测，没有更新检查；存储面板只监听 `127.0.0.1` / `::1`。不安装独立的包 `vrsi-center` 并启动 `vrsi-center uplink`，就不向任何地方发送数据；启动后只把数字发给你指定的中心节点。
* **无侵入**：默认的观察模式从不向循环回馈任何东西；评测器包装原样返回你的评测结果；记录失败可设为不影响循环。
* **默认数据最小化**：从不记录原文；题目 ID 默认用 HMAC 假名；可选的载荷库按数据主体分密钥，删除即销毁密钥；可自动生成 GDPR 第 30 条处理活动记录。
* **可验证**：RFC 8785 规范化 JSON 行、跨段 SHA-256 链、检查点、JSON Schema，以及 Python 和 JavaScript 两个实现都逐字节通过的一致性测试集。
* **可移植**：纯 Python 标准库，支持 Python 3.8 到 3.15（CPython；PyPy 理论可用但尚未测试）、x86-64 和 ARM64（树莓派、RK3588、Jetson）、Linux、macOS 和 Windows。可选扩展：`crypto`（加密）、`parquet`（Spark/Hive 导出）。
* **需要时启用零信任**：严格模式默认关闭，方便调试；开启后每次读取都重新校验、用存储目录之外的密钥锚定历史、强制最小权限，校验失败即拒绝服务。

## 环境要求

| | |
|---|---|
| Python | CPython 3.8 到 3.15。PyPy 理论可用但未测试 |
| 必需的 Python 包 | **无**：核心只用标准库 |
| 可选的 Python 包 | `cryptography>=49`（Python 3.8 上 `>=47`），用于静态加密，扩展 `crypto`；`pyarrow>=14.0.1`，用于 Parquet 导出，扩展 `parquet`；`pyyaml>=6.0.1`，用于读取 PenguinHarness 记分板，扩展 `yaml`；独立的包 `vrsi-center`，用于中心节点 |
| Node.js（可选） | 18 或更高，只用于 npm 包 `@vrsi/vrsi`（第二个独立实现的校验器），它没有任何依赖 |
| 操作系统 | Linux、macOS、Windows；x86-64 和 ARM64 |
| 硬件 | 不需要 GPU、网络、模型或 API 密钥；记录进程一个 CPU 核、约 25 MiB 内存即可；安装占 1.4 MB 磁盘，另加存储本身（实测数字见[产品规格卡](docs/zh-CN/spec-card.md)） |
| 开发 | `pip install -e ".[dev]"` 另装 pytest、pytest-cov、ruff、mypy、build、twine、bandit 和 pip-audit |

## 安装

```bash
pip install --pre vrsi                    # 核心，无任何依赖（alpha 版需要 --pre）
uv pip install --prerelease=allow vrsi    # 用 uv 也一样
pip install --pre "vrsi[crypto]"          # 加上可选的静态加密（cryptography）
pip install --pre "vrsi[parquet]"         # 加上 Parquet 导出（pyarrow）
pip install --pre "vrsi[yaml]"            # 加上读取 YAML 文件，例如 PenguinHarness 记分板（PyYAML）
npm install @vrsi/vrsi                    # Node.js 校验器和命令行前端（其余命令转给 Python）
```

五分钟上手见 [快速上手](docs/zh-CN/quickstart.md)。离线安装和端侧设备见 [安装说明](docs/zh-CN/installation.md)。

## 使用说明

更完整的步骤（包括多个进程写同一个存储）见[快速上手](docs/zh-CN/quickstart.md)。

### 1. 无需 GPU、模型或 API 密钥即可试用

```bash
vrsi demo ./demo-store          # 模拟一次 RSI 运行（合成数据，标注 simulated=true）
vrsi verify ./demo-store        # 校验哈希链、schema、序号、检查点
vrsi serve ./demo-store         # 本地只读面板；打开打印的网址并登录（新面板：admin / admin）
vrsi report ./demo-store --out report.html   # 生成可离线打开的单文件报告
vrsi report ./demo-store --aggregate-only --out overview.html   # 只含跨运行聚合统计，不含哈希
# 面板、报告和命令行输出支持 en、zh-CN、ja、ko、es、de、fr：可在页面内切换，或用 --lang / VRSI_LANG 指定默认语言
```

### 2. 接入你的循环

```python
import vrsi

with vrsi.Recorder("./vrsi-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                 # 题目 ID 默认做 HMAC 假名化
    parent = rec.artifact(prompt_v1, kind="prompt")       # 只存 SHA-256，从不存原文
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)   # 布尔列表存为位图；整数为次数；浮点为分数

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)
    rec.model_call("openai", "gpt-x", response=api_response)  # 只记 token 用量，从不记消息

    dev_facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # 每个数据划分：n、分数、新做对、新做错、p、置信区间
    accept = dev_facts["effect"] > 0 and dev_facts["p"] < 0.05           # 循环自己的规则，不是 vRSI 的
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

### 3. 不改变行为地包装已有评测函数

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # 返回与 dev 对齐的布尔列表，或 {题目ID: 布尔}
    ...
```

### 4. 复用模式（需显式开启，按功能开关）

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # 超时或出错时 outcome 不是 ok，循环按自己的默认行为继续
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # 只返回 {"pass": 布尔}，并消耗预算
```

### 5. 读取记录的数据

存储就是一个目录，里面是普通的 JSON 行文件（`log/NNNNNN.jsonl`，每行一条记录），任何 JSON 读取器都能读。
要带校验地读取，或交给其他工具：

```bash
vrsi verify ./vrsi-store --json                        # 先做完整性校验（失败时退出码为 1）
vrsi cat ./vrsi-store --type eval                      # 某一类型的记录
vrsi export ./vrsi-store --format csv --out ./export   # 也支持 jsonl、sqlite、parquet、grafana；附带 SQL 建表语句
vrsi metrics ./vrsi-store --out metrics.csv            # 只有数字的一张表
```

```python
import csv, glob                                       # 任何能读 CSV 的工具都一样
for path in sorted(glob.glob("export/eval-*.csv")):    # 每种记录类型、每段序号范围一个文件
    with open(path, newline="", encoding="utf-8-sig") as f:
        evals = list(csv.DictReader(f))
```

每种记录的字段定义见[数据格式](docs/zh-CN/data-format.md)和 JSON Schema
[schema/vrsi-0.1.schema.json](schema/vrsi-0.1.schema.json)。

### 6. 导入框架已经写下的文件

训练完成的目录、lm-evaluation-harness 样本文件、autoresearch 日志、PenguinHarness 记分板、OpenEvolve 检查点、
ShinkaEvolve 数据库和 verl 验证文件，用[命令行](#命令行)表中的 `vrsi import-*` 命令读取（[说明](docs/zh-CN/adapters.md)）。

## 证据等级

证据等级是 **vRSI 对记录事实的解读**，不属于记录的事实，而且**默认关闭**：此时日志、面板和报告里只有事实（结论、各数据划分的分数、新做对和新做错的题数、p 值）。
开启方式：`Recorder(..., interpret=True)`（把等级随每个决策存下来）、面板上的“显示 vRSI 的解读”开关、`vrsi serve --interpretation` / `vrsi report --interpretation`，或 `vrsi evidence`。
凡是显示等级的地方，都会标注为 vRSI 的解读。

| 等级 | 含义 |
|---|---|
| E0 | 候选有评测结果（只有点估计） |
| E1 | 在非留出划分上有正的配对增益；以题目数最多的划分为准，小批量上的增益被更大数据集否定时停在 E0 |
| E2 | 开发集增益显著：二值结果用精确符号检验，连续分数用配对 t 检验，p < α 且置信区间下界大于 0（声明了候选族时用校正后的 p）。指标声明为 `exact` 时有正增益即可 |
| E3 | 开发集上至少两个不同种子的重复实验，每个都为正，合并后显著 |
| E4 | 留出集上显著，且在声明的留出集预算之内 |

每个证据结果都会列出**为什么还到不了下一级**，面板据此告诉你下一步该跑什么。

## 命令行

| 命令 | 用途 |
|---|---|
| `vrsi init STORE [--encrypt]` | 新建存储 |
| `vrsi verify STORE [--json]` | 校验哈希链、规范化形式、schema、序号、分段、检查点（失败返回 1） |
| `vrsi cat STORE [--type T] [--since N] [--until N]` | 打印记录 |
| `vrsi items STORE --metric M` | 同一道题在各次评测中的记录结果，按日志顺序 |
| `vrsi compare STORE --cand H --base H --metric M` | 候选相对基线的记录事实，各数据划分并排列出 |
| `vrsi evidence STORE --cand H --base H --metric M` | 同样的事实，另加 vRSI 的解读（证据等级） |
| `vrsi export STORE --format jsonl\|csv\|sqlite\|parquet\|grafana --out DIR [--incremental]` | 导出给 MySQL、Postgres、Hive/Spark、Grafana |
| `vrsi serve STORE` / `vrsi report STORE` | 本地面板 / 离线 HTML 报告 |
| `vrsi import-adapter STORE DIR --run R [--quant-bits 4]` | 导入 PEFT 适配器目录（LoRA、QLoRA）：设置、损失曲线、权重文件哈希 |
| `vrsi import-train STORE DIR --run R [--base-model NAME]` | 导入全量微调的输出目录：损失曲线、权重文件哈希 |
| `vrsi import-scalars STORE FILE --run R [--step COLUMN] [--train ID]` | 从 JSONL 或 CSV 文件导入按步记录数值的训练日志 |
| `vrsi import-lm-eval STORE FILE --run R --artifact ID --split SPLIT` | 从 lm-evaluation-harness 的样本文件导入逐文档结果 |
| `vrsi import-autoresearch STORE FILE --run R [--descriptions]` | 导入 autoresearch 类循环的实验日志（`results.tsv` 或 `.auto/log.jsonl`）：实验、测量、保留或丢弃（[指南](docs/zh-CN/adapters.md)） |
| `vrsi import-penguin STORE scoreboard.yaml --run R` | 导入 PenguinHarness 记分板里的评测：每个用例每次运行的分数，不存文件里的平均分；需要 `vrsi[yaml]`（[指南](docs/zh-CN/adapters.md)） |
| `vrsi import-openevolve STORE CHECKPOINT --run R [--trace FILE]` | 导入 OpenEvolve 检查点里的程序：代码哈希、谱系、每个程序一个分数；轨迹文件补上检查点丢掉的程序（[指南](docs/zh-CN/adapters.md)） |
| `vrsi import-shinka STORE programs.sqlite --run R` | 导入 ShinkaEvolve 数据库里的程序：代码哈希、谱系、每个程序的分数和是否正确（[指南](docs/zh-CN/adapters.md)） |
| `vrsi watch STORE openevolve\|shinka PATH --run R` | 在独立进程里跟读运行中的 OpenEvolve 或 ShinkaEvolve 搜索的文件，记录新增内容；不改动搜索（[指南](docs/zh-CN/adapters.md)） |
| `vrsi import-verl STORE DIR --run R` | 导入 verl 训练的逐样本验证文件（`<step>.jsonl`）：每个样本在各训练步的结果（[指南](docs/zh-CN/adapters.md)） |
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | 新建适配器：生成适配器类及其契约测试（[指南](docs/zh-CN/adapter-sdk.md)） |
| `vrsi adapter list` | 列出已安装的包注册的适配器 |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | 列出、查看、复制、导入、导出和使用模板：每类 RSI 循环一个 CSV 文件（[指南](docs/zh-CN/templates.md)） |
| `vrsi skill list\|install\|plugin\|navigator` | 写出 `navigator.md`（告诉任何编程助手如何使用 vRSI 的单个文件），或把面向编程助手的 vRSI 技能（记录循环、编写适配器）放到 Codex、Claude Code、WorkBuddy、opencode、VS Code、Trae、Antigravity 或 Gemini CLI 读取的位置，或生成插件（[指南](docs/zh-CN/coding-tools.md)） |
| `vrsi metrics STORE [--out FILE]` | 把存储的指标输出为一张 CSV 表：只有数字，不含记录内容 |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | 多个分节点的中心节点、分节点上的发送进程，以及两者之间链路用的密钥和证书（[指南](docs/zh-CN/center.md)） |
| `vrsi hook claude-code STORE --settings` | 通过钩子记录 Claude Code 的工具调用（[说明](docs/zh-CN/adapters.md)） |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | GDPR 工具 |
| `vrsi zerotrust status\|harden [STORE]` | 零信任状态与加固 |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | schema、SQL 建表语句、环境检查、模拟运行 |
| `vrsi crash-report list` / `show` / `delete` | 查看和删除本地崩溃转储（默认关闭；用 `VRSI_CRASH_DUMP=1` 开启，不发送任何内容） |

凡是能用 `vrsi` 的地方都能用 `python -m vrsi`。全局选项：`--zero-trust`、`--require-encryption`、`--crash-dump`。

## 代码说明

vRSI 用 Python 编写（只用标准库），另有一个 JavaScript 写的第二校验器。源码结构：

| 路径 | 内容 |
|---|---|
| `src/vrsi/core/` | 记录器（`recorder.py`）、只追加的哈希链存储（`store.py`）、RFC 8785 规范化 JSON（`canonical.py`）、哈希、假名和 UUIDv7 ID（`ids.py`）、题目位图（`bitset.py`）、配对统计（`stats.py`）、按数据划分的记录事实（`facts.py`）、schema 校验（`schema.py`）、GDPR 工具（`gdpr.py`）、可选的载荷库（`payload.py`） |
| `src/vrsi/cli/` | `vrsi` 命令行 |
| `src/vrsi/dashboard/` | 本地面板服务、流程图及其状态机、离线报告；网页文件在 `static/` |
| `src/vrsi/adapters/`、`src/vrsi/hooks/`、`src/vrsi/sdk/` | 训练工具和 RSI 框架的导入器与实时适配器、Claude Code 钩子、适配器 SDK 及其契约测试 |
| `src/vrsi/exporters/`、`src/vrsi/metrics/` | 导出为 JSON 行、CSV、SQLite、Parquet 和 Grafana；指标表 |
| `src/vrsi/interpret/`、`src/vrsi/reuse/` | 可选的证据等级和需显式开启的复用模式，都不在核心里 |
| `src/vrsi/security/` | 登录、零信任模式、可选加密 |
| `src/vrsi/templates/`、`src/vrsi/icons/`、`src/vrsi/skill/`、`src/vrsi/locale/` | 每类 RSI 循环一个模板（各为一个 CSV 文件）、图标、编程助手技能、7 种语言的提示信息 |
| `packages/vrsi-center/` | 独立的包：中心节点、指标上行、TLS 1.3 链路的证书 |
| `npm/` | Node.js 包 `@vrsi/vrsi`：读取器和校验器、命令行前端 |
| `schema/`、`conformance/` | 格式的 JSON Schema；两个实现都必须通过的一致性测试集 |
| `examples/` | 可运行的循环：`live_selftrain`（CPU）、`live_llm`（本地模型服务）、`kernel_opt` |
| `tests/` | pytest 测试；`tests/adapters/data/` 存放用作测试数据的真实工具输出文件 |
| `tools/` | 变更审计、健壮性与资源占用审计、发布清单与签名、软件包校验、1.0 论文数据回放 |
| `audit/` | 每次变更一份经过审核的变更记录，以及所有受审计文件的基线 |

## 数据说明

vRSI 是软件，不是数据集。它不附带任何训练或评测数据，也不收集任何数据。它处理的数据，是你自己的循环写进本地存储的记录。
仓库里有以下数据文件：

| 数据 | 位置 | 内容 |
|---|---|---|
| 模拟运行 | 由 `vrsi demo STORE` 生成 | 一次合成的 RSI 运行（264 条记录），每条都标注 `simulated=true`；只用于试用 |
| 一致性测试集 | `conformance/` | 一个有效存储（2 段共 31 条记录，最终链头和记录类型见 `valid/basic.expected.json`）、六个必须校验失败的存储（改字段、删行、换行序、非规范行、尾部残缺、检查点截断），以及规范化与位图测试向量；由 `scripts/make_conformance.py` 生成 |
| 真实工具的测试数据 | `tests/adapters/data/` | 由真实工具（transformers、lm-evaluation-harness、autoresearch、verl、OpenEvolve、ShinkaEvolve、PenguinHarness）写出，或按其格式手工构造的文件；每个文件的来源、版本和许可证见其 [README](tests/adapters/data/README.md) |

存储里关于你的运行保存的内容：候选的 SHA-256 哈希（从不存原文）、题目 ID 的 HMAC 假名（默认）、每次评测逐题的结果、决策、模型调用的
token 数、训练过程的数字和工具调用的元数据。原文从不写入日志。主机名、用户名和目录写在日志之外、可删除的本地上下文文件里。
格式见[数据格式](docs/zh-CN/data-format.md)；数据保护见 [GDPR](docs/zh-CN/gdpr.md)。

vRSI 论文中报告的测试结果另存于 Zenodo：[doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217)。

## 方法

vRSI 只记录和汇报，不做决定。数据依次经过：

1. **记录**：循环（或适配器）调用 `Recorder`。候选以其内容的 SHA-256 保存，连同父代和产生它的操作。评测逐题保存，与声明的题目
   索引对齐：布尔值存为位图，整数存为次数，浮点数存为分数。题目 ID 用 HMAC 假名替换，密钥保存在存储的 `keys/` 目录。
2. **编码**：每条记录是一行规范化 JSON（RFC 8785，数字遵循 RFC 7493），带 UUIDv7 ID、序号和 `prev`（上一行的 SHA-256）。
   各行追加到分段文件，每段以检查点记录结束。每个存储同时只允许一个写入者（加锁）。
3. **校验**：`vrsi verify` 逐行检查：合法 JSON、规范字节、`prev` 等于上一行的哈希、序号、schema、分段结构和检查点。任何被改、
   被删、被插入或被调换顺序的行，以及残缺的尾部，都会被报告。Python 和 JavaScript 两个校验器分别独立编写，都逐字节通过一致性测试集。
4. **事实**：对同一批题上的候选与基线，vRSI 逐题配对，按数据划分汇报：题数、双方分数、新做对和新做错的题、平均差及其 95% 区间，
   以及单侧 p 值：二值指标用不一致对上的精确符号检验（McNemar），连续指标用配对 t 检验。循环声明了一组候选时，另给出
   Benjamini-Hochberg 校正后的 p 值。统计量以可合并的形式保存（计数与求和），多次运行的结果可以合并。
5. **展示与导出**：面板、离线报告、`vrsi items` 和各种导出都只由日志计算；每个数字都能回溯到产生它的日志行。证据等级是对这些事实
   的可选解读，并标注为 vRSI 的解读。

决策规则留在循环里：vRSI 记录循环做出的决定，从不替它做决定。

## 工程保障

vRSI 写下的记录要经得起别人校验，所以它自身的工程也同样可以校验。[工程手册](docs/zh-CN/engineering.md)里的每一条要求都写明由哪个测试或工具执行；某条要求一旦失去对应的检查，测试就会失败。

* **每次变更都经过审计**：只有测试、lint、严格类型检查和安全扫描全部通过，变更才能登记，之后由作者以外的人审核。CI 和 pre-push 钩子会拒绝任何没有变更记录的文件改动（[`audit/`](audit/)、`tools/change_audit/`）。
* **每次变更都更新产品规格卡和发布说明**，否则记录里必须写明原因（[产品规格卡](docs/zh-CN/spec-card.md)、[CHANGELOG.md](CHANGELOG.md)）。
* **统一的输出规则**：命令的结果写到标准输出，错误写到标准错误；其余输出一律经由 Python `logging`，格式统一（文本或 JSON）。lint 规则拦截随意的 `print`。
* **格式不会悄悄漂移**：CI 重新生成 JSON Schema 和包含有效日志与被篡改日志的一致性测试集，有任何差异即失败。
* **按用户安装的方式测试**：测试在构建好的 wheel 上运行，覆盖 Linux（x86-64 与 ARM64）、macOS、Windows 上的 Python 3.8 到 3.14 以及 Alpine（musl）；JavaScript 测试覆盖 Node 18 到 22。
* **核心精简、只在本机**：核心没有第三方依赖，也没有连接其他机器的代码；布局测试规定每个包可以导入什么。
* **可验证的发布**：每个版本附带签名清单；一个只依赖标准库的脚本即可校验软件包是否完整、未被改动、来自维护者（[软件包校验](docs/zh-CN/verify-package.md)）。
* **为编码助手准备好**：为常用编码工具提供的 skill 说明如何使用 vRSI、如何编写适配器（[编码工具](docs/zh-CN/coding-tools.md)）。

## 开发

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python 测试
(cd npm && npm test)        # 用同一套一致性测试集跑 JavaScript 测试
scripts/test-matrix.sh      # 在本机所有 Python 3.8 到 3.15 上分别跑有无扩展的测试（需要 uv）
```

见 [CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md) 和 [测试环境要求](docs/zh-CN/test-environment.md)。

## 引用

在研究中使用 vRSI 时，请引用软件存档。引用元数据见 [CITATION.cff](CITATION.cff)（GitHub 页面上的 "Cite this repository"）。

```bibtex
@software{vrsi,
  author    = {{vRSI contributors}},
  title     = {{vRSI: Visible and Verifiable Recursive Self-Improvement}},
  version   = {0.1.0a4},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25225469},
  url       = {https://github.com/gausstang/vRSI}
}
```

随软件报告的测试结果：[doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217)。

## 许可证与贡献

vRSI 采用 Apache License 2.0 许可，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。

欢迎贡献。[CONTRIBUTING.md](CONTRIBUTING.md) 说明了开发环境、每次变更必须通过的检查（测试、ruff、mypy、bandit），以及每次变更都需要的
变更记录（[工程手册](docs/zh-CN/engineering.md)）。缺陷和功能需求请提交到 [issue 列表](https://github.com/gausstang/vRSI/issues)；
安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。
