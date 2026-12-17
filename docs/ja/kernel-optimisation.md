# カーネル最適化ループを記録する

[English](../kernel-optimisation.md) · [简体中文](../zh-CN/kernel-optimisation.md) · **日本語** · [한국어](../ko/kernel-optimisation.md) · [Español](../es/kernel-optimisation.md) · [Deutsch](../de/kernel-optimisation.md) · [Français](../fr/kernel-optimisation.md)

カーネル最適化ループは、候補カーネルを書き（手作業、言語モデル、または探索で）、正しさと速さを測り、良ければ残し、残したカーネルから次の回を始めます。これはプロンプトやスキルの最適化と同じループなので、vRSI は既存のレコードで記録できます。このページは、どの事実をどのレコードに入れるかと、自分のベンチマークハーネスに加える数行を示します。CPU でも NVIDIA GPU でも動く完全な例は [examples/kernel_opt](../../examples/kernel_opt/README.md) にあります。

vRSI はカーネルをコンパイル、実行、計時、検査せず、PyTorch、Triton、CUDA への依存も加えません。測るのはハーネスです。vRSI は測った結果を記録し、あとからどの数値もテスト形状までたどれ、ハッシュチェーンで確かめられるようにします。

## 1. どの事実をどのレコードに入れるか

| 事実 | レコード | 補足 |
|---|---|---|
| テストケース（形状、データ型、入力範囲） | `item_index`、分割ごとに 1 つ | ケースごとに公開 ID、例 `M4096_N4096_K4096_bf16`。`public=True` で ID を平文で保存 |
| 探索が選択に使うケース | 分割 `dev` | |
| 探索が選択に決して使わないケース | 分割 `holdout` | vRSI のホールドアウト予算とリーク規則が他のループと同じく適用されます |
| カーネルの 1 バージョン | `artifact`、`kind="code"` | 内容はカーネルのソースとビルドオプション。保存するのは SHA-256 とサイズだけで、ソースは保存しません。`parents` に元のバージョン、`op` に変更を記します |
| ケースごとの正誤 | `eval`、指標 `correct` | インデックスに並びをそろえた真偽値のリスト |
| ケースごとの数値誤差 | `eval`、指標 `max_abs_err` | 任意。有限の値があるケースだけを記録（ケース ID から値への対応） |
| ケースごとの速さ | `eval`、指標 `latency_us` | `lower_is_better` と宣言し、比較で短い時間が改善として数えられるようにします |
| 誰が測ったか | 各 `eval` の `evaluator` | ハーネスとマシンをまとめた 1 つの ID：ベンチマークスクリプトのハッシュ + GPU + ドライバー + ライブラリのバージョン |
| 残すか捨てるか | `decision` | ループの判定と理由。`base` と `metric` を渡すと、親との対応比較も記録されます |

1 つの `eval` レコードは 1 つの指標を持つので、カーネル 1 回の評価で `eval` レコードは 2 つか 3 つになります。

## 2. ハーネスに加える行

```python
import vrsi

METRICS = [{"name": "correct", "lower_is_better": False, "score_type": "binary"},
           {"name": "latency_us", "lower_is_better": True, "score_type": "continuous"}]
CASES = ["M1024_N1024_K1024_bf16", "M4096_N4096_K4096_bf16", "M8192_N1024_K4096_bf16"]
EVALUATOR = "gemm-bench-3f9a1c2e|RTX 5070 Ti|570.153|torch 2.9|triton 3.5"   # your harness + machine

with vrsi.attach("kernel-opt", "./store", run="gemm-search-1", metrics=METRICS) as run:
    rec = run.rec
    dev = rec.item_index("dev", CASES, public=True)
    start = rec.artifact(start_source, kind="code")
    for source, parent, change in my_search():                  # your proposer
        h = rec.artifact(source, kind="code", parents=[parent], op=change)
        ok, latency = my_bench(source, CASES)                   # your harness: lists aligned with CASES
        rec.eval(h, dev, ok, metric="correct", evaluator=EVALUATOR)
        rec.eval(h, dev, latency, metric="latency_us", evaluator=EVALUATOR)
        keep = all(ok) and my_gate(latency)                     # your rule, not vRSI's
        rec.decide(h, "accept" if keep else "reject", base=parent, metric="latency_us",
                   gate="correct-and-faster", reason="your reason in words")
```

`vrsi.attach("kernel-opt", ...)` は、このランが組み込みテンプレート `kernel-opt` を使うことを記録します。ダッシュボードはその図を描きます：カーネルのバージョン、dev ケースでの正しさと遅延、比較、判定、採用と不採用、そしてホールドアウトケースでの正しさです。テンプレートを使わない場合は、同じ `metrics` で `vrsi.Recorder` を作ります。レコードは同じです。

ソースを vRSI にまったく渡せない場合は、自分でハッシュを計算して `rec.artifact(hash="sha256:<hex>", kind="code", ...)` を渡します。

## 3. 何が見えるか

- **平均では速いが 1 つのケースで誤るカーネル。** `vrsi items STORE --metric correct` はすべての評価のすべてのケースを並べます。ダッシュボードの項目表も同じです。平均の高速化が、正から誤に変わったケースを隠すことはありません。
- **dev ケースでは速く、ホールドアウトケースではそうでない。** 開始カーネルと残したカーネルをホールドアウト分割で評価します。`vrsi items STORE --metric latency_us --split holdout` と両者の比較がケースごとに示します。
- **ハーネスやマシンの変更。** 比較する 2 つの評価が異なる評価者を名乗るとき、vRSI はダッシュボード、レポート、`vrsi compare`、`vrsi items` で警告します。探索中に書き換えられたベンチマークスクリプトや、別の GPU やドライバーに移ったランは、高速化として通らずに表に出ます。これは評価者 ID がスクリプトやマシンの変更とともに変わる場合にだけ働くので、上のようにスクリプトのハッシュとデバイスから作ってください。
- **すべてのカーネルの系譜**：どのバージョンから、どの変更で作られたか、その正しさと速さ。

## 4. 制限

- vRSI はハーネスが報告したものを記録します。測定が妥当か（ウォームアップ、クロック固定、入力のキャッシュ、正誤判定の許容誤差）はハーネスの責任です。
- 遅延を記録するのは、このループではそれが最適化される得点だからです。vRSI は学習やサービングのシステムの性能を観測しません。
- テンプレートは `experimental` です。`examples/kernel_opt` の例では実行しましたが、名前のあるカーネル探索フレームワークではまだ実行していません。
