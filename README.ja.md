# vRSI — 可視化・検証可能な再帰的自己改善

**自己改善する AI ループのための、ローカルで依存ゼロ、改ざんを検知できる、可視化されたデータフロー。**

[English](README.md) · [简体中文](README.zh-CN.md) · **日本語** · [한국어](README.ko.md) · [Español](README.es.md) · [Deutsch](README.de.md) · [Français](README.fr.md)

[クイックスタート](docs/ja/quickstart.md) · [インストール](docs/ja/installation.md) · [データ形式](docs/ja/data-format.md) · [学習とツール呼び出し](docs/ja/adapters.md) ·
[アダプター SDK](docs/ja/adapter-sdk.md) ·
[コーディングアシスタント](docs/ja/coding-tools.md) ·
[テンプレート](docs/ja/templates.md) · [カーネル最適化](docs/ja/kernel-optimisation.md) ·
[中央ノード](docs/ja/center.md) ·
[デバッグ](docs/ja/debugging.md) · [セキュリティとゼロトラスト](docs/ja/security.md) · [GDPR](docs/ja/gdpr.md) ·
[テスト環境](docs/ja/test-environment.md) ·
[パッケージの検証](docs/ja/verify-package.md) · [エンジニアリング手引き](docs/ja/engineering.md) ·
[製品カード](docs/ja/spec-card.md) · [FAQ](docs/ja/faq.md)

> 状態: **0.1.0a7（アルファ）**。データ形式 `vrsi/0.1` はドラフトです。マイナーバージョンでは任意フィールドの追加だけを行います。

