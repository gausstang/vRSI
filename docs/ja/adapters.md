# 学習とツール呼び出しの記録

[English](../adapters.md) · [简体中文](../zh-CN/adapters.md) · **日本語** · [한국어](../ko/adapters.md) · [Español](../es/adapters.md) · [Deutsch](../de/adapters.md) · [Français](../fr/adapters.md)

vRSI は候補、評価、決定に加えて、RSI ループの 2 つの部分を記録します。重みがどう学習されたか、そしてエージェントがどのツールを呼び出したかです。どちらのアダプターも読み取るだけです。報告された事実だけを保存し、内容は保存しません。記録の問題が学習やエージェントを止めることもありません。レコード形式は[データ形式 §6.2](data-format.md)を参照してください。

## 1. 学習: フルファインチューニング、LoRA、QLoRA

### 1.1 Hugging Face `Trainer` をライブで記録

```python
import vrsi
from vrsi.adapters.hf import trainer_callback

rec = vrsi.Recorder("./vrsi-store", run="sft-1")
base = rec.artifact(hash="sha256:...", kind="weights")   # optional
cb = trainer_callback(rec, base=base)
trainer = Trainer(model=model, args=args, train_dataset=ds, callbacks=[cb])
trainer.train()
model.save_pretrained("out/adapter")
cb.record_output("out/adapter")
rec.close()
```

同じコールバックは `SFTTrainer`（TRL）や、`Trainer` を使うツールでも動きます。書き込む内容:

* 学習開始時に `train` レコード 1 件: `model.peft_config` から読んだアダプター設定（手法、ランク、alpha、dropout、対象モジュール）、`model.config.quantization_config` から読んだ量子化、ハイパーパラメータ、サンプル数、全パラメータ数と学習対象パラメータ数、デバイス、ライブラリのバージョン。
* トレーナーがログを出すたびに `train_log` レコード 1 件: 損失、学習率、勾配ノルム、評価指標。NaN や無限大の値は名前を `nonfinite` に残します。
* 保存されたチェックポイントのうち単一の重みファイルであるものごとに `artifact` レコード 1 件（種類は `adapter` または `weights`）。`train` フィールドで学習に紐づきます。
* 学習終了時に `train_end` レコード 1 件。例外で終わった学習では書かれず、ダッシュボードは終了記録のない学習として表示します。

### 1.2 学習済みのアダプターディレクトリ

```bash
vrsi import-adapter STORE path/to/adapter --run sft-1 [--quant-bits 4] [--base sha256:...] [--label NAME]
```

`adapter_config.json` を読み、重みファイルのハッシュを計算し、ツールが `trainer_state.json` を残していれば損失曲線を取り込みます。学習ライブラリは不要なので、PEFT、LLaMA-Factory、Axolotl、Unsloth など PEFT のレイアウトで保存するツールのアダプターに対応します。書き込むレコードはすべて取り込み（`src` = `imp`）と記されます。`training_args.bin` は pickle なので開きません。

**QLoRA。** アダプターディレクトリには、学習時にベースモデルを量子化したかどうかは書かれていません。QLoRA のアダプターは LoRA のものと同じに見えます。vRSI が量子化を記録するのは、コールバックがライブで観測した場合か、`--quant-bits` を指定した場合だけです。どちらもなければ `quant` フィールドは存在せず、それは「量子化なし」ではなく「記録なし」を意味します。

### 1.3 学習済みのフルファインチューニングのディレクトリ

```bash
vrsi import-train STORE path/to/output --run sft-1 [--base-model NAME] [--base sha256:...] [--label NAME]
```

