# 记录算子优化循环

[English](../kernel-optimisation.md) · **简体中文** · [日本語](../ja/kernel-optimisation.md) · [한국어](../ko/kernel-optimisation.md) · [Español](../es/kernel-optimisation.md) · [Deutsch](../de/kernel-optimisation.md) · [Français](../fr/kernel-optimisation.md)

算子优化循环写出一个候选算子（人工、大模型或搜索方法写的），测它是否正确、有多快，更好就保留，
然后从保留的算子出发再来一轮。这和提示词或技能优化是同一种循环，所以 vRSI 用已有的记录类型就能记录它。
本页说明哪个记录存哪个事实，并给出要加进你自己的评测脚本的几行代码。一个能在 CPU 或 NVIDIA GPU
上运行的完整示例在 [examples/kernel_opt](../../examples/kernel_opt/README.zh-CN.md)。

vRSI 不编译、不运行、不计时，也不检查算子，并且不引入对 PyTorch、Triton 或 CUDA 的依赖。
测量由你的评测脚本完成；vRSI 记录它测到的结果，使每个数字以后都能追溯到某个测试形状，并能用哈希链校验。

## 1. 哪个记录存哪个事实

| 事实 | 记录 | 说明 |
|---|---|---|
| 测试用例（形状、数据类型、输入范围） | `item_index`，每个划分一条 | 每个用例一个公开 id，例如 `M4096_N4096_K4096_bf16`；`public=True` 明文存储这些 id |
| 搜索用来做选择的用例 | 划分 `dev` | |
| 搜索从不用来做选择的用例 | 划分 `holdout` | vRSI 的 holdout 预算和泄漏规则与其他循环一样适用 |
| 一个算子版本 | `artifact`，`kind="code"` | 内容是算子源码和编译选项；只存它的 SHA-256 和大小，从不存源码。`parents` 记从哪个版本改来，`op` 记改动 |
| 每个用例是否正确 | `eval`，指标 `correct` | 与索引对齐的布尔值列表 |
| 每个用例的数值误差 | `eval`，指标 `max_abs_err` | 可选；只记有限值的用例（用例 id 到数值的映射） |
| 每个用例的速度 | `eval`，指标 `latency_us` | 声明为 `lower_is_better`，比较时时间更短才算提升 |
| 谁测的 | 每条 `eval` 的 `evaluator` | 评测脚本和机器合成一个 id：基准脚本的哈希 + GPU + 驱动 + 库版本 |
| 保留还是丢弃 | `decision` | 你的循环的结论和理由；给出 `base` 和 `metric` 时，vRSI 还会记录与父版本的配对比较 |

一条 `eval` 记录只存一个指标，所以一次算子评测产生两到三条 `eval` 记录。

## 2. 要加进评测脚本的几行

```python
import vrsi

METRICS = [{"name": "correct", "lower_is_better": False, "score_type": "binary"},
           {"name": "latency_us", "lower_is_better": True, "score_type": "continuous"}]
CASES = ["M1024_N1024_K1024_bf16", "M4096_N4096_K4096_bf16", "M8192_N1024_K4096_bf16"]
EVALUATOR = "gemm-bench-3f9a1c2e|RTX 5070 Ti|570.153|torch 2.9|triton 3.5"   # your harness + machine

with vrsi.attach("kernel-opt", "./store", run="gemm-search-1", metrics=METRICS) as run:
    rec = run.rec
    dev = rec.item_index("dev", CASES, public=True)
    start = rec.artifact(start_source, kind="code")
    for source, parent, change in my_search():                  # your proposer
        h = rec.artifact(source, kind="code", parents=[parent], op=change)
        ok, latency = my_bench(source, CASES)                   # your harness: lists aligned with CASES
        rec.eval(h, dev, ok, metric="correct", evaluator=EVALUATOR)
        rec.eval(h, dev, latency, metric="latency_us", evaluator=EVALUATOR)
        keep = all(ok) and my_gate(latency)                     # your rule, not vRSI's
        rec.decide(h, "accept" if keep else "reject", base=parent, metric="latency_us",
                   gate="correct-and-faster", reason="your reason in words")
```

`vrsi.attach("kernel-opt", ...)` 记录这次运行使用内置模板 `kernel-opt`，看板因此画出它的流程图：
算子版本、dev 用例上的正确性和延迟、比较、决定、接受和拒绝，以及 holdout 用例上的正确性。
不用模板时，用同样的 `metrics` 创建 `vrsi.Recorder`，记录内容相同。

如果源码完全不能经过 vRSI，自己算哈希，然后调用 `rec.artifact(hash="sha256:<hex>", kind="code", ...)`。

## 3. 能看到什么

- **平均更快、但某个用例算错的算子。** `vrsi items STORE --metric correct` 列出每次评测的每个用例；
  看板的逐题表格也一样。平均加速掩盖不了一个从对变错的用例。
- **dev 用例上更快，holdout 用例上不快。** 在 holdout 划分上评测起始算子和保留下来的算子；
  `vrsi items STORE --metric latency_us --split holdout` 和两者的比较逐个用例显示出来。
- **换了评测脚本或机器。** 两个被比较的评测记录的评测器不同时，vRSI 在看板、报告、`vrsi compare` 和
  `vrsi items` 中给出警告。搜索中途被改过的基准脚本、或换到另一块 GPU 或另一个驱动上的运行，
  就会显现出来，而不会被当成加速。前提是评测器 id 在脚本或机器变化时也跟着变，所以要像上面那样用脚本哈希
  和设备来拼。
- **每个算子的血缘**：从哪个版本、经哪个改动而来，以及它的正确性和速度。

## 4. 局限

- vRSI 记录你的评测脚本报告的内容。测量是否可靠（预热、锁频、输入缓存、正确性检查的容差）由评测脚本负责。
- 延迟之所以被记录，是因为在这个循环里它就是被优化的分数。vRSI 不观测训练或推理服务系统的性能。
- 该模板标为 `experimental`：它用 `examples/kernel_opt` 里的示例运行过，还没有用某个具名的算子搜索框架运行过。
