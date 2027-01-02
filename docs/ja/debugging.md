# vRSI のデバッグ

[English](../debugging.md) · [简体中文](../zh-CN/debugging.md) · **日本語** · [한국어](../ko/debugging.md) · [Español](../es/debugging.md) · [Deutsch](../de/debugging.md) · [Français](../fr/debugging.md)

## 1. 最初の手順

```bash
vrsi --version
vrsi doctor                  # Python, OS/CPU, sqlite3, cryptography (ok / missing / BROKEN), Argon2id, pyarrow
vrsi info STORE              # store id, format, segments, head seq, encryption, runs
vrsi verify STORE            # exit 0 = valid, 1 = problems found (listed), 3 = could not run
vrsi verify STORE --json     # machine-readable report
```

すべてのコマンドの終了コード: `0` 成功、`1` 検査に失敗（verify、validate、該当する場合はしきい値未満の evidence）、
`2` 使い方の誤り、`3` 実行時エラー（ストアがない、鍵が違う、権限の問題など）、`141` 出力が終わる前にパイプの読み手が
パイプを閉じた（`vrsi cat STORE | head`）。これはエラーではありません。

1 行の `error:` メッセージの代わりに、Python の完全なトレースバックを得るには:

```bash
VRSI_DEBUG=1 vrsi verify STORE          # Windows PowerShell: $env:VRSI_DEBUG=1; vrsi verify STORE
```

### ログ

コマンドは結果を標準出力に、エラー（`error: ...`）を標準エラーに出します。それ以外、つまり実行中に起きることは
すべて標準の `logging` モジュールに送られます。サーバーが起動した、ログインが既定のままである、レコードを書けなかった、
センターが表を拒否した、リンクが切れた、などです。コマンド `vrsi` と `vrsi-center` は、このログを 1 レコード 1 行で
標準エラーに書きます。

```
2026-12-27T12:40:01Z WARNING vrsi.core.recorder: failed to record eval (loop continues)
```

時刻は UTC で、その後にレベル（`DEBUG`、`INFO`、`WARNING`、`ERROR`）、ロガー、メッセージが続きます。各モジュールは
自分の名前（`vrsi.core.recorder`、`vrsi.dashboard.server`、`vrsi_center.server` など）でログを書くので、ロガー
`vrsi` と `vrsi_center` がそのすべてを含みます。2 つの変数で変えられます。

| 変数 | 値 | 既定 |
|---|---|---|
| `VRSI_LOG_LEVEL` | `DEBUG`、`INFO`、`WARNING`、`ERROR` | `INFO`。`VRSI_DEBUG` が設定されていれば `DEBUG` |
| `VRSI_LOG_FORMAT` | `text`、または `json`：1 行に 1 オブジェクトで `ts`、`level`、`logger`、`msg`、トレースバック付きの `exc` | `text` |

`DEBUG` では、ダッシュボードとセンターがすべてのリクエスト（メソッド、パス、ステータス。クライアントのアドレスは
決して含めない）を、センターは閉じた接続それぞれのトレースバックをログに書きます。ログにはペイロード、プロンプト、
鍵、パスワードは含まれません。

vRSI を import するプログラムは、どのライブラリでも同じように自分でログを設定します。その場合 vRSI はハンドラーを
追加しません。何も設定しなくても、Python は `WARNING` と `ERROR` を標準エラーに表示します。もっと見るには：

```python
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger("vrsi").setLevel(logging.DEBUG)
```

## 2. ループ内での記録の問題

* `Recorder(strict=True)`（既定）は、不正な入力に対して例外を送出します。組み込み作業中はこれが適しています。
* `Recorder(strict=False)` は、問題を `vrsi` ロガーに記録し、ループを動かし続けます。本番の実行で使ってください。
* `@rec.evaluator` ラッパーは、`strict` の設定にかかわらず、vRSI が原因で例外を送出することはありません。常にあなたの
  評価器の結果をそのまま返します。
* `Recorder(background=True)` はスレッドから書き込みます。検証エラーは `flush()`/`close()` の時点で現れます。
  `on_full="drop"` の場合、破棄されたレコード数は `rec.dropped` に入り、クローズ時に報告されます。
* 何が書かれたかを見るには: `vrsi cat STORE --type eval --since 0 | head`（鍵を渡せば復号します）。
* 手書きまたは変換したファイルは、取り込む前に検証してください: `vrsi validate records.jsonl`。

