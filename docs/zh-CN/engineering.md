# 工程手册

[English](../engineering.md) · **简体中文** · [日本語](../ja/engineering.md) · [한국어](../ko/engineering.md) · [Español](../es/engineering.md) · [Deutsch](../de/engineering.md) · [Français](../fr/engineering.md)

vRSI 按自上而下的方式做工程。下面每一层都因为上一层而存在，并且对照上一层来检查。一个变更如果说不出是上面哪一层要求的，就不做。

## 1. 层次

| # | 层次 | 它确定什么 | 写在哪里 | 谁决定 |
|---|---|---|---|---|
| 1 | 使命 | 安全的 RSI 监控和通用 RSI 数据流社区；vRSI 如实记录和展示，不做评判，也不参与循环 | [README](../../README.zh-CN.md) | 项目负责人 |
| 2 | 需求 | 任何时候都必须成立的事（第 2 节） | 本文件 | 项目负责人 |
| 3 | 架构 | 有哪些包、谁可以导入谁；数据格式 | [CONTRIBUTING](../../CONTRIBUTING.md)、[data-format.md](data-format.md) | 维护者；格式由负责人决定 |
| 4 | 变更 | 原因、涉及的文件、用户能看到的效果 | `audit/changes/` 里的变更记录、`CHANGELOG.md` | 作者 |
| 5 | 代码和测试 | 实现，以及它能工作的证明 | `src/`、`tests/` | 作者 |
| 6 | 验证 | 质量关卡（第 4 节） | 变更记录里的结果 | 工具 |
| 7 | 评审 | 第二个人接受这个变更 | 变更记录里的评审 | 评审人 |
| 8 | 发布 | 哪些软件包文件构成这次发布 | 签名的清单（[releasing.md](releasing.md)） | 项目负责人 |
| 9 | 客户 | 收到的软件包就是发布的软件包 | [verify-package.md](verify-package.md) | 客户 |

## 2. 需求

| 编号 | 需求 | 由什么检查 |
|---|---|---|
| R1 | 合规优先（GDPR）：默认不记录原始内容；个人数据留在本地并且可以擦除 | `tests/dashboard/test_gdpr_dashboard_cli.py`、`docs/gdpr.md` |
| R2 | 如实、可发现篡改的记录：对日志的任何改动都会被发现 | `tests/core/test_store.py`、`tests/core/test_conformance.py` |
| R3 | 零遥测；`vrsi` 没有任何连接其他机器的代码；发送指标由独立的包 `vrsi-center` 完成，只有用户启动时才进行，并且使用 TLS 1.3 和固定证书 | `tests/test_layout.py`、`packages/vrsi-center/tests/test_center.py` |
| R4 | 两个看板都需要登录；密码以加盐的 scrypt 哈希保存 | `tests/security/test_accounts.py` |
| R5 | 核心没有第三方依赖，可在 Python 3.8 及以上运行，包括 ARM | `pyproject.toml`、`scripts/test-matrix.sh` |
| R6 | 数据格式严格并带版本：未知类型会被拒绝 | `tests/core/test_schema.py`、`docs/data-format.md` |
| R7 | 显示的每个数字都能追溯到原始记录 | `tests/core/test_trace.py` |
| R8 | 源码按职责分目录；一个包只能导入规则允许的包 | `tests/test_layout.py` |
| R9 | 界面、命令行和文档提供七种语言 | `tests/test_i18n.py` |
| R10 | 没有死代码、无效代码或解释不了的代码 | `pyproject.toml`（lint 规则）、第 3 节的评审清单 |
| R11 | 每个变更都有记录、经过检查和评审 | `tools/change_audit/change_audit.py`、`tests/tools/test_change_audit.py` |
| R12 | 客户可以检查软件包完整、未被改动、确实来自维护者 | `tools/verify/vrsi_verify.py`、`tests/tools/test_verify_package.py` |
| R13 | 没有项目负责人的决定，什么都不发布 | `docs/releasing.md`、`.github/workflows/release.yml` |
| R14 | 每个变更都更新产品规格卡和发布说明，否则其变更记录要写明为什么不用改 | `tools/change_audit/change_audit.py`、`docs/spec-card.md` |
| R15 | 统一的输出规则：命令把结果打印到标准输出、把错误打印到标准错误；其余所有输出都经由 `logging.getLogger(__name__)`，格式统一（`docs/zh-CN/debugging.md`“日志”一节） | ruff 规则 `T20`、`TID251`、`LOG`、`G`（`pyproject.toml`）、`tests/test_logging.py` |

新需求使用下一个编号，并配一项检查。检查还比较弱的需求列在第 7 节。

## 3. 一个变更的一生

1. **原因。** 上面的某条需求、某个发现（例如审计报告里的编号），或者项目负责人的决定。原因写进变更记录。
2. **一个逻辑变更。** 小到评审人能完整读完。
3. **测试随变更一起提交。** 修复要带一个没有这个修复就会失败的测试。
4. **文档**：用户能看到的变更，要更新英文和简体中文的文档以及 `CHANGELOG.md`。其余五种语言的文档在发布前统一更新
   （见 [releasing.md](releasing.md)），两次发布之间可以落后。界面和命令行的文字仍然随变更同时提供七种语言。
