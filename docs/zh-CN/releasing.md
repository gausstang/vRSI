# 发布（维护者）

[English](../releasing.md) · **简体中文** · [日本語](../ja/releasing.md) · [한국어](../ko/releasing.md) · [Español](../es/releasing.md) · [Deutsch](../de/releasing.md) · [Français](../fr/releasing.md)

> **不会自动发布任何东西。** 发布到 PyPI 或 npm 会让代码公开，并且无法撤销（PyPI 的版本号永远不能重复使用）。每次发布都需要维护者明确作出决定。

## 检查清单

1. `main` 上所有 CI 任务通过；[test-environment.md](test-environment.md) 里端侧设备的手动检查已完成。
2. `scripts/test-matrix.sh` 在本地通过；`python scripts/make_conformance.py && git diff --exit-code conformance/`。
3. 同时提升 `src/vrsi/_version.py`、`npm/package.json` **和** `packages/vrsi-center`（`_version.py` 以及它的
   `pyproject.toml` 里 `vrsi==` 那一行）的版本号，全部必须一致（npm 的预发布版本写法不同：Python 的 `0.1.0a1` 在 `npm/package.json` 里写作
   `0.1.0-alpha.1`，有测试和 Release 工作流检查）；把 `CHANGELOG.md` 里的
   “Unreleased” 移到带日期的新版本下。把日文、韩文、西班牙文、德文、法文的文档更新到与英文一致（两次发布之间只保持
   英文和简体中文为最新，见 [engineering.md](engineering.md)）；代码块在所有语言里保持相同。在产品规格卡
   （[spec-card.md](spec-card.md)）上写上新版本号和日期，并重新实测上面的数字（`python tools/audit/footprint.py`）。把
   `src/vrsi/skill/navigator.md` 里写版本号的两处改成新版本（有测试检查）。
4. 构建并检查：
   ```bash
   python -m build && python -m build --outdir dist packages/vrsi-center && python -m twine check dist/*
   (cd npm && npm pack --dry-run)
   ```
5. 打标签：`git tag -s v0.1.0a1 -m "vRSI 0.1.0a1" && git push origin v0.1.0a1`。
6. 用这个标签手动运行 **Release** 工作流（Actions → Release → Run workflow）。它会构建 sdist、wheel 和 npm 压缩包，
   生成 SBOM 和校验和，并把它们作为工作流产物上传。只有当输入 `publish` 为 `true` **并且**维护者批准了受保护的
   `pypi` / `npm` 环境时，发布任务才会运行。

## 一次性设置（维护者决定发布时）

* **PyPI**：为 `gausstang/vRSI`、工作流 `release.yml`、环境 `pypi` 创建带
  [Trusted Publisher](https://docs.pypi.org/trusted-publishers/) 的项目。GitHub 里不保存任何 API 令牌。
  一共有两个项目：`vrsi` 和 `vrsi-center`，各自都要配置。两个项目的四项值（所有者、仓库、工作流、环境）必须逐字相同：
  工作流用一个令牌上传两个项目，只有两边的发布者完全相同时，PyPI 才签发对两个项目都有效的令牌。“待定”发布者
  （项目还不存在时登记的）每次运行只创建一个项目，所以首次发布要每个项目运行一次：第一次运行在上传时失败后，
  重跑失败的那一项即可。失败的运行不会上传任何文件。（0.1.0a1 发布时的经验：第一次运行报
  “Non-user identities cannot create new projects”；两个发布者不一致时报
  “OIDC scoped token is not valid for project”。）
* **npm**：用同一个仓库和工作流为包 `@vrsi/vrsi` 配置 npm 可信发布，或者把自动化令牌添加为 `npm` 环境的 `NPM_TOKEN`
  密钥。发布时使用 `--provenance`。
* 在仓库设置里创建 `pypi` 和 `npm` 两个环境，并把 “Required reviewers” 设为维护者。
* 先用 TestPyPI 试一次（`repository-url: https://test.pypi.org/legacy/`）。

注意：npm provenance 和 PyPI attestations 要求发布时源代码仓库是公开的；请在第一次发布之前决定仓库的可见性。

## 变更审计、清单和签名

客户对照签名的清单来校验软件包（[verify-package.md](verify-package.md)）。

* 构建之前：`python tools/change_audit/change_audit.py check --release` 必须通过（[engineering.md](engineering.md)）。
* 构建之后：`python tools/release/make_release.py manifest dist` 写出 `dist/vrsi-<version>.manifest.json`。Release 工作流也会做同样的事。
* 在维护者自己的机器上：`python tools/release/make_release.py sign dist/vrsi-<version>.manifest.json vrsi-release.key` 写出 `.sig` 文件。清单里报告有变更审计问题时它会拒绝签名。把清单和 `.sig` 文件随软件包一起发出。
* 只做一次：`python tools/release/make_release.py keygen vrsi-release.key vrsi-release.pub` 创建发布密钥（需要 `vrsi[crypto]`）。`vrsi-release.key` 和它的口令要离线保存并备份，绝不放进仓库，也绝不放进 CI。把 `vrsi-release.pub` 和它的指纹公布在至少两个地方。密钥丢失或泄露，就要换新密钥并通知每一位客户。
