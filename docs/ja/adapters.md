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

## 4. ループの実験ログ

### 4.1 autoresearch ループ

autoresearch ループは、コーディングエージェントにプログラムを変更させ、ベンチマークを 1 回実行させ、数値が良くなったら変更を保持させます。そのログは事後に取り込みます。

```bash
vrsi import-autoresearch STORE results.tsv     --run NAME [--metric COLUMN] [--higher-is-better] [--descriptions]
vrsi import-autoresearch STORE .auto/log.jsonl --run NAME [--descriptions]
```

* `results.tsv` は、karpathy/autoresearch の `program.md` がエージェントに書かせるファイルです。列は `commit`、指標（`val_bpb`）、`memory_gb`、`status`（`keep`、`discard`、`crash`）、`description` です。どの列が指標か、どちらの向きが良いかはファイルに書かれていません。`commit`、`status`、`description` 以外の最初の列を使い、指定がなければ小さいほど良いとみなします。
* `.auto/log.jsonl` は pi-autoresearch のログです。指標と向きをログ自身が示します。`config` 行は、ツールと同じく新しいベースラインのセグメントを始めます。

書き込まれるもの（すべて取り込みの印付き）:

* 実験ごとに種類 `code` の `artifact` を 1 つ。**ログにはコードが含まれないので、アーティファクト id はコードではなく名前のハッシュです**。行に固有のコミットがあればそのコミット id の、なければ実行名と実行番号のハッシュです（pi-autoresearch は保持するものしかコミットしません）。ラベルにどちらかを示します。親はその行より前に最後に保持された実験です。ログには書かれていないので、`parents` には推定の印を付けます。
* 測定値を持つ行ごとに `eval` を 1 つ。ベンチマークが出した単一の数値を、アイテムが 1 つのアイテム索引上に記録します。クラッシュした実行には測定値がなく、`eval` も作りません。
* 行ごとに `decision` を 1 つ。`keep` は受理、それ以外の状態は棄却とし、実行番号と状態を理由に入れます。決定とともに記録する比較は単一の測定値の対なので、`n` = 1 と示します。保持したコードを測り直した行は、同じアーティファクトに 2 つ目の評価を加えます。

ログだけでは見えず、これで見えること: `vrsi items STORE --metric val_bpb` はすべての測定値を順に並べ、各決定はその根拠となる 2 つの評価を示し、そのどれもが測定値 1 つ対 1 つであることが分かります。vRSI はノイズの推定を加えません。

### 4.2 制限

* `results.tsv` は実際のセッションが書いたファイルで実行しました: karpathy/autoresearch のコミット `228791fb` を、2026-12-22 に opencode 2.6.7 で、16 GB の RTX 5070 Ti 1 枚の上で動かし、ベースライン 1 回と実験 4 回（保持 3、破棄 2）。その GPU で動くよう、ベースラインの前に `train.py` を変更しています。バッチを小さくし、その GPU 向けのビルドがないプリコンパイル済みカーネルの代わりに PyTorch の attention を使いました。保存された 5 つの値と 5 つの決定はファイルと一致します。そのファイルにないもの: クラッシュした実験。リーダーは karpathy/autoresearch の `program.md`（2026-12-20 時点）に基づいて書きました。
* `.auto/log.jsonl` は実験的です。pi-autoresearch 2.4.0 のソースに基づいて書き、そのソースが書く形式で手作りしたログファイルでテストしました。**pi-autoresearch が実際のセッションで書いたログではまだ実行していません。**
* 取り込みは事後に作る記録です。ハッシュ連鎖は取り込んだ時点から取り込んだ内容を守りますが、ログファイルがその前に編集されたかどうかは示せません。
* 行の説明はエージェントが書いた自由なテキストです。`--descriptions` を付けたときだけ、アーティファクトのラベルに 200 文字までに切り詰めて保存します。
* pi-autoresearch の `confidence` はそのツール自身の数値です。決定の理由にそのツールの値として明記してコピーし、vRSI は計算し直しません。
* 取り込まないもの: メモリ使用量、所要時間、副次的な指標、フック行、エージェントが述べた理由、各実験の時刻（レコードには取り込み時の時刻が入ります）。省いたものは出力に表示します。
* pi-autoresearch の複数目的モードでは、`metric` の数値だけを取り込みます。
* ブランチを手で巻き戻しても、どちらのログにも現れません。その場合、以降の行の推定した親は誤りになります。
* 同じ指標名が、ある部分では小さいほど良く、別の部分では大きいほど良いとされているログは拒否します。

