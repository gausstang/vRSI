# 记录训练过程与工具调用

[English](../adapters.md) · **简体中文** · [日本語](../ja/adapters.md) · [한국어](../ko/adapters.md) · [Español](../es/adapters.md) · [Deutsch](../de/adapters.md) · [Français](../fr/adapters.md)

除了候选、评测和决策，vRSI 还能记录 RSI 循环的另外两部分：权重是怎么训练出来的，以及智能体调用了哪些工具。两个适配器都只读不写，只按上报内容记录事实，从不保存内容；记录出问题也不会中断训练或智能体。记录格式见[数据格式 §6.2](data-format.md)。

## 1. 训练：全量微调、LoRA、QLoRA

### 1.1 Hugging Face `Trainer`，实时记录

```python
import vrsi
from vrsi.adapters.hf import trainer_callback

rec = vrsi.Recorder("./vrsi-store", run="sft-1")
base = rec.artifact(hash="sha256:...", kind="weights")   # optional
cb = trainer_callback(rec, base=base)
trainer = Trainer(model=model, args=args, train_dataset=ds, callbacks=[cb])
trainer.train()
model.save_pretrained("out/adapter")
cb.record_output("out/adapter")
rec.close()
```

同一个回调也适用于 `SFTTrainer`（TRL）以及底层用 `Trainer` 的工具。它会写入：

* 训练开始时一条 `train` 记录：从 `model.peft_config` 读到的适配器设置（方法、秩、alpha、dropout、挂载的模块），从 `model.config.quantization_config` 读到的量化信息，超参数，样本数，全部参数量和可训练参数量，设备，库版本。
* 训练器每次打日志时一条 `train_log` 记录：损失、学习率、梯度范数、评估指标。NaN 或无穷大的值会把名称记进 `nonfinite`。
* 每个保存下来、且是单个权重文件的检查点一条 `artifact` 记录（类型 `adapter` 或 `weights`），通过 `train` 字段关联到这次训练。
* 训练结束时一条 `train_end` 记录。训练抛异常时不会写这条记录，面板会把它列为“没有结束记录的训练”。

### 1.2 已经训练好的适配器目录

```bash
vrsi import-adapter STORE path/to/adapter --run sft-1 [--quant-bits 4] [--base sha256:...] [--label NAME]
```

这条命令读取 `adapter_config.json`，计算权重文件的哈希；如果训练工具留下了 `trainer_state.json`，还会导入损失曲线。它不依赖任何训练库，所以 PEFT、LLaMA-Factory、Axolotl、Unsloth 等按 PEFT 目录格式保存的适配器都能接。写入的记录都标记为“导入”（`src` = `imp`）。`training_args.bin` 是 pickle 文件，从不打开。

**QLoRA。** 适配器目录里不保存训练时基座模型是否做了量化：QLoRA 训出来的适配器和 LoRA 的看起来一样。只有回调实时观测到，或者你传了 `--quant-bits`，vRSI 才会记录量化。两者都没有时，`quant` 字段不存在，含义是“没有记录”，不是“没有量化”。

### 1.3 已经训练好的全量微调目录

```bash
vrsi import-train STORE path/to/output --run sft-1 [--base-model NAME] [--base sha256:...] [--label NAME]
```

用于更新了全部权重的训练（没有适配器）。它对权重文件（`model.safetensors` 或 `pytorch_model.bin`）算哈希，并从 `trainer_state.json` 导入损失曲线。Hugging Face `Trainer` 把这个文件写在每个 `checkpoint-<step>` 目录里，所以当你给出的目录里没有它时，会读取编号最大的检查点里的状态，并且命令会说明读的是哪个文件。目录里不写基座模型的名称：请传 `--base-model`。较早版本的 transformers 会把加载模型的路径写进 `config.json`；如果里面有而你没有传名称，就使用它并标记为“推断”。含有 `adapter_config.json` 的目录会被拒绝：请对它使用 `import-adapter`。

### 1.4 按步记录数值的日志（JSONL 或 CSV）

```bash
vrsi import-scalars STORE train_log.jsonl --run sft-1 [--step iteration] [--epoch epoch] [--columns loss,lr]
                    [--trainer megatron-lm] [--base-model NAME] [--train ID]
```

