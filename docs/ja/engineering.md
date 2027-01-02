# エンジニアリング手引き

[English](../engineering.md) · [简体中文](../zh-CN/engineering.md) · **日本語** · [한국어](../ko/engineering.md) · [Español](../es/engineering.md) · [Deutsch](../de/engineering.md) · [Français](../fr/engineering.md)

vRSI はトップダウンで開発します。下の各階層は上の階層があるから存在し、上の階層に照らして確認されます。上のどの階層が求めているのかを言えない変更は行いません。

## 1. 階層

| # | 階層 | 何を定めるか | どこに書くか | 誰が決めるか |
|---|---|---|---|---|
| 1 | 使命 | 安全な RSI 監視と汎用 RSI データフローのコミュニティ。vRSI はありのままに記録して表示し、判定せず、ループに参加しない | [README](../../README.ja.md) | プロジェクト責任者 |
| 2 | 要求 | 常に成り立つべきこと (第 2 節) | このファイル | プロジェクト責任者 |
| 3 | アーキテクチャ | パッケージと、どれがどれをインポートできるか。データ形式 | [CONTRIBUTING](../../CONTRIBUTING.md)、[data-format.md](data-format.md) | 保守者。形式は責任者 |
| 4 | 変更 | 理由、対象ファイル、ユーザーに見える効果 | `audit/changes/` の変更記録、`CHANGELOG.md` | 作成者 |
| 5 | コードとテスト | 実装と、それが動くことの証明 | `src/`、`tests/` | 作成者 |
| 6 | 検証 | 品質ゲート (第 4 節) | 変更記録の中の結果 | ツール |
| 7 | レビュー | 二人目が変更を受け入れる | 変更記録の中のレビュー | レビュー担当者 |
| 8 | リリース | どのパッケージファイルがリリースか | 署名付きの一覧 ([releasing.md](releasing.md)) | プロジェクト責任者 |
| 9 | 顧客 | 受け取ったパッケージがリリースされたパッケージである | [verify-package.md](verify-package.md) | 顧客 |

## 2. 要求

| 番号 | 要求 | 確認するもの |
|---|---|---|
| R1 | コンプライアンス優先 (GDPR): 既定で生の内容を記録しない。個人データはローカルに留まり、消去できる | `tests/dashboard/test_gdpr_dashboard_cli.py`、`docs/gdpr.md` |
| R2 | ありのままで改ざんが分かる記録: ログへのどんな変更も検出される | `tests/core/test_store.py`、`tests/core/test_conformance.py` |
| R3 | テレメトリなし。ネットワークはユーザーが起動したときだけ使い、TLS 1.3 と固定した証明書を使う | `tests/test_layout.py`、`packages/vrsi-center/tests/test_center.py` |
| R4 | 両方のダッシュボードにログインが必要。パスワードはソルト付き scrypt ハッシュで保存する | `tests/security/test_accounts.py` |
| R5 | コアに第三者の依存がなく、ARM を含め Python 3.8 以降で動く | `pyproject.toml`、`scripts/test-matrix.sh` |
| R6 | データ形式は厳格でバージョン付き: 未知の型は拒否される | `tests/core/test_schema.py`、`docs/data-format.md` |
| R7 | 表示されるすべての数値は生の記録までたどれる | `tests/core/test_trace.py` |
| R8 | ソースは責務ごとに配置する。パッケージは規則が許すものだけをインポートする | `tests/test_layout.py` |
| R9 | 画面、コマンドライン、文書は 7 言語 | `tests/test_i18n.py` |
| R10 | 死んだコード、無効なコード、説明できないコードがない | `pyproject.toml` (lint 規則)、第 3 節のレビュー項目 |
| R11 | すべての変更を記録し、検査し、レビューする | `tools/change_audit/change_audit.py`、`tests/tools/test_change_audit.py` |
| R12 | 顧客はパッケージが完全で、変更されておらず、保守者からのものであることを確認できる | `tools/verify/vrsi_verify.py`、`tests/tools/test_verify_package.py` |
| R13 | プロジェクト責任者の決定なしに何も公開しない | `docs/releasing.md`、`.github/workflows/release.yml` |
| R14 | すべての変更は製品仕様カードとリリースノートを更新する。更新しない場合は変更記録にその理由を書く | `tools/change_audit/change_audit.py`、`docs/spec-card.md` |
| R15 | 出力の規則を一つに：コマンドは結果を標準出力に、エラーを標準エラーに出す。それ以外の出力はすべて `logging.getLogger(__name__)` を通し、形式は一つ（`docs/debugging.md` の「ログ」） | ruff の規則 `T20`、`TID251`、`LOG`、`G`（`pyproject.toml`）、`tests/test_logging.py` |

新しい要求には次の番号と確認手段を付けます。確認がまだ弱い要求は第 7 節に載せます。

## 3. 変更の一生

1. **理由。** 上の要求、指摘 (たとえば監査報告の番号)、またはプロジェクト責任者の決定。変更記録に書きます。
2. **論理的に一つの変更。** レビュー担当者が全部読める大きさにします。
3. **変更と一緒にテスト。** 修正には、それがないと失敗するテストを付けます。
4. **文書**: ユーザーに見える変更は、7 言語の文書と `CHANGELOG.md` を更新します。
5. **記録。** `python tools/change_audit/change_audit.py record --id 20261208-short-name --title ... --reason ... --author ...`
   が品質ゲートを実行して記録を書きます。ゲートが一つでも失敗すると何も記録されません。
