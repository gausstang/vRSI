# vRSI — 可視化・検証可能な再帰的自己改善

**自己改善する AI ループのための、ローカルで依存ゼロ、改ざんを検知できる、可視化されたデータフロー。**

[English](README.md) · [简体中文](README.zh-CN.md) · **日本語** · [한국어](README.ko.md) · [Español](README.es.md) · [Deutsch](README.de.md) · [Français](README.fr.md)

[インストール](docs/ja/installation.md) · [データ形式](docs/ja/data-format.md) · [学習とツール呼び出し](docs/ja/adapters.md) ·
[アダプター SDK](docs/ja/adapter-sdk.md) ·
[コーディングアシスタント](docs/ja/coding-tools.md) ·
[テンプレート](docs/ja/templates.md) ·
[中央ノード](docs/ja/center.md) ·
[デバッグ](docs/ja/debugging.md) · [セキュリティとゼロトラスト](docs/ja/security.md) · [GDPR](docs/ja/gdpr.md) ·
[テスト環境](docs/ja/test-environment.md) ·
[パッケージの検証](docs/ja/verify-package.md) · [エンジニアリング手引き](docs/ja/engineering.md) ·
[製品カード](docs/ja/spec-card.md)

> 状態: **0.1.0a2（アルファ）**。データ形式 `vrsi/0.1` はドラフトです。マイナーバージョンでは任意フィールドの追加だけを行います。

再帰的自己改善（RSI）ループは、候補（プロンプト、メモリ、スキル、設定、アダプターなど）を提案し、アイテムごとに評価し、
採用するか却下するかを決めます。vRSI はそのループを、追記専用でハッシュチェーンでつながったログとして記録し、
どのループもいずれ間違える 2 つの問いに答えます。

1. **実際に何が起きたのか。** すべての評価を項目ごとに保持するので、各判定をその裏付けとなる事実とともに表示できます。
   すべての分割のスコアを並べ、正解が増えた項目と減った項目の数、p 値を示します。vRSI はこれらの事実を忠実に記録して報告するだけで、
   モデルが改善したかどうかは判断しません。証拠レベル E0〜E4 は、明示的に表示される任意の解釈で、既定ではオフです。
2. **ループは自分自身をだますことなく、自分の履歴を再利用できるか。** オプトインの再利用モードは、プル型でスナップショットに
   固定されたクエリ（評価キャッシュ、不確実性を考慮した親の選択、直った／壊れたアイテム、回帰ガード）を、分割ごとの
   リーク規則のもとで提供します。ホールドアウトは、予算付きの合否ゲートを通じてのみ利用できます。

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

## インストール

```bash
pip install vrsi                  # core: no dependencies
pip install "vrsi[crypto]"        # + optional at-rest encryption (cryptography)
pip install "vrsi[parquet]"       # + Parquet export (pyarrow)
pipx install vrsi                 # or: uv tool install vrsi   (CLI only, isolated)
npm install -g @vrsi/vrsi               # Node.js verifier + CLI front-end (forwards to Python)
```

まだ公開されていない場合は、リポジトリからインストールします: `pip install "git+https://github.com/gausstang/vRSI.git"`。
詳細、オフラインインストール、エッジデバイスについては [docs/ja/installation.md](docs/ja/installation.md) を参照してください。

## GPU もモデルも API キーもなしで試す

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

## ループに組み込む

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

既存の評価器を、挙動を変えずにラップします。

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

再利用モード（機能ごとにオプトイン）:

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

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
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | 新しいアダプターを始める：アダプタークラスとその契約テスト（[ガイド](docs/ja/adapter-sdk.md)） |
| `vrsi adapter list` | インストール済みパッケージが登録したアダプターを一覧表示 |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | テンプレートの一覧、表示、コピー、インポート、エクスポート、使用：RSI ループの種類ごとに CSV ファイル 1 つ（[ガイド](docs/ja/templates.md)） |
| `vrsi skill list\|install\|plugin` | コーディングアシスタント向けの vRSI スキル（ループの記録、アダプターの作成）を、Codex、Claude Code、WorkBuddy、opencode、VS Code、Trae、Antigravity、Gemini CLI が読む場所に置く、またはプラグインとして書き出す（[ガイド](docs/ja/coding-tools.md)） |
| `vrsi metrics STORE [--out FILE]` | ストアの指標を 1 つの CSV の表として出力：数値のみで、レコードの内容は含まない |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | 複数のサブノードのための中央ノード、サブノード側の送信プロセス、両者間のリンク用の鍵と証明書（[ガイド](docs/ja/center.md)） |
| `vrsi hook claude-code STORE --settings` | フック経由で Claude Code のツール呼び出しを記録（[ガイド](docs/ja/adapters.md)） |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | GDPR ツール |
| `vrsi zerotrust status\|harden [STORE]` | ゼロトラストの状態とハードニング |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | スキーマ、SQL DDL、環境チェック、シミュレーション実行 |

`vrsi` が動く場所ならどこでも `python -m vrsi ...` が使えます。グローバルフラグ: `--zero-trust`、`--require-encryption`。

## vRSI ではないもの

ホスト型サービスでも、エージェントフレームワークでも、最適化器でも、審判でもありません。あなたのループに代わって決定することは
ありません。記録し、検証し、問いに答えるだけです。法的助言でもありません。データの管理者はあなた自身です。

## 開発

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

[CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md)、[docs/ja/test-environment.md](docs/ja/test-environment.md) を参照してください。

## ライセンス

Apache License 2.0。[LICENSE](LICENSE) と [NOTICE](NOTICE) を参照してください。研究で vRSI を使う場合は [CITATION.cff](CITATION.cff) を参照してください。
