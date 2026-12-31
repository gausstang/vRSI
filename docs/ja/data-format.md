# vRSI データ形式仕様 `vrsi/0.1`

[English](../data-format.md) · [简体中文](../zh-CN/data-format.md) · **日本語** · [한국어](../ko/data-format.md) · [Español](../es/data-format.md) · [Deutsch](../de/data-format.md) · [Français](../fr/data-format.md)

状態: **ドラフト。vRSI 0.1.x に対して規範的**。キーワード MUST、MUST NOT、SHOULD、MAY は RFC 2119 の意味で使います。
これは翻訳です。[英語版](../data-format.md) と食い違う場合は、英語版が優先します。

機械可読のスキーマは [`schema/vrsi-0.1.schema.json`](../../schema/vrsi-0.1.schema.json)（JSON Schema draft 2020-12）で、
`src/vrsi/core/schema.py` から生成されます。言語に依存しない適合性スイートは [`conformance/`](../../conformance) にあります。

## 1. 目標

この形式は、再帰的自己改善（RSI）ループのデータの流れを記録します。候補（成果物）、その系譜、アイテムごとの評価結果、
対統計、採用／却下の判定、モデル呼び出しのメタデータ、そしてループがデータを再利用するときに行う読み取りです。
次の性質を持つように設計されています。

* **改ざんを検出できる**: 追記専用でハッシュチェーンでつながったログ。編集、削除、並べ替え、切り詰めはすべて検出できます。
* **最小限で GDPR に配慮**: 既定では生のテキストなし。人に関係しうる識別子は、鍵付きの仮名です。
* **移植性**: RFC 8785 の正規形による UTF-8 の JSON 行。ホストのバイトオーダーも、pickle も、ライブラリ固有の符号化もなし。
  ARM ボードで書いたログは、x86 上でも、SHA-256 のあるどの言語でも、バイト単位で検証できます。
* **マージ可能**: すべての要約統計量は和なので、多数の実行やマシンのデータを `GROUP BY ... SUM()` で集約できます。
* **モデルにもプロバイダーにも中立**: モデル呼び出しは、OpenTelemetry GenAI の名前に対応づけた正規化済みメタデータで記述します。

## 2. ストアのレイアウト

*ストア* は 1 つのディレクトリです。

```
vrsi.json                store manifest (no secrets)
log/000001.jsonl         segment 1 (one record per line)
log/000001.ckpt          sidecar written when segment 1 is closed
log/000002.jsonl         ...
keys/                    secrets, owner-only, NEVER exported or committed
  pseudonym.key          32-byte HMAC key for pseudonyms
  000001.dek             wrapped data key of segment 1 (encrypted stores only)
  payload/<subject>.key  payload keys (payload store only)
payload/                 optional payload store, absent unless enabled
context/                 local debugging context files (§6.2 `env`); not part of the log, never exported
spool/                   ハーネスのフックが報告し、まだログに書かれていないツール呼び出し（docs/ja/adapters.md）
hook-errors.log          フックの失敗 1 回につき 1 行: 時刻、イベント、例外クラス
.lock                    single-writer lock file
.gitignore               ignores keys/, payload/, index files, .lock
```

セグメントのファイル名は `000001` から始まる 10 進 6 桁で、欠番はありません。現在のセグメントが `segment_max_bytes`
（既定 64 MiB）を超えたとき、および書き込み側が起動するたびに、新しいセグメントが開かれます（書き込み側は、自分が
作っていないセグメントに追記することはありません）。

### 2.1 マニフェスト `vrsi.json`

| キー | 型 | 意味 |
|---|---|---|
| `format` | 文字列 | `"vrsi/0.1"` |
| `store` | UUIDv7 文字列 | ストア ID。すべての `seg` レコードにも書かれる |
| `created` | タイムスタンプ文字列 | 作成時刻（§3.4） |
| `writer` | 文字列 | ストアを作成したソフトウェア |
| `segment_max_bytes` | 整数 | ローテーションのしきい値 |
| `enc` | オブジェクトまたは `null` | 暗号化の設定（§8）。暗号化されていない場合は `null` |
| `payload` | オブジェクト | `{"enabled": bool, "encrypted": bool}` |

マニフェストは設定であって、証拠ではありません。検証器は、完全性の判断にこれを信頼してはなりません（MUST NOT。§9 を参照）。

### 2.2 チェックポイントのサイドカー `NNNNNN.ckpt`

セグメントが閉じられるときに書かれる JSON オブジェクト: `seg`、`lines`（チェックポイントレコードを含む行数）、`bytes`、
`last`（セグメントの最終行の SHA-256 の 16 進）、`next_seq`、そしてゼロトラストモードでは `mac`（§9）。サイドカーが存在し、
その `last` または `lines` がセグメントと食い違う場合、検証器はエラーを報告しなければなりません（MUST）。サイドカーが JSON
オブジェクトでない場合や、その `seg`・`bytes`・`next_seq` がセグメントと食い違う場合も、検証器はエラーを報告すべきです（SHOULD）。

## 3. 行と符号化

### 3.1 正規形 JSON

各行は、**JSON Canonicalization Scheme、RFC 8785** で直列化し、UTF-8 で符号化した 1 つの JSON オブジェクトで、その後に
`\n`（0x0A）が 1 つだけ続きます。BOM も `\r` もありません。したがって:

