# vRSI のインストール

[English](../installation.md) · [简体中文](../zh-CN/installation.md) · **日本語** · [한국어](../ko/installation.md) · [Español](../es/installation.md) · [Deutsch](../de/installation.md) · [Français](../fr/installation.md)

vRSI には **必須の依存関係がありません**。コアは Python 標準ライブラリだけで動くので、ノート PC でも、CI ランナーでも、
ネットワークから隔離されたサーバーでも、ARM のエッジボードでも、同じ方法でインストールできます。

## 1. 要件

| | 最小 | 備考 |
|---|---|---|
| Python | **3.8** | 3.8 から 3.14 でテスト済み。3.15（プレリリース）はコアをテスト済み。下の「なぜ 3.8 か」を参照。 |
| `sqlite3` モジュール | 任意 | `vrsi export --format sqlite` にのみ必要。最小構成の Python では省かれていることがあります。 |
| OS | Linux、macOS、Windows | ファイルロックは `fcntl`（POSIX）または `msvcrt`（Windows）を使います。 |
| CPU | 任意 | 純粋な Python で、コンパイル済みコードはありません。x86-64 と ARM64（aarch64）でテスト済み。32 ビット ARM、RISC-V、PyPy は**未テスト**です（[製品カード](spec-card.md)を参照）。 |
| Node.js | 18 | 任意の npm パッケージにのみ必要。 |

任意の追加機能:

| extra | インストールされるもの | 得られる機能 | プラットフォームの注意 |
|---|---|---|---|
| `vrsi[crypto]` | `cryptography>=49` (Python 3.8 では `>=47`) | 保存時の暗号化（AES-256-GCM / ChaCha20-Poly1305、Argon2id または scrypt） | Linux（glibc と musl）、macOS、Windows の x86-64 と aarch64 向け wheel あり |
| `vrsi[parquet]` | `pyarrow>=14.0.1` | Spark/Hive/Trino 向けの Hive パーティション付き Parquet エクスポート | 最近の pyarrow は Python ≥ 3.10 が必要（pyarrow 26 は ≥ 3.11）。aarch64 向け wheel あり |
| `vrsi[yaml]` | `pyyaml>=6.0.1` | PenguinHarness の `scoreboard.yaml` の読み取り（`vrsi import-penguin`） | wheel がない環境では純 Python 版にフォールバック |
| `vrsi[all]` | 3 つすべて | | |

中央ノードと、サブノードがメトリクスを送るためのコマンドは、別のパッケージ `vrsi-center` です
（`python -m pip install vrsi-center`、[中央ノード](center.md)）。これがなければ、`vrsi` には他のマシンに接続するコードはありません。

### なぜ 3.8 で、「すべての Python 3」ではないのか

Python 3.0 から 3.7 はサポートが終了しており（3.7 は 2023 年 6 月）、現在の `pip`、`setuptools`、`hatchling`、PyPI への
アップロード用ツールはそれらの上では動かず、GitHub がホストする CI でも提供されていません。3.0 対応をうたうパッケージは、
そこではビルドも、最新の pip でのインストールも、テストもできないので、その主張は偽りになります。3.8 は、インストールから
テストまで一通り確認できる最も古いバージョンであり、それを保つためにコードは新しい構文機能をすべて避けています。
`requires-python = ">=3.8"` により、古いインタープリター上の pip は、インポート時に失敗するのではなく、きちんと拒否します。

## 2. PyPI から（公開後）

> vRSI はアルファ版として PyPI と npm に公開されています。pip は指定したときだけプレリリースをインストールします。
> 下のコマンドに `--pre` を付けるか、バージョンを指定してください（`vrsi==0.1.0a6`）。

```bash
python -m pip install vrsi              # core
python -m pip install "vrsi[crypto]"    # + encryption
python -m pip install "vrsi[parquet]"   # + Parquet
python -m pip install "vrsi[yaml]"      # + reading YAML files
vrsi doctor                             # check the environment
```

CLI を分離してインストールする場合:

```bash
pipx install vrsi
uv tool install vrsi
```

uv または Poetry で管理しているプロジェクトでは: `uv add vrsi` / `poetry add vrsi`。
Conda: conda-forge パッケージはまだありません。conda 環境の中では `python -m pip install vrsi` を使ってください
（コンパイル済みコードがないので安全です）。

## 3. Git リポジトリから

リポジトリは公開されているので、GitHub のアカウントや認証情報は必要ありません。

```bash
python -m pip install "git+https://github.com/gausstang/vRSI.git"
python -m pip install "vrsi[crypto] @ git+https://github.com/gausstang/vRSI.git@main"
```

開発用の編集可能インストール:

```bash
git clone git@github.com:gausstang/vRSI.git && cd vRSI
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m pytest
```

## 4. オフライン / 隔離環境でのインストール

ネットワークにつながったマシンで一度ビルドし、ファイルをコピーして、インデックスなしでインストールします。