用于自己写日志的工具（Megatron-LM、你自己的循环）：把数值导出为 JSONL（每行一个对象）或 CSV（带表头行；`.tsv` 用制表符），然后导入这个文件。其中一列是步数（`step`，或 `--step` 指定的列）。其余每个值为数值的列都成为 `train_log` 记录里的一个指标；文字、空单元格和嵌套值不导入。没有不小于 0 的整数步数的行会被跳过并计数，命令会打印这个数。

不带 `--train` 时，会先写一条新的 `train` 记录，内容是你声明的信息（`--trainer`、`--base-model`、`--base`、`--label`）：文件本身不说明训练的设置。带 `--train ID` 时，数值被加到那次训练上，例如在训练日志之外再加一份评测日志。不读取 TensorBoard 事件文件和 Weights & Biases 的运行。

### 1.5 其他任意训练循环

```python
tr = rec.train(base=base, peft={"type": "LORA", "r": 16, "alpha": 32, "targets": ["q_proj", "v_proj"]},
               quant={"bits": 4, "type": "nf4"}, hp={"lr": 2e-4, "batch": 8}, data={"n": len(examples)})
for step, loss in loop():
    rec.train_log(tr, step, {"loss": loss})
rec.train_end(tr, steps=step)
rec.artifact(adapter_bytes, kind="adapter", parents=[base], op="train", train=tr)
```

### 1.6 限制

* 训练进行中不对超过 1 GiB 的权重文件算哈希，因为算哈希会阻塞训练循环（可用 `hash_limit` 调整）。这样的检查点没有 artifact 记录。拆成多个文件的权重也不算哈希。
* 基座权重不会自动算哈希。如果你已经记录了它，请传 `base=`。
* 本地模型路径只保存最后一段，带用户名的目录不会进日志。
* 已用 transformers 5.27 和 peft 0.22 在 CPU 上跑真实 LoRA 训练测试过。读取 bitsandbytes 模型的量化信息只对着它的配置对象测过，还没有在 GPU 上跑过。
* `import-train` 和 `import-scalars` 不写 `train_end` 记录：目录或日志文件不说明训练是如何结束的。
* `import-train` 已对着一次真实全量微调的输出目录测试过（transformers 5.27，CPU）。
* 仪表盘用名为 `loss` 的指标画损失曲线。日志里用其他名称（例如 `lm loss`）时，数据会完整保存并计数，但不画曲线。

## 2. 智能体 harness 的工具调用

### 2.1 Claude Code

```bash
vrsi hook claude-code STORE --settings [--run NAME]   # creates the store, prints the settings
vrsi hook claude-code STORE --flush  [--run NAME]     # write waiting tool calls into the log now
```

把打印出来的 `hooks` 配置合并进 `.claude/settings.json`（项目级）或 `~/.claude/settings.json`。之后：

* `PostToolUse`、`PostToolUseFailure`、`PermissionDenied` 各产生一条 `tool_call` 记录，结果分别是 `ok`、`error`、`denied`。
* 一条记录包含工具名、MCP 服务器、智能体类型、结果、Claude Code 测得的耗时、输入和结果的大小，以及输入、结果、会话 id、调用 id 的带密钥哈希。不保存输入、结果、工作目录和对话记录路径。
* 钩子进程只把准备好的记录追加到存储目录下的 `spool/`（约 50 毫秒，在后台执行）。Claude 结束一轮（`Stop`）或会话结束（`SessionEnd`）时，等待中的记录会一次写进带哈希链的日志，占一个分段。在此之前它们不在日志、面板和导出里；`--flush` 可以立即写入。
* 钩子不输出任何内容，退出码始终为 0，并以 `async` 方式注册，因此无法阻塞或改动工具调用。失败会在存储目录的 `hook-errors.log` 里记一行。

通过这些钩子事件观测不到、因此不会记录的情况：用户在执行中取消的调用，用户在权限对话框里拒绝的调用，以及在任何钩子运行前就被拒绝的调用（未知工具、输入不合法）。钩子不支持加密存储。

### 2.2 Python 智能体循环或其他 harness

```python
@rec.tool(server="local")            # returns and raises exactly what the tool does
def search(query): ...

rec.tool_call("search", harness="my-agent", outcome="ok", session=sid, call=cid,
              args=arguments, result=output, latency_ms=12.5)
```

`args` 和 `result` 用存储的密钥算哈希、量大小，然后丢弃。无法规范化成 JSON 的数据不记哈希和大小。