## 5. 実行中の探索

### 5.1 GEPA

GEPA（`gepa.optimize`、`optimize_anything`、DSPy の GEPA オプティマイザー）は、各ステップで `callbacks` リストのオブジェクトを呼びます。vRSI のアダプターはそうしたオブジェクトの 1 つです。

```python
from vrsi.adapters.gepa import GepaAdapter

with GepaAdapter("./vrsi-store", run="gepa-1") as adapter:      # kind="prompt" by default; "code", "skill" ...
    result = gepa.optimize(seed_candidate=..., trainset=..., valset=..., callbacks=[adapter], ...)
```

聞くだけです。アダプターのすることは探索に一切届かず、コールバックが投げた例外は GEPA 自身が捕まえます。探索の実行中に書き込まれるもの:

* 候補ごと、提案ごとに `artifact` を 1 つ。**GEPA が棄却した提案についても作ります**。id は候補の正規 JSON（コンポーネント名とテキスト）の SHA-256 で、テキストは保存しません。GEPA 自身の状態ファイルは棄却された提案のテキストを残さないので、そのハッシュはライブで記録した場合にしか存在しません。
* 提案ごとに: 同じミニバッチ上の親と提案のスコアをアイテムごとに（分割 `search`）、そして GEPA の決定と GEPA が示した理由。たとえば「New subsample score 1.0 not better than old score 3.0」や「Passed acceptance ... but was not selected by the selection strategy」です。
* GEPA のプールに加わった候補ごとに: 評価された各検証アイテムでのスコア（分割 `dev`）。
* マージごとに: マージされた候補と両方の親、そして加えられたかどうか。
* 最後に: GEPA が最良として返す候補をシードと比べ、検証でスコアの付いた他のすべての候補をその選択のファミリーとして記録します。

GEPA の W&B や MLflow のトラッキングもこれらの数値を表示しますが、ここではどの数値も、誰でも再計算できるハッシュ連鎖ログの 1 行です: `vrsi verify`、`vrsi compare`、`vrsi items STORE --metric score`。

ライブで記録しなかった完了済みの実行には、`tools/replay/import_gepa_state.py` が GEPA の `gepa_state.bin` を読みます。どちらの方法でも、候補には同じアーティファクト id が付きます。

### 5.2 制限

* GEPA 0.1.4 で、言語モデルなしのおもちゃのタスクに対する実際の `gepa.optimize` 探索で実行しました: 1 イテレーションに 1 つの提案、選択戦略付きで 1 イテレーションに複数の提案、そしてマージ。ストア内の検証スコア、系譜、最良候補は GEPA の返す値と一致します（`tests/adapters/test_gepa_live.py`。CI では GEPA 0.1.4 をインストールする `all` extras のジョブで実行し、それ以外では GEPA がインストールされている環境で実行します）。**言語モデルを使った実行、`optimize_anything` 経由、DSPy 内での実行はまだです。**
* 記録しないもの: プロンプト、モデルの出力、軌跡、リフレクション用データセット、トークンのコストと予算、GEPA が提案をしなかったミニバッチ評価、マージのミニバッチスコア。
* イテレーションのスコアは、イテレーションの終了時に GEPA 自身の記録（`state.full_program_trace`）から読みます。その記録とイテレーションのイベントが食い違う場合、そのイテレーションについては何も書かず、失敗を `adapter.errors` に数えます。
* 同じテキストの候補 2 つは 1 つのアーティファクトです。最初に記録されたときの親を保ちます。
* 学習例と検証例の id は鍵付きハッシュとして保存します。`public_ids=True` を指定すると平文で保存します。
* 1 つのミニバッチで 2 回引かれた例は、状態ファイルのインポーターと同じく 1 回（最初のスコア）だけ記録します。

## 6. 評価のファイル

### 6.1 PenguinHarness のスコアボード

