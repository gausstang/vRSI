# 调试 vRSI

[English](../debugging.md) · **简体中文** · [日本語](../ja/debugging.md) · [한국어](../ko/debugging.md) · [Español](../es/debugging.md) · [Deutsch](../de/debugging.md) · [Français](../fr/debugging.md)

## 1. 第一步

```bash
vrsi --version
vrsi doctor                  # Python、系统/CPU、sqlite3、cryptography（ok / missing / BROKEN）、Argon2id、pyarrow
vrsi info STORE              # 存储 id、格式、分段、最新 seq、是否加密、运行列表
vrsi verify STORE            # 退出码 0 = 有效，1 = 发现问题（会列出），3 = 无法执行
vrsi verify STORE --json     # 机器可读的报告
```

所有命令的退出码：`0` 成功，`1` 检查未通过，`2` 用法错误，`3` 运行时错误（存储不存在、密钥错误、权限问题等），
`141` 管道的读取方在输出结束前关闭了管道（`vrsi cat STORE | head`），这不是错误。

想看完整的 Python 回溯而不是一行 `error:` 信息：

```bash
VRSI_DEBUG=1 vrsi verify STORE          # Windows PowerShell: $env:VRSI_DEBUG=1; vrsi verify STORE
```

### 日志

命令把结果打印到标准输出，把错误（`error: ...`）打印到标准错误。其余的一切，也就是运行过程中发生的事，都走标准
`logging` 模块：服务器已启动、登录仍是默认值、某条记录没能写入、中心节点拒收了一张表、链路断开。命令 `vrsi` 和
`vrsi-center` 把日志写到标准错误，每条一行：

```
2026-12-27T12:40:01Z WARNING vrsi.core.recorder: failed to record eval (loop continues)
```

时间为 UTC；然后是级别（`DEBUG`、`INFO`、`WARNING`、`ERROR`）、logger 和消息。每个模块用自己的名字记日志
（`vrsi.core.recorder`、`vrsi.dashboard.server`、`vrsi_center.server` ……），所以 logger `vrsi` 和 `vrsi_center`
涵盖全部。两个变量可以改变它：

| 变量 | 取值 | 默认 |
|---|---|---|
| `VRSI_LOG_LEVEL` | `DEBUG`、`INFO`、`WARNING`、`ERROR` | `INFO`；设置了 `VRSI_DEBUG` 时为 `DEBUG` |
| `VRSI_LOG_FORMAT` | `text`，或 `json`：每行一个对象，含 `ts`、`level`、`logger`、`msg`，有回溯时含 `exc` | `text` |

在 `DEBUG` 级别，面板和中心节点会记录每个请求（方法、路径、状态码；从不记录客户端地址），中心节点还会记录它关闭的每个连接的回溯。日志不含
payload、提示词、密钥或密码。

导入 vRSI 的程序自己配置 logging，和任何库一样；这时 vRSI 不添加 handler。没有任何配置时，Python 仍会把 `WARNING`
和 `ERROR` 显示到标准错误。想看更多：

```python
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger("vrsi").setLevel(logging.DEBUG)
```

## 2. 在你的循环里记录出问题

* `Recorder(strict=True)`（默认）遇到无效输入会抛异常，接入阶段就应该这样。
* `Recorder(strict=False)` 把问题写到 `vrsi` logger，循环继续运行。生产运行用这个。
* `@rec.evaluator` 包装器无论 `strict` 如何都不会因为 vRSI 抛异常，它总是原样返回你的评估器结果。
* `Recorder(background=True)` 在线程中写入，校验错误在 `flush()`/`close()` 时暴露。使用 `on_full="drop"` 时，被丢弃的记录数在 `rec.dropped` 中，并在关闭时报告。
* 查看写入了什么：`vrsi cat STORE --type eval --since 0 | head`（提供密钥时会解密）。
* 导入手写或转换的文件前先校验：`vrsi validate records.jsonl`。