## 3. `vrsi verify` のメッセージと対処

| メッセージ | 意味 | 対処 |
|---|---|---|
| `torn tail (N bytes without newline)` | 書き込みの途中でプロセスまたはマシンが落ちた | 無害。次の書き込み側がそれを切り詰め、取り除いたバイトを `seg.torn` フィールドに記録します |
| `hash chain broken (prev mismatch)` | 行が編集、挿入、削除、または並べ替えられた | ストアは改ざんされたものとして扱い、バックアップから復元します。その seq の前後を `vrsi cat` で比較してください |
| `seq N, expected M` | 行が欠けているか重複している | 同上 |
| `line is not in RFC 8785 canonical form` | ツール（整形ツール、エディター、`jq`）がファイルを書き換えた | ストアをその場で編集してはいけません。エクスポートし、変換し、再取り込みしてください |
| `checkpoint sidecar mismatch` / `checkpoint count` / `last-hash mismatch` | 閉じたセグメントが切り詰められたか変更された | そのセグメントを復元します |
| `segment gap: 000004 follows 000002` | セグメントファイルが丸ごと欠けている | 復元します。あるいは `vrsi gdpr shred-segment` の使い方を誤っています（シュレッドではファイルは残ります） |
| `wrapped data key file was altered` | `keys/NNNNNN.dek` が置き換えられた | 鍵ファイルを復元します。シュレッドされたセグメントは「変更」ではなく「シュレッド済み」と表示されます |
| `zero-trust: closed segment is not anchored` | 厳格モードはアンカーを期待しているが、そのセグメントはアンカーなしで書かれた | 厳格モードを有効にする前に書かれたものです。受け入れるか、厳格モードで再エクスポートします |
| `zero-trust: anchor MAC mismatch (history rewritten ...)` | チェーンは内部的には整合しているが、外部のアンカー鍵と一致しない | ストアが書き換えられたと考えてください。正しいアンカー鍵を使っているかも確認します |
| スキーマのメッセージ（`eval: missing field ...`） | レコードが `vrsi/0.1` のスキーマに違反している | 書き込んだ側を特定します。`vrsi verify --shallow` はチェーンだけを検査します |

## 4. よくある実行時エラー

| エラー | 原因 | 修正 |
|---|---|---|
| `store is locked by another writer` | ストアごとに書き込み側は 1 つ（OS のファイルロック） | もう一方のプロセスを止めます。読み取り側（`cat`、`serve`、`verify`）はロックを必要としません。プロセスごと、または実行ディレクトリごとに 1 つのストアを使ってください |
| `not a vRSI store (missing vrsi.json)` | パスが違う | `vrsi.json` を含むディレクトリを指定します |
| `store is encrypted; unlock it ...` | 鍵が渡されていない | `VRSI_PASSPHRASE=...`、`--passphrase-file`、または `--key-file` |
| `DecryptionError` / 認証に失敗 | パスフレーズが違うか、暗号文が変更された | パスフレーズを確認します。正しければ、データが変更されています |
| `encryption unavailable` / `cryptography: BROKEN` | extra が入っていないか、この Python でバインディングが動かない | `pip install "vrsi[crypto]"`。プレリリース版の Python ではリリース版を使ってください |
| `existing store is not encrypted; encryption cannot be added later` | 暗号化は `init` の時点で選ぶ | 新しい暗号化ストアを作って記録し直すか、エクスポートして平文のストアを保護したまま保管します |
| `zero-trust: unsafe store permissions` | 厳格モードで、グループや全員がアクセスできるファイルがある | `vrsi zerotrust harden STORE`（0700/0600 に設定） |
| `zero-trust: the anchor key must live outside the store` | `VRSI_ANCHOR_KEY` がストアの中を指している | 鍵を移します。例: `~/.config/vrsi/anchor.key` |
| `PayloadDisabled` | ペイロードストアは既定でオフ | 生のコンテンツが本当に必要な場合にだけ `vrsi payload enable STORE`。先に docs/gdpr.md を読んでください |
| `--format parquet` が失敗する | `pyarrow` がないか、この Python/CPU 向けの wheel がない | Python ≥ 3.10 で `pip install "vrsi[parquet]"`、または CSV をエクスポートして別の場所で変換します |

## 5. 再利用モード

