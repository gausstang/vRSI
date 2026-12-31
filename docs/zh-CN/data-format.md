# vRSI 数据格式规范 `vrsi/0.1`（中文版）

[English](../data-format.md) · **简体中文** · [日本語](../ja/data-format.md) · [한국어](../ko/data-format.md) · [Español](../es/data-format.md) · [Deutsch](../de/data-format.md) · [Français](../fr/data-format.md)

状态：**草案，对 vRSI 0.1.x 具有规范效力**。英文版 [../data-format.md](../data-format.md) 为准；两者不一致时以英文版为准。
机器可读的 schema 是 [`schema/vrsi-0.1.schema.json`](../../schema/vrsi-0.1.schema.json)（JSON Schema 2020-12），由 `src/vrsi/core/schema.py` 生成；
与语言无关的一致性测试集在 [`conformance/`](../../conformance)。

## 1. 设计目标

这个格式记录一个递归自改进（RSI）循环的数据流：候选产物、谱系、逐题评测结果、配对统计、接受或拒绝的决定、模型调用元数据，以及循环在复用模式下发起的查询。

* **防篡改**：只追加、带哈希链的日志，任何修改、删除、调换顺序或截断都能被发现。
* **数据最小化，便于符合 GDPR**：默认不存原文；可能关联到个人的标识一律用带密钥的假名。
* **可移植**：UTF-8 的 JSON 行，采用 RFC 8785 规范化形式；不依赖本机字节序，不用 pickle。在 ARM 板上写的日志拷到 x86 上逐字节可校验，任何有 SHA-256 的语言都能校验。
* **可合并**：所有统计量都是求和量，多个运行、多台机器的数据用 `GROUP BY ... SUM()` 就能汇总。
* **与模型和提供商无关**：模型调用只记录规范化元数据，字段对应 OpenTelemetry GenAI 名称。

## 2. 存储目录结构

```
vrsi.json                存储清单（不含任何密钥）
log/000001.jsonl         第 1 段（每行一条记录）
log/000001.ckpt          第 1 段关闭时写的旁路校验文件
keys/                    密钥，仅属主可读，永不导出、永不提交到 git
  pseudonym.key          32 字节 HMAC 假名密钥
  000001.dek             第 1 段被包装的数据密钥（仅加密存储）
  payload/<主体>.key     载荷密钥（仅启用载荷库时）
payload/                 可选载荷库，默认不存在
context/                 本地调试上下文文件（§6.2 `env`）；不属于日志，从不导出
spool/                   harness 钩子已上报、尚未写入日志的工具调用（见 docs/zh-CN/adapters.md）
hook-errors.log          钩子每失败一次记一行：时间、事件、异常类名
.lock                    单写入者锁
.gitignore               忽略 keys/、payload/、索引文件、.lock
```

段文件名是从 `000001` 开始、不留空号的 6 位数字。当前段超过 `segment_max_bytes`（默认 64 MiB）时滚动到新段；每个写入者启动时也会新开一段，从不向别人创建的段追加。

### 2.1 清单 `vrsi.json`

| 键 | 类型 | 含义 |
|---|---|---|
| `format` | 字符串 | `"vrsi/0.1"` |
| `store` | UUIDv7 | 存储 ID，每条 `seg` 记录里也会写 |
| `created` | 时间串 | 创建时间（§3.4） |
| `writer` | 字符串 | 创建它的软件 |
| `segment_max_bytes` | 整数 | 滚动阈值 |
| `enc` | 对象或 `null` | 加密配置（§8），未加密时为 `null` |
| `payload` | 对象 | `{"enabled": 布尔, "encrypted": 布尔}` |

清单只是配置，不是证据，校验时不能信任它（见 §9）。

### 2.2 旁路校验文件 `NNNNNN.ckpt`

段关闭时写入的 JSON：`seg`、`lines`（含检查点记录在内的行数）、`bytes`、`last`（该段最后一行的 SHA-256）、`next_seq`，零信任模式下还有 `mac`（§9）。旁路文件存在但 `last` 或 `lines` 与段内容不符时，校验器必须报错。旁路文件不是 JSON 对象，或其 `seg`、`bytes`、`next_seq` 与段内容不符时，校验器也应当报错。

## 3. 行与编码

### 3.1 规范化 JSON

每行是一个 JSON 对象，按 **RFC 8785（JSON 规范化方案，JCS）** 序列化、UTF-8 编码，后接一个 `\n`。没有 BOM，没有 `\r`。因此：