6. **レビュー**: 作成者以外の人が、高リスクと印の付いたファイルから読み、その後
   `python tools/change_audit/change_audit.py review ID --reviewer NAME --notes ...` を実行します。
7. `change_audit.py check` が通ったときだけ**引き渡し**、`check --release` が通ったときだけ**リリース**します。

レビュー担当者が確認すること:

* 理由が成り立ち、変更が理由の求める範囲を超えていない
* 追加された各行がどこかの場合に実行され、その目的がコードかコメントから分かる
* 新しい依存がない、新しいネットワーク利用がない、記録に生の内容がない、ログに個人データがない
* エラーは起きた場所で扱い、何をすればよいかをメッセージで伝える
* テストは振る舞いを確認している (コードが間違っていれば失敗する)
* 文書がコードの動作どおりである

## 4. 品質ゲート

| ゲート | コマンド | 実行する時 |
|---|---|---|
| 下の 4 つ、その後に変更監査 | `python tools/change_audit/change_audit.py gates` | プルリクエストの前 (記録や CI と同じ確認) |
| テスト。分岐カバレッジの下限付き (`pyproject.toml` の `fail_under`) | `python -m pytest -q --cov` | 記録のたび。CI は対応するすべての Python と OS で (カバレッジは 1 つのジョブで) |
| lint (セキュリティ規則を含む) | `ruff check src tests scripts tools examples packages` | 記録のたび。CI |
| 型 | `mypy` | 記録のたび。CI |
| セキュリティ検査 | `bandit -q -r src/vrsi packages/vrsi-center/src -ll` | 記録のたび。CI (CI は `pip-audit` も実行) |
| 配置 | `tests/test_layout.py` | テストと一緒に |
| 形式の適合 | `python scripts/make_conformance.py` を実行し `conformance/` に差分がない | CI。ストアや正規形を変えたときは手動 |
| Python 3.8 から 3.15 | `scripts/test-matrix.sh` | リリース前 |
| 堅牢性と性能 | `tools/audit/` のスクリプト | リリース前 |
| 変更監査 | `python tools/change_audit/change_audit.py check` | CI。`tools/hooks/pre-push`。リリース前は `--release` |

## 5. 変更監査

```
audit/baseline.json     監査済みの開始状態: 各ファイルの SHA-256
audit/changes/ID.json   変更ごとに 1 件の記録
```

記録の内容: 番号、題名、理由、種類、作成者、時刻、作業したコミット、変更された各ファイルの変更前後の SHA-256、高リスクと印の付いたファイル (セキュリティ、コア、センターノード、形式、リリースと監査のツール、CI)、各品質ゲートの結果、レビュー (担当者、時刻、メモ、レビュー時点の記録のハッシュ)。

`check` が証明すること:

* 各ファイルが、基準と記録から導かれる状態と完全に一致する。つまり記録の外で変更、追加、削除されたファイルがない
* 記録が切れ目なく続いている
* レビュー済みの記録が後から編集されていない
* `--release` を付けた場合: すべての記録が作成者以外の人に承認されている

`check` は、レビュー担当者が丁寧に読んだことや、名前を誰が入力したかは証明しません。本人性はリリースの署名から得られます ([verify-package.md](verify-package.md))。git もホスティングサービスも不要です。git を使う場合は一度だけ `git config core.hooksPath tools/hooks` でフックを有効にします。

記録には作成者とレビュー担当者の名前が入ります。これは個人データで、プロジェクトが変更を説明するために保持します。貢献者は別名を使えます。

## 6. リリース

手順とリリース鍵: [releasing.md](releasing.md)。顧客が結果をどう使うか: [verify-package.md](verify-package.md)。

## 7. 既知の不足 (2026-12-29)

* リリース鍵は 1 つです (2026-12-10 から。指紋は [verify-package.md](verify-package.md))。0.1.0a1 以降のすべての
  リリースはこの鍵で署名されています。鍵はプロジェクト責任者のマシンにあり、2 人目の署名者も、鍵を取り替える手順も
  ありません。
* 変更記録の名前は入力されたもので、署名されていません。
* `pip-audit` (依存の既知の勧告) はネットワークが必要なため、CI でだけ実行します。
* 二つの関数が他よりはるかに複雑です (`_semantic`、`verify_store`)。そこでは R10 のレビューが難しくなります。
* リリースとリリースの間、日本語、韓国語、スペイン語、ドイツ語、フランス語のドキュメントは、英語と中国語のページより遅れていることがあります (プロジェクト責任者の決定、2026-12-08)。翻訳の内容を比較する検査はありません。最新にそろえる作業はリリースチェックリストの一段階です。
* ホストされた CI が公開リポジトリへのプッシュごとに動くのは 2026-12-10 からです。それ以前は、品質ゲートは変更を記録するときにだけ動いていました。
* GitHub Actions はコミットに固定しています (バージョンは横のコメントにあります)。更新は Dependabot が提案します。
  `tools/audit/` の堅牢性と性能のスクリプトは、CI ではなくリリースの前に手で実行します。
