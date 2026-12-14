# 在线测试：真实本地大模型改进自己的"打法笔记"，由 vRSI 记录

[English](README.md)

这是 `../live_selftrain` 的 GPU 版。一个部署在本机的大模型玩 24 点（用四个数算出 24），
并改写自己的"打法笔记"（放在它自己系统提示词里的一段笔记）。vRSI 在线记录整个循环，
包括每一次模型调用（只记 token 数和耗时，从不记文本）。

这是对 vRSI 的测试。模型是否真的变强，是测试要展示的结果之一，不是预设。

## 循环

1. 候选就是一份笔记。第一份是空的。
2. 每一代从已接受候选的存档里抽一个父代。同一个模型读父代的笔记和父代在 search 题上做错的题，
   写一份新笔记。每代 2 个提案。没有给出可用笔记的回复也算一个提案。
3. 子代先做 24 道 search 题。只有超过父代，才去做 100 道 dev 题；dev 上也超过父代才被接受。
4. 150 道 holdout 题只给最初和最终最好的候选各做一次。

题目在本地生成，用精确检查器判对错。测试本身不下载任何东西，接口地址必须是 `127.0.0.1` 或
`localhost`，其他地址会被拒绝。

## 流程

B 遍是开着 vRSI 的真实运行，模型的每个回复同时写进 `model_replies.jsonl`。A 遍不开 vRSI 重跑循环，
回复从这个文件里读，所以不占 GPU 时间。两遍的决策必须完全相同。即使 GPU 不是确定性的，这个比较也成立，
因为两遍看到的回复相同。运行中断后重新执行同一条命令即可，已完成的调用会被复用。

| 检查项 | 含义 |
|---|---|
| `same_decisions_without_vrsi` | 不开 vRSI 的回放，决策完全相同 |
| `store_verifies` | 存储的哈希链、格式、序号、检查点都有效 |
| `store_matches_loop` | 存储里的分数、决策、模型调用次数、token 总数与循环自己的一致 |
| `report_rendered` | 能生成离线 HTML 报告 |

另外报告：vRSI 占用的秒数、token 用量、每个决策的证据等级，以及同一个问题问两次时接口是否返回相同文本。

## 运行

先在本机用任意兼容 OpenAI 接口的服务（vLLM、Ollama、llama.cpp、LM Studio）部署一个对话模型，例如
`vllm serve <model> --host 127.0.0.1 --port 8000`。脚本会依次查找 vLLM（`127.0.0.1:8000`）和 Ollama
（`127.0.0.1:11434`），接口只提供一个模型时自动使用它。`setup_env.sh` 为测试单独建一个环境，
不改动机器上已有的 vLLM，也不下载任何东西；在 Windows 上请手动 `python -m venv .venv` 后安装 wheel。

```bash
./setup_env.sh                                   # own environment in ./.venv, installs only vRSI
./.venv/bin/python run_llm_test.py --mock        # plumbing test without a model, a few seconds
./.venv/bin/python run_llm_test.py --pilot       # 24 calls: baseline score, speed, time estimate
./.venv/bin/python run_llm_test.py               # the full test
```

正式跑之前先看试跑结果。模型在 24 道试跑题里答对 5 到 19 道时，测试才有信息量；否则换一个弱一些或强一些的模型。
先思考再回答的模型需要更大的回复长度，例如 `--max-tokens 4096`。

可选参数：`--model NAME`、`--base-url URL`、`--engine NAME`、`--generations N`（默认 10）、`--parallel N`（默认 4）、
`--seed N`、`--fresh`、`--max-tokens N`、`--pilot`。

SoftwareX 论文的测试还用到以下选项：

* `--no-think`：要求本机接口回答前不思考（Ollama 用 `reasoning_effort: "none"`，vLLM 用
  `chat_template_kwargs.enable_thinking=false`）。
* `--task gsm8k --data test.jsonl`：用小学数学应用题代替 24 点。按 `--seed` 从 GSM8K 测试集固定抽取
  （`--n-search`、`--n-dev`、`--n-holdout`，互不重叠），最终数字精确比对。不附带 GSM8K，请自行下载
  `test.jsonl`。24 点的路径不变。
* `--retry`：循环结束后，初始候选和最终最佳候选在各自答错的保留集题目上再答一次，只被告知"答案不对"。
  记为第二条 `eval`，带 `attempt: 2`、`after` 和 `feedback`（`kind: "verdict"`；提示文本只存哈希），
  因此 `vrsi items` 能显示同一题从错到对的轨迹。它不参与任何决策；`result.json` 中的保留集比较只用第一次作答。

输出：`llm_test_out/` 和 `vrsi_llm_test_result.zip`（不含存储的 `keys/` 目录）。
`model_replies.jsonl` 里是模型关于题目的原始回复。它是循环自己的文件，不属于 vRSI；
放进压缩包是为了方便调试提示词。

## 文件

* `game24.py`：题目、精确检查器、穷举求解器。
* `tasks.py`：两个任务（24 点、GSM8K）共用一个接口：题目、提示词、答案检查。
* `llm_loop.py`：循环、本机接口客户端、回复缓存，以及 `--mock` 用的假模型。不导入 vRSI。
* `run_llm_test.py`：vRSI 适配器和测试流程。
