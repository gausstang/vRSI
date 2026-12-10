# 校验 vRSI 软件包

[English](../verify-package.md) · **简体中文** · [日本語](../ja/verify-package.md) · [한국어](../ko/verify-package.md) · [Español](../es/verify-package.md) · [Deutsch](../de/verify-package.md) · [Français](../fr/verify-package.md)

怎样检查你收到的 vRSI 软件包完整、未被改动，并且确实来自 vRSI 维护者。校验工具是一个 Python 文件，只需要 Python 3.8 或更高版本，不需要其他任何东西；它不使用网络，不发送任何数据，也不导入或运行 vRSI。

> 发布密钥已于 2026-12-10 创建。它的指纹是
> `4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`
> 公钥是源码仓库里的文件 [`vrsi-release.pub`](../../vrsi-release.pub)。0.1.0a1 版已用这把密钥签名：
> 清单和签名附在 GitHub 的 [v0.1.0a1 发布页](https://github.com/gausstang/vRSI/releases/tag/v0.1.0a1)上。

## 1. 你需要什么

| | 文件 | 来源 |
|---|---|---|
| 软件包 | `vrsi-<version>-py3-none-any.whl`、`vrsi-<version>.tar.gz`、`vrsi-<version>.tgz`（npm） | 你拿到它的地方 |
| 清单和它的签名 | `vrsi-<version>.manifest.json`、`vrsi-<version>.manifest.json.sig` | 随软件包一起 |
| 校验工具 | `vrsi_verify.py`（源码中的 `tools/verify/`） | **另一个渠道** |
| 公钥和它的指纹 | `vrsi-release.pub`、64 位十六进制数字 | **另一个渠道** |

能在传输途中改动软件包的人，也能改动随包一起传来的校验工具或密钥。请从第二个地方获取它们，例如源码仓库，并把指纹与维护者公布的指纹核对。

## 2. 安装之前

```bash
python vrsi_verify.py package vrsi-0.1.0a1.manifest.json vrsi-0.1.0a1-py3-none-any.whl \
    --key vrsi-release.pub --fingerprint <64 位十六进制数字>
```

```
版本：vrsi 0.1.0a1
通过    清单由指纹为 5f0c... 的密钥签名
通过    vrsi-0.1.0a1-py3-none-any.whl
校验通过：完整、未被改动，并由给定密钥签名。
```

可以一次给出多个软件包文件。

## 3. 安装之后

```bash
python vrsi_verify.py installed vrsi-0.1.0a1.manifest.json --key vrsi-release.pub --fingerprint <64 位十六进制数字>
```

会把已安装的 `vrsi` 包里的每个文件与清单中 wheel 的文件列表比对，并指出每个被改动、缺失或多出来的文件。请用安装了 vRSI 的那个 Python 运行，或者用 `--path` 给出包所在的目录。`__pycache__` 里的字节码是在你的机器上生成的，不参与比对。

## 4. 结果

| 退出状态 | 含义 |
|---|---|
| 0 | 校验通过：文件与清单一致，清单由给定密钥签名 |
| 1 | 失败：有文件不一致、不在清单中或缺失，签名不对，或者密钥不是预期的那一个。请不要使用这个软件包 |
| 2 | 无法运行：某个文件读不了，或者不是应有的格式 |
| 3 | 仅完整性：文件与清单一致，但没有给出密钥，所以无法证明清单是谁写的 |

`--json` 给出供程序读取的同样结果。`--lang en|zh|ja|ko|es|de|fr` 设置语言；默认依次取 `VRSI_LANG` 和系统语言环境。

## 5. 校验能说明什么，不能说明什么

它说明你手里的字节就是发布密钥持有者签名的字节。清单还写明了构建软件包所用源码的变更审计状态（`change_audit`：变更记录数、未评审的记录、问题数；见 [engineering.md](engineering.md)）；这个状态有问题时，维护者的工具会拒绝签名。

它不能说明软件没有缺陷；如果发布密钥本身被盗，或者校验工具和指纹与伪造的软件包来自同一个地方，它也无能为力。

## 6. 格式

* **清单** `vrsi-release/1`，JSON：`name`、`version`、`created`、`change_audit` 和 `artifacts`；每个条目有 `file`、`kind`（`wheel`、`sdist`、`npm`、`sbom`）、`size`、`sha256`；wheel 还有 `files`：其中每个文件的 `path`、`size`、`sha256`。
* **签名** `vrsi-signature/1`，JSON：`algorithm`（`ed25519`）、`key_sha256`、`signature`（base64）。它是对清单文件原始字节的 Ed25519 签名（RFC 8032）。
* **公钥**：一行，`vrsi-ed25519 <32 字节密钥的 base64>`。
* **指纹**：32 字节密钥的 SHA-256，十六进制。

不用校验工具的第二种核对方法：对软件包文件运行 `sha256sum`，结果应等于清单里的 `sha256`；签名可以用 `cryptography` 包核对：

```python
import base64, json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
key = Ed25519PublicKey.from_public_bytes(base64.b64decode(open("vrsi-release.pub").read().split()[1]))
sig = base64.b64decode(json.load(open("vrsi-0.1.0a1.manifest.json.sig"))["signature"])
key.verify(sig, open("vrsi-0.1.0a1.manifest.json", "rb").read())   # 签名不对时抛出 InvalidSignature
```
