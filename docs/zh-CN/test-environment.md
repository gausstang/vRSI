# 测试环境要求

[English](../test-environment.md) · **简体中文** · [日本語](../ja/test-environment.md) · [한국어](../ko/test-environment.md) · [Español](../es/test-environment.md) · [Deutsch](../de/test-environment.md) · [Français](../fr/test-environment.md)

vRSI 核心是纯 Python、零依赖，所以测试环境很小。**任何测试都不需要 GPU、模型、API key 或网络访问**；演示和测试都使用模拟数据。

## 1. 贡献者最低配置

| 组件 | 要求 |
|---|---|
| Python | 3.8 – 3.14 任一版本（推荐 3.12） |
| pip 包 | `pip install -e ".[dev]"` → pytest、pytest-cov、ruff、mypy（可选装 `jsonschema` 跑模式交叉测试；可选装 `gepa` 跑 `tests/adapters/test_gepa_live.py` 里的真实 GEPA 搜索，需要 Python 3.10 或更高） |
| Node.js | 18、20 或 22，用于 npm 包测试（`cd npm && npm test`），无 npm 依赖 |
| 磁盘 / 内存 | < 200 MB 磁盘，< 512 MB 内存 |
| 耗时 | Python 测试约 1 分钟，npm 测试几秒 |
| 操作系统 | Linux、macOS 或 Windows |

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check src tests scripts
mypy src
(cd npm && npm test)
```

## 2. 发布前完整测试矩阵

每次发布都要覆盖下表所有格子。CI（`.github/workflows/ci.yml`）跑 GitHub 托管的部分，其余用 `scripts/test-matrix.sh` 手动跑（用 `uv` 获取各版本解释器）。

### Python 版本 × 可选扩展

| Python | 核心 | `[crypto]` | `[parquet]` | 0.1.0 实测结果 |
|---|---|---|---|---|
| 3.8 | ✔ | ✔ | –（不要求） | 通过 |
| 3.9 | ✔ | ✔ | 可选 | 通过（核心、加密） |
| 3.10 | ✔ | ✔ | ✔ | 通过（核心、加密） |
| 3.11 | ✔ | ✔ | ✔ | 通过（核心、加密） |
| 3.12 | ✔ | ✔ | ✔ | 通过（核心、加密） |
| 3.13 | ✔ | ✔ | ✔ | 通过（核心、加密） |
| 3.14 | ✔ | ✔ | ✔ | 通过（核心、加密） |
| 3.15（预发布） | ✔ | 允许失败 | 允许失败 | 核心通过；`cryptography` 绑定尚不可用，加密测试自动跳过 |
| PyPy 3.10 / 3.11 | ✔ | ✔ | – | **尚未测试** |

`pyarrow` 缺失时 Parquet 测试（`tests/exporters/test_export.py::test_parquet`）自动跳过；每次发布至少在一个 Python ≥ 3.11 上跑一次。

### 操作系统 × CPU

| 平台 | 运行环境 / 设备 | 测什么 |
|---|---|---|
| Linux x86-64（glibc） | `ubuntu-latest` | 完整矩阵 |
| Linux ARM64 | `ubuntu-24.04-arm` | 3.8、3.12、3.14，含加密 |
| macOS ARM64 | `macos-latest` | 3.10、3.14 |
| Windows x86-64 | `windows-latest` | 3.8、3.12、3.14（覆盖 `msvcrt` 文件锁、无 POSIX 权限的情况） |
| Linux musl | `python:3.12-alpine` 容器 | 核心 + 加密 |
| 端侧（发布前手动） | NVIDIA Jetson AGX Thor（JetPack 7）或 GB10/DGX Spark；一块 RK3588 板卡（Debian 12） | `pytest -q`、`vrsi demo`、`vrsi verify`、通过 `ssh -L` 访问 `vrsi serve` |

### Node.js

| Node | 内容 |
|---|---|
| 18、20、22 | Linux 上跑 `npm test`（一致性测试集、JCS 向量、校验器）；22 另在 Windows 上跑 |

## 3. 测试覆盖范围

* **单元与性质测试**（`tests/`）：规范 JSON（RFC 8785 向量）、UUIDv7 单调性、位集、可合并统计量、精确检验、e-process、存储写入/截断尾修复/分段轮转/文件锁、加密（两种 AEAD、两种 KDF、粉碎）、模式、记录器 API、证据等级 E0–E4、复用泄漏规则和失败放行、导出与 DDL、GDPR 工具、仪表盘（token、Host 检查、CSP、锁定）、命令行退出码、零信任策略。
* **一致性测试集**（`conformance/`）：一个确定性的有效存储和六个被篡改的存储及其预期结论，外加规范化和位集向量。Python 和 JavaScript 两个实现必须给出完全一致的结果。用 `python scripts/make_conformance.py` 重新生成，diff 必须为空。
* **已安装包模式**：`VRSI_TEST_INSTALLED=1 pytest` 针对构建出的 wheel 而不是 `src/` 运行测试（`scripts/test-matrix.sh` 使用），能发现打包错误。

## 4. 发布前的构建与打包检查

```bash
python -m build                       # sdist + wheel
python -m twine check dist/*
python -m pip install dist/vrsi-*.whl && vrsi doctor
(cd npm && npm pack --dry-run)        # 检查文件列表：不含测试、密钥、存储
```

## 5. 科研实验硬件（测试不需要）

测试完全不需要这些。基于 vRSI 的研究实验使用一台 GB10（128 GB 统一内存）和一台 RTX 5070 Ti 16 GB 台式机。库的用户两者都不需要：vRSI 可在纯 CPU 笔记本或 ARM 板卡上运行。