**程序化工具调用。** 模型编写调用你的工具的程序时（例如 Claude API 的程序化工具调用），每次调用仍会回到你的代码里执行。请在执行处记录，并带上 API 给出的发起方：

```python
for block in response.content:
    if block.type == "server_tool_use":          # e.g. code_execution: the code run, its code as a keyed hash
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, via="direct")
    elif block.type == "tool_use":
        output = run_tool(block.name, block.input)
        from_code = block.caller.type != "direct"
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, result=output,
                      via="code" if from_code else "direct",
                      parent=block.caller.tool_id if from_code else None)
```

这样同一次代码运行发起的调用共享同一个 `parent`，它等于该代码运行那条记录的 `call`。仪表盘在"由代码发起"一列按工具统计这些调用：它们的结果交给了程序，没有进入模型的上下文。装饰器 `@rec.tool` 无法得知调用是怎样发起的，因此不写 `via`。

### 2.3 限制

* 现成的钩子适配器只有 Claude Code。其他 harness 在自己的钩子或插件里调用 `rec.tool_call`。
* Claude Code 钩子能看到 Claude Code 执行的每次工具调用。Claude 用 Bash 运行的脚本若自己再调用程序或服务，钩子只记录一次 `Bash` 调用；脚本内部做了什么不在日志里。
* 一个存储同一时间只能有一个写入者。请让钩子写自己的存储，不要指向正在被运行中的循环写入的存储；写入时发现存储被占用，暂存内容会留到下一次。
* 工具名按原样保存。自己定义的工具名里不要放个人数据。

## 3. 评测结果

### 3.1 lm-evaluation-harness

```bash
lm_eval --model ... --tasks TASK --output_path out --log_samples
vrsi import-lm-eval STORE out/.../samples_TASK_<time>.jsonl --run sft-1 --artifact sha256:... --split dev
                    [--filter NAME] [--scores] [--task NAME]
```

它为你指定的产物（被评测的权重或适配器）按每个指标写一条 `eval` 记录，含每个文档的结果。这个产物必须已经记录在该运行里，例如由 `import-train` 记录。每一行只读取 `doc_id`、过滤器名和指标值。文档、提示词和回答不进日志，文档 id 和所有条目 id 一样保存为带密钥的哈希。

* `--split` 必填：文件无法说明这些文档是用于选择（`dev`）还是留出（`holdout`）。
* 取值全为 0 或 1 的指标按每个文档“通过或未通过”记录，其他指标按每个文档一个分数记录。`--scores` 让所有指标都按分数记录。
* lm-eval 过滤器不是 `none` 时，指标记为 `metric@filter`。
* 每个文档没有单个数值的指标（`bleu`、`perplexity`）不导入，并在输出中列出。语料级的数值在 lm-eval 的 `results_*.json` 里，该文件不读取。
* 已对着 lm-eval 0.4.13 写出的文件核对过。

### 3.2 限制

* 还不能读取 OpenCompass 的结果目录。任何评测器都可以通过 `rec.eval` 记录。

## 4. 循环的实验日志

### 4.1 autoresearch 类循环

autoresearch 类循环让编码智能体修改一个程序，跑一次基准测试，数值变好就保留这次修改。它的日志可以事后导入：

```bash
vrsi import-autoresearch STORE results.tsv     --run NAME [--metric COLUMN] [--higher-is-better] [--descriptions]
vrsi import-autoresearch STORE .auto/log.jsonl --run NAME [--descriptions]
```

* `results.tsv` 是 karpathy/autoresearch 的 `program.md` 要求智能体写的文件：列为 `commit`、指标（`val_bpb`）、`memory_gb`、`status`（`keep`、`discard`、`crash`）和 `description`。文件本身不说明哪一列是指标、哪个方向更好：默认取第一个不是 `commit`、`status`、`description` 的列，并按数值越低越好处理，除非你另行指定。
* `.auto/log.jsonl` 是 pi-autoresearch 的日志。它自己写明了指标和方向。和该工具一样，一条 `config` 行开始一个新的基线段。

写入的内容，全部标记为“导入”：