PenguinHarness は Benchmark ごとに `scoreboard.yaml` を 1 つ持ちます。各エントリーは Agent State の 1 つのバージョンの評価で、実行したモデルと、Case ごとに各 Run のスコア（0 から 100）、そしてモデルが書いた平均が並んでいます。PenguinHarness はこれらの平均を書かれたまま表示し、そのリーダーは何も再計算しないと明記しています。ファイルは事後に取り込みます。

```bash
pip install "vrsi[yaml]"                                  # reading YAML needs PyYAML
vrsi import-penguin STORE scoreboard.yaml --run NAME [--agent ID] [--model PROVIDER/MODEL_ID@THINKING] [--split dev]
```

ストアの 1 つの実行には、1 つのエージェントの 1 つのモデル設定での評価だけを入れます。エージェントやモデルが違えば、スコアは同じものを測っていないからです。ファイルに複数ある場合、コマンドは止まってそれらを一覧表示します。`--agent` と `--model` で選んでください。

書き込まれるもの（すべて取り込みの印付き）:

* Agent State のバージョンごとに種類 `other` の `artifact` を 1 つ。**スコアボードにはバージョンの内容が含まれないので、アーティファクト id は名前（エージェント id とバージョン）のハッシュです**。ラベルにそう示します。親は、そのバージョンの最初の評価より前に最後に評価された別のバージョンです。ファイルには書かれていないので、`parents` には推定の印を付けます。
* Case id のリストが異なるごとにアイテム索引を 1 つ。
* 評価ごとに、Run の位置ごとに `eval` を 1 つ。その Run のスコアを、スコアのあるすべての Case について入れます。`seed` には Case のリスト内での Run の位置（1、2、...）が入ります。PenguinHarness にはシードがなく、1 つの評価の Run を区別するのは位置だからです。`evaluator` にはモデル設定が入ります。

**ファイルの平均は保存しません。** ストア内の平均はすべて Run のスコアから計算するので、`vrsi items STORE --metric score` と `vrsi compare` は誰でも再計算できる数値に基づきます。コマンドはさらに、ファイルの平均のうち、それが表すスコアの平均と PenguinHarness が定める丸め（小数点以下 2 桁）を超えて異なるものがいくつあるかを表示します。Case のスコアとその Run、評価のスコアとその Case のスコアを比べます。数えるだけで、拒否も修正もしません。

### 6.2 制限

* 実験的: `@penguinharness/rsi-workbench` 0.2.0 のスコアボード形式（そのリーダー `scoreboard.ts` と Skills）に基づいて書き、そのパッケージに同梱された例の Benchmark のスコアボード（パッケージ自身の説明で例のデータとされているもの）と、手作りのファイルでテストしました。**実際の PenguinHarness の評価が書いたスコアボードではまだ実行していません。**
* `decision` は書きません。ファイルにあるのは評価で、決定ではありません。バージョンが受理されたかどうかは書かれておらず、PenguinHarness が棄却した候補はそもそもファイルに入りません。
* 取り込みは事後に作る記録です。ハッシュ連鎖は取り込んだ時点から取り込んだ内容を守りますが、ファイルがその前に編集されたかどうかは示せません。
* 同じファイルをもう一度取り込むと、その評価が二重に加わります。スコアボードは新しい実行に 1 回だけ取り込んでください。
* 取り込まないもの: コスト、所要時間、セッション id、要約、各評価の時刻（レコードには取り込み時の時刻が入り、ファイルの順序は保たれます）。
* PenguinHarness 自身のリーダーが形式に合わないとして捨てるエントリーは同じ規則で読み飛ばし、Case を 2 回挙げているエントリーも読み飛ばします。その件数をコマンドが表示します。
* 2 つのバージョンの比較で Run 1 と Run 1 を対にするのはファイル内の位置に従ったものです。Run は独立した繰り返しなので、別の対の作り方も同じく妥当です。

## 7. 進化的探索のプログラム

OpenEvolve と ShinkaEvolve は、探索が生み出したものをプログラムの集合として保持します。各プログラムには id、コード、親の id、評価が返した数値があります。どちらも事後に、同じレコードへ取り込みます。

```bash
vrsi import-openevolve STORE out/checkpoints/checkpoint_100 --run NAME [--trace out/evolution_trace.jsonl] [--metric combined_score] [--lower-is-better]
vrsi import-shinka     STORE results/programs.sqlite        --run NAME
```

書き込まれるもの（すべて取り込みの印付き）:

