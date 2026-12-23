# 安装 vRSI

[English](../installation.md) · **简体中文** · [日本語](../ja/installation.md) · [한국어](../ko/installation.md) · [Español](../es/installation.md) · [Deutsch](../de/installation.md) · [Français](../fr/installation.md)

vRSI **没有任何必需依赖**，核心只用 Python 标准库，所以在笔记本、CI、隔离内网服务器和 ARM 端侧板卡上的安装方式完全相同。

## 1. 环境要求

| | 最低要求 | 说明 |
|---|---|---|
| Python | **3.8** | 已测试 3.8 到 3.14；3.15（预发布版）核心功能已测试。原因见下文“为什么是 3.8”。 |
| `sqlite3` 模块 | 可选 | 只有 `vrsi export --format sqlite` 需要，部分精简版 Python 没有它。 |
| 操作系统 | Linux、macOS、Windows | 文件锁使用 `fcntl`（POSIX）或 `msvcrt`（Windows）。 |
| CPU | 任意 | 纯 Python，没有编译代码。已在 x86-64 和 ARM64（aarch64）上测试；32 位 ARM、RISC-V 和 PyPy **未测试**（见[产品规格卡](spec-card.md)）。 |
| Node.js | 18 | 仅可选的 npm 包需要。 |

可选扩展：

| 扩展 | 安装内容 | 提供的功能 | 平台说明 |
|---|---|---|---|
| `vrsi[crypto]` | `cryptography>=49`（Python 3.8 上为 `>=47`） | 静态加密（AES-256-GCM / ChaCha20-Poly1305，Argon2id 或 scrypt） | Linux（glibc 和 musl）、macOS、Windows 的 x86-64 与 aarch64 均有预编译 wheel |
| `vrsi[parquet]` | `pyarrow>=14.0.1` | 面向 Spark/Hive/Trino 的 Hive 分区 Parquet 导出 | 新版 pyarrow 需要 Python ≥ 3.10（pyarrow 26 需要 ≥ 3.11）；有 aarch64 wheel |
| `vrsi[yaml]` | `pyyaml>=6.0.1` | 读取 PenguinHarness 的 `scoreboard.yaml`（`vrsi import-penguin`） | 没有 wheel 的平台回退到纯 Python 实现 |
| `vrsi[all]` | 以上三者 | | |

中心节点以及分节点发送指标的命令在一个独立的包 `vrsi-center` 里（`python -m pip install vrsi-center`，见[中心节点](center.md)）。
不安装它时，`vrsi` 没有任何连接其他机器的代码。

### 为什么是 3.8，而不是“所有 Python 3”

Python 3.0 到 3.7 已全部停止维护（3.7 于 2023 年 6 月终止），现在的 `pip`、`setuptools`、`hatchling` 和 PyPI 上传工具链都无法在这些版本上运行，GitHub 托管的 CI 也不再提供这些版本。如果声称支持 3.0，这个包在那里既无法构建，也无法用现代 pip 安装和测试，这个声明就是不真实的。3.8 是我们能够端到端安装和测试的最老版本，代码刻意避开了所有更新的语法特性来保持这一点。`requires-python = ">=3.8"` 会让旧解释器上的 pip 直接给出明确的拒绝，而不是在 import 时才出错。

## 2. 从 PyPI 安装（正式发布后）

> vRSI 已作为 alpha 版发布到 PyPI 和 npm。pip 只在明确要求时才安装预发布版：在下面的命令里加上 `--pre`，或者写明版本（`vrsi==0.1.0a6`）。

```bash
python -m pip install vrsi              # 核心
python -m pip install "vrsi[crypto]"    # + 加密
python -m pip install "vrsi[parquet]"   # + Parquet
python -m pip install "vrsi[yaml]"      # + 读取 YAML 文件
vrsi doctor                             # 检查环境
```

隔离安装命令行工具：

```bash
pipx install vrsi
uv tool install vrsi
```

在 uv 或 Poetry 管理的项目中：`uv add vrsi` / `poetry add vrsi`。
Conda：暂时没有 conda-forge 包；在 conda 环境中使用 `python -m pip install vrsi` 即可（没有编译代码，安全）。

## 3. 从 Git 仓库安装

仓库是公开的，不需要 GitHub 账号或凭据。

```bash
python -m pip install "git+https://github.com/gausstang/vRSI.git"
python -m pip install "vrsi[crypto] @ git+https://github.com/gausstang/vRSI.git@main"
```

开发用的可编辑安装：

```bash
git clone git@github.com:gausstang/vRSI.git && cd vRSI
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m pytest
```