## 3. `vrsi verify` 的消息及处理

| 消息 | 含义 | 处理 |
|---|---|---|
| `torn tail (N bytes without newline)` | 进程或机器在写入中途中断 | 无害；下一个写入者会截掉它，并在 `seg.torn` 字段中记录被移除的字节数 |
| `hash chain broken (prev mismatch)` | 有行被修改、插入、删除或调换顺序 | 视为被篡改；从备份恢复；用 `vrsi cat` 查看该 seq 附近的记录 |
| `seq N, expected M` | 缺行或重复行 | 同上 |
| `line is not in RFC 8785 canonical form` | 有工具改写了文件（格式化工具、编辑器、`jq`） | 不要原地编辑存储；导出、转换、再导入 |
| `checkpoint sidecar mismatch` / `checkpoint count` / `last-hash mismatch` | 已关闭的分段被截断或修改 | 恢复该分段 |
| `segment gap: 000004 follows 000002` | 整个分段文件缺失 | 恢复它（`vrsi gdpr shred-segment` 会保留文件，不会造成缺失） |
| `wrapped data key file was altered` | `keys/NNNNNN.dek` 被替换 | 恢复密钥文件；被粉碎的分段显示为 shredded，而不是 altered |
| `zero-trust: closed segment is not anchored` | 严格模式期望锚定，但该分段写入时没有锚定 | 是严格模式开启前写的；接受或在严格模式下重新导出 |
| `zero-trust: anchor MAC mismatch (history rewritten ...)` | 链内部一致，但与外部锚定密钥不符 | 假定存储被整体改写；也检查是否用对了锚定密钥 |
| 模式错误（如 `eval: missing field ...`） | 记录不符合 `vrsi/0.1` 模式 | 找到写入者；`vrsi verify --shallow` 只检查链 |

## 4. 常见运行时错误

