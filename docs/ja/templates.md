# テンプレート：ある種類の RSI ループを接続して表示する

[English](../templates.md) · [简体中文](../zh-CN/templates.md) · **日本語** · [한국어](../ko/templates.md) · [Español](../es/templates.md) · [Deutsch](../de/templates.md) · [Français](../fr/templates.md)

RSI ループはさまざまです。プロンプトを書き換えるもの、重みを学習するもの、ツールを呼び出すエージェントハーネスもあります。**テンプレート**は 1 種類のループを記述します。どのアダプターが報告し、図にどのステージがあるかです。1 つの CSV ファイルで、データだけを持ちます。コードも数式も、特定のマシンに関する情報も含みません。テンプレートを選んでもループは何も変わりません。vRSI はループが報告した内容を記録して表示するだけです。

## 1. テンプレートを使う

```bash
vrsi template list                               # built-in templates and yours
vrsi template show hf-lora                       # sources, adapters on this machine, stages
vrsi template use hf-lora ./store --run exp-1    # record the template for the run
```

`vrsi template use` は実行に `template` レコード（テンプレートの識別子と内容の SHA-256）を書き込みます。レコーダーを自分で呼び出すソースについては、テンプレートが示す報告範囲を `adapter` レコードとして書き込みます。その後、ソースごとに次に行うことを表示します。テンプレートがアダプターをインストールしたりダウンロードしたりすることはありません。

| 表示 | 意味 |
|---|---|
| 組み込み | アダプターは vRSI に同梱されています。実行するコマンドまたは Python の呼び出しが表示されます |
| インストール済み | インストールしたパッケージがアダプターを登録しています。名前を指定したときだけコードを読み込みます：`vrsi.attach(..., allow=["name"])` |
| アダプターなし | このマシンにはそのソースを報告するものがありません。[アダプター SDK](adapter-sdk.md) で作り始めるための `vrsi adapter new ...` コマンドが表示されます。実行は他のソースが報告する内容を引き続き記録します |

Python では `vrsi.attach` が同じことを行い、レコーダーとアダプターのオブジェクトを返します。

```python
import vrsi

with vrsi.attach("hf-lora", "./store", run="exp-1") as run:
    trainer.add_callback(run.adapter("trainer"))   # trainer: your transformers.Trainer
    trainer.train()

with vrsi.attach("generic", "./store", run="exp-2") as run:
    a = run.rec.artifact("prompt v1", kind="prompt")   # run.rec is a vrsi.Recorder in observe mode
```

テンプレートから設定された実行は、ダッシュボードがそのテンプレートで描画します。ボックス、矢印、位置、アイコンはテンプレートから、数値は実行のレコードから得ます（`vrsi serve`、`vrsi report`）。実行が記録した版そのものだけを使い、このマシンにその版がなければその旨を表示し、別の版では描画しません。レコードだけから導いた図は引き続きその下に表示されます。

## 2. 組み込みテンプレート

| テンプレート | ループ | アダプター | 状態 |
|---|---|---|---|
| `generic` | レコーダーを自分で呼び出すループ：提案、候補、評価、比較、判定、採用済み | `record-api` | `experimental` |
| `selftrain` | 自分の次の重みを学習するループ。学習ステージは任意で、Hugging Face のコールバック経由 | `record-api`, `hf-trainer` | `experimental` |
| `hf-lora` | Hugging Face Trainer と LoRA / QLoRA による 1 回の学習。完成したアダプターディレクトリも取り込めます | `hf-trainer`, `peft-dir` | `experimental` |
| `claude-code` | Claude Code セッションのツール呼び出し（結果別） | `claude-code` | `experimental` |
| `sft-data` | ラウンドごとにデータレシピを変える教師ありファインチューニング: データ、学習、重み、評価、判定。学習と評価はファイルから取り込めます | `record-api`, `hf-trainer`, `train-dir`, `scalar-log`, `lm-eval-samples` | `experimental` |
| `kernel-opt` | カーネル最適化: カーネルのバージョン、テスト形状ごとの正しさと遅延、判定、ホールドアウト形状での正しさ（[ガイド](kernel-optimisation.md)） | `record-api` | `experimental` |

6 つとも `experimental` です。使用するアダプターはテスト済みですが（[学習とツール呼び出しの記録](adapters.md)を参照）、特定のフレームワークバージョンに対して最初から最後まで実行したテンプレートはまだありません。`tested_with` にそのバージョンを記したときにだけ `verified` になります。

## 3. 自分のテンプレート

