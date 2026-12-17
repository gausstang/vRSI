# クイックスタート

[English](../quickstart.md) · [简体中文](../zh-CN/quickstart.md) · **日本語** · [한국어](../ko/quickstart.md) · [Español](../es/quickstart.md) · [Deutsch](../de/quickstart.md) · [Français](../fr/quickstart.md)

どのノートパソコンでも 5 分です。必要なのは Python 3.8 以降だけで、GPU もローカルモデルも API キーも要りません。
vRSI 自身がモデルを呼び出すことはありません。モデルを呼び出すのはあなたのループで（API でもほかの方法でも構いません）、
その結果を vRSI に渡します。

このページのコマンドはすべて、2026-12-17 に Linux・Python 3.13 上の vRSI 0.1.0a5 で実行しました。

## 1. インストール

どれか一つを選んでください。このバージョンはアルファ版なので、pip と uv にはプレリリースを受け入れるよう指定する
必要があります。

```bash
pip install --pre vrsi
uv pip install --prerelease=allow vrsi
```

Node.js を使う方は任意で `npm install @vrsi/vrsi` も使えます。検証ツールと同じ `vrsi` コマンドが入ります
（`npx vrsi ...` として実行）。`verify` は Node.js で動き、それ以外のコマンドは Python パッケージに渡されるので、
Python パッケージもインストールしておく必要があります。

インストールを確認します。

```bash
vrsi doctor
```

バージョン、プラットフォーム、最後に `ok` が表示されます。

## 2. シミュレーションの実行を見る

```bash
vrsi demo ./demo-store
vrsi verify ./demo-store
```

`demo` はプロンプトを改善するループのシミュレーション実行を書き込みます（合成データで、シミュレーションと明記
されます）。`verify` はハッシュチェーンを検査し、`OK: 264 records in 1 segments, head ...` と表示します。

## 3. ダッシュボードを開く

```bash
vrsi serve ./demo-store
```

表示されたアドレス（`http://127.0.0.1:PORT/`）を同じマシンのブラウザーで開き、ユーザー名 `admin`、パスワード
`admin` でログインします。ページ下部の *アカウント* で **両方をすぐに変更してください**。新しいパスワードは 8 文字
以上必要です。変更するまでページと端末に警告が出ます。ダッシュボードはこのマシンだけで待ち受け、データは一切
変更しません。Ctrl+C で止めます。

## 4. オフラインのレポートを書き出す

```bash
vrsi report ./demo-store --out report.html
```

サーバーもネットワークもなしで開ける HTML ファイル一つです。

## 5. 同じ項目を評価をまたいで追う

```bash
vrsi items ./demo-store --metric acc
```

評価ごとに、ログの順で、候補、その平均、決定、直前の評価と比べて上がった項目と下がった項目の数を示します。
その下には、最初と最後の結果で分けた項目のグループ（たとえば「最初は不正解、最後は正解」）が並びます。
このバージョンでは `--metric` が必須です。`acc` はデモのメトリクスです。

## 6. 自分のループを記録する

`loop.py` として保存して実行します。二つの結果リストは、あなた自身の評価器が返すものの代わりです。

```python
import vrsi

item_ids = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]
prompt_v1, prompt_v2 = "Answer briefly.", "Think step by step, then answer."
results_v1 = [True, False, False, True, False, True, False, False]   # one result per item, from YOUR evaluator
results_v2 = [True, True, False, True, True, True, False, True]

with vrsi.Recorder("./my-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                     # ids are stored as pseudonyms, never as text
    parent = rec.artifact(prompt_v1, kind="prompt")           # only the SHA-256 is stored, never the prompt
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)

    facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # n, scores, gained, lost, p, ci
    accept = facts["effect"] > 0                              # your loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

```bash
python loop.py
vrsi verify ./my-store
vrsi items ./my-store --metric acc
vrsi serve ./my-store
```

`items` は二つの評価と「最初は不正解、最後は正解が 3 件」を報告します。

ループが API 経由でモデルを呼び出す場合は、`with` ブロックの中で呼び出しのたびに一行追加します。保存されるのは
プロバイダー、モデル名、トークン数だけで、メッセージは保存されません。

```python
response = client.messages.create(...)                  # your own call, here with the Anthropic SDK
rec.model_call("anthropic", "your-model-name", response=response)