| 错误 | 原因 | 处理 |
|---|---|---|
| `store is locked by another writer` | 每个存储只允许一个写入者（操作系统文件锁） | 停止另一个进程；读者（`cat`、`serve`、`verify`）不需要锁。每个进程或每次运行使用一个存储 |
| `this store writer belongs to process N; process M cannot write through it` | 用 `fork` 启动的子进程试图通过继承来的 `Recorder` 写入；为保持哈希链完整而拒绝 | 把结果交回打开 `Recorder` 的进程，在那里记录（[快速上手第 7 节](quickstart.md#7-程序有多个进程时)） |
| `not a vRSI store (missing vrsi.json)` | 路径错误 | 指向包含 `vrsi.json` 的目录 |
| `store is encrypted; unlock it ...` | 没有提供密钥 | `VRSI_PASSPHRASE=...`、`--passphrase-file` 或 `--key-file` |
| `DecryptionError` / 认证失败 | 口令错误或密文被修改 | 检查口令；如果口令正确，说明数据被修改 |
| `encryption unavailable` / `cryptography: BROKEN` | 没装扩展，或绑定在当前 Python 上不可用 | `pip install "vrsi[crypto]"`；预发布版 Python 上请换正式版 |
| `existing store is not encrypted; encryption cannot be added later` | 加密在 `init` 时决定 | 新建加密存储重新记录，或导出后妥善保护明文存储 |
| `zero-trust: unsafe store permissions` | 严格模式下文件对组/其他用户可访问 | `vrsi zerotrust harden STORE`（设为 0700/0600） |
| `zero-trust: the anchor key must live outside the store` | `VRSI_ANCHOR_KEY` 指向存储内部 | 移到外部，例如 `~/.config/vrsi/anchor.key` |
| `PayloadDisabled` | payload 存储默认关闭 | 确实需要原始内容时才 `vrsi payload enable STORE`；先读 docs/gdpr.md |
| `--format parquet` 失败 | 没有 `pyarrow` 或当前 Python/CPU 无 wheel | 在 Python ≥ 3.10 上 `pip install "vrsi[parquet]"`，或导出 CSV 后在别处转换 |

## 5. 复用模式

每个复用查询返回一个 `Advice`，其 `outcome` 为 `ok`、`denied`、`budget_exhausted`、`timeout` 或 `error`，非 ok 时 `value=None`。当 `adv.ok` 为假时，你的循环必须用它自己的默认行为继续，vRSI 从不阻塞它。`denied` 的原因和 `error` 的回溯会写到 `vrsi` logger。

* `denied`：该功能不在 `reuse=[...]` 中、记录器处于 observe 模式、泄漏规则拒绝了查询（例如在 `holdout_gate` 之外查询 holdout），或者在零信任模式下日志校验失败。
* `budget_exhausted`：声明的 `holdout_budget` 已用完。
* `timeout`：查询超过复用超时（默认 2 秒，用 `rec.reuse.timeout = 5.0` 修改）。
* 每个被回答的查询本身都会记录为一条 `read` 记录（含快照 seq 和答案哈希），所以 `vrsi cat STORE --type read` 能准确显示循环看到了什么。

## 6. 仪表盘

```bash
vrsi serve STORE                 # 打印 http://127.0.0.1:PORT/  在那里登录（新面板：admin / admin）
vrsi serve STORE --port 8765
```

* `401 log in first`，或者看到的是登录页而不是面板：用你的用户名和密码登录（新面板是 `admin` / `admin`；请在“账户”里把两者都改掉）。重启服务器会结束所有登录。
* `421 Misdirected Request`：`Host` 头不是 `127.0.0.1`、`localhost` 或 `[::1]`。通过 SSH 隧道时用 `http://127.0.0.1:本地端口/`。
* 正确的密码也被拒绝，且服务器打印了 `dashboard locked after N failed authentication attempts`（零信任模式，失败 10 次）：重启服务器。不在零信任模式下，连续输错五次密码会把该用户名锁定一分钟。
* 长时间使用后回到登录页：一次登录有效 8 小时，请重新登录。忘记密码：停止服务器，删除 `<store>/keys/dashboard-users.json`，再启动；登录恢复为 `admin` / `admin`。
* 零信任模式失败即关闭：校验失败时仪表盘显示错误，不显示数据。
* 页面空白且浏览器控制台提到 CSP：有东西试图加载外部资源；vRSI 页面本身不会，请检查浏览器扩展。
* 绑定到 `0.0.0.0` 或局域网地址会被设计性拒绝。远程查看请用 SSH 隧道。

### 不安全调试开关

在登录碍事的短时调试中（例如用 `curl` 脚本访问 JSON 接口）：

```bash
vrsi serve STORE --insecure-debug-no-auth
```

它会关闭登录和 Host 检查，并在启动时向 stderr 打印醒目的警告：

```
################################################################################
#  WARNING: vRSI dashboard started with --insecure-debug-no-auth               #
#  Login and Host checks are OFF. Any local process or any web page open in a  #
#  browser on this machine (via DNS rebinding) can read this dashboard.        #
...
```

它仍然只绑定回环地址，仍然只读，且不能与 `--zero-trust` 同时使用。不要在多人共用的机器上使用。

## 7. 零信任模式

```bash
vrsi zerotrust status [STORE]     # 哪些始终开启、严格模式额外增加什么、锚定密钥位置、权限问题
vrsi --zero-trust verify STORE    # 强制检查锚定和权限的校验
VRSI_ZERO_TRUST=1 python train.py # 通过环境变量对 Recorder 开启严格模式
```

如果在很长的日志上严格模式太慢，可以对 `verify` 和仪表盘保持开启，而对记录器传入显式策略关闭 `verify_reads`（`Recorder(..., zero_trust=vrsi.security.zerotrust.Policy.strict(verify_reads=False))`），并记录这一选择。

## 8. 报告问题

运行 `vrsi doctor --json` 和 `vrsi verify STORE --json`，附上两者输出。**不要附上存储本身、密钥文件或 payload**，它们可能含个人数据。最好用 `vrsi demo` 数据做最小复现。安全问题请走 [SECURITY.md](../../SECURITY.md) 中的私密渠道，不要发公开 issue。

### 崩溃转储（默认关闭）

vRSI 自身的 bug 会让命令以 Python traceback 结束，而不是一行 `error:` 消息。若要为问题报告保留记录，请开启崩溃转储并重新运行该命令：

```bash
VRSI_CRASH_DUMP=1 vrsi verify STORE     # 或：vrsi --crash-dump verify STORE
                                        # Windows PowerShell：$env:VRSI_CRASH_DUMP=1; vrsi verify STORE
vrsi crash-report list                  # 最新的在前
vrsi crash-report show                  # 最新的一个，与磁盘上完全一样；也可以给出列表中的文件名
vrsi crash-report delete NAME           # 或 --all
```

- **只在本地。** 转储是一个 JSON 文件，位于 `VRSI_CRASH_DIR`，否则在 `~/.local/state/vrsi/crash/`（Windows 上为
  `%LOCALAPPDATA%\vrsi\crash\`，属于该用户自己的文件夹），在 Linux 和 macOS 上只有文件所有者可读。不会发送到任何地方；附什么到 issue 由你决定。保留最新的 20 个，更早的会被删除。
- **包含什么：** vRSI、数据格式和 Python 的版本，操作系统和处理器，命令及其选项，已设置的 `VRSI_*` 变量的名称（只有
  `VRSI_LANG`、`VRSI_ZERO_TRUST`、`VRSI_DEBUG`、`VRSI_CRASH_DUMP`、`VRSI_LOG_LEVEL`、`VRSI_LOG_FORMAT` 记录取值），以及错误、其起因和 traceback（文件、行号、函数；只有 vRSI
  和 Python 自己的文件才带代码行）。
- **不包含什么：** 日志记录、payload、提示词、密钥、口令和密码。主机名、用户名和所有绝对路径（主目录、工作目录、存储、传给命令的文件）都替换为
  `<host>`、`<user>` 和 `<path>`；vRSI 和 Python 自己的目录替换为 `<vrsi>` 和 `<python>`。错误消息截断到 500 个字符。
- **分享前请先阅读。** 如果某个错误消息里带有你数据中的文字，它仍可能出现在转储里；`vrsi crash-report show` 打印的正是将被分享的内容。
- 只有属于 bug 的错误才会写转储。用法错误、一行的 `error:` 消息（找不到存储、密钥错误等）和 Ctrl-C 都不会。Python
  解释器本身的崩溃（段错误）以及把 vRSI 当作库使用的你自己的程序中的错误不在范围内。

## 9. 追溯一个数字，查出一次运行是在哪里记录的

面板和报告里的每个数字都由日志中的记录算出。带下划线的数字可以点击：侧栏会列出这个数字背后的记录，每条都给出所在文件和行号、该行的 SHA-256、它是否与前一行相连、它的来源（直接观测、推断、事后导入）、哪些字段是 vRSI 自己计算的，以及由逐题结果对存储值的重算（“40 / 60 = 0.667。记录值：0.667。一致。”）。命令行同样可以：

```bash
vrsi trace STORE 0193c1a2            # record id, unique id prefix (8+ characters) or seq number
vrsi trace STORE 412 --json          # the same as JSON
vrsi env STORE                       # host, user, directories, command line, runtime of every session
vrsi env STORE --no-host             # runtime facts only
vrsi env STORE --erase               # delete the local context files
```

```python
rec = vrsi.Recorder("store", run="exp-1", source="obs", context="host")   # the defaults
rec.eval(cand, dev, results, metric="acc", src="inf", inferred=["seed"])  # this record: seed was reconstructed
vrsi.Recorder("store", run="old-run", source="imp", context="off")        # importing finished logs
```

可以手工核对的内容：所示分段文件的第 *N* 行就是这条记录，对该行（不含换行符）执行 `sha256sum` 得到的就是所示哈希。

**来源。** `src` 说明一条记录是怎样得到的：`obs` 运行时从循环中实时取得，`inf` 由适配器重建，`imp` 运行结束后从日志载入。`inferred` 列出单个被重建的字段。“数据来源”卡片按来源统计一次运行的记录，并列出这次运行没有记录的内容（没有基线的决策、没有随机种子的评测、没有留出集等）。没有记录的值显示为“–”，vRSI 从不替它填数。vRSI 记录的是循环或其适配器报告的内容，无法检查循环本身的评测是否如实。

**运行环境。** 记录器每打开一次存储就写一条 `env` 记录（操作系统、CPU 架构、Python、vRSI 和机器学习包的版本、CPU 数、进程号、git 提交、主机名的假名）；在默认级别 `host` 下还会写一个本地文件 `STORE/context/<hex>.json`，其中有主机名、用户名、工作目录、存储路径、脚本路径、解释器路径、命令行和少量环境变量（`CUDA_VISIBLE_DEVICES`、`OMP_NUM_THREADS`、`SLURM_JOB_ID` 等）。名称中含 key、token、secret、pass、auth 或 cred 的选项的值，以及看起来像凭据的参数，会被替换为 `***`；这只是尽力而为，所以不要在命令行上传递密钥。用 `Recorder(context=...)` 或 `VRSI_CONTEXT` 选择级别：`host`（默认）、`basic`（只有 `env` 记录，没有主机假名和文件）、`off`。本地文件由 `vrsi env` 和实时面板显示；导出和报告中不包含它们，除非使用 `vrsi report --include-host`。加密存储不会有上下文文件。

## 10. RSI 循环组态图

面板和报告的单次运行视图以一张组态图开头：循环的每个环节一个方框，方框里的数字读自该环节的记录，箭头表示环节之间流动的数据。它只根据本次运行的记录画出，不依赖任何别的东西。

| 环节 | 记录 |
|---|---|
| `propose` | `model_call`, `role` = `proposer` |
| `candidate` | `artifact` |
| `evaluate` | `eval`; `model_call`, `role` = `evaluator` / `judge` |
| `compare` | `stats` |
| `decide` | `decision` |
| `accepted` | `decision`, `verdict` = `accept` |
| `reuse` | `read` |
| `model_other` | `model_call`, `role` = `other` / — |

* 组态图**随循环自适应**。候选、评测、统计比较、门控决定和已接受存档总是画出，因为各类循环都共用这些记录。提议、数据复用查询和其他模型调用只有在本次运行有这类记录，或运行声明了该环节（`reuse` 模式的运行声明了数据复用查询）时才有方框；否则在图下方用一行文字列出。没有专属环节的记录类型（目前是 `latent`）只要运行里出现这种记录，就会得到一个以类型命名的方框，所以新增记录类型不需要改面板。布局根据实际存在的方框和箭头自动计算。
* 运行带有**适配器声明**时（`adapter` 记录，由 `vrsi.sdk.Adapter` 或 `Recorder.declare_adapter` 写入），空方框会说明是两种情况中的哪一种：适配器会上报这类记录但什么都没上报（“未记录”，而且声明过的类型在第一条记录出现之前就有方框），或者这类记录不在适配器上报范围内（点线方框，“适配器看不到”：循环可能有这个环节，但 vRSI 看不到）。图下方的一行文字写明适配器的名字和它声明的记录类型。没有声明时两者都无从得知，方框只标“未记录”。
* **虚线方框**表示日志里没有这个环节的记录。vRSI 无法分辨是循环跳过了它，还是做了但没有上报，图上也不做这种判断。
* **箭头**上的数字是“有记录的关联数 / 总数”，例如 `20 / 21`：21 个产物中有 20 个至少有一次评测。差值就是日志没有连起来的部分。虚线箭头表示完全没有关联。
* **高亮方框**是写下本次运行最新一条记录的环节。如果循环停住不动，它就是最后一个上报过东西的环节。
* **点击方框**可打开它最新的记录，带文件、行号和哈希（第 9 节）。
* 不描述任何环节的记录类型（`run`、`item_index`、`env` 等）在图下方单独计数，所以各方框加上这一行等于本次运行的全部记录。
* 在实时面板里，服务器通知有新记录时，组态图会重新读取（`GET /api/v1/flow?run=...`；通知来自 `GET /api/v1/events` 这条数据流，它只带日志的大小，不带任何记录内容）。它下面的表格不会自动刷新；落后时页面会说明并提供刷新按钮。组态图是只读的。

## 11. 运行的状态机

在组态图上方，单次运行视图把这次运行显示为一台状态机（`vrsi.dashboard.machine`）。它只按日志顺序读取本次运行的日志，不依据其他任何东西。

* 一个**状态**就是一个环节。对按模板设置的运行，状态是该模板那个确切版本里的环节，位置和数字都来自模板。一条记录属于记录类型和 `where` 都匹配的每个环节；同时匹配几个环节的记录（内置模板里判定为接受的 `decision`）按模板里的顺序依次经过它们。模板里没有任何环节容纳的记录类型会得到一个自己的方框，标注“模板外”。运行没有模板，或本机没有所记录的那个模板版本时，状态是第 10 节中有记录的环节，按首次出现的顺序排列。
* 从 A 到 B 的**箭头**带一个次数：在本次运行的日志里，B 中的记录紧跟在 A 中的记录之后出现了多少次。它只说明日志里什么挨着什么，不表示 A 导致了 B：两个同时写日志的写入方（例如训练器和评测器）会表现为它们的环节之间来回转移。
* 落在运行当前所在状态里的记录是一次**停留**，不算转移。方框上显示进入该状态的次数，悬停提示里还有停留的条数。如果模板画了从某个环节指向它自己的箭头，停留就计在这个箭头上。
* 有模板时，每个箭头都说明**模板里有没有画它**。模板里有但日志中从未出现的箭头画成虚线并标 `0`；发生过但模板里没有画的转移画成点划线并注明“模板外”。两者都是关于日志和模板的事实，vRSI 不判断哪一个对、哪一个错。
* **高亮方框**（“当前”）是最新一条记录所在的状态。在实时面板里，有新记录到达时它会随之移动。
* **点击方框或箭头**可打开它最新的记录，带文件、行号和哈希（第 9 节）。箭头对应的是到达 B 的那些记录。
* **回放。** 滑块和两个步进按钮显示本次运行前 *n* 条记录之后状态机的样子（`GET /api/v1/flow?run=...&upto=n`）；“跟随日志”回到实时视图。步进的单位是记录，不是轮次：数据格式里没有说明一条记录属于循环第几轮的字段（`artifact` 可以带 `gen`，`decision` 可以带 `family`，其他记录两者都没有），所以 vRSI 不把日志切分成轮。离线报告只保存一个时刻，没有滑块。第 10 节的组态图始终显示整次运行。
* 描述运行本身的记录（`run`、`env`、`template` 等）不属于任何状态，除非模板里有环节容纳它们。
* **颜色。** 两类标记分开显示。*记录里的事实*按其本来面目上色：某个状态里各决定的结果、`outcome` 不是 `ok` 的记录（`error` 为红色，其他为琥珀色）、模板里没有的转移和记录类型（琥珀色）、日志校验失败（红色，在图下方），以及距最新一条记录的时间（普通文字，不套用任何阈值）。*模板作者的规则*列在图下方，每条都带它读到的数；成立的规则会在对应环节上加一条该级别颜色的竖条和一面小旗，或给对应箭头上色。vRSI 自己没有任何规则，规则也绝不作用于循环（见 [templates.md](templates.md) 4.1 节）。

## 12. 同一道题在各次评测中的轨迹

自我改进的循环要逐题来看：同一道题，先答错后答对，或者反过来。一条 `eval` 记录里每道题有一个结果，所以每道题的轨迹都在日志里。“同一道题在各次评测中的轨迹”卡片和 `vrsi items` 命令把这些结果按题对齐。

```
vrsi items STORE --metric acc                      # 划分 dev，最近 40 次评测，200 道题
vrsi items STORE --metric acc --lineage sha256:... # 只看这个候选及其祖先
vrsi items STORE --metric acc --path wrong_right   # 只看先错后对的题
vrsi items STORE --metric acc --item q017 --evals 0 --limit 0 --json
```

* **列**是所选运行、划分和指标下的 `eval` 记录，按日志顺序排列。每列都带记录 id；在页面上点列号可打开对应的日志行，带文件、行号和哈希（第 9 节），以及由存储的逐题结果重算的均值。
* **行**是题目，在这些评测引用的所有题目索引之间按题目 id 对齐，按首次出现的顺序排列。格子是那次评测为这道题记录的内容：二值结果显示对或错，计数结果显示成功次数，其余显示分数；那次评测对这道题没有结果时为空（题目不在它的索引里，或被它的 `mask` 排除）。
* **分组**只在显示的评测全部是二值结果时才有。分组说明一道题首次和末次记录的结果，以及中间是否有不同的结果：`wrong_right`、`right_wrong`、`right_back`、`wrong_back`、`right`、`wrong`、`none`。这是对这一行的描述，不是判断；它只覆盖显示出来的评测，不含被截掉的更早评测。
* **相邻两次评测之间**，命令输出和列的悬停提示给出两次都有结果的题数，以及其中上升和下降的题数（按数值；对越低越好的指标，下降才是改进）。
* **作答次数与提示。** 循环可以记录某次评测是对同一批题的再次作答、它接续的是哪一次，以及两次之间系统看到了什么（`eval.attempt`、`after`、`feedback`；见 [data-format.md](data-format.md) 6.2 节，`Recorder.eval(..., attempt=2, after=first_id, feedback="hint", hints={题目: 文本})`）。这样的列带 ↻ 标记，并给出相对它所接续的那次作答有多少题上升或下降。作答前看到过内容的题，格子顶部有一条横条（命令输出里是 `*`），并带所看内容的哈希；原文从不存储。于是“答错、看提示、答对”可以在一行里直接读出，每一步都能打开对应的日志行。
* 如果写入方没有记录作答次数，只有当一列评测的是**与前一列相同的候选**时才会被标出；这时视图无法区分“看提示后修正”和“又评测了一次”。格式里没有轮次编号。视图只显示记录下来的内容。
* **评测器不同。** 每一次对两次评测的对比都会说明它们的 `evaluator` 字段是否不同（`evaluator_differs`，并给出两个值）。不同时 vRSI 显示警告：页面上在逐题表格、“第一个制品与最新接受的制品”表格和决定表格的上方，并在列号或变化值旁加 ⚠；`vrsi items` 在该列下面另起一行；`vrsi compare` 和 `vrsi evidence` 写到标准错误输出，使标准输出仍是一个完整的 JSON 文档。警告只用于显示：数字、记录的决定、`stats` 记录和证据等级与没有警告时完全相同，vRSI 也不会拒绝这次对比。两个评测器标识是否代表同一个打分方，由读者判断；vRSI 只比较这两个字符串。
* 页面和离线报告保留最近 40 次评测和前 200 道题；命令可读取全部。题目 id 按日志中的样子显示（默认是假名）。这个视图不属于发往中心节点的指标，也不属于 `vrsi metrics`。