* 每次实验一条 `code` 类型的 `artifact`。**日志里没有代码，所以产物 id 是一个名字的哈希，不是代码的哈希**：这一行有自己的提交时用提交号，否则用运行名加序号（pi-autoresearch 只提交它保留的修改）。标签里写明是哪一种。父产物取这一行之前最后一个被保留的实验；日志没有写明这一点，所以 `parents` 标记为“推断”。
* 每个有测量值的行一条 `eval`：基准测试给出的那一个数，记在只有一个条目的条目索引上。崩溃的运行没有测量值，不写 `eval`。
* 每一行一条 `decision`：`keep` 记为接受，其他状态都记为拒绝，理由里写运行序号和状态。随决定记录的对比就是这一对单次测量，所以它写着 `n` = 1。对已保留代码的再次测量，会给同一个产物多加一条评测。

这样能看到日志本身看不到的事：`vrsi items STORE --metric val_bpb` 按顺序列出每一次测量，每个决定都写明它依据的两条评测，而且每一个都是一次测量对一次测量。vRSI 不添加任何对噪声的估计。

### 4.2 限制

* `results.tsv` 已在真实会话写出的文件上跑过：karpathy/autoresearch，提交 `228791fb`，由 opencode 2.6.7 驱动，2026-12-22，一块 16 GB 的 RTX 5070 Ti，一次基线加四次实验（三次保留，两次丢弃）。为了能在这块显卡上运行，基线之前改过 `train.py`：调小了批大小，并用 PyTorch 的注意力函数替换了预编译内核（它没有给这块显卡编译的版本）。存储里的五个数值和五个决定与文件相同。那份文件里没有的情况：崩溃的实验。这个读取器是对照 karpathy/autoresearch 的 `program.md`（2026-12-20 的版本）编写的。
* `.auto/log.jsonl` 是实验性的：对照 pi-autoresearch 2.4.0 的源码编写，用一份按该源码的写法手工构造的日志文件测试。**还没有在 pi-autoresearch 真实运行写出的日志上跑过。**
* 导入是事后做的记录。哈希链从导入那一刻起保护已导入的内容；它无法说明日志文件在导入前是否被改过。
* 每一行的描述是智能体写的自由文本；只有加 `--descriptions` 才保存，存在产物标签里，截到 200 个字符。
* pi-autoresearch 的 `confidence` 是它自己算的数。它被照抄进决定的理由并注明出处；vRSI 不重新计算。
* 不导入：内存用量、计时、次要指标、hook 行、智能体给出的理由，以及每次实验的时间（记录里的时间是导入的时间）。输出会列出没有导入的内容。
* pi-autoresearch 的多目标模式下，只导入 `metric` 里的那个数。
* 手工回退分支在两种日志里都看不出来；这之后各行推断出的父产物就是错的。
* 同一个指标名在日志的一部分是越低越好、另一部分是越高越好时，拒绝导入。

## 5. 运行中的搜索

### 5.1 GEPA

GEPA（`gepa.optimize`、`optimize_anything`、DSPy 的 GEPA 优化器）在每一步都会调用 `callbacks` 列表里的对象。vRSI 的适配器就是这样一个对象：

```python
from vrsi.adapters.gepa import GepaAdapter

with GepaAdapter("./vrsi-store", run="gepa-1") as adapter:      # 默认 kind="prompt"；也可以是 "code"、"skill" 等
    result = gepa.optimize(seed_candidate=..., trainset=..., valset=..., callbacks=[adapter], ...)
```

它只旁听：它做的任何事都不会进入搜索，而且 GEPA 自己会接住回调抛出的任何异常。搜索运行期间写入：

* 每个候选和每个提案一条 `artifact`，**被 GEPA 拒绝的提案也有**。id 是候选的规范 JSON（组件名和文本）的 SHA-256；文本本身从不保存。GEPA 自己的状态文件不保留被拒提案的文本，所以它的哈希只有在实时记录时才存在。
* 每个提案：父候选和提案在同一个小批量上的逐题分数（划分 `search`），以及 GEPA 的决定和 GEPA 给出的理由，例如“New subsample score 1.0 not better than old score 3.0”或“Passed acceptance ... but was not selected by the selection strategy”。
* 每个进入 GEPA 候选池的候选：它在被评测的每一道验证题上的分数（划分 `dev`）。
* 每次合并：合并出的候选及其两个父候选，以及它是否被加入。
* 结束时：GEPA 返回的最优候选相对种子的选择，其他所有在验证集上打过分的候选作为这次选择的族；以及一条 `run_end` 记录：结束方式 `done`、这个候选，以及 GEPA 用掉的指标调用次数和迭代次数。如果错误结束了搜索（GEPA 的错误事件表明不会继续），`run_end` 记为 `error`，带异常类名。