* 对象键按 UTF-16 码元排序，不输出空白；
* 字符串只转义 `"`、`\` 和 U+0000 到 U+001F（`\b \f \n \r \t` 用短形式，其余用小写 `\u00xx`）；
* 数字采用 ECMAScript `Number.prototype.toString` 的写法（`1`、`0.1`、`1e+21`、`5e-324`；`-0` 写作 `0`）。

校验器必须把解析后的对象重新规范化，与原始字节不同即判为错误。解析器必须拒绝重复键。

### 3.2 数字（I-JSON，RFC 7493）

* 整数必须满足 `|n| <= 2^53 - 1`，更大的整数必须写成十进制字符串（`tns` 就是这样）。值为整数、落在 `(2^53-1, 1e21)` 区间的浮点数会被打印成纯数字串，也按此规则拒绝。
* 不允许 `NaN`、`Infinity`。
* 非整数按 IEEE 754 双精度。

### 3.3 哈希与标识

| 形式 | 模式 | 用途 |
|---|---|---|
| 内容哈希 | `sha256:` + 64 位小写十六进制 | 不含个人数据的内容：代码、提示词模板、配置、权重 |
| 假名 | `hmac:` + 64 位小写十六进制 | 用 `keys/pseudonym.key` 做 HMAC-SHA256；凡可能关联到个人的都用它 |
| 链哈希 | 64 位小写十六进制 | 一行原始字节的 SHA-256（`prev`、`last`） |
| 记录 ID | UUIDv7（RFC 9562） | 全局唯一、按时间有序；导出时的幂等去重键 |

按 EDPB 01/2025 指南，假名化数据仍是个人数据。假名密钥不得写入日志、导出或报告。`run.pkey` 记录密钥指纹，让使用者能判断两个存储是否属于同一假名域，而不会知道密钥本身。

### 3.4 时间

`ts` 为 UTC，固定形式 `YYYY-MM-DDTHH:MM:SS.nnnnnnnnnZ`（9 位纳秒）。`tns` 是同一时刻的 Unix 纳秒数，写成十进制**字符串**（超过 2^53）。两者必须一致。

### 3.5 位图

逐题的对错结果用位图表示。第 *i* 题（在题目索引中的位置，从 0 开始）是第 `floor(i/8)` 个字节的第 `i mod 8` 位（低位在前）。字节数为 `ceil(n/8)`，超出 `n` 的填充位必须为 0。传输时用带填充的标准 base64（RFC 4648 §4）。例：`n = 10`，第 0、3、8 题为真，字节为 `09 01`，base64 为 `CQE=`。

## 4. 哈希链与序号

* `seq` 是全存储统一、连续不留空号的计数，从 0 开始。它同时是**快照**：“快照 s 时的存储”指所有 `seq < s` 的记录。日志只追加，所以快照永远不变。
* `prev` 是**上一行原始字节**（不含换行）的 SHA-256，跨段连续；全存储第一行的 `prev` 是 64 个 0。
* 哈希按磁盘上的原样计算；加密记录算在密文信封上（§8）。

校验器按行依次检查：是合法 JSON 对象；是规范化字节；`prev` 等于上一行哈希；`seq` 等于期望值；符合 schema（§6）；`id` 不重复；段结构正确（§5）。

## 5. 段结构

* 每段第 1 行必须是 `seg` 记录，其 `seg` 等于文件编号，`store` 等于清单中的 ID。
* 已关闭的段以 `checkpoint` 记录结尾，之后不得再有记录。`count` 是检查点之前的行数，`last` 是检查点前一行的哈希。
* 没有检查点的段，要么是当前活动段（最后一段），要么是写入者崩溃留下的。后者报警告而不是错误，因为哈希链仍能证明其内容。
* **半行尾巴**：写入者在写一行时崩溃，最后一段末尾会有一截没有换行的字节，它从未提交。下一个写入者会截掉这些字节，并在新 `seg` 记录的 `torn` 字段里记录被删字节的段号、长度和 SHA-256。修复前校验器会把它报为错误。

## 6. 记录

### 6.1 信封字段（所有记录都有）

| 字段 | 类型 | 必填 | 含义 |
|---|---|---|---|
| `v` | `"vrsi/0.1"` | 是 | 格式版本 |
| `t` | 字符串 | 是 | 记录类型（§6.2） |
| `id` | UUIDv7 | 是 | 记录唯一 ID |
| `run` | 名称 | 是（`seg`、`checkpoint` 除外） | 运行 ID，模式 `[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}` |
| `seq` | 整数 | 是 | 全局序号（§4） |
| `ts`、`tns` | 字符串 | 是 | 时间（§3.4） |
| `prev` | 64 位十六进制 | 是 | 链哈希（§4） |
| `pd` | `none` / `pseudo` / `ref` | 是 | 个人数据类别：无；含假名；含载荷引用 |
| `src` | `obs` / `inf` / `imp` | 是 | 来源：实时观测；适配器推断；事后导入 |
| `x` | 对象 | 否 | 扩展字段，键名为 `命名空间/名称`（如 `org.example/notes`），最多 32 个 |
| `inferred` | 字段名列表 | 否 | 本记录中由适配器推断而非直接观测得到的字段；每一项必须是记录中存在的字段，不含信封字段 |

**严格性**：未声明的字段即为错误。未知的值**省略**，不填默认值（提供商不报缓存 token 时，不写 `tok.cache_r`，而不是写 0）。记录不可修改，纠错靠追加新记录。

`pd` 规则：记录中只要含有 `hmac:` 值，`pd` 必须是 `pseudo`（或 `ref`）；含有载荷引用时 `pd` 必须是 `ref`。

### 6.2 记录类型

#### `seg` 段头（由存储自动写入）
`seg`（段号）、`store`（存储 ID）、`writer`（写入软件和运行时）；可选 `enc`（加密存储：算法、密钥编号、被包装密钥文件的哈希）、`anchored`（零信任：本段检查点带锚定 MAC）、`torn`（从上一段截掉的未提交字节）。

#### `run` 运行声明
| 字段 | 必填 | 含义 |
|---|---|---|
| `mode` | 是 | `observe`：vRSI 不向循环回馈任何东西；`reuse`：开放拉取式查询 |
| `name`、`framework`（`{name, version}`） | 否 | 运行名称；被观测的 RSI 系统 |
| `reuse` | 否 | 开启的复用功能（§7）；observe 模式下必须为空 |
| `metrics` | 否 | 指标声明 `{name, lower_is_better, score_type, min?, max?, exact?}`，`score_type` 取 binary、continuous、levels。`exact: true` 声明分数是确定性的，且 dev 题目就是完整目标而不是抽样（例如单个优化实例）；这时 dev 上有正增益即为 E2，不做显著性检验，E2 也是最高等级 |
| `holdout_budget` | 否 | 留出集可被计量使用的次数（§7.3） |
| `budget` | 否 | 循环开始时给定的预算：`usd`、`tokens`、`evals`、`secs`、`iterations` 中的任意几项（至少一项）；见 `run_end` |
| `retention_days`、`seed`、`config`、`pkey` | 否 | 载荷保留期、随机种子、配置哈希、假名密钥指纹 |
| `labels` | 否 | 自由标签（不要放个人数据） |
| `latents` | 否 | 隐空间声明 `{space, dtype, shape, encoder, layer?, pooling?}` |

#### `item_index` 题目索引
`split`（划分名；`search`、`dev`、`holdout` 有明确的泄漏规则，见 §7.2）、`ver`（同一运行同一划分内的版本号）、`n`（题数，必须等于 `items` 长度）、`items`（题目 ID：默认是假名，`pd` 为 `none` 时可以是公开 ID）、`hash`（`items` 规范化 JSON 的 SHA-256）。所有引用这个索引的结果，第 *i* 位就是 `items[i]`。

#### `artifact` 候选产物
`hash`（内容哈希或假名；内容本身从不存储）、`kind`（prompt、memory、skill、config、code、weights、adapter、workflow、data、other）、`parents`（父代列表，最多 64 个，不能包含自己）；可选 `op`（产生它的算子）、`gen`（代数）、`ctx`（提议上下文哈希）、`label`、`size`、`train`（产出该产物的那次训练的 `train` 记录 id）、`shown`（提议者产生它时，**除父代之外**还看到的其他已记录产物的 id 列表，最多 64 个：灵感程序、从档案或最优候选列表中取出的示例；不能包含自己或父代，id 不重复；缺省表示写入方没有说明）。

#### `eval` 一次评测
| 字段 | 必填 | 含义 |
|---|---|---|
| `artifact`、`evaluator` | 是 | 被评对象；评测器标识（推荐用内容哈希）；成对比较的两次评测评测器不同时，读取端显示警告（[debugging.md](debugging.md) 第 12 节） |
| `split`、`index` | 是 | 划分名，以及对应 `item_index` 记录的 `id` |
| `metric`、`n`、`k` | 是 | 指标；题数（等于索引的 `n`）；每题采样次数 |
| `bits` / `counts` / `scores` | 三选一（失败时没有） | 逐题结果：位图（要求 `k = 1`）；0 到 k 的成功次数；数值分数。评测失败时没有 |
| `mask` | 否 | 实际评了哪些题的位图；缺省表示全部 |
| `seed` | 否 | 重复实验的种子（E3 需要至少两个不同种子） |
| `mean` | 是（失败时没有） | 已评题目上的均值。评测失败时没有 |
| `cost` | 否 | `{usd, secs, tok_in, tok_out}` |
| `outcome` | 否 | 评测如何结束：`ok`、`error`、`timeout`、`invalid`、`infra`；缺省表示 `ok`。其他取值都表示候选**没有得分** |
| `error` | 否 | 使评测失败的错误的类名或种类（如 `ZeroDivisionError`、`TimeoutError`），≤128 字符；从不存储错误信息。只能与 `ok` 以外的 `outcome` 一起出现 |
| `attempt` | 否 | 整数 ≥ 1：这次评测记录的是对这些题的第几次作答，1 表示第一次。缺省表示写入方没有说明 |
| `after` | 否 | 它所接续的那次作答的 `eval` 记录的 `id`；只能与 `attempt` ≥ 2 一起出现 |
| `feedback` | 否 | `{kind, items?, hints?}`：被评测的系统在再次作答之前，就上一次作答看到了什么；只能与 `attempt` ≥ 2 一起出现 |

**作答次数与反馈。** 如果循环让系统答一道题、给它看一些内容、再让它答一次，那么每次作答写一条 `eval`：`artifact` 和题目索引相同，`attempt` 为 1、2……，后一次用 `after` 指向前一次。`feedback.kind` 取值为：`none`（只是再问一次，什么都没给看）、`verdict`（只告诉对错）、`error`（报错信息或检查器输出）、`hint`（提示）、`reference`（参考答案）、`critique`（模型或人的评审意见）、`other`。`feedback.items` 是位图，标出哪些题看到了内容；缺省表示写入方没有说明是哪些题。`feedback.hints` 按索引顺序、恰好为这些题逐一列出所看到内容的内容哈希（或假名，此时 `pd` = `pseudo`）。提示的原文从不存储。这些字段是循环上报的事实；vRSI 不从中推导任何结论，比较两次作答时只用记录下来的结果。

**得分之前就失败。** 如果候选的评测没有产生结果就结束了，记为一条 `outcome` 不是 `ok` 的 `eval`：`error`（抛出异常或以错误退出）、`timeout`（超时）、`invalid`（打分前被检查拒绝，例如无法编译或被守卫拒绝）或 `infra`（是机器或服务出了故障，不是候选本身）。这样的记录没有 `bits`、`counts`、`scores`、`mask` 和 `mean`：框架只为表示“没有结果”而写下的分数（例如 0.0）不作为分数记录。`error` 记录错误的类名或种类；错误信息从不存储，因为其中可能有个人数据或候选的内容。读取方把失败的评测与有分数的评测分开：统计它们（多少候选失败、如何失败），但不计入任何均值、比较或统计量。在产生了结果的评测中个别题目的失败，仍按评测器给的分数留在结果里。没有产生任何候选的提议没有可评测的 `artifact`，不是 `eval`；它计入 `family_size`（见 `decision`）。

#### `stats` 可合并的配对统计量（`d_i = 候选_i − 基线_i`）
`base`、`cand`、`split`、`metric`、`index`、`n`、`sum_d`（Σd）、`sum_d2`（Σd²）、`n10`（基线对、候选错）、`n01`（候选对、基线错）；可选 `log_e`（e 值的对数）、`e_n`、`evals`（所用基线评测和候选评测的 id，按此顺序；旧日志只列候选评测）。越小越好的指标会把差值取反，保证正数总是“候选更好”。除 `log_e` 外，合并时逐项相加即可。`decision` 引用的 `stats` 记录只描述它所写 `index` 上的一次配对比较；E3 合并的多次重复不写进这条记录。

#### `decision` 决定
`artifact`、`verdict`（accept / reject / hold）、`by`（rsi / human / gate）；可选 `base`、`gate`、`evidence`（E0 到 E4）、`stats`（对应 `stats` 记录的 ID）、`reason`（不超过 500 字，不写个人数据）、`holdout_left`、`family`、`family_size`、`p_adj`。vRSI 只记录循环自己的决定，不替它决定。

`evidence` 是 **vRSI 对记录事实的解读**，不是记录的事实。默认不写入：除非显式开启了解读（`Recorder(interpret=True)`），写入方不得（MUST NOT）写这个字段。读取方不得（MUST NOT）要求它存在，并且必须（MUST）把它作为解读、与事实（`verdict`、`stats`、`p_adj`、`eval` 记录）分开展示。读取方可以应要求从事实计算等级；这时用的是它自己的 `alpha`（默认 0.05），可能与存储等级时用的不同。

**一步里比较多个候选。** 循环在一步里（一轮提议、一个批次）拿多个候选和同一个基线比较时，这一步的所有决定共用同一个 `family` 名。`family_size`（≥ 1）是这一步的假设总数，**包括没产生候选的提案**（按 p = 1 计），这样只看日志就能重算校正。`p_adj` 是 `artifact` 在族内经 Benjamini–Hochberg 校正后的单侧 dev p 值。有 `p_adj` 时，证据等级 E2 要求 `p_adj ≤ alpha`（循环自己的水平，比如它的 BH `q`），不再用单次检验的 `p < alpha`；不填族时 E2 按单次检验算，候选一多就会高估证据。

**整次运行的挑选。** 循环最后在 dev 划分上挑出最优候选时，把这次挑选再记成一条决定（最优候选对比起点），它的 `family` 包含所有在该划分上打过分的候选。最终选择的 E2 就用按挑选校正后的 p 值。

**被否定的增益。** E1 要求在非留出划分上有正的配对增益。多个非留出划分都有配对比较时，以题目数最多的为准（相同则取 dev）。小划分上的增益（比如 3 道题的小批量）如果没有被更大的划分证实，就停在 E0，证据结果带 `contradicted: true`。

#### `model_call` 模型调用元数据
| 字段 | 对应 OTel GenAI | 含义 |
|---|---|---|
| `provider` | `gen_ai.provider.name` | 规范化名称：openai、anthropic、gcp.gemini、deepseek、mistral_ai、local 等 |
| `model` / `model_resp` | 请求模型 / 响应模型 | |
| `tok.in` | `gen_ai.usage.input_tokens` | **包含**缓存命中的输入（Anthropic 的 input_tokens 加缓存读写） |
| `tok.out`、`tok.cache_r`、`tok.cache_w`、`tok.reason` | 输出、缓存读、缓存写、推理 token | |
| `params` | 请求参数 | temperature、top_p、top_k、max_tokens、seed、reasoning_effort |
| `finish`、`latency_ms` | 结束原因、耗时 | |
| `msgs_ref` | 消息 | 只存载荷库引用，日志里永远没有消息原文 |
| `engine`、`weights_hash`、`role`、`artifact`、`cost` | — | 推理引擎、本地权重哈希、角色、相关候选、成本 |

#### `train` 一次训练的开始（全量微调、LoRA、QLoRA 等）
所有字段都可选：没有出现的字段表示没有观测到。vRSI 不保存“训练方法”标签。有 `peft` 对象说明训练的是适配器；`peft.type` 为 `LORA` 且同时有 `quant` 对象，就是通常所说的 QLoRA。

| 字段 | 类型 | 含义 |
|---|---|---|
| `base` | id | 训练所基于的权重的产物 id |
| `base_model` | string ≤256 | 训练工具给出的基座模型名；本地路径只保留最后一段 |
| `base_rev` | string ≤128 | 基座模型的版本 |
| `trainer` | {name, version} | 训练库 |
| `peft` | object | 适配器设置：`type`（必填，如 `LORA`）、`r`、`alpha`、`dropout`、`targets`（挂载的模块）、`bias`、`task`、`dora`、`rslora`、`save`（modules_to_save）、`config`（`adapter_config.json` 的 SHA-256） |
| `quant` | object | 训练时基座模型的量化：`bits`（必填）、`type`（如 `nf4`）、`double`、`compute`、`lib` |
| `hp` | object | 超参数：`lr`、`epochs`、`max_steps`、`batch`、`grad_accum`、`weight_decay`、`warmup`、`optimizer`、`scheduler`、`max_grad_norm`、`precision`、`seed` |
| `data` | object | 训练数据：`n`（样本数）、`fingerprint`（指纹）、`artifact`（已记录的 `data` 产物 id）；不保存样本本身 |
| `params` | object | 参数量：`total`（全部）、`trainable`（可训练） |
| `steps` | int | 计划的优化步数 |
| `device` | string ≤64 | 模型所在设备 |
| `label` | string ≤200 | 人工标签 |

#### `train_log` 训练在某一步记下的数值
| 字段 | 类型 | 含义 |
|---|---|---|
| `train` | UUIDv7 | 对应 `train` 记录的 id |
| `step` | int | 优化步数 |
| `epoch` | number | 轮次（可以是小数） |
| `metrics` | {name: number} | 按名称记录的数值（`loss`、`learning_rate`、`grad_norm`、`eval_loss` 等） |
| `nonfinite` | list of names | 值为 NaN 或无穷大的数值名称；JSON 无法保存这类数值，所以保留名称 |

#### `train_end` 训练上报了结束
只有 `train` 记录而没有 `train_end` 记录，表示训练没有上报结束：崩溃、被终止，或仍在运行。

| 字段 | 类型 | 含义 |
|---|---|---|
| `train` | UUIDv7 | 对应 `train` 记录的 id |
| `outcome` | enum | `ok` 或 `error` |
| `steps` | int | 已完成的优化步数 |
| `epoch` | number | 轮次（可以是小数） |
| `secs` | number | 实际耗时（秒） |
| `error` | string ≤128 | `outcome` 为 `error` 时的异常类名；不保存异常信息 |

#### `tool_call` 智能体 harness 的一次工具调用
参数和结果从不保存。`args`、`result`、`session`、`call`、`parent` 都是 HMAC 假名（§3.3），只要出现其中之一，`pd` 就是 `pseudo`。`args` 相同表示输入相同。

**由代码发起的调用（程序化工具调用）。** 模型可以写一段调用工具的程序，例如 Claude API 的程序化工具调用：这类调用的每个 `tool_use` 块都在 `caller.tool_id` 里写明发起它的代码运行。结果交给该程序，只有程序自己的输出进入模型的上下文。`via` 为 `code` 表示这样的调用，`parent` 保存该代码运行 id 的带密钥哈希；harness 用该 id 记录这次代码运行时，`parent` 就等于那条记录的 `call`。没有 `via` 时，日志不说明调用是怎样发起的。

| 字段 | 类型 | 含义 |
|---|---|---|
| `harness` | name | harness 名称，如 `claude-code` |
| `tool` | string ≤256 | harness 给出的工具名 |
| `server` | string ≤128 | 提供该工具的 MCP 服务器 |
| `agent` | string ≤128 | 发起调用的智能体或子智能体类型 |
| `outcome` | enum | `ok`（执行并返回）、`error`（执行但失败）、`denied`（执行前被拒绝） |
| `interrupt` | bool | 失败是被中止，而不是工具自己报的错 |
| `session` | pseudonym | harness 会话 id 的假名 |
| `call` | pseudonym | harness 调用 id 的假名 |
| `args`, `args_size` | pseudonym, int | 序列化参数的假名和字节数 |
| `result`, `result_size` | pseudonym, int | 序列化结果的假名和字节数 |
| `latency_ms` | number | harness 测得的耗时 |
| `artifact` | id | 智能体当时运行的候选（如已知） |
| `via` | enum | `direct`（模型自己要求的调用）或 `code`（模型编写的程序发起的调用；结果交给该程序，不进入模型的上下文） |
| `parent` | pseudonym | 发起该调用的代码运行在 harness 中的 id 的假名；只能与 `via` 为 `code` 同时出现 |
| `at` | string (ns) | harness 上报该调用的 Unix 时间（纳秒）；记录晚于上报时间写入时才有（钩子暂存区） |

#### `run_end` 循环上报了运行如何结束
只有 `run` 记录而没有 `run_end` 记录，表示运行没有上报结束：崩溃、被终止、仍在运行，或者其框架不提供这一信息。只有循环说明运行已结束时才写这条记录（`Recorder.end(...)`，或看到框架结束事件的适配器），关闭记录器本身不会写。运行恢复后再次结束会再写一条 `run_end`，以最后一条为准。

| 字段 | 类型 | 含义 |
|---|---|---|
| `outcome` | enum | `done`（循环自己的停止规则）、`budget`（循环说明预算用尽）、`stopped`（被外部停止）或 `error` |
| `error` | string ≤128 | `outcome` 为 `error` 时的异常类名；不保存异常信息 |
| `best` | 产物 id | 循环最终选出的产物（如果它给出） |
| `used` | object | 运行实际用掉的量，单位与 `run.budget` 相同：`usd`、`tokens`、`evals`、`secs`、`iterations`（至少一项） |
| `budget` | object | 循环到结束时才给出的预算，单位相同；开始时已知的预算写在 `run.budget` |

vRSI 不判断预算是否守住：概览只在循环上报的结束方式旁边显示已用的比例。

#### `latent` 向量或张量的引用
`hash`（字节的 SHA-256）、`space`（标识编码器权重、层、池化、归一化、维度和分词器的哈希）、`dtype`、`shape`；可选 `store`（载荷引用）、`artifact`、`item`。由个人数据算出的向量本身就是个人数据（嵌入可被反推回原文），所以字节只放在载荷库。不同 `space` 的向量不能相互比较。

#### `read` 一次复用查询
`query`、`snapshot`（序号）、`outcome`（ok、timeout、error、denied、budget_exhausted）、`latency_ms`；可选 `split`、`result`（答案规范化后的 SHA-256，仅 ok 时有）、`budget_left`。

#### `env` 日志的某一部分是在哪里、用什么写入的
记录器每打开一次存储（一次*会话*）写一条。除 `level` 外的字段都是可选的，读不到就不写。

| 字段 | 类型 | 含义 |
|---|---|---|
| `level` | `basic` / `host` | `host`：这次会话有一个本地上下文文件 |
| `host` | 假名 | 主机名的带密钥假名：只能区分“同一台机器”和“另一台机器” |
| `os` | `{system, release, machine}` | 操作系统与 CPU 架构 |
| `py` | `{impl, version}` | Python 实现与版本 |
| `vrsi` | 字符串 | vRSI 版本 |
| `cpus`、`pid` | 整数 | CPU 数、进程号 |
| `pkgs` | 名称→版本 | 进程已导入的常见机器学习包的版本 |
| `git` | 十六进制 | 工作目录检出的提交 |
| `detail` | 假名 | 本地上下文文件的带密钥哈希（用假名密钥计算的 HMAC-SHA256） |

**本地上下文文件。** 主机名、用户名、工作目录、存储路径、脚本路径、解释器路径、命令行（疑似密钥替换为 `***`）以及白名单内的环境变量写入存储目录下的 `context/<detail 的十六进制>.json`，从不写入日志。该文件不在哈希链内，禁止导出，可随时删除；删除会记为一条 `erase` 记录，`target` = `context`，`ref` = `detail` 的值。若文件的带密钥哈希与 `detail` 不符，读取方不得显示它。加密存储不得写上下文文件。含 `host` 或 `detail` 的记录，`pd` 必须为 `pseudo`。采集是被动的：不启动子进程、不联网、不做 DNS 查询。

#### `adapter` 适配器能观测到什么
每个适配器在每次运行中写一条，在适配器启动时写入。它是适配器对自己观测范围的声明，不是测量结果。读取方据此区分两种情况：循环的某个部分适配器根本看不到，或者看得到但没有记录。没有 `adapter` 记录的运行不作任何声明。

| 字段 | 类型 | 含义 |
|---|---|---|
| `name` | 名称 | 适配器的标识 |
| `version` | 字符串，可选 | 适配器的版本 |
| `via` | `callback` / `files` / `protocol` / `api` | 适配器接在循环的哪里 |
| `observes` | 列表 | 适配器汇报的记录类型，取自 `artifact`、`eval`、`decision`、`model_call`、`latent`、`train`、`train_log`、`train_end`、`tool_call`、`run_end` |
| `roles` | 列表，可选 | 针对 `model_call`：适配器汇报哪些角色的调用。缺省表示任意角色 |

#### `template` 运行是按哪个模板设置的
按模板设置运行时写入（见[模板](templates.md)）。它说明选用了哪份对循环的描述，而不是循环做了什么。同一模板和哈希在每次运行中只写一次；用修改后的模板再次设置时会再写一条，以最新一条为准。没有 `template` 记录的运行不是按模板设置的。

| 字段 | 类型 | 含义 |
|---|---|---|
| `template` | 模板标识符 | 模板的标识符：小写字母、数字、`_` 或 `-`，以字母开头，最多 64 个字符 |
| `hash` | 64 位十六进制 | 模板内容的 SHA-256，与 `vrsi template show` 打印的一致。模板文件本身不在日志中 |

#### `erase` 删除事件
`target`（payload、subject、segment_key、context）、`ref`（载荷引用、主体假名或 `segment:NNNNNN`）、`reason`（retention、request、other）、`key_destroyed`。

#### `checkpoint` 段尾（由存储自动写入）
`count`、`last`；可选 `mac`（零信任锚定，§9）。

### 6.3 JSON Schema 无法表达、由校验器检查的语义规则

1. `item_index.n == len(items)`；`eval.n` 等于所引用索引的 `n`；位图长度与 `n` 匹配。
2. `eval` 的 `bits`、`counts`、`scores` 恰好一个；`bits` 要求 `k == 1`；每个计数不超过 `k`。
3. `stats.n10 + stats.n01 ≤ n`；`base ≠ cand`；`decision.base ≠ artifact`；一条 `eval` 恰好含 `bits`、`counts`、`scores` 之一和 `mean`，除非其 `outcome` 不是 `ok`，那时这些字段和 `mask` 都没有；`error` 只能与这样的 `outcome` 一起出现。产物不能是自己的父代；`artifact.shown` 中的 id 不重复，既不是自己也不是父代，其中有假名时 `pd` 为 `pseudo`。
4. `pd` 一致性（§6.1）；observe 模式下 `run.reuse` 为空；`ts` 与 `tns` 一致。
5. `train_log` 必须有 `metrics` 或 `nonfinite`，同一名称不能两边都出现；`train_end.error` 只能与 `outcome` 为 `error` 同时出现；`train.params.trainable ≤ total`；`run_end.error` 只能与 `outcome` 为 `error` 同时出现，`run_end.best` 是假名时 `pd` 为 `pseudo`；含 `session`、`call`、`args`、`result` 或 `parent` 的 `tool_call`，其 `pd` 为 `pseudo`，且 `parent` 只能与 `via` 为 `code` 同时出现。
6. `adapter.observes` 和 `adapter.roles` 中的值不得重复；只有 `observes` 含 `model_call` 时才能有 `roles`。
7. `eval.after` 和 `eval.feedback` 只能与 `attempt` ≥ 2 一起出现；`after` 不能是本记录自己的 `id`；`feedback.items` 的长度为 `n`；`feedback.hints` 需要有 `feedback.items`，且其中每个置位的题对应一项。

## 7. 复用语义

### 7.1 保证
复用按运行、按功能单独开启。vRSI 只回答 RSI 循环主动发起的**拉取**查询，从不调用、推送或修改循环。每次查询读取一个不可变快照，并以 `read` 记录写下快照号和答案哈希，任何答案都可以重放。超时或出错时返回“无建议”，循环按自己的默认行为继续。

功能：`eval_cache`（评测去重缓存）、`parent_select`（考虑不确定性的父代选择）、`contrast`（修好和弄坏的题）、`regression_guard`（回归保护）、`holdout_gate`（留出集门控）、`advise`（反馈包）。

### 7.2 按划分的泄漏规则
| 划分 | 查询能返回什么 |
|---|---|
| `search` | 逐题细节，包括题目 ID |
| `dev` | 只有位置和对错，不含题目 ID |
| `holdout` | 只能通过 `holdout_gate` 得到 `{"pass": 布尔}`，并消耗预算 |
| 其他 | 按 `dev` 处理 |

### 7.3 留出集计量
`run.holdout_budget` 限制留出集被适应性使用的次数。每次得到回答的 `holdout_gate` 消耗 1 个单位。预算用完后查询返回 `budget_exhausted`，之后的候选也拿不到 E4。

## 8. 静态加密（可选，默认关闭）

* 加密记录写成信封 `{"v","t":"enc","seq","prev","kid","ct"}`；`seg` 和 `checkpoint` 保持明文（不含个人数据）。`ct` 是 AEAD 加密内层规范化记录后的 base64。
* 算法：AES-256-GCM（默认）或 ChaCha20-Poly1305，不使用 RSA。
* nonce：4 字节大端段号拼 8 字节大端 `seq`；每段使用新的 256 位数据密钥，同一密钥下 nonce 永不重复。
* 附加认证数据：去掉 `ct` 的信封的规范化 JSON（绑定版本、序号、前一行哈希和密钥编号）。
* 密钥层级：口令经 Argon2id（t=3, p=4, m=64 MiB，RFC 9106 第二推荐参数）派生主密钥，不支持时用 scrypt（N=2^17, r=8, p=1），或使用 32 字节原始密钥文件。每段数据密钥用主密钥包装后存在 `keys/NNNNNN.dek`，不在哈希链里；`seg.enc.dek` 记录该文件的哈希。
* 内层记录的 `seq`、`prev` 必须与信封一致。
* 删除 `.dek` 文件即对该段做密码学粉碎：哈希链仍可校验，内容不可读。
* 加密只隐藏内容，不隐藏记录数、长度和时间。

## 9. 零信任锚定（可选，默认关闭）

不带密钥的哈希链只能证明内部一致；能改写整个目录的攻击者可以把整条链重算一遍。零信任严格模式下，每个已关闭段的 `checkpoint.mac` 为
`HMAC-SHA256(锚定密钥, "vrsi-anchor|" || 存储ID || "|" || 段号 || "|" || last)`（十六进制），旁路文件对最终链头也带同样的 MAC。锚定密钥必须放在存储目录之外（默认 `~/.config/vrsi/anchor.key`）。持有密钥的校验器发现不符必须报错；严格模式的校验器发现已关闭段没有 MAC 也必须报错。尚未关闭的活动段在关闭前只受哈希链保护。

## 10. 导出

| 格式 | 布局 | 说明 |
|---|---|---|
| JSONL | `records-<起>-<止>.jsonl` | 规范化记录（已解密） |
| CSV | `<类型>-<起>-<止>.csv` 加 `schema.{mysql,postgres,sqlite,hive}.sql` | 每种记录一张表；嵌套对象展开为 `父_子` 列；列表存为 JSON 文本 |
| SQLite | `vrsi.sqlite` | 增量更新，`vrsi_meta.until` 记录进度 |
| Parquet | `<类型>/run=<运行>/date=<日期>/part-<起>-<止>.parquet` | Hive 风格分区，供 Spark、Hive、Trino 使用；需要 `vrsi[parquet]` |
| Grafana | `grafana-dashboard.json` | 配合 Grafana 的 SQLite 数据源；vRSI 不运行也不连接 Grafana |

每次导出都会写 `_manifest.json` 记录快照区间。按 `id` 重复导入是幂等的。密钥和载荷永不导出。导出加密存储必须显式加 `--allow-plaintext`。

## 11. 版本规则

* 小版本只能新增可选字段、记录类型或枚举值（例如新的 `artifact.kind`），不改名、不改类型、不删除。
* 同一版本内校验保持严格：该版本没有定义的枚举值是错误。在新值加入之前，写入方必须使用最接近的已定义值（`artifact.kind` 用 `other`），并可以把具体类型写进扩展字段，例如 `"x": {"org.example/kind": "policy_checkpoint"}`。
* 读取方遇到不认识的 `v` 必须拒绝，而不是猜。
* 每个版本都发布 JSON Schema 和一致性测试集。相对设计讨论中的 v0 草案，0.1 新增了：`seg` 段头记录、全局 `seq`、`x` 扩展字段、`latent` 记录，以及零信任的 `mac`、`anchored` 字段。
* 2026-12-10 向 `vrsi/0.1` 新增，均为可选：`eval.attempt`、`eval.after`、`eval.feedback`。不使用它们的日志没有变化，仍然有效。在此日期之前构建的读取方会拒绝使用了这些字段的日志。
* 2026-12-30 向 `vrsi/0.1` 新增，可选：`artifact.shown`（提议者除父代之外还看到了什么）。不使用它的日志没有变化，仍然有效。在此日期之前构建的读取方会拒绝使用了这个字段的日志。
* 2026-12-31 向 `vrsi/0.1` 新增，均为可选：`eval.outcome`、`eval.error`（得分之前就失败的评测）；`outcome` 不是 `ok` 时，没有结果和 `mean`。不使用它们的日志没有变化，仍然有效。在此日期之前构建的读取方会拒绝使用了这些字段的日志。
* 2026-12-31 向 `vrsi/0.1` 新增，均为可选：`run.budget` 与记录类型 `run_end`（运行如何结束、最终产物和用量）。不使用它们的日志没有变化，仍然有效。在此日期之前构建的读取方会拒绝使用了它们的日志。
* 2026-12-30 向 `vrsi/0.1` 新增，均为可选：`tool_call.via`、`tool_call.parent`（由代码发起的调用，即程序化工具调用）。不使用它们的日志没有变化，仍然有效。在此日期之前构建的读取方会拒绝使用了这些字段的日志。

## 12. 示例

见英文版 §12，或直接打开 `conformance/valid/basic/log/000001.jsonl`。其中一条 `eval` 记录的 `bits` 为 `SQE=`，即字节 `49 01`，表示 9 道题中第 0、3、6、8 题答对，所以 `mean` = 4/9。