すべての重みを更新した学習（アダプターなし）のためのものです。重みファイル（`model.safetensors` または `pytorch_model.bin`）のハッシュを計算し、`trainer_state.json` から損失曲線をインポートします。Hugging Face `Trainer` はこのファイルを各 `checkpoint-<step>` ディレクトリに書くため、指定したディレクトリに無い場合は番号が最も大きいチェックポイントの状態を読み、どのファイルを読んだかをコマンドが表示します。ディレクトリにはベースモデルの名前がありません。`--base-model` を渡してください。古いバージョンの transformers はモデルを読み込んだパスを `config.json` に書いていました。それがあり、名前を渡さなかった場合は、その値を使い「推定」と記録します。`adapter_config.json` があるディレクトリは受け付けません。`import-adapter` を使ってください。

### 1.4 ステップごとの数値のログ（JSONL または CSV）

```bash
vrsi import-scalars STORE train_log.jsonl --run sft-1 [--step iteration] [--epoch epoch] [--columns loss,lr]
                    [--trainer megatron-lm] [--base-model NAME] [--train ID]
```

独自のログを書くツール（Megatron-LM、自作のループ）のためのものです。数値を JSONL（1 行に 1 オブジェクト）または CSV（ヘッダー行あり、`.tsv` はタブ区切り）に書き出し、そのファイルをインポートします。1 つの列がステップです（`step`、または `--step` で指定した列）。値が数値であるその他の列はすべて `train_log` レコードの指標になります。文字列、空のセル、入れ子の値は取り込みません。0 以上の整数のステップ番号がない行はスキップして数え、コマンドがその数を表示します。

`--train` を付けない場合は、指定した内容（`--trainer`、`--base-model`、`--base`、`--label`）で新しい `train` レコードを書きます。ファイル自体は学習の設定を何も示しません。`--train ID` を付けると、数値はその学習に追加されます。たとえば学習ログに加えて評価ログを追加できます。TensorBoard のイベントファイルと Weights & Biases の実行は読みません。

### 1.5 その他の学習ループ

```python
tr = rec.train(base=base, peft={"type": "LORA", "r": 16, "alpha": 32, "targets": ["q_proj", "v_proj"]},
               quant={"bits": 4, "type": "nf4"}, hp={"lr": 2e-4, "batch": 8}, data={"n": len(examples)})
for step, loss in loop():
    rec.train_log(tr, step, {"loss": loss})
rec.train_end(tr, steps=step)
rec.artifact(adapter_bytes, kind="adapter", parents=[base], op="train", train=tr)
```

### 1.6 制限

* 学習中は 1 GiB を超える重みファイルのハッシュを計算しません。ハッシュ計算が学習ループを止めるためです（`hash_limit` で変更可）。そのチェックポイントには artifact レコードができません。複数ファイルに分かれた重みもハッシュしません。
* ベースの重みは自動ではハッシュしません。記録済みなら `base=` を渡してください。
* ローカルのモデルパスは最後の要素だけを保存するので、ユーザー名を含むディレクトリはログに入りません。
* transformers 5.27 と peft 0.22 で、CPU 上の実際の LoRA 学習によりテスト済みです。bitsandbytes モデルの量子化の読み取りは設定オブジェクトに対してテストしており、GPU 上ではまだ実行していません。
* `import-train` と `import-scalars` は `train_end` レコードを書きません。ディレクトリやログファイルからは学習がどう終わったかが分からないためです。
* `import-train` は実際のフルファインチューニングの出力ディレクトリでテスト済みです（transformers 5.27、CPU）。
* ダッシュボードは `loss` という名前の指標から損失曲線を描きます。別の名前（たとえば `lm loss`）のログはすべて保存され数えられますが、曲線は描かれません。

## 2. エージェントハーネスのツール呼び出し

### 2.1 Claude Code

```bash
vrsi hook claude-code STORE --settings [--run NAME]   # creates the store, prints the settings
vrsi hook claude-code STORE --flush  [--run NAME]     # write waiting tool calls into the log now
```

表示された `hooks` ブロックを `.claude/settings.json`（プロジェクト）または `~/.claude/settings.json` に統合します。以後:

* `PostToolUse`、`PostToolUseFailure`、`PermissionDenied` がそれぞれ `tool_call` レコードを 1 件作り、結果は `ok`、`error`、`denied` になります。
* レコードにはツール名、MCP サーバー、エージェントの種類、結果、Claude Code が計測した所要時間、入力と結果のサイズ、そして入力、結果、セッション id、呼び出し id の鍵付きハッシュが入ります。入力、結果、作業ディレクトリ、トランスクリプトのパスは保存しません。
* フックのプロセスは、用意したレコードをストア内の `spool/` に追記するだけです（約 50 ミリ秒、バックグラウンド）。Claude がターンを終えたとき（`Stop`）またはセッション終了時（`SessionEnd`）に、待機中のレコードをハッシュチェーン付きログへ 1 セグメントで書き込みます。それまではログ、ダッシュボード、エクスポートに現れません。`--flush` ですぐに書き込めます。
* フックは何も出力せず、常に終了コード 0 で終わり、`async` として登録されるため、ツール呼び出しを止めたり変えたりできません。失敗はストアの `hook-errors.log` に 1 行で残ります。

これらのフックイベントでは観測できず、記録されないもの: 実行中にユーザーがキャンセルした呼び出し、権限ダイアログでユーザーが拒否した呼び出し、フックが動く前に拒否された呼び出し（未知のツール、不正な入力）。フックは暗号化ストアに対応していません。

### 2.2 Python のエージェントループや他のハーネス

```python
@rec.tool(server="local")            # returns and raises exactly what the tool does
def search(query): ...

rec.tool_call("search", harness="my-agent", outcome="ok", session=sid, call=cid,
              args=arguments, result=output, latency_ms=12.5)
```

`args` と `result` はストアの鍵でハッシュ化し、サイズを測ったうえで破棄します。正規の JSON 形式にできないデータでは、ハッシュとサイズを記録しません。

### 2.3 制限

* 既製のフックアダプターがあるのは Claude Code だけです。他のハーネスでは、自前のフックやプラグインから `rec.tool_call` を呼びます。
* ストアの書き込み手は同時に 1 つです。フックには専用のストアを指定し、実行中のループが書き込んでいるストアは指定しないでください。書き込み時にストアが使用中なら、スプールは次回まで残ります。
* ツール名はそのまま保存します。自分で定義するツール名に個人データを入れないでください。

## 3. 評価結果

### 3.1 lm-evaluation-harness

```bash
lm_eval --model ... --tasks TASK --output_path out --log_samples
vrsi import-lm-eval STORE out/.../samples_TASK_<time>.jsonl --run sft-1 --artifact sha256:... --split dev
                    [--filter NAME] [--scores] [--task NAME]
```

指定したアーティファクト（評価された重みまたはアダプター）について、指標ごとに 1 つの `eval` レコードを、各文書の結果とともに書きます。そのアーティファクトは、たとえば `import-train` によって、すでにその実行に記録されている必要があります。各行から読むのは `doc_id`、フィルター名、指標の値だけです。文書、プロンプト、回答はログに入らず、文書 id は他のアイテム id と同じく鍵付きハッシュとして保存されます。

* `--split` は必須です。これらの文書が選択に使われた（`dev`）のか取り置かれた（`holdout`）のかは、ファイルからは分かりません。
* 値がすべて 0 か 1 の指標は文書ごとの合否として、それ以外は文書ごとのスコアとして記録します。`--scores` を付けるとすべての指標をスコアとして記録します。
* lm-eval のフィルターが `none` 以外の場合、指標は `metric@filter` として記録します。
* 文書ごとに単一の数値を持たない指標（`bleu`、`perplexity`）は除外し、出力に名前を表示します。コーパス単位の値は lm-eval の `results_*.json` にあり、このファイルは読みません。
* lm-eval 0.4.13 が書いたファイルで確認済みです。

### 3.2 制限

* OpenCompass の結果ディレクトリはまだ読めません。どの評価器も `rec.eval` で記録できます。