## 4. 离线 / 隔离网络安装

在联网机器上构建一次，复制文件，然后在目标机器上不访问索引直接安装：

```bash
# 联网机器
python -m pip install build
python -m build                      # -> dist/vrsi-0.1.0a6-py3-none-any.whl 和 dist/vrsi-0.1.0a6.tar.gz
# 为目标平台下载可选依赖，例如 Python 3.12 的 aarch64 板卡：
python -m pip download "cryptography>=49" -d wheelhouse \
    --only-binary=:all: --platform manylinux_2_28_aarch64 --python-version 3.12
# 目标机器
python -m pip install --no-index --find-links ./dist --find-links ./wheelhouse "vrsi[crypto]"
```

核心 wheel 是 `py3-none-any`：同一个文件适用于所有操作系统、CPU 和 Python ≥ 3.8。

## 5. ARM 端侧设备

核心只需要 Python，没有编译代码。ARM64 Linux 由托管测试覆盖；下表的板卡本身**没有**测试过（见[产品规格卡](spec-card.md)）。目标板卡说明：

| 设备 | 常见系统 | Python | 说明 |
|---|---|---|---|
| NVIDIA Jetson AGX Thor | JetPack 7（Ubuntu 24.04，aarch64） | 3.12 | 核心、crypto、parquet 均有 wheel |
| NVIDIA Jetson Orin | JetPack 6（Ubuntu 22.04） | 3.10 | 同上 |
| NVIDIA DGX Spark / GB10 | DGX OS（Ubuntu 24.04，aarch64） | 3.12 | 同上 |
| 瑞芯微 RK3588 板卡 | 厂商 Debian 12 / Ubuntu 22.04，aarch64 | 3.11 / 3.10 | 同上；32 位用户态只用核心功能 |
| 树莓派 4/5 | Raspberry Pi OS 64 位（Debian 12） | 3.11 | 同上 |
| Alpine / musl 镜像 | | | `cryptography` 和 `pyarrow` 提供 musllinux wheel |

端侧使用建议：

* 把存储写到本地闪存，不要写到网络共享。默认的 `fsync="segment"` 会把每条记录刷到操作系统，并在分段轮转和关闭时 fsync；在可能突然断电的板卡上使用 `Recorder(..., fsync="always")`。被截断的最后一行会在下次打开时修复并记录（`seg.torn`）。
* 存储很慢时使用 `Recorder(..., background=True)`，日志不会阻塞循环；如果宁可丢记录也不愿卡住，用 `on_full="drop"`（丢弃会被计数）。
* 在设备上运行仪表盘，通过 SSH 隧道访问（`ssh -L 8765:127.0.0.1:8765 board`），不要绑定到公网接口（vRSI 也会拒绝）。
* 用 `vrsi export --incremental` 导出，再用你自己的工具复制文件；除了你启动 `vrsi-center uplink` 时发送的指标表（[中心节点](center.md)），vRSI 不通过网络发送任何数据。

## 6. Node.js / npm 包

npm 包 `@vrsi/vrsi` 是一个小型、无依赖的 JavaScript 配套包。它**不会安装 Python**，也**没有安装脚本**。

```bash
npm install @vrsi/vrsi            # 库：JCS、存储读取、哈希链校验、位集
npm install -g @vrsi/vrsi         # 命令行
```

* `vrsi verify|cat|info` 在 Node 中原生运行（未加密存储；加密存储在密文层面校验）。
* 其他命令都转发给 `python -m vrsi`。如果 `PATH` 上的 `python3`/`python` 不是装了 vRSI 的那个，设置 `VRSI_PYTHON=/path/to/python`。
* 需要 Node.js 18 或更高版本。两个包读取相同的文件，并通过同一套一致性测试。

## 7. 验证安装

```bash
vrsi --version
vrsi doctor             # Python、平台、可选模块、Argon2id 支持
vrsi demo /tmp/vrsi-demo && vrsi verify /tmp/vrsi-demo
python -c "import vrsi; print(vrsi.__version__)"
```

如果 `cryptography` 已安装但其编译绑定无法加载（在预发布版 Python 上出现过），`vrsi doctor` 会显示 `cryptography: BROKEN`；此时加密功能被禁用，其他功能照常工作。

## 8. 卸载

```bash
python -m pip uninstall vrsi
```

存储是普通目录，请自行删除。注意零信任锚定密钥存放在存储之外：`~/.config/vrsi/anchor.key`（或 `VRSI_ANCHOR_KEY` 指定的位置）。