* プログラムごとに種類 `code` の `artifact` を 1 つ。**id はプログラムのコードの SHA-256 です**。コードはどちらのフレームワークも保存しています。同じコードのプログラム 2 つは 1 つのアーティファクトです。親はフレームワークが書き留めたものです。
* プログラムと指標ごとに `eval` を 1 つ。フレームワークが保存した数値を、アイテムが 1 つのアイテム索引上に記録します。**これらのフレームワークが保持するのはプログラムごとに 1 つの数値で、テストケースごとの結果ではありません**。そのため 2 つのプログラムの比較は、各側 1 回の測定に基づきます（`n` = 1）。vRSI はノイズの推定を加えません。
* フレームワークが最良として追跡しているプログラム（`best_program_id`）について、ファイルにあるその最も古い祖先と比べた `decision` を 1 つ。

### 7.1 OpenEvolve

チェックポイントのディレクトリにあるのは、**その時点で集団にいる**プログラムです。集団の上限で除かれたプログラムはそこにはなく、チェックポイント内のプログラムがもう存在しない親を指していることがあります。その数をコマンドが表示します。

実行で `evolution_trace.enabled: true` にしていた場合は、その `evolution_trace.jsonl` を `--trace` で渡してください。各行は親、子、両者の指標を示すので、チェックポイントから失われたプログラムがスコアと系譜上の位置とともに戻ります。トレースがそのコードを含むのは、実行で `include_code: true` にしていた場合だけです。そうでなければ、そのプログラムは id で記録します（その場合アーティファクト id は名前のハッシュで、ラベルにそう示します）。

取り込む指標は 1 つで、`--metric` で別の指標を指定しなければ `combined_score` です。OpenEvolve は `combined_score` で順位を付け、大きいほど良いとします。別の指標では、どちらの向きが良いかがファイルに書かれていないので、該当する場合は `--lower-is-better` で指定してください。

### 7.2 ShinkaEvolve

`programs.sqlite` は、正しいかどうかにかかわらず実行のすべてのプログラムを保持します。プログラムごとに 2 つの指標を保存されたまま取り込みます: `combined_score` と `correct`（プログラムがタスクの検証に合格したかどうか）。ShinkaEvolve が別の島のために作る最初のプログラムのコピーは同じコードで、評価し直されていないので、アーティファクトも測定値も加えません。データベースは読み取り専用で開きます。

### 7.3 制限

* OpenEvolve 0.4.1 と ShinkaEvolve 0.0.8（PyPI の `shinka-evolve`）で実行しました: それぞれおもちゃのタスクで実際の探索を 1 回ずつ、`openevolve-run` で 12 イテレーション、`ShinkaEvolveRunner` で 10 世代。言語モデルの代わりに、すべての要求に決まった編集で答えるローカルの代役を使いました。それらの実行が書いたチェックポイント、トレース、データベースがテストデータです（`tests/adapters/data`）。**実際の言語モデルや実際のタスクでの探索の出力ではまだ実行していません。** ShinkaEvolve では埋め込み、メタ推薦、プロンプトの進化を無効にしていました。
* 取り込みは事後に作る記録です。ハッシュ連鎖は取り込んだ時点から取り込んだ内容を守りますが、ファイルがその前に編集されたかどうかは示せません。
* 同じファイルをもう一度取り込むと、その測定値が二重に加わります。チェックポイントやデータベースは新しい実行に 1 回だけ取り込んでください。
* プログラムごとの決定は書きません。どちらのフレームワークも個々のプログラムを受理したり棄却したりせず、評価したプログラムをすべて集団に加えるからです。記録する唯一の決定は、フレームワークによる最良プログラムの選択です。
* 取り込まないもの: プロンプト、モデルの応答、変更の説明と差分、評価器の成果物とテキストのフィードバック、埋め込み、島、アーカイブと特徴グリッド、モデル名、トークン使用量、コスト、時間。ShinkaEvolve ではさらに、タスクが自由に定義するマップである公開指標と非公開指標。OpenEvolve では選んだもの以外のすべての指標。
* OpenEvolve のトレースは圧縮されていない JSONL として読みます。JSON、HDF5、圧縮された形式と、失敗したイテレーションのファイルは読みません。
* コードが親と等しいプログラムは、親と同じアーティファクトです。

