# vRSI パッケージの検証

[English](../verify-package.md) · [简体中文](../zh-CN/verify-package.md) · **日本語** · [한국어](../ko/verify-package.md) · [Español](../es/verify-package.md) · [Deutsch](../de/verify-package.md) · [Français](../fr/verify-package.md)

受け取った vRSI パッケージが完全で、変更されておらず、vRSI の保守者からのものであることを確認する方法です。検証ツールは Python ファイル 1 個です。Python 3.8 以降だけが必要で、ネットワークを使わず、何も送信せず、vRSI をインポートも実行もしません。

> リリース鍵は 2026-12-10 に作成されました。指紋は
> `4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`
> で、公開鍵はソースリポジトリのファイル [`vrsi-release.pub`](../../vrsi-release.pub) です。バージョン 0.1.0a1 はこの鍵で署名されています。
> マニフェストと署名は GitHub の[リリース v0.1.0a1](https://github.com/gausstang/vRSI/releases/tag/v0.1.0a1) に添付されています。

## 1. 必要なもの

| | ファイル | 入手元 |
|---|---|---|
| パッケージ | `vrsi-<version>-py3-none-any.whl`、`vrsi-<version>.tar.gz`、`vrsi-<version>.tgz` (npm) | 入手した場所 |
| 一覧とその署名 | `vrsi-<version>.manifest.json`、`vrsi-<version>.manifest.json.sig` | パッケージと一緒 |
| 検証ツール | `vrsi_verify.py` (ソースの `tools/verify/`) | **別の経路** |
| 公開鍵とその指紋 | `vrsi-release.pub`、16 進 64 桁 | **別の経路** |

届く途中でパッケージを変更できる人は、一緒に届く検証ツールや鍵も変更できます。これらは別の場所、たとえばソースリポジトリから入手し、指紋を保守者が公開しているものと照合してください。

## 2. インストール前

```bash
python vrsi_verify.py package vrsi-0.1.0a1.manifest.json vrsi-0.1.0a1-py3-none-any.whl \
    --key vrsi-release.pub --fingerprint <16 進 64 桁>
```

```
リリース: vrsi 0.1.0a1
OK      一覧は指紋 5f0c... の鍵で署名されています
OK      vrsi-0.1.0a1-py3-none-any.whl
検証済み: 完全で、変更がなく、指定の鍵で署名されています。
```

複数のパッケージファイルを一度に指定できます。

## 3. インストール後

```bash
python vrsi_verify.py installed vrsi-0.1.0a1.manifest.json --key vrsi-release.pub --fingerprint <16 進 64 桁>
```

インストール済みの `vrsi` パッケージの各ファイルを、一覧にある wheel のファイル一覧と比較し、変更された、欠けている、追加されたファイルをそれぞれ示します。vRSI をインストールした Python で実行するか、`--path` でパッケージのディレクトリを指定します。`__pycache__` のバイトコードはお使いのマシンで作られるため、比較しません。

## 4. 結果

| 終了状態 | 意味 |
|---|---|
| 0 | 検証済み: ファイルが一覧と一致し、一覧は指定の鍵で署名されている |
| 1 | 失敗: ファイルが違う、一覧にない、欠けている、署名が正しくない、または鍵が期待したものではない。このパッケージを使わないでください |
| 2 | 実行できない: ファイルを読めない、または正しい形式ではない |
| 3 | 完全性のみ: ファイルは一覧と一致するが、鍵がないため、一覧を誰が書いたかは分からない |

`--json` はプログラム向けに同じ結果を出します。`--lang en|zh|ja|ko|es|de|fr` で言語を設定します。既定は `VRSI_LANG`、次にシステムのロケールです。

## 5. 検証で分かること、分からないこと

手元のバイト列が、リリース鍵の持ち主が署名したバイト列であることが分かります。一覧には、パッケージのビルド元ソースの変更監査の状態も書かれています (`change_audit`: 変更記録の数、レビューのない記録、問題の数。[engineering.md](engineering.md) を参照)。この状態に問題があると、保守者のツールは署名を拒否します。

ソフトウェアに欠陥がないことは分かりません。リリース鍵そのものが盗まれた場合や、検証ツールと指紋が偽のパッケージと同じ場所から来た場合も、役に立ちません。

## 6. 形式

* **一覧** `vrsi-release/1`、JSON: `name`、`version`、`created`、`change_audit`、`artifacts`。各項目に `file`、`kind` (`wheel`、`sdist`、`npm`、`sbom`)、`size`、`sha256`。wheel にはさらに `files`: 中の各ファイルの `path`、`size`、`sha256`。
* **署名** `vrsi-signature/1`、JSON: `algorithm` (`ed25519`)、`key_sha256`、`signature` (base64)。一覧ファイルのバイト列そのものに対する Ed25519 署名 (RFC 8032) です。
* **公開鍵**: 1 行、`vrsi-ed25519 <鍵 32 バイトの base64>`。
* **指紋**: 鍵 32 バイトの SHA-256 (16 進)。

検証ツールを使わない確認: パッケージファイルの `sha256sum` は一覧の `sha256` と一致します。署名は `cryptography` パッケージで確認できます。

```python
import base64, json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
key = Ed25519PublicKey.from_public_bytes(base64.b64decode(open("vrsi-release.pub").read().split()[1]))
sig = base64.b64decode(json.load(open("vrsi-0.1.0a1.manifest.json.sig"))["signature"])
key.verify(sig, open("vrsi-0.1.0a1.manifest.json", "rb").read())   # 正しくなければ InvalidSignature
```