**目次:** [概要](#概要) · [vRSI にできること、できないこと](#vrsi-にできることできないこと) · [動作要件](#動作要件) ·
[インストール](#インストール) · [使い方](#使い方) · [コードの情報](#コードの情報) · [データセットの情報](#データセットの情報) ·
[方法](#方法) · [証拠レベル](#証拠レベル) · [CLI](#cli) · [開発](#開発) · [引用](#引用) · [ライセンスと貢献](#ライセンスと貢献)

## 概要

再帰的自己改善（RSI）ループは、候補（プロンプト、メモリ、スキル、設定、アダプターなど）を提案し、アイテムごとに評価し、
採用するか却下するかを決めます。vRSI はそのループを、追記専用でハッシュチェーンでつながったログとして記録し、
どのループもいずれ間違える 2 つの問いに答えます。

1. **実際に何が起きたのか。** すべての評価を項目ごとに保持するので、各判定をその裏付けとなる事実とともに表示できます。
   すべての分割のスコアを並べ、正解が増えた項目と減った項目の数、p 値を示します。vRSI はこれらの事実を忠実に記録して報告するだけで、
   モデルが改善したかどうかは判断しません。証拠レベル E0〜E4 は、明示的に表示される任意の解釈で、既定ではオフです。
2. **ループは自分自身をだますことなく、自分の履歴を再利用できるか。** オプトインの再利用モードは、プル型でスナップショットに
   固定されたクエリ（評価キャッシュ、不確実性を考慮した親の選択、直った／壊れたアイテム、回帰ガード）を、分割ごとの
   リーク規則のもとで提供します。ホールドアウトは、予算付きの合否ゲートを通じてのみ利用できます。

## vRSI にできること、できないこと

0.1.0a7 についての記述です。同じ表が[製品カード](docs/ja/spec-card.md)の 8 節にもあります。

**現在できること**

* 長さを問わず自己改善ループを検証可能なログとして記録します。系譜つきの候補、項目ごとの評価、決定、モデル呼び出し
  （トークン数のみ）、学習の実行、ツール呼び出し。形式はラウンド数も終点も定めません。
* API で呼び出すどのモデルとも使えます（OpenAI、Anthropic、ローカルサーバー、その他何でも）。vRSI 自身はモデルを
  呼び出さず、GPU もローカルモデルも API キーも不要です。呼び出しはループが行い、結果を渡します。
* ループを見せます。ローカルのダッシュボードとオフラインの HTML レポートで、すべての分割のスコア、評価をまたいだ
  同じ項目（最初は不正解、後で正解）、実行の状態機械を示し、すべての数値をログの行までたどれます。
* 項目の集合で評価され、その後ループがプロンプト、メモリー、スキル、設定、重みを変える場合、テキストモデルも
  視覚言語モデルも同じように記録します。
* 学習（フルファインチューニング、LoRA、QLoRA）を記録し、完了した学習ディレクトリ、ステップごとの数値ログ、
  lm-evaluation-harness の結果を取り込みます（[ガイド](docs/ja/adapters.md)）。
* 実行中の GEPA 探索をそのコールバック経由で記録し、autoresearch ループの実験ログを取り込みます
  （[ガイド](docs/ja/adapters.md) の 4 節と 5 節）。
* カーネル最適化を記録します: テンプレート `kernel-opt` で、カーネルの各バージョンのテスト形状ごとの正しさと遅延を残します
  （[ガイド](docs/ja/kernel-optimisation.md)）。vRSI はカーネルをコンパイル、実行、計時しません。
* ストアを検査し（`vrsi verify`）、エクスポートし（JSON Lines、CSV、SQLite、Parquet、Grafana）、別パッケージ
  `vrsi-center` で中央ノードにメトリクスだけを送ります。

**最も向いているもの**

評価が有界なループ、つまり固定の項目セットとスコアがあるループです。ダッシュボード、項目ビュー、比較は
「固定の項目セットで評価する」ことを前提に作られています。

**現在できないこと**

| | 状態 |
|---|---|
| ロボット、身体性のある視覚言語行動モデル、エッジデバイス | **予約済みのインターフェースのみで、実装はありません。** そうしたモデルは種別 `other` と独自の名前空間つき `x` フィールドで書き留められますが、アダプターはなく、行動の軌跡、センサーデータ、実機のエピソードは記録しません |
| オープンエンドなループ（固定の評価がなく、新規性やアーカイブで進むもの） | 過程は記録できますが、新規性、アーカイブの被覆、行動の多様性を示す**ビューはダッシュボードにありません** |
| OpenAI や Anthropic の SDK 呼び出し用の既製アダプター | ありません。呼び出しのたびに `rec.model_call(...)` を一行加えます |
| ダッシュボードでの非常に大きな実行 | ダッシュボードはストア全体をメモリに保持します（候補あたり約 35 KB、候補 100,000 件で約 3.5 GB）。記録と `vrsi verify` には影響しません |
| 判定、決定、制御 | 決して行いません。vRSI はモデルが改善したかを判定せず、ループに代わって採用も却下もせず、ダッシュボードに制御ボタンはありません。これは設計であり、変わりません |
| ホスト型サービス、テレメトリー | ありません。vRSI はホスト型サービスでも、エージェントフレームワークでも、最適化器でもありません |

vRSI は法的助言ではありません。データの管理者は引き続きあなたです。

## 原則

* **既定ではローカル専用。** テレメトリなし、更新チェックなし。ストアのダッシュボードは `127.0.0.1` / `::1` にのみバインドします。`vrsi-center uplink` を起動しない限りどこにも何も送信せず、起動しても指定した中央ノードに数値だけを送ります。
* **非侵入。** 観察モード（既定）はループに何もフィードバックしません。評価器ラッパーはあなたの評価器が返した値をそのまま
  返します。記録の失敗を致命的でないようにできます。
* **既定でデータ最小化。** 生のテキストは決して記録しません。アイテム ID は既定で HMAC による仮名です。任意のペイロードストアは
  主体ごとの鍵を持ち、暗号シュレッドで消去できます。GDPR 第 30 条の記録を生成できます。
* **検証可能。** RFC 8785 の正規形 JSON 行、セグメントをまたぐ SHA-256 チェーン、チェックポイント、JSON Schema、そして
  Python 実装と JavaScript 実装の両方がバイト単位で合格する適合性スイート。
* **移植性。** Python 標準ライブラリのみ。Python 3.8 から 3.15（CPython。PyPy も動くはずですが未テスト）、x86-64 と ARM64（Raspberry Pi、RK3588、
  Jetson）、Linux、macOS、Windows。任意の追加機能: `crypto`（暗号化）、`parquet`（Spark/Hive 向けエクスポート）。
* **必要なときにゼロトラスト。** 厳格モード（既定はオフなので、デバッグは簡単なまま）は、読み取りのたびに再検証し、
  ストアの外に置いた鍵で履歴をアンカーし、最小権限を強制し、失敗時には閉じます（フェイルクローズ）。

## 動作要件

| | |
|---|---|
| Python | CPython 3.8 から 3.15。PyPy でも動くはずですが、テストしていません |
| 必須の Python パッケージ | **なし**: コアは標準ライブラリだけを使います |
| 任意の Python パッケージ | 保存時の暗号化に `cryptography>=49`（Python 3.8 では `>=47`）、extra `crypto`。Parquet エクスポートに `pyarrow>=14.0.1`、extra `parquet`。PenguinHarness のスコアボードの読み取りに `pyyaml>=6.0.1`、extra `yaml`。中央ノードには別パッケージ `vrsi-center` |
| Node.js（任意） | 18 以降。npm パッケージ `@vrsi/vrsi`（2 つ目の独立した検証器）にだけ必要で、依存関係はありません |
| OS | Linux、macOS、Windows。x86-64 と ARM64 |
| ハードウェア | GPU、ネットワーク、モデル、API キーはいずれも不要。記録するプロセスには CPU 1 コアと約 25 MiB のメモリ。ディスクは 1.4 MB とストア自体（実測値: [製品カード](docs/ja/spec-card.md)） |
| 開発 | `pip install -e ".[dev]"` で pytest、pytest-cov、ruff、mypy、build、twine、bandit、pip-audit が入ります |

## インストール

```bash
pip install --pre vrsi                    # core: no dependencies (--pre because the version is an alpha)
uv pip install --prerelease=allow vrsi    # the same with uv
pip install --pre "vrsi[crypto]"          # + optional at-rest encryption (cryptography)
pip install --pre "vrsi[parquet]"         # + Parquet export (pyarrow)
pip install --pre "vrsi[yaml]"            # + reading YAML files such as a PenguinHarness scoreboard (PyYAML)
npm install @vrsi/vrsi                    # Node.js verifier + CLI front-end (forwards to Python)
```

5 分で始める：[docs/ja/quickstart.md](docs/ja/quickstart.md)。
詳細、オフラインインストール、エッジデバイスについては [docs/ja/installation.md](docs/ja/installation.md) を参照してください。

## 使い方

複数のプロセスが 1 つのストアに書き込む場合も含めた詳しい手順は [docs/ja/quickstart.md](docs/ja/quickstart.md) にあります。

### 1. GPU もモデルも API キーもなしで試す

```bash
vrsi demo ./demo-store          # a simulated RSI run (synthetic data, labelled simulated=true)
vrsi verify ./demo-store        # check chain, schema, sequence, checkpoints
vrsi serve ./demo-store         # local read-only dashboard; open the printed URL and log in (new: admin / admin)
vrsi report ./demo-store --out report.html   # self-contained offline HTML report
vrsi report ./demo-store --aggregate-only --out overview.html   # cross-run counts only, no hashes
# dashboard, report and command line speak en, zh-CN, ja, ko, es, de, fr: switch in the page, or set --lang / VRSI_LANG
```

ダッシュボード、レポート、コマンドラインの出力は en、zh-CN、ja、ko、es、de、fr に対応しています。ページ内で切り替えるか、
`--lang` または環境変数 `VRSI_LANG` で指定します。

### 2. ループに組み込む

```python
import vrsi

with vrsi.Recorder("./vrsi-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                 # ids are pseudonymised (HMAC) by default
    parent = rec.artifact(prompt_v1, kind="prompt")       # only the SHA-256 is stored, never the text
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)   # list[bool] -> bitset; ints -> counts; floats -> scores

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)
    rec.model_call("openai", "gpt-x", response=api_response)  # token usage only, never messages

    dev_facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # per split: n, scores, gained, lost, p, ci
    accept = dev_facts["effect"] > 0 and dev_facts["p"] < 0.05           # the loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

### 3. 既存の評価関数を、動作を変えずにラップする

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

### 4. 再利用モード（明示的に有効化、機能ごと）

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

### 5. 記録したデータを読み込む

ストアはプレーンな JSON Lines ファイル（`log/NNNNNN.jsonl`、1 行に 1 レコード）が入ったディレクトリで、どの JSON
リーダーでも読めます。検査付きで読む場合や、ほかのツールに渡す場合は次のようにします。

```bash
vrsi verify ./vrsi-store --json                        # integrity check first (exit code 1 on failure)
vrsi cat ./vrsi-store --type eval                      # the records of one type
vrsi export ./vrsi-store --format csv --out ./export   # also jsonl, sqlite, parquet, grafana; with SQL table definitions
vrsi metrics ./vrsi-store --out metrics.csv            # numbers only, one table
```

```python
import csv, glob                                       # any tool that reads CSV works the same way
for path in sorted(glob.glob("export/eval-*.csv")):    # one file per record type and range of sequence numbers
    with open(path, newline="", encoding="utf-8-sig") as f:
        evals = list(csv.DictReader(f))
```

各レコード型のフィールドは [docs/ja/data-format.md](docs/ja/data-format.md) と JSON Schema
[schema/vrsi-0.1.schema.json](schema/vrsi-0.1.schema.json) に定められています。

### 6. フレームワークがすでに書いたものを取り込む

完了した学習ディレクトリ、lm-evaluation-harness のサンプル、autoresearch のログ、PenguinHarness のスコアボード、
OpenEvolve のチェックポイント、ShinkaEvolve のデータベース、verl の検証ファイルは、[CLI](#cli) の表にある
`vrsi import-*` コマンドで読み込みます（[ガイド](docs/ja/adapters.md)）。

## 証拠レベル

証拠レベルは、記録された事実に対する **vRSI の解釈**であり、事実の一部ではありません。**既定ではオフ**で、そのときログ、
ダッシュボード、レポートには事実（判定結果、分割ごとのスコア、正解が増えた項目と減った項目の数、p 値）だけが含まれます。
有効にするには、`Recorder(..., interpret=True)`（各判定とともにレベルを保存）、ダッシュボードの「vRSI の解釈を表示」スイッチ、
`vrsi serve --interpretation` / `vrsi report --interpretation`、または `vrsi evidence` を使います。
レベルを表示する箇所には、必ず vRSI の解釈であることを明示します。

| レベル | 意味 |
|---|---|
| E0 | 候補に評価がある（点推定のみ） |
| E1 | ホールドアウト以外の分割で、対比較の改善が正。項目数が最も多い分割で判定するため、小さなミニバッチでの改善がより大きな集合で否定された場合は E0 のまま |
| E2 | dev での改善が有意: 正確符号検定（二値）または対応のある t 検定（連続値）で p < α、かつ信頼区間が 0 より上（候補のファミリーが宣言されている場合は補正後の p）。`exact` と宣言された指標では、改善が正であれば十分 |
| E3 | シードの異なる dev の反復が 2 回以上あり、それぞれ正で、統合した結果が有意 |
| E4 | 宣言したホールドアウト予算の範囲内で、ホールドアウトでも有意 |

各証拠結果には **次のレベルに届かない理由** が並ぶので、ダッシュボードは次に何を実行すればよいかを正確に示せます。

## CLI

| コマンド | 目的 |
|---|---|
| `vrsi init STORE [--encrypt]` | ストアを作成 |
| `vrsi verify STORE [--json]` | チェーン、正規形、スキーマ、連番、セグメント、チェックポイントを検証（失敗時は終了コード 1） |
| `vrsi cat STORE [--type T] [--since N] [--until N]` | レコードを出力 |
| `vrsi items STORE --metric M` | 同じアイテムを評価をまたいで見る：各評価に記録された結果をログの順に表示 |
| `vrsi compare STORE --cand H --base H --metric M` | 候補とベースの比較に関する記録済みの事実（すべての分割を並べて表示） |
| `vrsi evidence STORE --cand H --base H --metric M` | 同じ事実に vRSI の解釈（証拠レベル）を加えて表示 |
| `vrsi export STORE --format jsonl\|csv\|sqlite\|parquet\|grafana --out DIR [--incremental]` | MySQL、Postgres、Hive/Spark、Grafana 向けのファイル |
| `vrsi serve STORE` / `vrsi report STORE` | ローカルダッシュボード / オフライン HTML レポート |
| `vrsi import-adapter STORE DIR --run R [--quant-bits 4]` | PEFT アダプターのディレクトリ（LoRA、QLoRA）を取り込む: 設定、損失曲線、重みファイルのハッシュ |
| `vrsi import-train STORE DIR --run R [--base-model NAME]` | フルファインチューニングの出力ディレクトリを取り込む: 損失曲線、重みファイルのハッシュ |
| `vrsi import-scalars STORE FILE --run R [--step COLUMN] [--train ID]` | JSONL または CSV ファイルからステップごとの数値の学習ログを取り込む |
| `vrsi import-lm-eval STORE FILE --run R --artifact ID --split SPLIT` | lm-evaluation-harness のサンプルファイルから文書ごとの結果を取り込む |
| `vrsi import-autoresearch STORE FILE --run R [--descriptions]` | autoresearch ループの実験ログ（`results.tsv` または `.auto/log.jsonl`）を取り込む: 実験、測定値、保持か破棄か（[ガイド](docs/ja/adapters.md)） |
| `vrsi import-penguin STORE scoreboard.yaml --run R` | PenguinHarness のスコアボードの評価を取り込む: ケースごとの各実行のスコア、保存された平均は取り込まない。`vrsi[yaml]` が必要（[ガイド](docs/ja/adapters.md)） |
| `vrsi import-openevolve STORE CHECKPOINT --run R [--trace FILE]` | OpenEvolve のチェックポイントのプログラムを取り込む: コードのハッシュ、系譜、プログラムごとに 1 つのスコア。トレースでチェックポイントから失われたプログラムを補う（[ガイド](docs/ja/adapters.md)） |
| `vrsi import-shinka STORE programs.sqlite --run R` | ShinkaEvolve のデータベースのプログラムを取り込む: コードのハッシュ、系譜、プログラムごとのスコアと正しさ（[ガイド](docs/ja/adapters.md)） |
| `vrsi watch STORE openevolve\|shinka PATH --run R` | 実行中の OpenEvolve または ShinkaEvolve の探索のファイルを別プロセスから追いかけ、新しいものを記録する。探索は変更しない（[ガイド](docs/ja/adapters.md)） |
| `vrsi import-verl STORE DIR --run R` | verl 学習のサンプルごとの検証ファイル（`<step>.jsonl`）を取り込む: 学習ステップをまたいだ各サンプル（[ガイド](docs/ja/adapters.md)） |
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | 新しいアダプターを始める：アダプタークラスとその契約テスト（[ガイド](docs/ja/adapter-sdk.md)） |
| `vrsi adapter list` | インストール済みパッケージが登録したアダプターを一覧表示 |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | テンプレートの一覧、表示、コピー、インポート、エクスポート、使用：RSI ループの種類ごとに CSV ファイル 1 つ（[ガイド](docs/ja/templates.md)） |
| `vrsi skill list\|install\|plugin\|navigator` | どのコーディングアシスタントにも vRSI の使い方を伝える 1 つのファイル `navigator.md` を書き出す、またはコーディングアシスタント向けの vRSI スキル（ループの記録、アダプターの作成）を、Codex、Claude Code、WorkBuddy、opencode、VS Code、Trae、Antigravity、Gemini CLI が読む場所に置く、またはプラグインとして書き出す（[ガイド](docs/ja/coding-tools.md)） |
| `vrsi metrics STORE [--out FILE]` | ストアの指標を 1 つの CSV の表として出力：数値のみで、レコードの内容は含まない |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | 複数のサブノードのための中央ノード、サブノード側の送信プロセス、両者間のリンク用の鍵と証明書（[ガイド](docs/ja/center.md)） |
| `vrsi hook claude-code STORE --settings` | フック経由で Claude Code のツール呼び出しを記録（[ガイド](docs/ja/adapters.md)） |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | GDPR ツール |
| `vrsi zerotrust status\|harden [STORE]` | ゼロトラストの状態とハードニング |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | スキーマ、SQL DDL、環境チェック、シミュレーション実行 |
| `vrsi crash-report list` / `show` / `delete` | ローカルのクラッシュダンプを読む・削除する（既定ではオフ。`VRSI_CRASH_DUMP=1` でオン。何も送信しません） |

`vrsi` が動く場所ならどこでも `python -m vrsi ...` が使えます。グローバルフラグ: `--zero-trust`、`--require-encryption`、`--crash-dump`。

## コードの情報

vRSI は Python（標準ライブラリのみ）で書かれ、2 つ目の検証器が JavaScript で書かれています。ソースの構成:

| パス | 内容 |
|---|---|
| `src/vrsi/core/` | レコーダー（`recorder.py`）、追記専用でハッシュ連鎖したストア（`store.py`）、RFC 8785 の正規 JSON（`canonical.py`）、ハッシュ・仮名・UUIDv7 の id（`ids.py`）、アイテムのビットセット（`bitset.py`）、対応のある統計（`stats.py`）、分割ごとの記録された事実（`facts.py`）、スキーマ検査（`schema.py`）、GDPR ツール（`gdpr.py`）、任意のペイロードストア（`payload.py`） |
| `src/vrsi/cli/` | `vrsi` コマンドライン |
| `src/vrsi/dashboard/` | ローカルのダッシュボードサーバー、プロセス図とその状態機械、オフラインレポート。Web ファイルは `static/` |
| `src/vrsi/adapters/`、`src/vrsi/hooks/`、`src/vrsi/sdk/` | 学習ツールと RSI フレームワーク向けのインポーターとライブアダプター、Claude Code のフック、アダプター SDK とその契約テスト |
| `src/vrsi/exporters/`、`src/vrsi/metrics/` | JSON Lines、CSV、SQLite、Parquet、Grafana へのエクスポート。指標の表 |
| `src/vrsi/interpret/`、`src/vrsi/reuse/` | 任意の証拠レベルと、明示的に有効化する再利用モード。どちらもコアの外 |
| `src/vrsi/security/` | ログイン、ゼロトラストモード、任意の暗号化 |
| `src/vrsi/templates/`、`src/vrsi/icons/`、`src/vrsi/skill/`、`src/vrsi/locale/` | RSI ループの種類ごとのテンプレート（それぞれ 1 つの CSV ファイル）、アイコン、コーディングアシスタント向けのスキル、7 言語のメッセージ |
| `packages/vrsi-center/` | 別パッケージ: 中央ノード、指標のアップリンク、TLS 1.3 接続用の証明書 |
| `npm/` | Node.js パッケージ `@vrsi/vrsi`: リーダーと検証器、CLI フロントエンド |
| `schema/`、`conformance/` | 形式の JSON Schema。両方の実装が合格しなければならない適合性スイート |
| `examples/` | 実行できるループ: `live_selftrain`（CPU）、`live_llm`（ローカルのモデルサーバー）、`kernel_opt` |
| `tests/` | pytest スイート。`tests/adapters/data/` には実際のツールのファイルがテストデータとして入っています |
| `tools/` | 変更監査、堅牢性とフットプリントの監査、リリースのマニフェストと署名、パッケージ検査、論文 1.0 の再現 |
| `audit/` | 変更ごとにレビュー済みの変更記録 1 件と、監査対象の全ファイルのベースライン |

## データセットの情報

vRSI はソフトウェアであり、データセットではありません。学習データや評価データを同梱せず、収集もしません。扱うデータは、
あなた自身のループがローカルのストアに書く記録です。リポジトリには次のデータファイルがあります。

| データ | 場所 | 内容 |
|---|---|---|
| シミュレーション実行 | `vrsi demo STORE` が生成 | 合成した RSI 実行（264 レコード）。すべてのレコードに `simulated=true` の印。vRSI を試すためだけのもの |
| 適合性スイート | `conformance/` | 有効なストア 1 つ（2 セグメントに 31 レコード、最終のチェーンヘッドとレコード型は `valid/basic.expected.json`）、検証が失敗しなければならないストア 6 つ（フィールドの編集、行の削除、行の入れ替え、正規形でない行、末尾の破損、チェックポイントの切り詰め）、正規化とビットセットのテストベクター。`scripts/make_conformance.py` が生成 |
| 実際のツールのテストデータ | `tests/adapters/data/` | 実際のツール（transformers、lm-evaluation-harness、autoresearch、verl、OpenEvolve、ShinkaEvolve、PenguinHarness）が書いたファイル、またはその形式で手作りしたファイル。各ファイルの出所、バージョン、ライセンスはその [README](tests/adapters/data/README.md) にあります |

ストアがあなたの実行について保持するもの: 候補の SHA-256 ハッシュ（テキストは保持しない）、HMAC 仮名としてのアイテム id
（既定）、すべての評価のアイテムごとの結果、決定、モデル呼び出しのトークン数、学習の数値、ツール呼び出しのメタデータ。
生のテキストはログに書きません。ホスト名、ユーザー名、ディレクトリは、ログの外にある消去可能なローカルのコンテキスト
ファイルに入ります。形式: [docs/ja/data-format.md](docs/ja/data-format.md)、データ保護: [docs/ja/gdpr.md](docs/ja/gdpr.md)。

vRSI の論文で報告したテストの結果は、別途 Zenodo に保管しています:
[doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217)。

## 方法

vRSI は記録して報告します。判断はしません。データに起こることを順に示します。

1. **記録。** ループが `Recorder` を呼びます（またはアダプターが呼びます）。候補は内容の SHA-256 として、親と、
   それを作った操作とともに保存します。評価は宣言されたアイテム索引に合わせてアイテムごとに保存します。真偽値は
   ビットセット、整数はカウント、浮動小数点数はスコアです。アイテム id は、ストアの `keys/` ディレクトリにある鍵で
   HMAC 仮名に置き換えます。
2. **符号化。** 各レコードは正規 JSON（RFC 8785、数値は RFC 7493 のとおり）の 1 行で、UUIDv7 の id、シーケンス番号、
   直前の行の SHA-256 である `prev` を持ちます。行はセグメントファイルに追記され、各セグメントはチェックポイント
   レコードで閉じられます。書き込みはストアごとに 1 つの書き手にロックされます。
3. **検証。** `vrsi verify` はすべての行を読み、順に検査します: 有効な JSON、正規のバイト列、`prev` が直前の行の
   ハッシュと等しいこと、シーケンス番号、スキーマ、セグメント構造、チェックポイント。編集、削除、挿入、並べ替えの
   あった行や末尾の破損はすべて報告されます。Python と JavaScript の検証器は別々に書かれ、どちらも適合性スイートに
   バイト単位で合格します。
4. **事実。** 同じアイテム上の候補とそのベースについて、vRSI は結果をアイテムごとに対にし、分割ごとに報告します:
   アイテム数、両方のスコア、新たに正解・不正解になったアイテム、平均差とその 95 % 区間、片側 p 値（二値の指標には
   不一致の対に対する正確な符号検定（McNemar）、連続値の指標には対応のある t 検定）。ループが候補のファミリーを
   宣言した場合は、Benjamini-Hochberg で補正した p も示します。統計量は併合できる形（カウントと和）で保存するので、
   複数の実行の結果を組み合わせられます。
5. **表示とエクスポート。** ダッシュボード、オフラインレポート、`vrsi items`、エクスポートはログだけから計算し、
   どの数値もその元になったログの行へたどれます。証拠レベルはこれらの事実の任意の読み方で、vRSI の解釈と明記されます。

ループ自身の決定規則はループの中にとどまります。vRSI はループが下した決定を記録し、自分で決定することはありません。

## vRSI のエンジニアリング

vRSI は他者が検証できなければならない記録を残すので、vRSI 自身のエンジニアリングも検証できるようにしています。
[エンジニアリング・ハンドブック](docs/ja/engineering.md)の各要求には、それを強制するテストまたはツールが書かれており、
要求が確認手段を失うとテストが失敗します。

* **すべての変更を監査します。** テスト、lint、厳格な型チェック、セキュリティスキャンが通ったときだけ変更を記録でき、
  その後は作成者以外の人がレビューします。CI と pre-push フックは、どの変更記録にも説明されていないファイルを拒否します
  （[`audit/`](audit/)、`tools/change_audit/`）。
* **すべての変更は製品カードとリリースノートを更新します。** 更新しない場合は、記録にその理由を書きます
  （[spec-card.md](docs/ja/spec-card.md)、[CHANGELOG.md](CHANGELOG.md)）。
* **出力の規則は一つ。** コマンドは結果を標準出力に、エラーを標準エラーに出します。それ以外はすべて Python の `logging`
  を通り、形式は一つ（テキストまたは JSON）です。lint の規則が紛れ込んだ `print` 呼び出しを止めます。
* **形式がずれることはありません。** CI は JSON Schema と、正しいログと改ざんされたログからなる適合性スイートを作り直し、
  少しでも違えば失敗します。
* **利用者がインストールするとおりにテストします。** テストはビルドした wheel に対して、Linux（x86-64 と ARM64）、macOS、
  Windows の Python 3.8 から 3.14、Alpine（musl）で実行し、JavaScript のテストは Node 18 から 22 で実行します。
* **コアは小さく、ローカルのままです。** コアにはサードパーティの依存も、他のマシンに接続するコードもありません。
  どのパッケージが何を import してよいかは構成テストが強制します。
* **検証できるリリース。** 各リリースには署名済みマニフェストが付きます。標準ライブラリだけで動くスクリプトが、
  パッケージが完全で、変更されておらず、保守者からのものであることを確認します
  （[verify-package.md](docs/ja/verify-package.md)）。
* **コーディングアシスタントに対応。** よく使われるコーディングツール向けのスキルが、vRSI の使い方とアダプターの書き方を
  伝えます（[coding-tools.md](docs/ja/coding-tools.md)）。

## 開発

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

[CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md)、[docs/ja/test-environment.md](docs/ja/test-environment.md) を参照してください。

## 引用

研究で vRSI を使う場合は、ソフトウェアのアーカイブを引用してください。引用用のメタデータは [CITATION.cff](CITATION.cff)
にあります（GitHub では「Cite this repository」に表示されます）。

```bibtex
@software{vrsi,
  author    = {{vRSI contributors}},
  title     = {{vRSI: Visible and Verifiable Recursive Self-Improvement}},
  version   = {0.1.0a4},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25225469},
  url       = {https://github.com/gausstang/vRSI}
}
```

ソフトウェアとともに報告したテスト結果: [doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217)。

## ライセンスと貢献

vRSI は Apache License 2.0 のもとで提供されます。[LICENSE](LICENSE) と [NOTICE](NOTICE) を参照してください。

貢献を歓迎します。[CONTRIBUTING.md](CONTRIBUTING.md) に、開発環境の準備、変更が合格すべき検査（テスト、ruff、mypy、
bandit）、すべての変更に必要な変更記録（[docs/ja/engineering.md](docs/ja/engineering.md)）を説明しています。バグの報告や
機能の要望は [Issue トラッカー](https://github.com/gausstang/vRSI/issues) へ、セキュリティの問題は [SECURITY.md](SECURITY.md)
に書かれた方法で非公開で報告してください。