再利用の回答はすべて `Advice` で、`outcome` は `ok`、`denied`、`budget_exhausted`、`timeout`、`error` のいずれかです。
ok でない限り `value=None` です。`adv.ok` が偽のとき、ループは自分の既定の動作で続行しなければなりません。vRSI がループを
止めることはありません。`denied` の理由と `error` のトレースバックは `vrsi` ロガーに記録されます。

* `denied`: その機能が `reuse=[...]` に入っていない、レコーダーが観察モードである、リーク規則がクエリを拒否した（たとえば
  `holdout_gate` 以外からのホールドアウトへのクエリ）、または、ゼロトラストモードでログの検証に失敗した。
* `budget_exhausted`: 宣言した `holdout_budget` を使い切った。
* `timeout`: クエリが再利用のタイムアウトより長くかかった（既定 2 秒。変更するには `rec.reuse.timeout = 5.0`）。
* 回答されたクエリはすべて、スナップショットの seq と回答のハッシュとともに `read` レコードとして記録されます。したがって
  `vrsi cat STORE --type read` で、ループが何を見たかを正確に確認できます。

## 6. ダッシュボード

```bash
vrsi serve STORE                 # prints http://127.0.0.1:PORT/   log in there (a new dashboard: admin / admin)
vrsi serve STORE --port 8765
```

* `401 log in first`、またはダッシュボードの代わりにログインページが出る: ユーザー名とパスワードでログインしてください（新しいダッシュボードは `admin` / `admin`。「アカウント」で両方を変更してください）。サーバーを再起動するとすべてのログインが終了します。
* `421 Misdirected Request`: `Host` ヘッダーが `127.0.0.1`、`localhost`、`[::1]` のいずれでもありません。そのどれかを
  使ってください。SSH トンネル経由では `http://127.0.0.1:LOCALPORT/` を使います。
* 正しいパスワードでも拒否され、サーバーが `dashboard locked after N failed authentication attempts` と表示した（ゼロトラストモード、10 回失敗）: サーバーを再起動します。ゼロトラストでない場合は、パスワードを 5 回続けて間違えるとそのユーザー名が 1 分間ロックされます。
* 長いセッションの後でログインページに戻る: ログインの有効期間は 8 時間です。もう一度ログインしてください。パスワードを忘れた場合: サーバーを止め、`<store>/keys/dashboard-users.json` を削除して起動し直します。ログインは `admin` / `admin` に戻ります。
* ゼロトラストモードは失敗時に閉じます。検証に失敗すると、ダッシュボードはデータの代わりにエラーを表示します。
* 何も読み込まれず、ブラウザーのコンソールに CSP が出ている: 何かが外部リソースを読み込もうとしました。vRSI のページは
  それをしないので、ブラウザーの拡張機能を確認してください。
* `0.0.0.0` や LAN のアドレスへのバインドは、設計上拒否されます。リモートから見るには SSH トンネルを使ってください。

### 安全でないデバッグスイッチ

ログインが邪魔になる短いデバッグ作業（たとえば JSON エンドポイントに対して `curl` をスクリプトで実行する場合）のために:

```bash
vrsi serve STORE --insecure-debug-no-auth
```

これはログインと Host の検査をオフにし、起動時に標準エラーへ大きな警告を出します。

```
################################################################################
#  WARNING: vRSI dashboard started with --insecure-debug-no-auth               #
#  Login and Host checks are OFF. Any local process or any web page open in a  #
#  browser on this machine (via DNS rebinding) can read this dashboard.        #
...
```

この場合もループバックにのみバインドし、読み取り専用のままです。`--zero-trust` と一緒には使えません。共有マシンでは
使わないでください。

## 7. ゼロトラストモード

```bash
vrsi zerotrust status [STORE]     # what is always on, what strict mode adds, anchor key location, permission problems
vrsi --zero-trust verify STORE    # verify with anchors and permissions enforced
VRSI_ZERO_TRUST=1 python train.py # strict mode for the Recorder via environment
```

非常に長いログで厳格モードが遅すぎる場合は、`verify` とダッシュボードでは有効にしたまま、明示的なポリシーを渡して
レコーダーの `verify_reads` を無効にし（`Recorder(..., zero_trust=vrsi.security.zerotrust.Policy.strict(verify_reads=False))`）、その選択を文書に残してください。

## 8. バグの報告

`vrsi doctor --json` と `vrsi verify STORE --json` を実行し、両方を添付してください。**ストアそのもの、鍵ファイル、
ペイロードは添付しないでください**。個人データを含んでいる可能性があります。`vrsi demo` のデータによる最小の再現が
理想的です。セキュリティの問題は、公開の issue ではなく、[SECURITY.md](../../SECURITY.md) にある非公開の窓口へ送ってください。