* オブジェクトのキーは UTF-16 コードユニットの順に並び、空白は出力されません。
* 文字列でエスケープするのは `"`、`\`、U+0000-U+001F だけです（`\b \f \n \r \t` は短縮形、それ以外は小文字 16 進の `\u00xx`）。
* 数値は ECMAScript の `Number.prototype.toString` の形式を使います（`1`、`0.1`、`1e+21`、`5e-324`。`-0` は `0` と書きます）。

検証器は、解析した各行を再直列化し、バイトが異なれば拒否しなければなりません（MUST）。パーサーは重複キーを拒否しなければなりません（MUST）。

### 3.2 数値（I-JSON、RFC 7493）

* 整数は `|n| <= 2^53 - 1` を満たさなければなりません（MUST）。それより大きい整数は、10 進文字列として符号化しなければなりません
  （MUST。`tns` がそうです）。これには `(2^53-1, 1e21)` の範囲の整数値も含まれます。RFC 8785 はこれらを単なる数字として出力します。
* `NaN`、`Infinity`、`-Infinity` は現れてはなりません（MUST NOT）。
* 非整数は IEEE 754 binary64 です。

### 3.3 ハッシュと識別子

| 形式 | パターン | 用途 |
|---|---|---|
| コンテンツハッシュ | `sha256:` + 小文字 16 進 64 桁 | 個人に関係しない内容（コード、プロンプトのテンプレート、設定、重み）の鍵なし SHA-256 |
| 仮名 | `hmac:` + 小文字 16 進 64 桁 | ストアの `keys/pseudonym.key` による HMAC-SHA256。人に関係しうるものすべてに使う |
| チェーンハッシュ | 小文字 16 進 64 桁 | 生の行の SHA-256（`prev`、`last`） |
| レコード ID | UUIDv7（RFC 9562）、小文字、ハイフン付き | グローバルに一意で時刻順。エクスポートの冪等性キー |

仮名化されたデータも個人データです（EDPB ガイドライン 01/2025）。仮名の鍵は、ログ、エクスポート、レポートに書いては
なりません（MUST NOT）。`run.pkey` はフィンガープリント（`sha256("vrsi-pkey-fp|" || key)`）を持つので、利用側は鍵を知ることなく、
2 つのストアが仮名の領域を共有しているかどうかを判別できます。

### 3.4 時刻

`ts` は、厳密に `YYYY-MM-DDTHH:MM:SS.nnnnnnnnnZ` の形式の UTC です（ナノ秒、常に 9 桁）。`tns` は同じ瞬間を Unix エポックからの
整数ナノ秒で表したもので、10 進の **文字列** として書きます（2^53 を超えるため）。両者は一致しなければなりません（MUST）。

### 3.5 ビットセット

アイテムごとの二値の結果はビットセットです。アイテム *i*（アイテムインデックス内の 0 始まりの位置）は、バイト `floor(i / 8)` の
ビット `i mod 8`（最下位ビットが先）です。バイト列は `ceil(n / 8)` バイトで、`n` を超えるパディングビットは 0 でなければなりません
（MUST）。伝送上の表現は、パディング付きの標準 base64（RFC 4648 §4）です。例: `n = 10`、アイテム {0, 3, 8} がセット: バイト `09 01`、base64 `CQE=`。

## 4. ハッシュチェーンと連番

* `seq` は、ストア全体にわたる欠番のないグローバルなカウンターで、0 から始まります。これは **スナップショット** も兼ねます。
  「スナップショット *s* におけるストア」とは、`seq < s` のすべてのレコードを意味します。ログは追記専用なので、スナップショットは決して変わりません。
* `prev` は、セグメントの境界をまたいで、**前の行の生のバイト列**（改行を除く）の SHA-256（16 進）です。
  ストアの最初の行の `prev` は 0 が 64 個です。
* ハッシュは、保存されているとおりの行に対して計算されます。暗号化されたレコードでは、暗号文のエンベロープ（§8）に対して計算されます。

検証器は、行の順に次を検査しなければなりません（MUST）: 有効な JSON オブジェクトであること。正規形のバイト列であること。`prev` が前の行の
ハッシュに等しいこと。`seq` が期待されるカウンターに等しいこと。スキーマに適合すること（§6）。`id` が一意であること。セグメントの構造（§5）。

## 5. セグメントの構造

* すべてのセグメントの 1 行目は `seg` レコードでなければならず（MUST）、その `seg` はファイル番号に、`store` はマニフェストの ID に等しくなければなりません。
* 閉じたセグメントは `checkpoint` レコードで終わります。そのセグメント内で、その後にレコードが続いてはなりません。`count` は
  チェックポイントより前のセグメント内の行数、`last` はその直前の行のハッシュです（チェックポイントの `prev` に等しい）。
* チェックポイントのないセグメントは、アクティブなセグメント（最後のもの）か、クラッシュした書き込み側が残したものです。後者は
  エラーではなく警告として報告されます。チェーンが依然としてその内容を証明しているからです。
* **途中で切れた末尾**: 書き込み側が行の途中でクラッシュした場合、最後のセグメントの末尾のバイト列には改行がありません。それらは
  コミットされていません。次の書き込み側がそれを切り詰め、取り除いたバイト列の `{"seg", "bytes", "sha256"}` を、新しい `seg` レコードの
  `torn` フィールドに記録します。修復の前は、検証器は途中で切れた末尾をエラーとして報告します。

## 6. レコード

### 6.1 エンベロープ（すべてのレコード）

| フィールド | 型 | 必須 | 意味 |
|---|---|---|---|
| `v` | `"vrsi/0.1"` | はい | 形式のバージョン |
| `t` | 文字列 | はい | レコードの種別（§6.2） |
| `id` | UUIDv7 | はい | 一意なレコード ID |
| `run` | 名前 | はい（`seg`、`checkpoint` を除く） | 実行 ID。`[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}` |
| `seq` | 整数 | はい | グローバルな連番（§4） |
| `ts`, `tns` | 文字列 | はい | 時刻（§3.4） |
| `prev` | hex64 | はい | チェーンハッシュ（§4） |
| `pd` | `none` / `pseudo` / `ref` | はい | 個人データの区分: なし。仮名を含む。ペイロード参照を含む |
| `src` | `obs` / `inf` / `imp` | はい | 出所: 実行中に観察。アダプターが推定。事後に取り込み |
| `x` | オブジェクト | いいえ | 拡張。キーは `namespace/name`（例: `org.example/notes`）、最大 32 個 |
| `inferred` | フィールド名のリスト | いいえ | このレコードのうち、アダプターが観測せずに推定したフィールド。各要素はレコード内に存在するフィールドでなければならず、エンベロープのフィールドは不可 |

**厳格さ。** 未知のフィールドはエラーです。値が分からないものは **省略** し、既定値で埋めることは決してしません（プロバイダーが
報告しない場合は、`0` を書くのではなく `tok.cache_r` を書かない）。レコードは不変です。訂正は新しいレコードで行います。

`pd` の規則: `hmac:` の値を 1 つでも持つレコードは、`pd` = `pseudo`（または `ref`）でなければなりません（MUST）。ペイロード参照を持つ
レコードは、`pd` = `ref` でなければなりません（MUST）。

### 6.2 レコードの種別

#### `seg` — セグメントヘッダー（ストアが書く）
| フィールド | 型 | 必須 | 意味 |
|---|---|---|---|
| `seg` | int ≥ 1 | はい | セグメント番号 |
| `store` | UUIDv7 | はい | ストア ID |
| `writer` | 文字列 ≤128 | はい | 書き込み側のソフトウェアとランタイム |
| `enc` | `{alg, kid, dek}` | いいえ | 暗号化ストアに存在: アルゴリズム、鍵 ID、ラップ済み鍵ファイルの SHA-256 |
| `anchored` | bool | いいえ | ゼロトラスト: このセグメントのチェックポイントがアンカー MAC を持つ |
| `torn` | `{seg, bytes, sha256}` | いいえ | 前のセグメントから取り除かれた、コミットされていないバイト列 |

#### `run` — 実行の宣言
| フィールド | 型 | 必須 | 意味 |
|---|---|---|---|
| `mode` | `observe` / `reuse` | はい | observe = vRSI は何もフィードバックしない。reuse = プル型のクエリが有効 |
| `name` | 文字列 ≤256 | いいえ | 人が読むためのラベル |
| `framework` | `{name, version}` | いいえ | 観察対象の RSI システム |
| `reuse` | 機能のリスト | いいえ | 有効な再利用機能（§7）。観察モードでは空でなければならない（MUST） |
| `metrics` | `{name, lower_is_better, score_type, min?, max?, exact?}` のリスト | いいえ | 指標の宣言。`score_type` ∈ binary、continuous、levels。`exact: true` は、スコアが決定的であり、dev の項目が標本ではなく対象全体である（たとえば 1 つの最適化インスタンス）ことを宣言します。この場合、dev で改善が正であれば有意性検定なしで E2 となり、E2 が最高レベルです |
| `holdout_budget` | int | いいえ | 許可される、計量付きのホールドアウト使用回数（§7.3） |
| `retention_days` | int | いいえ | ペイロードの保存期間 |
| `seed` | int | いいえ | 実行のシード |
| `config` | コンテンツハッシュ | いいえ | 実行の設定のハッシュ |
| `pkey` | コンテンツハッシュ | いいえ | 仮名の鍵のフィンガープリント（§3.3） |
| `labels` | 名前→文字列 ≤256 のマップ | いいえ | 自由なラベル（ここに個人データを入れないこと） |
| `latents` | `{space, dtype, shape, encoder, layer?, pooling?}` のリスト | いいえ | 潜在空間の宣言（§6.3） |

#### `item_index` — ある分割の、順序付きアイテムリスト
| フィールド | 型 | 必須 | 意味 |
|---|---|---|---|
| `split` | `[a-z][a-z0-9_-]{0,31}` | はい | `search`、`dev`、`holdout` には定められたリーク規則がある（§7.2）。ほかの名前も使える |
| `ver` | int ≥ 1 | はい | （実行、分割）内でのバージョン |
| `n` | int | はい | アイテム数。`len(items)` に等しくなければならない（MUST） |
| `items` | リスト | はい | アイテム ID: 既定では仮名、`pd` = `none` の場合は公開 ID |
| `hash` | コンテンツハッシュ | はい | `items` の正規形 JSON の SHA-256 |

このインデックスを参照するすべての結果のビット *i* は、アイテム `items[i]` です。

#### `artifact` — 候補
| フィールド | 型 | 必須 | 意味 |
|---|---|---|---|
| `hash` | コンテンツハッシュまたは仮名 | はい | 候補のコンテンツアドレス。内容そのものは決して保存されない |
| `kind` | prompt、memory、skill、config、code、weights、adapter、workflow、data、other | はい | |
| `parents` | ID のリスト（≤64） | はい | 系譜の辺。`hash` を含んではならない（MUST NOT） |
| `op` | 名前 | いいえ | それを生み出した操作（mutation、crossover、reflect など） |
| `gen` | int | いいえ | 世代 |
| `ctx` | コンテンツハッシュ | いいえ | 提案器のコンテキストのハッシュ |
| `label` | 文字列 ≤200 | いいえ | 人が読むためのラベル |
| `size` | int | いいえ | 内容のサイズ（バイト） |
| `train` | UUIDv7 | no | このアーティファクトを生成した学習の `train` レコードの id |

#### `eval` — 1 つのアイテムインデックスに対する、1 つの成果物の 1 回の評価
| フィールド | 型 | 必須 | 意味 |
|---|---|---|---|
| `artifact` | ID | はい | 評価された成果物 |
| `evaluator` | 文字列 ≤256 | はい | 評価器の ID（コンテンツハッシュを推奨）。対になる 2 つの評価で異なる場合、読み取り側が警告を表示（[debugging.md](debugging.md) 12 節） |
| `split`, `index` | 分割、UUIDv7 | はい | 分割名と、`item_index` レコードの `id` |
| `metric` | 名前 | はい | |
| `n` | int | はい | インデックスの `n` に等しい |
| `k` | int ≥ 1 | はい | アイテムあたりのサンプル数 |
| `bits` / `counts` / `scores` | | ちょうど 1 つ | アイテムごとの結果: ビットセット（`k` = 1 が必要）。成功数 0..k。数値 |
| `mask` | ビットセット | いいえ | 実際に評価されたアイテム。ない場合はすべて |
| `seed` | int | いいえ | 反復のシード（証拠レベル E3 には異なるシードが 2 つ以上必要） |
| `mean` | 数値 | はい | 評価されたアイテムの平均（counts の場合: 成功数 / (k · アイテム数)） |
| `cost` | `{usd, secs, tok_in, tok_out}` | いいえ | |
| `attempt` | int ≥ 1 | いいえ | この評価が、これらのアイテムに対する何回目の試行を記録しているか。1 = 最初。省略 = 書き込み側は述べていない |
| `after` | UUIDv7 | いいえ | この試行の前の試行の `eval` レコードの `id`。`attempt` ≥ 2 のときのみ |
| `feedback` | `{kind, items?, hints?}` | いいえ | 評価対象のシステムが再試行の前に、前の試行について何を見せられたか。`attempt` ≥ 2 のときのみ |

**試行とフィードバック。** システムにアイテムへ回答させ、何かを見せ、もう一度回答させるループは、試行ごとに 1 つの
`eval` を書きます。同じ `artifact`、同じアイテムインデックスで、`attempt` は 1、2、… となり、後の試行はそれぞれ直前の試行を
`after` で指します。`feedback.kind` は `none`（もう一度尋ねただけで何も見せていない）、`verdict`（正しかったかどうかだけを
伝えた）、`error`（エラーメッセージやチェッカーの出力）、`hint`（ヒント）、`reference`（参照解答）、`critique`（モデルまたは
人によるレビュー）、`other` のいずれかです。`feedback.items` は、何かを見せられたアイテムのビットセットです。省略した場合、
書き込み側はどのアイテムかを述べていません。`feedback.hints` は、ちょうどそれらのアイテムについてインデックス順に、各アイテムに
見せたもののコンテンツハッシュ（または仮名。その場合 `pd` = `pseudo`）を並べます。ヒントの本文は決して保存されません。
これらのフィールドはループが報告する事実です。vRSI はそこから何も導出せず、試行の比較は記録された結果だけで行います。

#### `stats` — マージ可能な対統計、`d_i = cand_i − base_i`
`base`、`cand`、`split`、`metric`、`index`、`n`、`sum_d`（Σd）、`sum_d2`（Σd²）、`n10`（ベースが正解で候補が不正解）、
`n01`（候補が正解でベースが不正解）、任意の `log_e`（e 値の対数）、`e_n`、`evals`（使用したベースの評価と候補の評価の ID、この順。古いログは候補の評価のみ）。
小さいほど良い指標では、正の値が常に「候補のほうが良い」を意味するように、差の符号を反転します。
`base` は `cand` と異ならなければなりません（MUST）。`n10 + n01 ≤ n`。`log_e` 以外のすべてのフィールドは、マージ時に成分ごとに加算されます。
`decision` から参照される `stats` レコードは、それが指す単一の `index` 上での 1 回の対比較を記述します。
証拠レベル E3 のために統合された反復は、そこには書き込まれません。

#### `decision`
`artifact`、`verdict`（accept / reject / hold）、`by`（rsi / human / gate）、任意の `base`、`gate`、`evidence`（E0–E4）、
`stats`（`stats` レコードの ID）、`reason`（500 文字以内。個人データなし）、`holdout_left`、`family`、`family_size`、
`p_adj`。vRSI はループの判定を記録します。判定を下すことはありません。

`evidence` は記録された事実に対する **vRSI の解釈**であり、記録された事実ではありません。既定では存在しません。解釈が明示的に
有効化された場合（`Recorder(interpret=True)`）を除き、ライターはこれを書いてはなりません（MUST NOT）。リーダーはこれを必須としては
ならず（MUST NOT）、事実（`verdict`、`stats`、`p_adj`、`eval` レコード）とは別に、解釈として提示しなければなりません（MUST）。
リーダーは要求に応じて事実からレベルを計算できます。その場合はリーダー自身の `alpha`（既定 0.05）を使い、保存されたレベルに
使われた値と異なることがあります。

**1 ステップに複数の候補。** ループが 1 つのステップ（提案器の 1 ラウンド、1 バッチ）で、同じベースに対して複数の候補を
試す場合、そのステップの判定は同じ `family` 名を共有します。`family_size`（≥ 1）はそのステップの仮説の数で、
**候補を生まなかった提案も含みます**（それらは p = 1 として数えます）。これにより、補正をログだけから再計算できます。
`p_adj` は、ファミリー内での `artifact` の、Benjamini–Hochberg 補正後の片側 dev p 値です。
`p_adj` がある場合、証拠レベル E2 は、単一検定の `p < alpha` の代わりに `p_adj ≤ alpha`（ループ自身の水準。たとえばその BH の `q`）を
要求します。ファミリーがない場合、E2 は単一の検定であり、多くの候補を試したときには証拠を過大に評価します。

**実行全体にわたる選択。** ループが最後に dev 分割で最良の候補を選ぶとき、その選択をもう 1 つの決定（最良の候補と開始時のアーティファクトの比較）として
記録し、その `family` にはその分割で採点されたすべての候補を含めます。最終選択の E2 は、選択について補正した p 値を使います。

**否定された改善。** E1 には、ホールドアウト以外の分割で対比較の改善が正であることが必要です。そのような分割が複数あり、それぞれに対比較がある場合は、
項目数が最も多い分割で判定します（同数の場合は dev）。小さい分割（たとえば 3 項目のミニバッチ）での改善が、より大きい分割で確認されない場合は E0 の
ままとなり、証拠の結果に `contradicted: true` が付きます。

#### `model_call` — 1 回の LLM 呼び出しのメタデータ
| フィールド | OTel GenAI の属性 | 意味 |
|---|---|---|
| `provider` | `gen_ai.provider.name` | 正規化済み: openai、anthropic、gcp.gemini、deepseek、mistral_ai、local など |
| `model` / `model_resp` | `gen_ai.request.model` / `gen_ai.response.model` | 要求したモデルと実際のモデル |
| `tok.in` | `gen_ai.usage.input_tokens` | キャッシュされた入力を **含む**（Anthropic の `input_tokens` + キャッシュ読み取り + キャッシュ書き込み） |
| `tok.out` | `gen_ai.usage.output_tokens` | |
| `tok.cache_r` / `tok.cache_w` | `gen_ai.usage.cache_read.input_tokens` / `cache_creation.input_tokens` | |
| `tok.reason` | `gen_ai.usage.reasoning.output_tokens` | |
| `params` | リクエストの属性 | temperature、top_p、top_k、max_tokens、seed、reasoning_effort |
| `finish`, `latency_ms` | レスポンスの属性 | |
| `msgs_ref` | （メッセージ） | ペイロード参照のみ。メッセージのテキストがログに入ることはない |
| `engine`, `weights_hash`, `role`, `artifact`, `cost` | — | 推論エンジン、ローカルの重みのハッシュ、proposer/evaluator/judge、関連する成果物 |

#### `train` — 1 回の学習の開始（フルファインチューニング、LoRA、QLoRA など）
すべてのフィールドは任意です。存在しないフィールドは観測されなかったことを意味します。vRSI は手法のラベルを保存しません。`peft` オブジェクトがあればアダプターの学習です。`peft.type` が `LORA` で `quant` オブジェクトもある場合が、一般に QLoRA と呼ばれるものです。

| フィールド | 型 | 意味 |
|---|---|---|
| `base` | id | 学習元の重みのアーティファクト id |
| `base_model` | string ≤256 | 学習ツールが示したベースモデル名。ローカルパスは最後の要素のみ |
| `base_rev` | string ≤128 | ベースモデルのリビジョン |
| `trainer` | {name, version} | 学習ライブラリ |
| `peft` | object | アダプター設定: `type`（必須、例 `LORA`）、`r`、`alpha`、`dropout`、`targets`（対象モジュール）、`bias`、`task`、`dora`、`rslora`、`save`（modules_to_save）、`config`（`adapter_config.json` の SHA-256） |
| `quant` | object | 学習時のベースモデルの量子化: `bits`（必須）、`type`（例 `nf4`）、`double`、`compute`、`lib` |
| `hp` | object | ハイパーパラメータ: `lr`、`epochs`、`max_steps`、`batch`、`grad_accum`、`weight_decay`、`warmup`、`optimizer`、`scheduler`、`max_grad_norm`、`precision`、`seed` |
| `data` | object | 学習データ: `n`（サンプル数）、`fingerprint`、`artifact`（記録済みの `data` アーティファクトの id）。サンプル自体は保存しません |
| `params` | object | パラメータ数: `total`、`trainable` |
| `steps` | int | 予定の最適化ステップ数 |
| `device` | string ≤64 | モデルが置かれたデバイス |
| `label` | string ≤200 | 人が付けるラベル |

#### `train_log` — 学習があるステップで記録した数値
| フィールド | 型 | 意味 |
|---|---|---|
| `train` | UUIDv7 | `train` レコードの id |
| `step` | int | 最適化ステップ |
| `epoch` | number | エポック（小数も可） |
| `metrics` | {name: number} | 名前ごとの数値（`loss`、`learning_rate`、`grad_norm`、`eval_loss` など） |
| `nonfinite` | list of names | NaN または無限大だった数値の名前。JSON はそのような数値を保持できないため、名前を残します |

#### `train_end` — 学習が終了を報告した
`train_end` レコードのない `train` レコードは、終了を報告していません。クラッシュ、強制終了、または実行中です。

| フィールド | 型 | 意味 |
|---|---|---|
| `train` | UUIDv7 | `train` レコードの id |
| `outcome` | enum | `ok` または `error` |
| `steps` | int | 実行した最適化ステップ数 |
| `epoch` | number | エポック（小数も可） |
| `secs` | number | 経過時間（秒） |
| `error` | string ≤128 | `outcome` が `error` のときの例外クラス名。メッセージは保存しません |

#### `tool_call` — エージェントハーネスのツール呼び出し 1 回
引数と結果は保存しません。`args`、`result`、`session`、`call` は HMAC 仮名（§3.3）で、いずれかがあれば `pd` は `pseudo` です。`args` が等しければ入力が等しいことを意味します。

| フィールド | 型 | 意味 |
|---|---|---|
| `harness` | name | ハーネス名（例 `claude-code`） |
| `tool` | string ≤256 | ハーネスが示すツール名 |
| `server` | string ≤128 | ツールを提供する MCP サーバー |
| `agent` | string ≤128 | 呼び出したエージェントまたはサブエージェントの種類 |
| `outcome` | enum | `ok`（実行して戻った）、`error`（実行して失敗）、`denied`（実行前に拒否） |
| `interrupt` | bool | 失敗がツールの報告したエラーではなく中断だった |
| `session` | pseudonym | ハーネスのセッション id の仮名 |
| `call` | pseudonym | ハーネスの呼び出し id の仮名 |
| `args`, `args_size` | pseudonym, int | シリアライズした引数の仮名とバイト数 |
| `result`, `result_size` | pseudonym, int | シリアライズした結果の仮名とバイト数 |
| `latency_ms` | number | ハーネスが計測した所要時間 |
| `artifact` | id | エージェントが実行していた候補（わかる場合） |
| `at` | string (ns) | ハーネスが呼び出しを報告した Unix 時刻（ns）。レコードが後から書き込まれた場合のみ（フックのスプール） |

#### `latent` — ベクトルまたはテンソルへの参照
`hash`（バイト列の SHA-256）、`space`（エンコーダーの重み、層、プーリング、正規化、次元、トークナイザーを識別するハッシュ）、
`dtype`（f16、bf16、f32、f64、i8、u8）、`shape`、任意の `store`（ペイロード参照）、`artifact`、`item`。
個人データから計算されたベクトルは個人データです（埋め込みの逆変換は現実的に可能です）。そのためバイト列はペイロードストアにのみ
置かれます。異なる `space` の値を持つベクトルを比較してはなりません（MUST NOT）。

#### `read` — 1 回の再利用クエリ（§7）
`query`、`snapshot`（seq）、`outcome`（ok、timeout、error、denied、budget_exhausted）、`latency_ms`、任意の `split`、
`result`（正規形の回答の SHA-256。ok の場合のみ）、`budget_left`。

#### `env` — ログの各部分がどこで、何によって書かれたか
レコーダーがストアを開くたび（*セッション*）に 1 件書かれます。`level` 以外のフィールドは任意で、読み取れない場合は省略されます。

| フィールド | 型 | 意味 |
|---|---|---|
| `level` | `basic` / `host` | `host`: このセッションにローカルのコンテキストファイルがある |
| `host` | 仮名 | ホスト名の鍵付き仮名。「同じマシン」か「別のマシン」かだけが分かる |
| `os` | `{system, release, machine}` | OS と CPU アーキテクチャ |
| `py` | `{impl, version}` | Python の実装とバージョン |
| `vrsi` | 文字列 | vRSI のバージョン |
| `cpus`, `pid` | 整数 | CPU 数、プロセス ID |
| `pkgs` | 名前→バージョン | プロセスが既にインポートしていた既知の ML パッケージのバージョン |
| `git` | 16 進 | 作業ディレクトリでチェックアウトされているコミット |
| `detail` | 仮名 | ローカルのコンテキストファイルの鍵付きハッシュ（仮名化鍵による HMAC-SHA256） |

**ローカルのコンテキストファイル。** ホスト名、ユーザー名、作業ディレクトリ、ストアのパス、スクリプトのパス、インタープリターのパス、コマンドライン（秘密らしき値は `***` に置換）、許可リストにある環境変数は、ストアのディレクトリ内の `context/<detail の 16 進>.json` に書かれ、ログには決して書かれません。このファイルはハッシュチェーンの対象外で、エクスポートしてはならず（MUST NOT）、いつでも削除できます（MAY）。削除は `target` = `context`、`ref` = `detail` の値を持つ `erase` レコードとして記録されます。鍵付きハッシュが `detail` と異なるコンテキストファイルを、リーダーは表示してはなりません（MUST NOT）。暗号化ストアにコンテキストファイルを作ってはなりません（MUST NOT）。`host` または `detail` を持つレコードの `pd` は `pseudo` でなければなりません（MUST）。収集は受動的で、サブプロセス、ネットワーク、DNS 参照を使いません。

#### `adapter` — アダプターが観測できるもの
アダプターと実行ごとに 1 レコード。アダプターの起動時に書かれます。これはアダプター自身による観測範囲の申告であり、測定結果ではありません。読み手はこれを使って、アダプターから見えないループの部分と、見えるがレコードが存在しない部分とを区別します。`adapter` レコードのない実行は何も申告していません。

| フィールド | 型 | 意味 |
|---|---|---|
| `name` | 名前 | アダプターの識別子 |
| `version` | 文字列、任意 | アダプターのバージョン |
| `via` | `callback` / `files` / `protocol` / `api` | アダプターがループに接続する場所 |
| `observes` | リスト | アダプターが報告するレコード型。`artifact`、`eval`、`decision`、`model_call`、`latent`、`train`、`train_log`、`train_end`、`tool_call`、`run_end` から選ぶ |
| `roles` | リスト、任意 | `model_call` について：アダプターが報告する呼び出しの役割。省略時は任意の役割 |

#### `template` — 実行がどのテンプレートで設定されたか
テンプレートから実行を設定したときに書かれます（[テンプレート](templates.md)）。ループのどの記述が選ばれたかを示すもので、ループが行ったことではありません。同じテンプレートとハッシュは実行ごとに 1 回だけ書かれます。変更したテンプレートで再び設定するとレコードが追加され、最新のものが有効です。`template` レコードのない実行は、テンプレートから設定されていません。

| フィールド | 型 | 意味 |
|---|---|---|
| `template` | テンプレート識別子 | テンプレートの識別子：小文字、数字、`_`、`-`。文字で始まり、最大 64 文字 |
| `hash` | 16 進 64 桁 | テンプレートの内容の SHA-256。`vrsi template show` が表示するものと同じです。テンプレートファイル自体はログにありません |

#### `erase` — 消去イベント
`target`（payload、subject、segment_key、context）、`ref`（ペイロード参照、主体の仮名、または `segment:NNNNNN`）、
`reason`（retention、request、other）、`key_destroyed`。

#### `checkpoint` — セグメントのトレーラー（ストアが書く）
`count`、`last`、任意の `mac`（ゼロトラストのアンカー、§9）。

### 6.3 JSON Schema では表現できない意味規則

1. `item_index.n == len(items)`。`eval.n` は参照先のインデックスの `n` に等しい。ビットセットの長さは `n` に一致する。
2. `eval` は `bits`、`counts`、`scores` のうちちょうど 1 つを持つ。`bits` には `k == 1` が必要。すべてのカウントは ≤ `k`。
3. `stats.n10 + stats.n01 ≤ stats.n`。`base ≠ cand`。`decision.base ≠ decision.artifact`。成果物は自分自身の親ではない。
4. `pd` の整合性（§6.1）。観察モードでは `run.reuse` は空。`ts` と `tns` は一致する。
5. `train_log` には `metrics` か `nonfinite` が必要で、同じ名前が両方に現れてはなりません。`train_end.error` は `outcome` が `error` のときのみ。`train.params.trainable ≤ total`。`session`、`call`、`args`、`result` のいずれかを持つ `tool_call` の `pd` は `pseudo`。
6. `adapter.observes` と `adapter.roles` に同じ値を 2 度入れない。`roles` は `observes` に `model_call` がある場合のみ。
7. `eval.after` と `eval.feedback` は `attempt` ≥ 2 のときのみ。`after` はそのレコード自身の `id` ではない。
   `feedback.items` の長さは `n`。`feedback.hints` には `feedback.items` が必要で、そこで立っているアイテムごとに 1 件を持つ。

## 7. 再利用の意味論

### 7.1 保証

再利用モードは、実行ごと、機能ごとのオプトインです。vRSI は、RSI ループが行う **プル型** のクエリに答えるだけです。ループを
呼び出すことも、ループに何かを送り込むことも、ループを編集することも決してありません。すべてのクエリは不変のスナップショットを
読み、スナップショットと回答のハッシュとともに `read` レコードとして記録されるので、どの回答も再現できます。タイムアウトや
エラーの場合、回答は「助言なし」となり、ループは自分の既定の動作で続行します。

機能: `eval_cache`、`parent_select`、`contrast`、`regression_guard`、`holdout_gate`、`advise`。

### 7.2 分割ごとのリーク規則

| 分割 | クエリが返してよいもの |
|---|---|
| `search` | アイテム ID を含む、アイテムごとの詳細 |
| `dev` | 位置と正誤のみ（アイテム ID なし） |
| `holdout` | `holdout_gate` からの `{"pass": bool}` のみ。予算を消費する |
| その他 | `dev` と同じ扱い |

### 7.3 ホールドアウトの計量

`run.holdout_budget` は、ホールドアウト分割の適応的な使用に上限を設けます。回答された `holdout_gate` は、それぞれ 1 単位を
消費します（`query = holdout_gate` かつ `outcome = ok` の `read` レコード）。予算を使い切ると、クエリは
`budget_exhausted` を返し、それ以降の候補では証拠レベル E4 が得られなくなります。

## 8. 保存時の暗号化（任意、既定はオフ）

* 暗号化されたレコードは、エンベロープ `{"v","t":"enc","seq","prev","kid","ct"}` として書かれます。`seg` と `checkpoint` は
  平文のままです（個人データを持ちません）。`ct` は AEAD(平文 = 正規形の内側レコード) の base64 です。
* アルゴリズム: AES-256-GCM（既定）または ChaCha20-Poly1305。RSA なし。
* ノンス: 4 バイトのビッグエンディアンのセグメント番号 || 8 バイトのビッグエンディアンの `seq`。各セグメントは新しい 256 ビットの
  データ鍵を持つので、1 つの鍵のもとでノンスが再利用されることはありません。
* 関連データ: `ct` を除いたエンベロープの正規形 JSON（バージョン、seq、prev、鍵 ID を束縛します）。
* 鍵の階層: パスフレーズ → Argon2id（t=3、p=4、m=64 MiB。RFC 9106 の第 2 推奨オプション）による KEK。Argon2id が使えない場合は
  scrypt（N=2^17、r=8、p=1）。または 32 バイトの生の鍵ファイル。セグメントごとのデータ鍵は KEK でラップされ
  （AES-256-GCM、AAD `vrsi-dek|store|seg|alg`）、チェーンの外の `keys/NNNNNN.dek` に置かれます。`seg.enc.dek` はそのファイルのハッシュを持ちます。
* 内側レコードの `seq` と `prev` は、エンベロープのものと等しくなければなりません（MUST）。
* `.dek` ファイルを削除すると、そのセグメントは暗号シュレッドされます。チェーンは引き続き検証でき、内容は読めなくなります。
* 暗号化が隠すのは内容であり、レコード数、サイズ、タイミングは隠しません。

## 9. ゼロトラストのアンカー（任意、既定はオフ）

鍵なしのハッシュチェーンは内部の整合性を証明しますが、ディレクトリ全体を書き換えられる攻撃者はそれを再計算できます。
ゼロトラスト厳格モードでは、閉じた各セグメントの `checkpoint.mac` は
`HMAC-SHA256(anchor_key, "vrsi-anchor|" || store_id || "|" || seg || "|" || last)`（16 進）であり、サイドカーは最終的な先頭に対する
同じ MAC を持ちます。アンカー鍵はストアの外に保存しなければなりません（MUST。既定は `~/.config/vrsi/anchor.key`）。鍵を持つ検証器は、
不一致をエラーとして報告しなければなりません（MUST）。厳格な検証器は、MAC のない閉じたセグメントをエラーとして報告しなければなりません（MUST）。
アクティブな（まだ閉じていない）セグメントは、閉じられるまではチェーンによってのみ保護されます。

## 10. エクスポート

| 形式 | レイアウト | 備考 |
|---|---|---|
| JSONL | `records-<since>-<until>.jsonl` | 正規形のレコード、復号済み |
| CSV | `<type>-<since>-<until>.csv` + `schema.{mysql,postgres,sqlite,hive}.sql` | 種別ごとに 1 テーブル。入れ子のオブジェクトは `parent_child` に平坦化。リストは JSON テキスト |
| SQLite | `vrsi.sqlite` | 増分。`vrsi_meta.until` が進捗を記録 |
| Parquet | `<type>/run=<run>/date=<YYYY-MM-DD>/part-<since>-<until>.parquet` | Spark/Hive/Trino 向けの Hive パーティション。`vrsi[parquet]` が必要 |
| Grafana | `grafana-dashboard.json` | Grafana の SQLite データソース用。vRSI が Grafana を実行したり、それに接続したりすることはない |

すべてのエクスポートは、スナップショットの範囲を記した `_manifest.json` を書きます。再取り込みは `id` によって冪等です。鍵とペイロードは
決してエクスポートされません。暗号化ストアのエクスポートには、明示的な `--allow-plaintext` が必要です。

## 11. バージョン管理

* マイナーバージョン（`vrsi/0.x` → `0.y`）は、任意のフィールド、レコード種別、または列挙値（たとえば新しい `artifact.kind`）の追加だけを行えます。名前の変更、型の変更、削除は決してしません。
* 1 つのバージョンの中では検証は厳格なままです。そのバージョンが定義していない列挙値はエラーです。値が追加されるまで、ライターは最も近い定義済みの値
  （`artifact.kind` では `other`）を使わなければならず（MUST）、正確な種別を拡張マップに入れてもかまいません（MAY）。例: `"x": {"org.example/kind": "policy_checkpoint"}`。
* リーダーは、知らない `v` を推測するのではなく、拒否しなければなりません（MUST）。
* 各バージョンには、その JSON Schema と適合性スイートが付属します。設計ノートで議論された 0.1 ドラフトからの追加: `seg`
  ヘッダーレコード、グローバルな `seq`、`x` 拡張マップ、`latent`、ゼロトラストの `mac`/`anchored` フィールド。
* 2026-12-10 に `vrsi/0.1` へ追加（すべて任意）：`eval.attempt`、`eval.after`、`eval.feedback`。これらを含まないログは
  変わらず有効です。その日より前に作られたリーダーは、これらを使うログを拒否します。

## 12. 具体例

`conformance/valid/basic/log/000001.jsonl` の連続する 2 行（それぞれディスク上では物理的に 1 行です）:

```json
{"gen":1,"hash":"sha256:fe221f023205bf17e3047ff94eed1ff70e5c7b1367f43550bca4d081d5aa77ab","id":"019b76da-a812-700a-8000-00000000000b","kind":"prompt","op":"append","parents":["sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882"],"pd":"none","prev":"95821d0606e55fcf3a0451bff7a8bae9d22e6e25537eb6f70a584c8e968b8302","run":"conformance","seq":5,"size":33,"src":"obs","t":"artifact","tns":"1767225600016500000","ts":"2026-01-01T00:00:00.016500000Z","v":"vrsi/0.1"}
{"artifact":"sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882","bits":"SQE=","cost":{"secs":1.25},"evaluator":"exact-match@1","id":"019b76da-a815-700c-8000-00000000000d","index":"019b76da-a809-7004-8000-000000000005","k":1,"mean":0.4444444444444444,"metric":"acc","n":9,"pd":"none","prev":"8624a9ab7f33251e0a9ab54f482cc29054376c2c1652fb13272c5577ec551040","run":"conformance","seed":1,"seq":6,"split":"dev","src":"obs","t":"eval","tns":"1767225600019500000","ts":"2026-01-01T00:00:00.019500000Z","v":"vrsi/0.1"}
```

`eval` 行の `bits` = `SQE=` = バイト `49 01` = `n` = 9 のうち、アイテム {0, 3, 6, 8} が正解。したがって `mean` = 4/9。
2 行目の `prev` は、1 行目のバイト列の SHA-256 です。