GEPA 的事件不携带它的预算（`max_metric_calls` 等停止条件）。要记录预算，请随适配器传入：`GepaAdapter(store, run=..., budget={"evals": 500})`。概览会显示这次运行用掉的比例。

GEPA 的 W&B 和 MLflow 跟踪能显示这些数；在这里，每个数都是哈希链日志里的一行，任何人都能据此重算：`vrsi verify`、`vrsi compare`、`vrsi items STORE --metric score`。

没有实时记录的已结束运行，可以用 `tools/replay/import_gepa_state.py` 读取 GEPA 的 `gepa_state.bin`；两种方式下同一个候选的产物 id 相同。

### 5.2 限制

* 已在 GEPA 0.1.4 上用真实的 `gepa.optimize` 搜索跑过，任务是不用语言模型的玩具任务：每轮一个提案、每轮多个提案加选择策略、以及合并。存储里的验证分数、谱系和最优候选与 GEPA 返回的一致（`tests/adapters/test_gepa_live.py`；CI 在带 `all` 附加依赖的任务里装 GEPA 0.1.4 并运行它；其他地方装了 GEPA 才运行）。**还没有带语言模型跑过，也没有通过 `optimize_anything` 或在 DSPy 里跑过。**
* 不记录：提示词、模型输出、轨迹、反思数据集、token 成本和预算、GEPA 没有据此提出提案的小批量评测，以及合并的小批量分数。
* 一轮的分数在该轮结束时从 GEPA 自己对这一轮的记录（`state.full_program_trace`）读取。如果这份记录和该轮的事件对不上，这一轮什么都不写，并在 `adapter.errors` 里计一次失败。
* 文本相同的两个候选是同一个产物；它保留第一次记录时的父候选。
* 训练题和验证题的 id 保存为带密钥的哈希；`public_ids=True` 则明文保存。
* 同一小批量里被抽到两次的题只记录一次（取第一次的分数），和状态文件导入器的做法一样。

## 6. 一份评测结果文件

### 6.1 PenguinHarness 记分板

PenguinHarness 为每个 Benchmark 保存一份 `scoreboard.yaml`。每个条目是对某个 Agent State 版本的一次评测：它运行所用的模型，以及每个 Case 每次 Run 的分数（0 到 100），旁边是模型自己写下的平均分。PenguinHarness 按写下的样子显示这些平均分；它的读取代码写明不做任何复算。这个文件在事后导入：

```bash
pip install "vrsi[yaml]"                                  # 读取 YAML 需要 PyYAML
vrsi import-penguin STORE scoreboard.yaml --run NAME [--agent ID] [--model PROVIDER/MODEL_ID@THINKING] [--split dev]
```

存储里的一次运行只收一个智能体在一种模型设置下的评测，因为不同智能体或不同模型的分数量的不是同一件事。文件里有多个时，命令会停下并列出它们；用 `--agent` 和 `--model` 选择。

写入的内容，全部标记为“导入”：

* 每个 Agent State 版本一个 `artifact`，类型为 `other`。**记分板里没有版本的内容，所以产物 id 是一个名字的哈希**（智能体 id 加版本号），标签里写明了这一点。父版本取该版本第一次评测之前最后被评测的另一个版本；文件没有写明，所以 `parents` 标记为推断。
* 每种不同的 Case id 列表一个题目索引。
* 每次评测按 Run 的位置各写一条 `eval`，内容是每个有这次 Run 的 Case 在这次 Run 的分数。`seed` 存的是这次 Run 在 Case 列表里的位置（1、2……）：PenguinHarness 没有随机种子，位置是区分同一次评测里各次 Run 的依据。`evaluator` 存模型设置。

**文件里的平均分一个都不存。** 存储里的每个均值都由单次 Run 的分数算出，所以 `vrsi items STORE --metric score` 和 `vrsi compare` 依据的都是任何人能重算的数。命令还会打印文件里有多少个平均分与它所代表的分数的平均值不一致，差距超过 PenguinHarness 规定的取整（两位小数）才算：Case 的分数对它的各次 Run，评测的分数对它的各个 Case 分数。它只计数，不拒绝也不改正任何东西。

### 6.2 限制

