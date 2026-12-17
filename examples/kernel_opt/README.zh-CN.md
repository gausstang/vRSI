# 算子优化：一个自己改写 softmax 算子的循环，由 vRSI 记录

[English](README.md)

一个小而完整的算子优化循环，由 vRSI 通过内置模板 `kernel-opt` 实时记录。用 NumPy 时在 CPU 上几秒钟跑完，
用 Triton 时在 NVIDIA GPU 上运行。不需要下载模型、数据集，也不联网。

这是对 vRSI 的测试，不是研究结果：算子是按行的 softmax，提出新版本的是一个固定种子的随机变异，
代替真实系统里的大模型或搜索方法。

## 循环做什么

每一代，循环

1. 从当前最好的算子派生几个子版本，每个改动一到两个选择（是否先减去行最大值、精度、是否复用缓冲区、
   每块行数；GPU 上还有 `exp` 或 `exp2`、`num_warps`、`num_stages`、每个多处理器上的程序数），
2. 在五个 **dev** 形状上运行每个子版本，并与 float64 参考结果比较（最大绝对误差不超过 `1e-5` 算正确），
3. 在每个 dev 形状上计时（多次运行取中位数），
4. 只保留在所有 dev 形状上都正确、并且比父版本至少快 3% 的子版本（dev 延迟的几何平均）。

已经试过的算子不会再试。**holdout** 形状从不用来做选择。它们包含宽度不是 2 的幂的形状和数值很大的输入
（尺度 100），只在起始算子、每 4 代的当前最好算子和最终的最好算子上运行。

起始算子是普通的 NumPy softmax（`numpy`）或 `torch.softmax`（`triton`）。

## vRSI 记录什么

| 事实 | vRSI 记录 |
|---|---|
| 测试形状，例如 `r512_c1024_s1` | `dev` 和 `holdout` 的 `item_index`，公开 id |
| 每个算子版本 | 类型为 `code` 的 `artifact`：源码的 SHA-256、父版本、改动（`op`）、各项选择（`label`）。源码本身不存 |
| 每个形状上是否正确 | `eval`，指标 `correct` |
| 每个形状上的最大绝对误差 | `eval`，指标 `max_abs_err`（越低越好）；输出含 NaN 或无穷大的形状没有值 |
| 每个形状上的延迟中位数 | `eval`，指标 `latency_us`（越低越好） |
| 谁测的 | `evaluator` = `kernel_loop.py` 的哈希 + 设备 + 驱动和库的版本 |
| 保留还是丢弃 | `decision`，带循环自己的理由，并在 `latency_us` 上与父版本配对比较 |

vRSI 不编译、不运行、不计时，也不判断任何算子的对错。数字都是循环自己测的。

## 测试检查什么

`run_kernel_test.py` 带 vRSI 运行一次循环，然后检查：

| 检查 | 含义 |
|---|---|
| `store_verifies` | 存储的哈希链、格式、序号和检查点都有效 |
| `store_matches_loop` | 从存储读回的每个算子在每个 dev 形状上的正确性、误差和延迟，以及每个决定，都与循环自己的一致 |
| `every_candidate_recorded` | 循环试过的每个算子都有一条 `artifact` |
| `report_rendered` | 能从存储生成离线 HTML 报告 |

然后只根据存储列出：循环接受的算子在哪些 holdout 形状上算错了，最好的算子在哪些 holdout 形状上比起始算子慢。
同时报告 vRSI 调用内花的时间和存储大小。每次测出的时间都不同，所以两次运行的决定不会完全一样；
测试不做这方面的断言。

在编写这个示例的机器的 CPU 上，一次典型运行让 dev 形状快了约 4 倍，并接受了一个不减行最大值、用 float32
计算的算子。这个算子在所有 dev 形状上都正确，在两个大数值输入的 holdout 形状上输出 NaN。
循环自己的门槛看不到这一点；`vrsi items` 按形状逐个显示出来。

## 在 CPU 上运行

```bash
python -m pip install vrsi numpy
python run_kernel_test.py              # 几秒钟
python run_kernel_test.py --quick      # 3 代
```

## 在 NVIDIA GPU 上运行（Linux）

需要支持该 GPU 的 NVIDIA 驱动（RTX 50 系列：570 或更新）和带 CUDA 的 PyTorch；PyPI 上 Linux 版
PyTorch 自带 CUDA 和 Triton。

```bash
./setup_env.sh                                     # 在 ./.venv 中装 vRSI、numpy、torch（含 Triton）
./.venv/bin/python run_kernel_test.py --backend triton --quick    # 约一分钟
./.venv/bin/python run_kernel_test.py --backend triton            # 12 代，几分钟
```

Windows 上的 Triton 来自单独的包 `triton-windows`；这个示例没有在 Windows 上运行过。

## 查看结果

```bash
vrsi verify kernel_test_out/vrsi-store
vrsi items kernel_test_out/vrsi-store --metric correct --split holdout
vrsi items kernel_test_out/vrsi-store --metric latency_us --split holdout
vrsi serve kernel_test_out/vrsi-store                 # 带 kernel-opt 流程图的看板
```

`kernel_test_out/report.html` 是离线报告，`kernel_test_out/result.json` 包含测试的全部数字；脚本还会写出
`vrsi_kernel_test_result.zip`，内含存储（不含密钥）、日志和报告。

选项：`--seed N`、`--generations N`、`--out DIR`、`--quick`。

## 用于你自己的算子

`kernel_loop.py` 是循环；`run_kernel_test.py` 里的适配器（`VrsiObserver`，约 60 行）把循环的事件变成记录。
要记录你自己的算子搜索，在你的评测脚本里调用同样的 `Recorder` 方法：每个算子版本一条 `artifact`，
每次评测三条 `eval`（`correct`、`max_abs_err`、`latency_us`），每次保留或丢弃一条 `decision`。
见 [docs/zh-CN/kernel-optimisation.md](../../docs/zh-CN/kernel-optimisation.md)。