```bash
vrsi template new my-loop --from generic         # your copy, version 1
vrsi template export my-loop my-loop.csv         # edit this file in a spreadsheet or an editor
vrsi template validate my-loop.csv               # lists every problem, saves nothing
vrsi template import my-loop.csv                 # saved as version 2
vrsi template show my-loop --store ./store --run exp-1   # the stages with the numbers of a run
```

自分のテンプレートは自分のディレクトリに置かれます（`VRSI_TEMPLATES`、なければ設定ディレクトリ下の `vrsi/templates`。1 つのコマンドだけなら `--library DIR`）。保存で上書きされることはありません。インポートのたびに新しいファイル `<id>/<number>-<hash>.csv` ができ、番号が最大のものが現行版です。組み込みテンプレートは読み取り専用です。変更するには新しい識別子でコピーしてください。テンプレートの共有は、この CSV ファイル 1 つを送ることです。

## 4. ファイル

セルが `[name]` だけの行がセクションを開始し、次の行がそのセクションのヘッダー、その後の行がデータです。区切り文字はカンマ、セミコロン、タブを受け付け、バイト順マークの有無も問いません。どのロケールの表計算ソフトで保存しても読み込めます。

```
[template]
key,value
format,vrsi-template/1
id,my-loop
name,t_name

[sources]
source,adapter,via,required,observes,roles
loop,record-api,api,yes,artifact eval decision,

[stages]
stage,label,record_type,where,expected,icon,x,y,group
candidate,s_candidate,artifact,,yes,,0,0,
accepted,s_accepted,decision,verdict=accept,optional,,1,0,

[edges]
from,to,kind,label
candidate,accepted,flow,

[tiles]
stage,metric,field,unit,order
candidate,count,,,1

[labels]
key,en,zh-CN,ja,ko,es,de,fr
t_name,My loop,,,,,,
s_candidate,Candidates,,,,,,
s_accepted,Accepted,,,,,,
```

| セクション | 列 | 意味 |
|---|---|---|
| `[template]` | `key,value` | `format`、`id`、`name`（ラベルキー）。任意で `family`、`status`、`tested_with` |
| `[sources]` | `source,adapter,via,required,observes,roles` | ループを観測する場所ごとに 1 行：アダプター名、接続方法、テンプレートに必須かどうか、報告するレコード型（およびモデル呼び出しのロール） |
| `[params]` | `source,param,type,required,default` | ソースの任意の設定：`str`、`int`、`float`、`bool`、`path`。`path` は特定のマシンに属するため既定値を持ちません |
| `[stages]` | `stage,label,record_type,where,expected,icon,x,y,group` | 図のボックス：ボックスが保持するレコード型、任意のフィルター、ループが報告すると期待されるか、位置 |
| `[edges]` | `from,to,kind,label` | ボックス間の矢印：`flow`、`feedback`、`about` |
| `[tiles]` | `stage,metric,field,unit,order` | ボックスに表示する数値：`count`、または数値フィールド 1 つの `latest`、`mean`、`min`、`max`、`sum` |
| `[labels]` | `key,en,zh-CN,ja,ko,es,de,fr` | 表示するすべての文言（最大 7 言語）。英語は必須で、他の言語が空なら英語を表示します |
| `[icons]` | `icon,path` | ステージ用の自分の画像：名前と、自分のマシン上の PNG または JPEG ファイルのパス |
| `[alerts]` | `alert,label,level,on,stage,from,to,metric,field,is,op,value` | ダッシュボードでステージや矢印に印を付けるための自分のルール（4.1 節） |

vRSI にはアイコン一式が同梱されています。組み込みテンプレートを `vrsi template show` で表示すると、`icon` 列に名前が出ます。自分のアイコンを使うには、`[icons]` に名前と PNG または JPEG ファイルのパス（最大 256 KiB。相対パスはテンプレートライブラリからの相対）を 1 行追加し、その名前を `[stages]` で使います。vRSI はファイルを読むだけです。表示できない画像はページ上で示され、既定のアイコンに置き換わります。

### 4.1 自分のルール：`[alerts]`

vRSI は記録して表示するだけです。実行が問題を抱えているかどうかを決めるルールは持たず、組み込みテンプレートにもありません。
ダッシュボードに何かを目立たせたい場合は、自分のテンプレートの `[alerts]` セクションにルールを自分で書きます。すると実行の
ステートマシン（[debugging.md](debugging.md) 11 節）が、各ルールとそれが読み取った数値を一覧にし、成り立っているルールの
ステージまたは矢印に色を付けます。ページには、これらがテンプレートの作者のルールであることが表示されます。ルールが変えるのは
表示だけです。ループを止めたり、通過を判定したり、変更したりすることは決してありません。