* 实验性：依据 `@penguinharness/rsi-workbench` 0.2.0 的记分板格式（它的读取代码 `scoreboard.ts` 和它的 Skill）编写，用该包自带的示例 Benchmark 的记分板（它自己的文字说明这是示例数据）和手工构造的文件测试过。**还没有在真实 PenguinHarness 评测写出的记分板上跑过。**
* 不写 `decision`。文件里是评测，不是决定：某个版本是否被接受不在文件里，被 PenguinHarness 拒绝的候选也从不进入文件。
* 导入是事后做的记录。哈希链从导入那一刻起保护导入的内容；它无法说明文件在此之前是否被改过。
* 同一个文件再导入一次，会把它的评测再加一遍。一份记分板只导入一次，导入到一个新的运行里。
* 不导入：成本、耗时、会话 id、摘要和每次评测的时间（记录带的是导入的时间；文件里的顺序保留）。
* PenguinHarness 自己的读取代码会因格式不符而丢弃的条目，这里按同样的规则跳过；把同一个 Case 列了两次的条目也跳过。命令会打印跳过了多少。
* 比较两个版本时把 Run 1 对 Run 1，依据的是文件里的位置；各次 Run 是相互独立的重复，换一种配对同样成立。

## 7. 进化搜索产生的程序

OpenEvolve 和 ShinkaEvolve 把一次搜索的产出保存为一组程序：每个程序有 id、代码、父程序的 id，以及评测返回的数值。两者都在事后导入，写成同样的记录。

```bash
vrsi import-openevolve STORE out/checkpoints/checkpoint_100 --run NAME [--trace out/evolution_trace.jsonl] [--metric combined_score] [--lower-is-better]
vrsi import-shinka     STORE results/programs.sqlite        --run NAME
```

写入的内容，全部标记为“导入”：

* 每个程序一个 `artifact`，类型为 `code`。**id 是程序代码的 SHA-256**，两个框架都保存了代码。代码相同的两个程序是同一个产物。父程序取框架自己记下的那一个。
* 每个程序每个指标一条 `eval`：框架保存的那个数，题目索引只有一个题目。**这两个框架为每个程序只保存一个数，不保存逐条测试用例的结果**，所以两个程序之间的比较，每一边都只有一次测量（`n` = 1）。vRSI 不添加任何噪声估计。
* **得分之前就评测失败**的程序，记一条主指标的 `eval`，带 `outcome`（`error` 或 `timeout`；文件写明时还有错误种类），没有数值，因此它算作失败，绝不算作 0 分。
* 为框架记为最优的那个程序（`best_program_id`）写一条 `decision`，比较对象是文件里它最早的祖先。

这两个框架都不把预算（迭代数、代数、API 费用上限）或运行如何结束写进这些文件，所以不为它们记录 `run.budget` 或 `run_end`。

### 7.1 OpenEvolve

检查点目录里是**那一刻种群里的**程序。被种群上限淘汰的程序不在其中，检查点里的程序也可能指向一个已经不在的父程序；命令会打印有多少个这样的程序。

如果运行时设置了 `evolution_trace.enabled: true`，用 `--trace` 给出它的 `evolution_trace.jsonl`。其中每一行写明父程序、子程序和两者的指标，于是检查点丢掉的程序连同分数和在谱系里的位置都能补回来。只有运行时设置了 `include_code: true`，轨迹里才有它们的代码；否则这样的程序按 id 记录（产物 id 是一个名字的哈希，标签里写明）。

只导入一个指标，默认是 `combined_score`，可以用 `--metric` 换成别的。OpenEvolve 按 `combined_score` 排序，越高越好；换成别的指标时文件里没有写明哪个方向更好，需要时用 `--lower-is-better` 说明。

评测抛出异常的程序，OpenEvolve 保存为 `{"error": 0.0}`，超时还加上 `"timeout": true`。这样的程序记为失败（`outcome` 为 `error` 或 `timeout`）。开启了评测产物时，程序 `artifacts_json` 里的 `error_type` 给出错误种类（异常类名，或 `crash`、`memory_limit` 等）；错误信息不读取。

### 7.2 ShinkaEvolve

`programs.sqlite` 保存运行中的每一个程序，无论是否正确。每个程序按保存的样子导入两个指标：`combined_score` 和 `correct`（程序是否通过了任务的校验）。ShinkaEvolve 为另一个岛复制的第一个程序是同一份代码，没有再评测；它不增加产物，也不增加测量。数据库以只读方式打开。