### クラッシュダンプ（既定ではオフ）

vRSI のバグでコマンドが終わると、一行の `error:` メッセージではなく Python のトレースバックが出ます。バグ報告のために
それを残すには、クラッシュダンプをオンにしてコマンドをもう一度実行します。

```bash
VRSI_CRASH_DUMP=1 vrsi verify STORE     # or: vrsi --crash-dump verify STORE
                                        # Windows PowerShell: $env:VRSI_CRASH_DUMP=1; vrsi verify STORE
vrsi crash-report list                  # newest first
vrsi crash-report show                  # the newest, exactly as it is on disk; or give a name from the list
vrsi crash-report delete NAME           # or --all
```

- **ローカルのみ。** ダンプは `VRSI_CRASH_DIR`、なければ `~/.local/state/vrsi/crash/`（Windows では
  `%LOCALAPPDATA%\vrsi\crash\`、ユーザー自身のフォルダー）に置かれる JSON ファイル一つで、Linux と macOS では
  所有者だけが読めます。何も送信されません。issue に何を添付するかはあなたが決めます。新しい 20 件だけを残し、
  古いものは削除します。
- **含まれるもの：** vRSI、データ形式、Python のバージョン、OS とプロセッサー、コマンドの語とオプション、設定されて
  いる `VRSI_*` 変数の名前（値は `VRSI_LANG`、`VRSI_ZERO_TRUST`、`VRSI_DEBUG`、`VRSI_CRASH_DUMP`、`VRSI_LOG_LEVEL`、`VRSI_LOG_FORMAT` のみ）、そしてエラーと
  その原因、トレースバック（ファイル、行、関数。コード行は vRSI と Python 自身のファイルだけ）。
- **含まれないもの：** ログのレコード、ペイロード、プロンプト、鍵、パスフレーズ、パスワード。ホスト名、ユーザー名、
  すべての絶対パス（ホーム、作業ディレクトリ、ストア、コマンドに渡したファイル）は `<host>`、`<user>`、`<path>` に、
  vRSI と Python 自身のディレクトリは `<vrsi>` と `<python>` に置き換えます。エラーメッセージは 500 文字で切ります。
- **共有する前に読んでください。** あなたのデータの文字列を含んで送出されたエラーメッセージには、その一部が残って
  いるかもしれません。`vrsi crash-report show` は共有される内容をそのまま表示します。
- ダンプを書くのはバグであるエラーだけです。使い方の誤り、一行の `error:` メッセージ（ストアがない、鍵が違う、…）、
  Ctrl+C では書きません。Python インタープリター自体のクラッシュ（セグメンテーション違反）や、vRSI をライブラリとして
  使うあなた自身のプログラム内のエラーは対象外です。

## 9. 数値をたどる、実行がどこで記録されたかを調べる

ダッシュボードとレポートの数値はすべて、ログ内のレコードから計算されます。下線付きの数値はクリックできます。パネルにその数値の元になったレコードが並び、それぞれについてファイルと行番号、その行の SHA-256、前の行とつながっているか、出どころ（観測、推定、インポート）、vRSI 自身が計算したフィールド、項目ごとの結果からの保存値の再計算（「40 / 60 = 0.667。記録値：0.667。一致します。」）が表示されます。コマンドラインでも同じことができます。

```bash
vrsi trace STORE 0193c1a2            # record id, unique id prefix (8+ characters) or seq number
vrsi trace STORE 412 --json          # the same as JSON
vrsi env STORE                       # host, user, directories, command line, runtime of every session
vrsi env STORE --no-host             # runtime facts only
vrsi env STORE --erase               # delete the local context files
```

```python
rec = vrsi.Recorder("store", run="exp-1", source="obs", context="host")   # the defaults
rec.eval(cand, dev, results, metric="acc", src="inf", inferred=["seed"])  # this record: seed was reconstructed
vrsi.Recorder("store", run="old-run", source="imp", context="off")        # importing finished logs
```

手作業で確認できること：示されたセグメントファイルの *N* 行目がそのレコードであり、その行（改行を除く）の `sha256sum` が表示されたハッシュになります。

**出どころ。** `src` はレコードの取得方法を示します。`obs` は実行中のループから直接取得、`inf` はアダプターが再構成、`imp` は実行後にログから読み込み。`inferred` は再構成された個々のフィールドの名前です。「データの出どころ」カードは実行のレコードを出どころ別に数え、その実行が記録しなかったもの（ベースのない決定、シードのない評価、ホールドアウト分割なし など）を列挙します。記録されなかった値は「–」と表示され、vRSI が補うことはありません。vRSI はループまたはアダプターが報告した内容を記録するもので、ループ自体の評価が正直かどうかは確認できません。

**実行環境。** レコーダーはストアを開くたびに `env` レコード（OS、CPU アーキテクチャ、Python・vRSI・ML パッケージのバージョン、CPU 数、プロセス ID、git コミット、ホスト名の仮名）を書き、既定のレベル `host` ではさらにローカルファイル `STORE/context/<hex>.json` に、ホスト名、ユーザー名、作業ディレクトリ、ストアのパス、スクリプトのパス、インタープリターのパス、コマンドライン、いくつかの環境変数（`CUDA_VISIBLE_DEVICES`、`OMP_NUM_THREADS`、`SLURM_JOB_ID` など）を書きます。名前に key、token、secret、pass、auth、cred を含むオプションの値と、認証情報らしき引数は `***` に置換されます。これはベストエフォートなので、コマンドラインで秘密を渡さないでください。レベルは `Recorder(context=...)` または `VRSI_CONTEXT` で選びます：`host`（既定）、`basic`（`env` レコードのみ。ホストの仮名もファイルもなし）、`off`。ローカルファイルは `vrsi env` とライブのダッシュボードで表示され、エクスポートには含まれず、レポートにも `vrsi report --include-host` を指定しない限り含まれません。暗号化ストアにはコンテキストファイルは作られません。

## 10. ループのプロセス図

ダッシュボードとレポートの単一実行ビューは、プロセス図から始まります。ループの各段階が 1 つの箱で、その段階のレコードから読み取った件数を表示し、矢印は段階間を流れたデータを表します。この実行のレコードだけから描かれます。

| 段階 | レコード |
|---|---|
| `propose` | `model_call`, `role` = `proposer` |
| `candidate` | `artifact` |
| `evaluate` | `eval`; `model_call`, `role` = `evaluator` / `judge` |
| `compare` | `stats` |
| `decide` | `decision` |
| `accepted` | `decision`, `verdict` = `accept` |
| `reuse` | `read` |
| `model_other` | `model_call`, `role` = `other` / — |

* 図は**ループに合わせて変わります**。候補、評価、比較、決定、採用済みは常に描かれます。どの種類のループもこれらのレコードを共有するからです。提案、再利用クエリ、その他のモデル呼び出しは、実行にそのレコードがあるか、実行がその段階を宣言している場合（`reuse` モードの実行は再利用クエリを宣言します）にだけ箱になり、そうでなければ図の下の 1 行に名前が挙がります。専用の段階を持たないレコード種別（現在は `latent`）は、実行にそのレコードが現れると種別名の箱になるため、新しいレコード種別はダッシュボードを変更しなくても表示されます。配置は存在する箱と矢印から計算されます。
* 実行に**アダプターの宣言**（`vrsi.sdk.Adapter` または `Recorder.declare_adapter` が書き込む `adapter` レコード）がある場合、空の箱は次のどちらであるかを示します。アダプターがその種別を報告するが何も報告しなかった（「記録なし」。宣言された種別は最初のレコードの前から箱になります）、またはその種別がアダプターの報告範囲外である（点線の箱、「アダプターの範囲外」。ループにその段階があるかもしれませんが、vRSI には見えません）。図の下の行にアダプター名と宣言されたレコード種別が示されます。宣言がなければどちらも分からず、箱は「記録なし」とだけ表示します。
* **破線の箱**は、ログにレコードがない段階です。ループがその段階を飛ばしたのか、実行したが報告しなかったのかは vRSI には分からず、図もどちらとも示しません。
* **矢印**の数字は「記録された関連の数 / 全体」です。例えば `20 / 21` は、アーティファクト 21 件中 20 件に評価が 1 回以上あることを表します。差はログがつないでいない部分です。破線の矢印は関連がまったくないことを表します。
* **強調された箱**は、この実行の最新のレコードを書いた段階です。動かなくなったループでは、最後に何かを報告した段階です。
* **箱をクリック**すると、最新のレコードがファイル、行番号、ハッシュとともに開きます（9 節）。
* どの段階も表さないレコード種別（`run`、`item_index`、`env` など）は図の下に数えられるので、箱とその行を合わせるとこの実行の全レコードになります。
* ライブのダッシュボードでは、図はサーバーが新しいレコードを知らせるたびに読み直されます（`GET /api/v1/flow?run=...`。通知は `GET /api/v1/events` のストリームで、ログのサイズだけを運び、レコードの内容は含みません）。その下の表は読み直しません。遅れているときはページがそれを示し、更新ボタンを出します。図は読み取り専用です。

## 11. 実行のステートマシン

単一実行のビューでは、プロセス図の上に、実行をステートマシンとして表示します（`vrsi.dashboard.machine`）。これは実行の
ログからログの順に読み取ったもので、それ以外の情報は使いません。

* **状態**はステージです。テンプレートから設定された実行では、状態はそのテンプレートのまさにそのバージョンのステージで、
  位置も数値もテンプレートのとおりです。レコードは、レコード型と `where` が合うすべてのステージに入ります。複数に合う
  レコード（組み込みテンプレートでは受理の `decision`）は、テンプレートの順にそれらを通過します。テンプレートのどのステージも
  保持しないレコード型には、*テンプレートにない* と印の付いた専用のボックスができます。テンプレートのない実行、または
  このマシンが記録されたバージョンを持っていない場合、状態は 10 節のステージのうちレコードがあるもので、最初に現れた順に
  並びます。
* A から B への**矢印**には回数が付きます。この実行のログで、A のレコードの直後に B のレコードが来た回数です。ログの中で
  何と何が隣り合っているかを示すものです。A が B を引き起こしたという意味ではありません。同時にログを書く 2 つの書き込み側
  （トレーナーと評価器）は、それぞれのステージの間の行き来として現れます。
* 実行がすでにいる状態にレコードが入った場合は**滞在**であり、移動ではありません。ボックスには実行がそこに入った回数が
  表示され、ツールチップには滞在の回数も出ます。テンプレートがあるステージから自分自身への矢印を描いている場合、滞在は
  その矢印で数えます。
* テンプレートがある場合、すべての矢印は**テンプレートがそれを描いているかどうか**を示します。テンプレートにあるがログに
  一度も現れなかった矢印は破線で、`0` が付きます。実際に起きたがテンプレートが描いていない移動は、一点鎖線と
  *テンプレートにない* という文言で描かれます。どちらもログとテンプレートについての事実です。vRSI はどちらも正しいとも
  誤りとも言いません。
* **強調表示されたボックス**（*現在*）は最新レコードの状態です。ライブのダッシュボードでは、新しいレコードが届くと
  移動します。
* **ボックスまたは矢印をクリック**すると、その最新のレコードがファイル、行番号、ハッシュとともに表示されます（9 節）。
  矢印の場合は、B に到着したレコードです。
* **さかのぼって見る。** スライダーと 2 つのステップボタンで、実行の最初の *n* 件のレコードの時点でのステートマシンを
  表示します（`GET /api/v1/flow?run=...&upto=n`）。*ログに追従* でライブ表示に戻ります。ステップはレコードであり、
  ラウンドではありません。データ形式には、レコードがループのどのラウンドに属するかを示すフィールドがないためです
  （`artifact` は `gen` を、`decision` は `family` を持てますが、他のレコードはどちらも持ちません）。そのため vRSI は
  ログをラウンドに区切りません。オフラインレポートは 1 つの時点を保持するもので、スライダーはありません。10 節の
  プロセス図は常に実行全体を表示します。
* 実行そのものを記述するレコード（`run`、`env`、`template` など）は、テンプレートのステージが保持していない限り、
  どの状態にも入りません。
* **色。** 2 種類の印を区別しています。*記録された事実* は、そのものとして色付けします。状態の中の判定の結果、
  `outcome` が `ok` でないレコード（`error` は赤、その他は黄）、テンプレートにない移動とレコード型（黄）、ログの検証の
  失敗（赤、図の下）、最新レコードからの経過時間（ただの文字で、しきい値は適用しません）。*テンプレートの作者のルール* は、
  それぞれが読み取った数値とともに図の下に一覧表示されます。成り立っているルールは、そのレベルの色のバーと旗をステージに
  付けるか、矢印に色を付けます。vRSI 自身のルールはなく、ルールがループに作用することは決してありません
  （[templates.md](templates.md) 4.1 節）。

## 12. 同じアイテムを評価をまたいで見る

自己改善ループはアイテムごとに読みます。同じ問いが、最初は誤答で後に正答になる、あるいはその逆です。`eval` レコードは
アイテムごとに 1 つの結果を持つので、各アイテムの経過はログの中にあります。「同じアイテムを評価をまたいで見る」カードと
`vrsi items` コマンドが、これらの結果を並べて表示します。

```
vrsi items STORE --metric acc                      # split dev, the latest 40 evaluations, 200 items
vrsi items STORE --metric acc --lineage sha256:... # only this candidate and its ancestors
vrsi items STORE --metric acc --path wrong_right   # only the items that were wrong first and right last
vrsi items STORE --metric acc --item q017 --evals 0 --limit 0 --json
```

* **列**は、選んだ実行、分割、メトリクスの `eval` レコードで、ログの順に並びます。各列はレコード id を持ちます。ページでは、
  列番号を押すと、ファイル、行番号、ハッシュ付きのログ行（9 節）と、保存されたアイテムごとの結果から再計算した平均が
  開きます。
* **行**はアイテムです。それらの評価が指すすべてのアイテムインデックスを通じてアイテム id で対応付け、最初に現れた順に
  並べます。セルは、その評価がそのアイテムについて記録したものです。二値の結果なら正誤、回数なら成功数、それ以外は
  スコアです。評価にそのアイテムの結果がない場合（インデックスにない、または `mask` で除外されている）は空です。
* **グループ**は、表示中のすべての評価が二値のときだけ存在します。グループは、アイテムの最初と最後に記録された結果と、
  途中の結果がそれと異なるかどうかを表します：`wrong_right`、`right_wrong`、`right_back`、`wrong_back`、`right`、
  `wrong`、`none`。これは行の説明であって判断ではなく、対象は表示中の評価であり、切り捨てられたそれ以前の評価は
  含みません。
* **隣り合う 2 つの評価の間**について、コマンドと列のツールチップは、両方に結果があるアイテムの数と、そのうち上がった
  もの、下がったものの数を示します（数値として。低いほど良いメトリクスでは、下がることが改善です）。
* **試行とヒント。** ループは、ある評価が同じアイテムに対する後の試行であること、どの試行に続くものか、その間に
  システムへ何を見せたかを記録できます（`eval.attempt`、`after`、`feedback`。[data-format.md](data-format.md) 6.2 節、
  `Recorder.eval(..., attempt=2, after=first_id, feedback="hint", hints={item: text})`）。そのような列には ↻ が付き、
  続く元の試行と比べて上がったアイテムと下がったアイテムの数を示します。試行の前に何かを見せられたアイテムは、セルの上に
  バーが付き（コマンドでは `*`）、見せられたもののハッシュが表示されます。本文そのものは決して保存されません。これにより
  「誤答、ヒントを提示、正答」を 1 行で読み取ることができ、その各部分からログ行を開けます。
* 書き込み側が試行を記録していない場合、列に印が付くのは**直前の列と同じ候補**を評価しているときだけです。その場合、
  ビューは「ヒントの後に修正された」のか「もう一度評価された」だけなのかを区別できません。形式にラウンド番号は
  ありません。ビューは記録されているものだけを表示します。
* **評価器が異なる場合。** 2 つの評価の比較にはすべて、`evaluator` フィールドが異なるかどうか（`evaluator_differs` と 2 つの値）が付きます。異なる場合、vRSI は警告を表示します。ページではアイテムの表、最初と最新の成果物の表、判定の表の上に表示し、列番号や変化の値に ⚠ を付けます。`vrsi items` では列の下の 1 行に、`vrsi compare` と `vrsi evidence` では標準エラー出力に表示するので、標準出力は 1 つの JSON 文書のままです。警告は表示だけのもので、数値、記録された判定、`stats` レコード、エビデンスレベルは警告がない場合と同じです。vRSI が比較を拒否することもありません。2 つの評価器 ID が同じ採点者を表すかどうかは読み手が判断します。vRSI は文字列を比較するだけです。
* ページとオフラインレポートが保持するのは、最新の 40 件の評価と最初の 200 件のアイテムです。コマンドはすべてを
  読みます。アイテム id はログにあるとおりに表示されます（既定では仮名）。このビューは、中央ノードへ送るメトリクスにも
  `vrsi metrics` にも含まれません。