ルールは、実行のレコードから**1 つの数値**を読み、**1 つの固定値**と比較し、レベルを 1 つ指定します。

| 列 | 意味 |
|---|---|
| `alert` | ルールの名前。ファイル内で一意 |
| `label` | `[labels]` のキー：ルールに表示する文言 |
| `level` | `info`、`warn`、`alarm`：青、黄、赤。選ぶのはあなたで、vRSI はそこに意味を持たせません |
| `on` | ルールが読むもの：`stage`、`move`、`quiet`、`streak`（下記） |
| `op`、`value` | 比較：`lt` <、`le` ≤、`gt` >、`ge` ≥、`eq` =、`ne` ≠ と、比較する数値 |

| `on` | 読むもの | 使うセル |
|---|---|---|
| `stage` | ステージの数値 1 つ。タイルに表示されるものと同じ | `stage`、`metric`（`count`、`latest`、`mean`、`min`、`max`、`sum`）、`field`（`count` では不要） |
| `move` | ログがあるステージから別のステージへ直接移った回数 | `from`、`to` |
| `quiet` | 実行全体、または 1 つのステージの最新レコードからの経過秒数 | `stage`（任意） |
| `streak` | あるステージの最新レコードのうち、フィールドが指定の文字列であるものが連続している件数。`!text` はその文字列以外すべて | `stage`、`field`、`is` |

その種類のルールが使わないセルは空のままにします。例：

```
[alerts]
alert,label,level,on,stage,from,to,metric,field,is,op,value
low,a_low,warn,stage,evaluate,,,latest,mean,,lt,0.6
rej,a_rej,alarm,streak,decide,,,,verdict,!accept,ge,3
back,a_back,info,move,,evaluate,candidate,,,,gt,0
quiet,a_quiet,alarm,quiet,,,,,,,gt,600
```

1 つ目のルールは、最新の評価の平均が 0.6 未満である間は成り立ちます。2 つ目は、直近 3 件の判定が `accept` でなかったとき。
3 つ目は、評価の直後に新しい候補が続いた時点で。4 つ目は、10 分間レコードが届かなかったときです。

* 数値がまだ存在しないルール（レコードが 0 件の平均など）は、*まだ読むものがない* と表示されます。成り立つとも
  成り立たないとも扱いません。
* `quiet` ルールを評価するのはライブのダッシュボードだけです。読み取った時刻が必要だからです。オフラインレポートと
  さかのぼり用スライダーでは評価しません。このためライブのページは 30 秒ごとにステートマシンを読み直します。
* ラウンド単位のルール（「N ラウンド改善なし」）はありません。データ形式にラウンドを表す名前がないためです。判定に対する
  `streak` が、レコードから言える最も近いものです。
* ルールはテンプレートのバージョンの一部です。ルールが異なるテンプレートはハッシュも異なります。`[alerts]` のない
  テンプレートは、このセクションができる前のハッシュのままです。
* ルールを読むのは、テンプレートを持つマシンのダッシュボードです。中央ノードには送信されません。

## 5. ファイルの規則

- 読み込みは厳格です。未知のセクション、列、キー、レコード型、フィールド、またはファイルが定義していないステージ、ソース、ラベルへの参照があると、ファイル全体が無効になります。無効なファイルからは何も保存されず、すべての問題がセクション、行、列とともに一覧表示されます。
- 表計算ソフトが数式として実行するセル（`=`、`+`、`-`、`@` で始まるもの。全角も含む）は、エスケープせずに拒否します。マイナス記号で始められるのは数値の列だけです。
- `where` は等値比較のみで、そのレコード型のテキストフィールドに対して使います：`role=proposer`、`verdict=accept`、`kind=adapter`。複数の条件は `;` でつなぎます。
- タイルはボックス内のレコードの事実そのものです。`field` はそのレコード型の数値フィールド、または `metrics.loss` のような `map.key` です。値がなければタイルは空で、0 にはなりません。
- 内容ハッシュは行の内容を対象とし、レイアウトは対象外です。区切り文字、引用符、行の順序を変えて保存し直しても変わりません。ログの `template` レコードはこのハッシュを持つため、読み手は実行がどの版で設定されたかを判別できます。
- 上限：1 ファイル 1 MiB、500 ステージ、2000 エッジ、1 セル 2000 文字。

## 6. まだないもの

- ページではまだテンプレートを編集できません。export と import で変更してください。
- GEPA、ACE、OpenEvolve、ShinkaEvolve、LLaMA-Factory のテンプレートはまだありません。必要なアダプターがまだ存在しないためです。
- ループが書き出すファイルのディレクトリを監視するコマンドはまだありません。