ShinkaEvolve 还记下了它在提示词里、父程序之外放进了哪些程序（`archive_inspiration_ids`、`top_k_inspiration_ids`）。它们成为产物的 `shown` 列表：模型写这个程序时，除父程序之外还看到了什么。只列出已经记录的程序，不列程序自己或它的父程序；代码相同的两个程序是同一个产物，只列一次。

评测失败的程序保存为 `combined_score` 0.0、`correct` 为假。较新的版本在程序的元数据里标记它（`evaluation_failed`）；这样的程序记为失败（`outcome` 为 `error`），不记这两个数。完全没有产生程序的提议（ShinkaEvolve 的 `attempt_log`）没有可记录的候选，不读取。

### 7.3 跟读运行中的搜索：`vrsi watch`

`vrsi watch` 在**搜索运行的同时**读取同样的文件。它在旁边的独立进程里运行，框架写出新内容后几秒内就把它记录下来：

```bash
vrsi watch STORE openevolve out                     --run NAME [--interval 5] [--metric combined_score] [--lower-is-better]
vrsi watch STORE shinka     results/programs.sqlite --run NAME [--interval 5]
```

* **不改动搜索。** 不往搜索里导入任何东西，不改它的配置，也不往它的目录里写任何文件。跟读进程每 `--interval` 秒（默认 5 秒）读一次文件，数据库以只读方式打开。用 Ctrl+C（或 SIGTERM）停止：它在两次读取之间停下，并正常关闭存储。`--once` 读一次就停。
* **能看到框架之后会删掉的状态。** 对 OpenEvolve，它按出现顺序读取每个 `checkpoints/checkpoint_<N>`，前提是其中的 `metadata.json` 已经写完整（OpenEvolve 最后写这个文件）。因此一个在后来的检查点里已经不在的程序仍然会被记录，连同它的代码和在谱系里的位置；运行结束后只读最后一个检查点就会丢掉它。如果有 `evolution_trace.jsonl` 也会一起读。在玩具任务上跑 OpenEvolve 0.4.1（30 轮，每 3 轮一个检查点，种群上限 6，不开轨迹），跟读进程记录了 31 个程序中的 27 个，以及最优程序的 7 次变化；最后一个检查点里只有 6 个程序。
* **最优程序每变一次就是一条决定**，带有看到它的时间：框架记为最优的程序每变化一次，就写一条 `decision`，比较对象是它已记录的最早祖先（gate 为 `<框架名>-best-program`）。
* **记录标记为 `obs`**（运行过程中取得的），而不是 `imp`；`adapter` 记录写明数据来自文件（`via` = `files`）。
* **不保存状态文件。** 已经记录了什么由日志本身说明：只有当运行里某段代码某个指标的测量次数还少于文件给出的次数时，才写入新的测量。停掉的跟读进程用同一条命令重新启动后，只写新增的内容；对同样的文件再运行 `vrsi import-openevolve` 或 `vrsi import-shinka` 也是如此。
* 跟读进程运行期间持有存储的写锁，和任何 `Recorder` 一样；请给它一个单独的存储（至少一个单独的运行）。仪表盘和其他读取方可以同时工作。

### 7.4 限制

* 已在 OpenEvolve 0.4.1 和 ShinkaEvolve 0.0.8（PyPI 上的 `shinka-evolve`）上跑过：各做了一次真实搜索，任务是玩具任务，`openevolve-run` 跑 12 轮，`ShinkaEvolveRunner` 跑 10 代，语言模型用本地替身代替，它对每个请求都回答一个固定的修改。这两次运行写出的检查点、轨迹和数据库就是测试数据（`tests/adapters/data`）。**还没有在使用真实语言模型或真实任务的搜索输出上跑过。** ShinkaEvolve 的嵌入、元建议和提示词进化当时是关闭的。
* 导入是事后做的记录。哈希链从导入那一刻起保护导入的内容；它无法说明文件在此之前是否被改过。`vrsi watch` 把这段空档缩短到一个读取间隔，但不能消除它。
* 对同样的文件再导入或再跟读一次，不会写入新内容。框架在读取之后原地修改的文件内容（例如之后才更新的程序行）不会再读：以第一次记录的为准。
* `vrsi watch` 在上面玩具任务的一次 OpenEvolve 0.4.1 实际运行旁边跑过。ShinkaEvolve 只在测试里跟读过：测试往真实运行数据库的副本里添加行，没有在正在运行的 `ShinkaEvolveRunner` 旁边跑过。
* 不为每个程序写决定：两个框架都不接受或拒绝单个程序，而是把每个评测过的程序加入种群。唯一记录的决定是框架对最优程序的选择。
* 不导入：提示词、模型回复、修改说明和差异、评测产物和文字反馈、嵌入、岛、归档和特征网格、模型名、token 用量、成本和时间。ShinkaEvolve 还不导入公开和私有指标，它们是任务自己定义的自由映射。OpenEvolve 不导入所选指标以外的指标。
* OpenEvolve 的轨迹只读未压缩的 JSONL；它的 JSON、HDF5 和压缩形式以及失败轮次的文件都不读。
* 代码与父程序相同的程序，与父程序是同一个产物。

