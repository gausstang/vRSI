# テスト環境の要件

[English](../test-environment.md) · [简体中文](../zh-CN/test-environment.md) · **日本語** · [한국어](../ko/test-environment.md) · [Español](../es/test-environment.md) · [Deutsch](../de/test-environment.md) · [Français](../fr/test-environment.md)

vRSI のコアは依存関係のない純粋な Python なので、テスト環境は小さくて済みます。どのテストにも **GPU、モデル、API キー、
ネットワークアクセスは不要です**。デモとテストはシミュレーションのデータを使います。

## 1. コントリビューターの最小構成

| 構成要素 | 要件 |
|---|---|
| Python | 3.8 – 3.14 のいずれか（3.12 を推奨） |
| pip パッケージ | `pip install -e ".[dev]"` → pytest、pytest-cov、ruff、mypy（+ スキーマのテスト用に任意で `jsonschema`、`tests/adapters/test_gepa_live.py` の実際の GEPA 探索用に任意で `gepa`。Python 3.10 以降が必要） |
| Node.js | npm パッケージのテスト（`cd npm && npm test`）に 18、20、または 22。npm の依存関係なし |
| ディスク / RAM | ディスク 200 MB 未満、RAM 512 MB 未満 |
| 時間 | Python のスイートは約 1 分、npm のスイートは数秒 |
| OS | Linux、macOS、または Windows |

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check src tests scripts
mypy src
(cd npm && npm test)
```

## 2. リリース時の完全なマトリクス

リリースは下のすべてのセルでテストされます。CI（`.github/workflows/ci.yml`）が GitHub ホストの部分を実行し、残りは
`scripts/test-matrix.sh` で手動実行します（インタープリターの取得に `uv` を使います）。

### Python のバージョン × extra

| Python | コア | `[crypto]` | `[parquet]` | 0.1.0 の状態 |
|---|---|---|---|---|
| 3.8 | ✔ | ✔ | –（pyarrow の wheel は古いバージョンまで。必須ではない） | 合格 |
| 3.9 | ✔ | ✔ | 任意 | 合格（コア、crypto） |
| 3.10 | ✔ | ✔ | ✔ | 合格（コア、crypto） |
| 3.11 | ✔ | ✔ | ✔ | 合格（コア、crypto） |
| 3.12 | ✔ | ✔ | ✔ | 合格（コア、crypto） |
| 3.13 | ✔ | ✔ | ✔ | 合格（コア、crypto） |
| 3.14 | ✔ | ✔ | ✔ | 合格（コア、crypto） |
| 3.15（プレリリース） | ✔ | 失敗を許容 | 失敗を許容 | コアは合格。`cryptography` のバインディングがまだ動かず、crypto のテストはスキップ |
| PyPy 3.10 / 3.11 | ✔ | ✔ | – | **未テスト** |

Parquet のテスト（`tests/exporters/test_export.py::test_parquet*`）は、`pyarrow` がないと自動的にスキップされます。リリースごとに、
少なくとも 1 つの Python ≥ 3.11 で実行してください。

### OS × CPU

| プラットフォーム | ランナー / デバイス | 実行するもの |
|---|---|---|
| Linux x86-64（glibc） | `ubuntu-latest` | 完全なマトリクス |
| Linux ARM64 | `ubuntu-24.04-arm` | 3.8、3.12、3.14（crypto 付き） |
| macOS ARM64 | `macos-latest` | 3.10、3.14 |
| Windows x86-64 | `windows-latest` | 3.8、3.12、3.14（`msvcrt` のロックを試す。POSIX の権限はなし） |
| Linux musl | `python:3.12-alpine` コンテナー | コア + crypto |
| エッジ（手動、リリース前） | NVIDIA Jetson AGX Thor（JetPack 7）または GB10/DGX Spark。RK3588 ボード 1 台（Debian 12） | `pytest -q`、`vrsi demo`、`vrsi verify`、`ssh -L` 経由でアクセスする `vrsi serve` |

### Node.js

| Node | 内容 |
|---|---|
| 18、20、22 | Linux で `npm test`（適合性スイート、JCS ベクトル、検証器）。22 は Windows でも |

## 3. スイートが網羅する範囲

* **単体テストとプロパティテスト**（`tests/`）: 正規形 JSON（RFC 8785 のベクトル）、UUIDv7 の単調性、ビットセット、
  マージ可能な統計、正確検定、e 過程、ストアの書き込み / 途中で切れた末尾の修復 / ローテーション / ロック、暗号化（両方の
  AEAD、両方の KDF、シュレッド）、スキーマ、レコーダー API、証拠レベル E0–E4、再利用のリーク規則とフェイルオープンの挙動、
  エクスポートと DDL、GDPR ツール、ダッシュボード（ログイン、Host の検査、CSP、ロックアウト）、CLI の終了コード、ゼロトラストのポリシー。
* **適合性スイート**（`conformance/`）: 決定的な有効ストア 1 つと、期待される判定付きの改ざんされたストア 6 つ、加えて
  正規化とビットセットのベクトル。Python 実装と JavaScript 実装の両方が同一の結果を出さなければなりません。
  `python scripts/make_conformance.py` で再生成し、差分が空でなければなりません。
* **インストール済みパッケージモード**: `VRSI_TEST_INSTALLED=1 pytest` は、`src/` ではなくビルドした wheel に対して
  テストを実行します（`scripts/test-matrix.sh` が使用）。これによりパッケージングの誤りを検出できます。

## 4. ビルドとパッケージングの確認（リリース前）

```bash
python -m build                       # sdist + wheel
python -m twine check dist/*
python -m pip install dist/vrsi-*.whl && vrsi doctor
(cd npm && npm pack --dry-run)        # check the file list: no tests, no keys, no stores
```

## 5. 研究実験用のハードウェア（テスト用ではない）

テストスイートはこれらを一切必要としません。vRSI の上に構築する研究実験のために、プロジェクトは GB10 マシン 1 台
（ユニファイドメモリ 128 GB）と、RTX 5070 Ti 16 GB を搭載したデスクトップ 1 台を使っています。ライブラリの利用者には
どちらも不要です。vRSI は CPU のみのノート PC でも ARM ボードでも動きます。