```bash
# connected machine
python -m pip install build
python -m build                      # -> dist/vrsi-0.1.0a6-py3-none-any.whl and dist/vrsi-0.1.0a6.tar.gz
# optional extras for the TARGET platform, e.g. an aarch64 board with Python 3.12:
python -m pip download "cryptography>=49" -d wheelhouse \
    --only-binary=:all: --platform manylinux_2_28_aarch64 --python-version 3.12
# target machine
python -m pip install --no-index --find-links ./dist --find-links ./wheelhouse "vrsi[crypto]"
```

コアの wheel は `py3-none-any` です。すべての OS、CPU、Python ≥ 3.8 に対して 1 つのファイルで済みます。

## 5. ARM エッジデバイス

コアは Python 以外に何も必要とせず、コンパイル済みコードもありません。ARM64 Linux はホストされたテスト実行で確認していますが、下の表のボード自体は**テストしていません**（[製品カード](spec-card.md)を参照）。対象としているボードについての注意:

| デバイス | 一般的な OS | Python | 備考 |
|---|---|---|---|
| NVIDIA Jetson AGX Thor | JetPack 7（Ubuntu 24.04、aarch64） | 3.12 | コア、crypto、parquet の wheel がすべて利用可能 |
| NVIDIA Jetson Orin | JetPack 6（Ubuntu 22.04） | 3.10 | 同上 |
| NVIDIA DGX Spark / GB10 | DGX OS（Ubuntu 24.04、aarch64） | 3.12 | 同上 |
| Rockchip RK3588 ボード | ベンダー提供の Debian 12 / Ubuntu 22.04、aarch64 | 3.11 / 3.10 | 同上。32 ビットのユーザーランドではコアのみを使用 |
| Raspberry Pi 4/5 | Raspberry Pi OS 64 ビット（Debian 12） | 3.11 | 同上 |
| Alpine / musl イメージ | | | `cryptography` と `pyarrow` は musllinux 向け wheel を提供 |

エッジで使う際の推奨:

* ストアはネットワーク共有ではなく、ローカルのフラッシュに書き込みます。既定の `fsync="segment"` は、レコードごとに OS へ
  フラッシュし、ローテーション時とクローズ時に fsync します。突然電源が落ちるボードでは `Recorder(..., fsync="always")` を
  使ってください。途中で切れた最終行は、次に開いたときに修復され、記録されます（`seg.torn`）。
* 非常に遅いストレージでは `Recorder(..., background=True)` を使うと、記録がループを止めることがなくなります。止まるより
  レコードを失うほうがよい場合は `on_full="drop"` を使います（破棄した数は数えられます）。
* ダッシュボードはデバイス上で動かし、SSH トンネル（`ssh -L 8765:127.0.0.1:8765 board`）経由でアクセスします。公開
  インターフェースにバインドしてはいけません（そもそも vRSI はそれを拒否します）。
* `vrsi export --incremental` を使い、ファイルは自分のツールでコピーしてください。`vrsi-center uplink` を起動したときに送る指標の表（[中央ノード](center.md)）を除き、vRSI がネットワーク越しにデータを送ることはありません。

## 6. Node.js / npm パッケージ

npm パッケージ `@vrsi/vrsi` は、依存関係のない小さな JavaScript の補助パッケージです。**Python をインストールすることはなく**、
**インストールスクリプトもありません**。

```bash
npm install @vrsi/vrsi            # library: JCS, store reader, chain verifier, bitsets
npm install -g @vrsi/vrsi         # CLI
```

* `vrsi verify|cat|info` は Node 上でネイティブに動きます（暗号化されていないストア。暗号化ストアは暗号文のレベルで検証されます）。
* それ以外のコマンドはすべて `python -m vrsi` に転送されます。`PATH` 上の `python3`/`python` が vRSI を入れたものでない場合は、
  `VRSI_PYTHON=/path/to/python` を設定してください。
* Node.js 18 以降が必要です。両方のパッケージは同じファイルを読み、同じ適合性スイートに合格します。

## 7. インストールの確認

```bash
vrsi --version
vrsi doctor             # Python, platform, optional modules, Argon2id support
vrsi demo /tmp/vrsi-demo && vrsi verify /tmp/vrsi-demo
python -c "import vrsi; print(vrsi.__version__)"
```

パッケージは入っているのにコンパイル済みバインディングが読み込めない場合（プレリリース版の Python で見られます）、
`vrsi doctor` は `cryptography: BROKEN` と報告します。その場合、暗号化は無効になり、それ以外はすべて動き続けます。

## 8. アンインストール

```bash
python -m pip uninstall vrsi
```

ストアはただのディレクトリです。削除は自分で行ってください。ゼロトラストのアンカー鍵はストアの外、
`~/.config/vrsi/anchor.key`（または `VRSI_ANCHOR_KEY`）にあることを忘れないでください。