5. **产品规格卡和发布说明。** 每个变更都要更新 [spec-card.md](spec-card.md)（英文和简体中文）以及 `CHANGELOG.md`
   （它就是发布说明）。如果变更不影响它们所写的内容（例如重构），就改为写明原因：`--spec-card-unchanged WHY`、
   `--release-notes-unchanged WHY`。两者都没有，变更就无法登记。规格卡上的数字必须是实测的
   （`python tools/audit/footprint.py`），不能是估计的。
6. **记录。** `python tools/change_audit/change_audit.py record --id 20261208-short-name --title ... --reason ... --author ...`
   会运行质量关卡并写出记录。有关卡失败时不会写任何记录。
7. **评审**：由作者以外的人进行，先看标为高风险的文件，然后运行
   `python tools/change_audit/change_audit.py review ID --reviewer NAME --notes ...`。
8. 只有 `change_audit.py check` 通过才能**交付**；只有 `check --release` 通过才能**发布**。

评审人检查：

* 原因成立，变更没有超出原因要求的范围；
* 新增的每一行在某种情况下都会执行，从代码或注释能看出它的用途；
* 没有新的依赖，没有新的网络使用，记录里没有原始内容，日志里没有个人数据；
* 错误在发生的地方处理，提示信息说明该怎么做；
* 测试检查的是行为（代码错了测试就会失败）；
* 文档说的和代码做的一致。

## 4. 质量关卡

| 关卡 | 命令 | 何时运行 |
|---|---|---|
| 下面四项全部，然后变更审计 | `python tools/change_audit/change_audit.py gates` | 提交 PR 之前（与记录和 CI 相同的检查） |
| 测试，含分支覆盖率下限（`pyproject.toml` 中的 `fail_under`） | `python -m pytest -q --cov` | 每次记录；CI 在所有支持的 Python 和系统上（覆盖率在其中一个任务里） |
| lint（含安全规则） | `ruff check src tests scripts tools examples packages` | 每次记录；CI |
| 类型 | `mypy` | 每次记录；CI |
| 安全扫描 | `bandit -q -r src/vrsi packages/vrsi-center/src -ll` | 每次记录；CI（CI 还运行 `pip-audit`） |
| 目录结构 | `tests/test_layout.py` | 随测试运行 |
| 输出规则 | ruff 规则 `T20`、`TID251`、`LOG`、`G` 和 `tests/test_logging.py` | 随 lint 和测试运行 |
| 格式一致性 | `python scripts/make_conformance.py`，并且 `conformance/` 没有差异 | CI；改动存储或规范形式时手动运行 |
| Python 3.8 到 3.15 | `scripts/test-matrix.sh` | 发布前 |
| 健壮性和性能 | `tools/audit/` 里的脚本 | 发布前 |
| 变更审计 | `python tools/change_audit/change_audit.py check` | CI；`tools/hooks/pre-push`；发布前加 `--release` |

## 5. 变更审计

```
audit/baseline.json     经过审计的起始状态：每个文件的 SHA-256
audit/changes/ID.json   每个变更一条记录
```

一条记录包含：编号、标题、原因、类别、作者、时间、所在的提交、每个被改动文件改动前后的 SHA-256、标为高风险的文件（安全、核心、中心节点、格式、发布和审计工具、CI）、产品规格卡和发布说明是已更新还是为什么不用改、每个质量关卡的结果，以及评审（评审人、时间、备注、评审时这条记录的哈希）。

`check` 能证明：

* 每个文件都正好处于基线加上各条记录得出的状态，所以没有文件在记录之外被修改、添加或删除；
* 各条记录前后衔接，没有缺口；
* 评审过的记录之后没有被改过；
* 加上 `--release`：每条记录都由作者以外的人批准。

`check` 不能证明评审人读得仔细，也不能证明名字是谁输入的。身份由发布签名保证（[verify-package.md](verify-package.md)）。它不需要 git，也不需要托管服务；使用 git 时，执行一次 `git config core.hooksPath tools/hooks` 打开钩子。

记录里有作者和评审人的名字。这是个人数据，项目为了说明自己的变更而保留；贡献者可以使用代号。

## 6. 发布

步骤和发布密钥见 [releasing.md](releasing.md)。客户拿到结果后怎么做见 [verify-package.md](verify-package.md)。

## 7. 已知缺口（2026-12-29）

* 发布密钥只有一把（2026-12-10 创建，指纹见 [verify-package.md](verify-package.md)）；0.1.0a1 以来的每个版本都用它签名。密钥在项目负责人的电脑上；没有第二签名人，也没有更换密钥的流程。
* 变更记录里的名字是输入的，没有签名。
* `pip-audit`（依赖的已知安全公告）需要网络，只在 CI 里运行。
* 有两个函数比其他函数复杂得多（`_semantic`、`verify_store`）；在那里 R10 很难评审。
* 两次发布之间，日文、韩文、西班牙文、德文、法文的文档可以落后于英文和中文（项目负责人 2026-12-08 的决定）。
  没有检查会比较各语言文档的内容；把它们更新到一致是发布检查清单里的一步。
* 托管的 CI 从 2026-12-10 起才在每次推送到公开仓库时运行。在此之前，质量关卡只在记录变更时运行。
* GitHub Actions 固定到某个提交（版本号写在旁边的注释里），由 Dependabot 提出更新。`tools/audit/` 里的健壮性和性能脚本在发布前手动运行，不在 CI 里。