response = client.chat.completions.create(...)          # or with the OpenAI SDK
rec.model_call("openai", "your-model-name", response=response)
```

## 7. プログラムが複数のプロセスを動かす場合

**一つのストアに書き込み手は一つ。** 書き込み用にストアを開けるのは、同時に一つの `Recorder` だけです。vRSI は
ストア内のファイル `.lock` のロックでこれを強制します。各レコードには、欠番のない一本の連番（`seq`）の次の番号と、
直前のレコードのハッシュが付くからです。書き込み手が二つあれば、同じ番号が二度作られてしまいます。

**記録するのは決定するプロセス。** それは制御ループ、つまり候補を作り、その結果を集め、採用か却下かを決める
プロセスです。ワーカー、評価用のサブプロセス、モデルサーバーはストアを開きません。結果（項目ごとの結果、トークン数）
を制御プロセスに返し、制御プロセスが `rec.eval(...)` と `rec.model_call(...)` で記録します。制御プロセス内の
スレッドは、その一つの `Recorder` を共有して構いません。

```python
from concurrent.futures import ProcessPoolExecutor
import vrsi

ITEMS = ["q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8"]

def score(job):                       # runs in a worker process: no vRSI here
    prompt, item = job
    return my_evaluator(prompt, item)  # YOUR evaluator, returns True or False

def evaluate(pool, prompt):
    return list(pool.map(score, [(prompt, item) for item in ITEMS]))

if __name__ == "__main__":            # the control process: the only one that records
    with ProcessPoolExecutor() as pool, \
         vrsi.Recorder("./my-store", run="exp-1",
                       metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
        dev = rec.item_index("dev", ITEMS)
        base = rec.artifact("Answer briefly.", kind="prompt")
        rec.eval(base, dev, evaluate(pool, "Answer briefly."), metric="acc", seed=1)
        # ... new candidates, rec.eval(...), rec.decide(...) as in section 6
```

**二つ目の書き込み手は拒否され、統合されることはありません。** 同じストアに対する二つ目の `Recorder` は、別の
プロセスでも同じプロセスでも、すぐに次のエラーで失敗します。

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked` は `vrsi.StoreError` のサブクラスです。何も書き込まれません。ロックは最初の `Recorder` を閉じたとき、
またはそのプロセスが終了したとき（クラッシュ後も含む）に解放されます。その後はストアを再び開くことができ、新しい
レコードは同じ連番を続けます。読むことは書くことではありません。`vrsi serve`、`verify`、`report`、`items`、
`metrics`、`vrsi-center uplink` は、ループが書き込んでいる最中のストアも読めます。

**`Recorder` は、それを開いたプロセスでしか書き込みません。** Linux の `multiprocessing` は既定でワーカーを `fork`
で起動し、そうして生まれた子プロセスは親の開いている `Recorder` をロックごと受け継ぎます。子がそのコピーを通して
書き込もうとすると拒否されます。そうしなければ二つのプロセスが同じ連番を書き、ハッシュチェーンが壊れるからです。

```
vrsi.core.store.StoreLocked: this store writer belongs to process 4101; process 4117 cannot write through it. ...
```

書き込めないほかのレコードと同じく、`Recorder` はこれを `rec.errors` に数え、ログに残し、ループを続けさせます。
`strict=True` ならエラーが送出されます。ストアには何も届かず、子でコピーを閉じても親のロックとレコードはそのまま
です。上の例のように、制御プロセスで記録してください。

**独立した複数のループには、それぞれ一つのストア。** 二つの実験や GPU ごとのループには、それぞれ専用の
ディレクトリを使います：`vrsi.Recorder("./store-a", ...)` と `vrsi.Recorder("./store-b", ...)`。一つのページで
見るには、ストアごとに `vrsi-center uplink` を一つと中央ノードを一つ起動します（[ガイド](center.md)）。中央ノードは
各ストアの数値を並べて表示します。

このバージョンでは、複数のプロセスが一つのストアに書き込むことはサポートしていません。

## このバージョンでできないこと

* ロボット、身体性のある視覚言語行動モデル、エッジデバイス：予約済みのインターフェースのみで、実装はありません。
* 固定の評価がないオープンエンドなループは記録できますが、それ専用のビューはダッシュボードにありません。
* ダッシュボードはストア全体をメモリに保持します（候補あたり約 35 KB）。
* vRSI はループに代わって判定することも決定することも決してありません。

完全な一覧は [README](../../README.ja.md#vrsi-にできることできないこと) にあります。

## 次に読むもの

[インストールの詳細](installation.md) · [学習とツール呼び出し](adapters.md) · [テンプレート](templates.md) ·
[コーディングアシスタント用スキル](coding-tools.md) · [デバッグ](debugging.md) · [セキュリティ](security.md) ·
[製品カード](spec-card.md) · [FAQ](faq.md)