## 8. 验证样本在训练各步的变化

### 8.1 verl

设置了 `trainer.validation_data_dir` 后，verl 在每次验证时往这个目录写一个 `<全局步数>.jsonl`：每个生成样本一行，包含 `input`（提示词）、`output`、`gts`、`score`（该样本的奖励）以及奖励函数返回的其他数值。这个目录在事后导入：

```bash
vrsi import-verl STORE path/to/validation_data_dir --run NAME [--metric score] [--lower-is-better]
vrsi items STORE --run NAME --metric score      # 每个样本在各步的结果
```

它给出的是每个验证样本在训练过程中的轨迹：第 0 步答错，第 100 步起答对，第 200 步又答错。它不导入损失曲线或奖励曲线。

写入的内容，全部标记为“导入”：

* 文件里的行没有能跨训练步跟随样本的 id（verl 0.11.0.dev 会写一个 `uid`，但每次验证都是新值），所以**样本靠提示词来识别**：题目 id 是 `input` 文本的 SHA-256，和所有题目 id 一样以带密钥的假名保存。提示词、输出和标准答案都不保存。各步的文件里样本顺序可以不同；同一组提示词是同一个题目索引。
* 每个训练步一个 `artifact`，类型为 `weights`。**文件里没有权重，所以产物 id 是一个名字的哈希**（运行名加步数），标签里写明了这一点。父产物取目录里的前一步；文件没有写明，所以 `parents` 标记为推断。
* 每个训练步一条 `eval`，内容是每个样本的数值。同一步里同一个提示词出现多次时（`val_kwargs.n` 大于 1，或数据里本来就有重复的提示词），每多出现一次就多写一条 `eval`，`seed` 存它是第几次出现（1、2……）。

### 8.2 限制

* 已在 verl 训练真实写出的文件上跑过：verl 0.11.0.dev，提交 `531dd74a`（2026-12-22），`main_ppo` 用 GRPO 在 GSM8K 上训练 Qwen2.5-0.5B-Instruct 6 步，一块 16 GB 的 RTX 5070 Ti；四个文件各 100 行。每一行都被读入，存储里的 400 个分数与文件逐行相同。**那次运行里 verl 给每个样本的分数都是 0**：它的 GSM8K 判分只接受 `#### 数字` 形式的答案，而这个小模型不这样写。全是 0 的相等不能说明分数落在了正确的样本上，所以这一点是在同一批文件上核对的：用 verl 自带的 GSM8K 判分函数的 `flexible` 模式把 `score` 字段重新算一遍，400 个分数里有 162 个是 1，存储里的 400 个分数全部与文件相同，而错开一行的配对会有 198 处不同。没有跑过的：verl 自己的分数在样本之间有差别的训练、其他奖励函数、`val_kwargs.n` 大于 1、verl 的其他训练器。这个导入器最初是依据 verl 0.9.0 的源码（`RayPPOTrainer._write_generations`）编写的。
* 提示词文本相同的两个不同样本无法区分，会被当作同一个样本出现了两次。
* 提示词在各步之间会变的样本（例如系统提示词里带日期），在每一步都是不同的样本，没有轨迹。
* 不写 `decision`：verl 不做决定。导入是事后做的记录；哈希链从导入那一刻起保护导入的内容。
* 每个样本只导入一个数：`score`，或用 `--metric` 指定的字段。不导入：生成的输出、标准答案和其他字段。verl 写成文本的数值（奖励函数附加项里的某些数值类型会这样）不当作数来读，这样的行计入跳过的行数。
* 同一个目录再导入一次，会把它的测量再加一遍。只导入一次，导入到一个新的运行里。
