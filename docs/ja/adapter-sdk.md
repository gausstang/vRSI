# アダプター SDK：自分のループを vRSI につなぐ

[English](../adapter-sdk.md) · [简体中文](../zh-CN/adapter-sdk.md) · **日本語** · [한국어](../ko/adapter-sdk.md) · [Español](../es/adapter-sdk.md) · [Deutsch](../de/adapter-sdk.md) · [Français](../fr/adapter-sdk.md)

アダプターは RSI ループの横に立ち、ループが行ったことを報告します。ループには決して参加しません。この SDK を使うと、アダプターは小さなクラス 1 つで書けます。何が見えるかを宣言し、ループのイベントごとにメソッドを 1 つ書き、規則を守っているかをテストキットで確認します。vRSI に同梱のアダプターは[学習とツール呼び出しの記録](adapters.md)を参照してください。

## 1. 2 つのコマンドで始める

```bash
vrsi adapter new my-loop          # writes my_loop_adapter.py and test_my_loop_adapter.py
python test_my_loop_adapter.py    # or: pytest test_my_loop_adapter.py
```

```text
declaration              pass
loop_repeatable          pass
same_result              pass
no_errors                pass
log_valid                pass
declared_types           pass
numbers_match            pass
survives_write_failure   pass
survives_missing_store   pass
no_network               pass
```

生成されたテストは、小さな代役のループでそのまま通ります。残る作業は、代役のループを自分のループの呼び出しに置き換え、ループが報告する内容をフックに書くことです。

## 2. アダプタークラス

```python
from vrsi.sdk import Adapter

class MyLoopAdapter(Adapter):
    name = "my-loop"
    via = "callback"                              # callback | files | protocol | api
    observes = ("artifact", "eval", "decision")   # what this adapter can report

    def on_start(self, item_ids):
        self.dev = self.rec.item_index("dev", item_ids)

    def on_candidate(self, text, parent_text, results, accepted):
        parent = self.rec.artifact(parent_text, kind="prompt")
        cand = self.rec.artifact(text, kind="prompt", parents=[parent])
        self.rec.eval(cand, self.dev, results, metric="acc")
        self.rec.decide(cand, "accept" if accepted else "reject", base=parent, metric="acc")
```

フックの中では `self.rec` が `vrsi.Recorder` です。ライブラリの記録用の呼び出しはすべて使えます。アダプターに渡したキーワード引数はレコーダーに渡されます（`run`、`name`、`metrics`、`labels`、`seed`、`background`、`encrypt` など）。

| 属性 | 意味 |
|---|---|
| `name` | 短い識別子。ログに書かれます |
| `via` | アダプターの接続先：`callback`（フレームワークのコールバック）、`files`（ループが書き出すファイル）、`protocol`（ループとサービスの間の通信）、`api`（ループ自身が行う呼び出し） |
| `observes` | 報告するレコード型：`artifact`、`eval`、`decision`、`model_call`、`latent`、`train`、`train_log`、`train_end`、`tool_call`、`run_end` |
| `roles` | 任意。`model_call` と併用：`proposer`、`evaluator`、`judge`、`other` |
| `version` | 任意のバージョン文字列 |
| `source` | `"obs"`（既定）は実行中のループを観測するアダプター、`"imp"` は終了したループが残したものを読むアダプター |

## 3. 契約

- **バイパスのみ。** アダプターは observe モードで記録し、reuse モードは拒否します。すべての `on_...` メソッドは、本体が何を返しても `None` を返すので、ループには何も戻りません。
- **障害はループに届きません。** `on_...` メソッド内の例外、ディスクの空き不足、開けないストアは、ログに書かれ `adapter.errors` に数えられるだけで、ループは続きます。`strict=True` では例外を送出します。開発中に使ってください。
- **観測範囲の宣言。** `observes` は `adapter` レコードとしてログに書かれます（[データ形式 §6.2](data-format.md)）。列挙されていない段階はアダプターの観測範囲の外です。列挙されているのにレコードがない段階は、何も報告されなかったということです。ダッシュボードはこの 2 つを区別でき、推測する必要がありません。
- フックは通常のメソッドでなければなりません。`async def` とジェネレーターはクラス定義時に拒否されます。名前が `on_...` で始まらないメソッドは通常のメソッドで、この保護はありません。

## 4. ループへの接続

**ループにコールバックがある、またはループを編集できる場合：** フックを呼び出します。

```python
adapter = MyLoopAdapter("./vrsi-store", run="exp-1")
adapter.on_start(item_ids)
for ... in my_loop:
    adapter.on_candidate(text, parent_text, results, accepted)
adapter.close()
```

