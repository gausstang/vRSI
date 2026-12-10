# 在线测试：用 vRSI 记录一个自训练循环

[English](README.md)

一个小而完整的递归自我改进循环，普通电脑的 CPU 几分钟就能跑完，运行时由 vRSI 在线记录。
不需要 GPU，不下载模型，不需要数据集，运行时不联网。

这是对 vRSI 的测试，不是研究结果：模型很小，题目很简单。

## 循环做什么

一个 2 层的小 transformer（约 10 万参数）从随机权重开始，自己学会填 4x4 数独的空格，没有人给它答案。
每一代从存档里抽一个父代，生成 3 个子代。每个子代：

1. 对新题目采样多个答案；
2. 只保留精确检查器确认正确的答案；
3. 用自己答对的题微调自己（权重发生变化）；
4. 在固定的 400 道 dev 题上逐题和父代比较。

自训练配方（采样温度、每题采样次数、题目难度、学习率、步数）是候选的一部分，会被继承和变异，
所以循环也在搜索"怎样改进自己"。子代的 dev pass@1 高于父代就进入存档。这个规则故意设得很宽松，
好让 vRSI 的证据等级有话可说。另有 1000 道 holdout 题，只评估几次，不参与任何决策。

和 vRSI 之前见过的循环（论文 1.0：带统计门控的 harness 搜索；GEPA：提示词优化）相比，
这个循环更新的是权重，有存档和谱系树，会变异自己的改进配方，评估是确定性的，并且同时记录 pass@1 和 pass@k。

## 测什么

`run_live_test.py` 用同一个随机种子把循环跑三遍：不开 vRSI、开 vRSI（观察模式）、再不开 vRSI，然后检查：

| 检查项 | 含义 |
|---|---|
| `loop_is_reproducible_without_vrsi` | 两遍不开 vRSI 的运行，决策完全相同 |
| `same_decisions_with_vrsi` | 开 vRSI 的运行，决策也完全相同（不干扰循环） |
| `store_verifies` | 存储的哈希链、格式、序号、检查点都有效 |
| `store_matches_loop` | 从存储读回的分数和接受/拒绝决策，与循环自己算的一致 |
| `report_rendered` | 能从存储生成离线 HTML 报告 |

同时报告 vRSI 调用占用的时间、总耗时差异、存储大小，以及 vRSI 给循环每个决策评的证据等级（E0 到 E4）。

## 运行

```bash
python -m pip install torch                      # any recent version; CPU build is enough
python -m pip install vrsi-0.1.0a1-py3-none-any.whl   # or: pip install -e ../..  from a checkout
python run_live_test.py                          # about 5 to 15 minutes on a desktop CPU
python run_live_test.py --quick                  # 2-minute smoke test
```

Linux x86-64 上想少下载一些：`python -m pip install torch --index-url https://download.pytorch.org/whl/cpu`。

可选参数：`--seed N`、`--generations N`、`--threads N`、`--device cuda`（默认 `cpu`，这样三遍运行才能逐位比较；
用 GPU 时第一项检查可能因为与 vRSI 无关的原因失败）。

输出：`live_test_out/`（`result.json`、`console.log`、`report.html`、`vrsi-store/`），以及内容相同的
`vrsi_live_test_result.zip`（不含存储的 `keys/` 目录）。跑完后可以用 `python -m vrsi serve live_test_out/vrsi-store` 打开面板查看。

这些文件里有题目编号、分数、权重哈希、耗时，以及 Python、PyTorch、操作系统的版本；
没有主机名、用户名、路径，也没有模型权重。

## 文件

* `selftrain_loop.py`：循环本身。它不导入 vRSI，只把事件报告给一个观察者对象，从不从观察者读回任何东西。
* `run_live_test.py`：vRSI 适配器（`VrsiObserver`，约 60 行）和测试流程。