## 8. 学習のステップをまたいだ検証サンプル

### 8.1 verl

`trainer.validation_data_dir` を設定すると、verl は検証のたびにそのディレクトリへ `<global step>.jsonl` を書きます。生成したサンプルごとに 1 行で、`input`（プロンプト）、`output`、`gts`、`score`（サンプルの報酬）、そして報酬関数が返した追加の数値が入ります。ディレクトリは事後に取り込みます。

```bash
vrsi import-verl STORE path/to/validation_data_dir --run NAME [--metric score] [--lower-is-better]
vrsi items STORE --run NAME --metric score      # each sample over the steps
```

得られるのは、学習を通した各検証サンプルの道筋です。ステップ 0 で不正解、ステップ 100 から正解、ステップ 200 で再び不正解、といったものです。損失や報酬の曲線は取り込みません。

書き込まれるもの（すべて取り込みの印付き）:

* 行には、ステップをまたいでサンプルについて回る id がありません（verl 0.11.0.dev は `uid` を書きますが、検証のたびに新しい値になります）。そのため**サンプルはプロンプトで識別します**。アイテム id は `input` テキストの SHA-256 で、他のアイテム id と同じく鍵付き仮名として保存します。プロンプト、出力、正解は保存しません。ファイルはステップごとにサンプルを違う順序で並べることがありますが、同じプロンプトの集合は 1 つのアイテム索引です。
* ステップごとに種類 `weights` の `artifact` を 1 つ。**ファイルには重みが含まれないので、アーティファクト id は名前（実行名とステップ）のハッシュです**。ラベルにそう示します。親はディレクトリ内の 1 つ前のステップです。ファイルには書かれていないので、`parents` には推定の印を付けます。
* ステップごとに、各サンプルの数値を持つ `eval` を 1 つ。1 つのステップで同じプロンプトが複数回現れる場合（`val_kwargs.n` が 1 より大きい、またはデータに同じプロンプトが 2 回ある）、2 回目以降の出現はそれぞれ別の `eval` に入り、`seed` に出現の位置（1、2、...）が入ります。

### 8.2 制限

* verl の学習が書いたファイルで実行しました: コミット `531dd74a` の verl 0.11.0.dev（2026-12-22）、GSM8K 上で GRPO を使う `main_ppo`、Qwen2.5-0.5B-Instruct、16 GB の RTX 5070 Ti 1 枚で 6 学習ステップ、100 行のファイル 4 つ。すべての行を読み、保存された 400 のスコアはファイルと行ごとに一致します。**その実行で verl はすべてのサンプルに 0 を付けました**。verl の GSM8K 採点器は `#### number` の形の答えしか受け付けず、この小さなモデルはその形で書かないからです。同じゼロが並んでいても、スコアが正しいサンプルに付いたことは示せません。そこで同じファイルの `score` フィールドを verl 自身の GSM8K 採点器の `flexible` モードで計算し直して確かめました: 400 のうち 162 のスコアが 1 で、保存された 400 のスコアはすべてファイルと一致し、1 行ずれた対応付けなら 198 か所で食い違います。実行していないもの: サンプルごとに verl 自身のスコアが異なる学習、ほかの報酬関数、`val_kwargs.n` が 1 より大きい場合、verl のほかのトレーナー。インポーターは最初、verl 0.9.0 のソース（`RayPPOTrainer._write_generations`）に基づいて書きました。
* プロンプトのテキストが同じ 2 つの異なるサンプルは区別できず、1 つのサンプルの 2 回の出現として読みます。
* ステップの間でプロンプトが変わるサンプル（たとえば日付を含むシステムプロンプト）は、ステップごとに別のサンプルになり、道筋を持ちません。
* `decision` は書きません。verl は決定をしないからです。取り込みは事後に作る記録で、ハッシュ連鎖は取り込んだ時点から取り込んだ内容を守ります。
* サンプルごとに取り込む数値は 1 つで、`score` か `--metric` で指定したフィールドです。取り込まないもの: 生成された出力、正解、ほかのフィールド。verl がテキストとして書いた値（報酬関数の追加の値の一部の数値型でそうします）は数値として読まず、その行は読み飛ばしとして数えます。
* 同じディレクトリをもう一度取り込むと、その測定値が二重に加わります。新しい実行に 1 回だけ取り込んでください。