**ループにコールバックがない場合：** ループの関数をラップします。ラッパーは関数の結果をそのまま返し、その後で報告します。関数の例外はそのまま伝わり、報告されません。

```python
loop.evaluate = adapter.watch(loop.evaluate, adapter.on_evaluated)
# on_evaluated(result, *args, **kwargs) is called after each loop.evaluate(*args, **kwargs)
```

**ループが終了していてファイルだけが残っている場合：** `via = "files"` と `source = "imp"` を設定し、ファイルを読んでフックを呼び出します。すべてのレコードがインポート済みとして記録されます。

**1 つの実行に複数のアダプターがある場合：** 1 つのレコーダーを共有し、それぞれが自分の宣言を書きます。

```python
with vrsi.Recorder("./vrsi-store", run="exp-1") as rec:
    loop_adapter = MyLoopAdapter(rec)
    trainer_cb = vrsi.adapters.hf.trainer_callback(rec)
```

## 5. テストキット

```python
from vrsi.sdk.testing import check_adapter

def run_loop(adapter):                 # adapter is None or a started MyLoopAdapter
    return my_loop(seed=0, adapter=adapter)        # the loop's own outcome, plain data

def expected(outcome):                 # optional: what the log must hold
    return {"records": {"eval": len(outcome)},
            "verdicts": {"accept": sum(1 for o in outcome if o.accepted)},
            "means": [o.score for o in outcome]}

def test_my_adapter():
    check_adapter(MyLoopAdapter, run_loop, expect=expected).assert_ok()
```

キットは実行同士を比較するので、`run_loop` は再現可能（シード固定）でなければなりません。キットはループを、アダプターなし、アダプターあり、すべての書き込みが失敗する状態、実行の途中から書き込みが失敗する状態、ストアを開けない状態で実行します。

| チェック | 成り立つべきこと |
|---|---|
| `declaration` | クラス属性が有効な宣言である |
| `loop_repeatable` | アダプターなしの 2 回の実行が同じ結果を返す |
| `same_result` | アダプターありの実行が同じ結果を返す |
| `no_errors` | アダプターが起動し、障害を 1 件も数えていない |
| `log_valid` | 書き出されたストアが `vrsi verify` に合格する |
| `declared_types` | 宣言したレコード型とモデル呼び出しの役割をすべて書き、宣言していないものは書いていない |
| `numbers_match` | ログの件数と平均が、ループ自身の報告と一致する（`expect` を渡した場合のみ） |
| `survives_write_failure` | 書き込み失敗時：同じ結果、例外なし、障害が数えられている |
| `survives_missing_store` | ストアを開けない場合：同じ結果 |
| `no_network` | アダプターが、マシンの外に出る接続や名前解決を追加していない |

`print(report)` は §1 の表と、アダプターありとなしでのループ 1 回の所要時間を表示します。`workdir=` を指定すると、書き出されたストアが確認用に残ります。

## 6. アダプターを独立したパッケージとして配布する

アダプターを vRSI のリポジトリに置く必要はありません。クラスをエントリポイントグループ `vrsi.adapters` に登録します。

```toml
[project.entry-points."vrsi.adapters"]
my-loop = "my_package.adapter:MyLoopAdapter"
```

```bash
vrsi adapter list                 # reads package metadata; runs no adapter code
```

```python
from vrsi import sdk
sdk.installed()                   # [{"name": "my-loop", "target": "...", "package": "...", ...}]
cls = sdk.load("my-loop")         # imports the package that registered it
```

一覧表示はパッケージのメタデータを読むだけです。`sdk.load()` はパッケージをインポートするので、自分でインストールすると決めたパッケージに対してだけ呼び出してください。

## 7. 宣言を読む

```python
from vrsi.sdk import declared
declared(view, run)
# {"adapters": [...], "observes": ["artifact", "decision", "eval"], "roles": None}   or None
```

ビューアーやツール向けです。`None` は、その実行に宣言がないことを意味します。観測範囲については何も分かりません。アダプターが役割を指定せずにモデル呼び出しを報告する場合、`roles` は `None` です。ダッシュボードの要約では同じオブジェクトが `adapters` に入ります。

## 8. 制限

- コールバックもファイルも標準プロトコルもなく、ラップできるコードもない閉じた環境は観測できません。その内部から記録 API を呼び出すしか方法がありません。
- キットが示すのは、キットが行った実行においてアダプターがループを変えなかったということです。これはテストであり、証明ではありません。
- `no_network` は、同じプロセス内で Python の `socket` モジュールを通じて行われた接続と名前解決を数えます。子プロセスやネイティブライブラリの通信は見えません。
- vRSI 同梱のアダプター（`hf-trainer`、`peft-dir`、`claude-code`）は宣言を書きますが、まだ `Adapter` のサブクラスではありません。
