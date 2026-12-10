# 학습과 도구 호출 기록

[English](../adapters.md) · [简体中文](../zh-CN/adapters.md) · [日本語](../ja/adapters.md) · **한국어** · [Español](../es/adapters.md) · [Deutsch](../de/adapters.md) · [Français](../fr/adapters.md)

vRSI는 후보, 평가, 결정 외에 RSI 루프의 두 부분을 더 기록합니다. 가중치가 어떻게 학습되었는지, 그리고 에이전트가 어떤 도구를 호출했는지입니다. 두 어댑터 모두 읽기만 합니다. 보고된 사실만 저장하고 내용은 저장하지 않으며, 기록 문제가 학습이나 에이전트를 멈추지 않습니다. 레코드 형식은 [데이터 형식 §6.2](data-format.md)를 참고하세요.

## 1. 학습: 전체 미세조정, LoRA, QLoRA

### 1.1 Hugging Face `Trainer`를 실시간으로 기록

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

같은 콜백이 `SFTTrainer`(TRL)와 `Trainer`를 사용하는 도구에서도 동작합니다. 기록하는 내용:

* 학습 시작 시 `train` 레코드 1건: `model.peft_config`에서 읽은 어댑터 설정(방법, 랭크, alpha, dropout, 대상 모듈), `model.config.quantization_config`에서 읽은 양자화, 하이퍼파라미터, 예시 수, 전체 및 학습 대상 파라미터 수, 장치, 라이브러리 버전.
* 트레이너가 로그를 남길 때마다 `train_log` 레코드 1건: 손실, 학습률, 그래디언트 노름, 평가 지표. NaN이나 무한대 값은 이름을 `nonfinite`에 남깁니다.
* 저장된 체크포인트 중 단일 가중치 파일인 것마다 `artifact` 레코드 1건(종류 `adapter` 또는 `weights`). `train` 필드로 학습과 연결됩니다.
* 학습 종료 시 `train_end` 레코드 1건. 예외로 끝난 학습은 이 레코드를 남기지 않으며, 대시보드는 종료 기록이 없는 학습으로 표시합니다.

### 1.2 이미 학습된 어댑터 디렉터리

```bash
vrsi import-adapter STORE path/to/adapter --run sft-1 [--quant-bits 4] [--base sha256:...] [--label NAME]
```

`adapter_config.json`을 읽고, 가중치 파일의 해시를 계산하고, 도구가 `trainer_state.json`을 남겼다면 손실 곡선을 가져옵니다. 학습 라이브러리가 필요 없으므로 PEFT, LLaMA-Factory, Axolotl, Unsloth 등 PEFT 레이아웃으로 저장하는 도구의 어댑터를 지원합니다. 기록되는 레코드는 모두 가져온 것(`src` = `imp`)으로 표시됩니다. `training_args.bin`은 pickle이므로 열지 않습니다.

**QLoRA.** 어댑터 디렉터리에는 학습 중 기반 모델을 양자화했는지가 들어 있지 않습니다. QLoRA 어댑터는 LoRA 어댑터와 똑같이 보입니다. vRSI는 콜백이 실시간으로 관측했거나 `--quant-bits`를 지정한 경우에만 양자화를 기록합니다. 둘 다 없으면 `quant` 필드가 없으며, 이는 "양자화하지 않음"이 아니라 "기록되지 않음"을 뜻합니다.

### 1.3 학습이 끝난 전체 미세조정 디렉터리

```bash
vrsi import-train STORE path/to/output --run sft-1 [--base-model NAME] [--base sha256:...] [--label NAME]
```

모든 가중치를 갱신한 학습(어댑터 없음)을 위한 것입니다. 가중치 파일(`model.safetensors` 또는 `pytorch_model.bin`)의 해시를 계산하고 `trainer_state.json`에서 손실 곡선을 가져옵니다. Hugging Face `Trainer`는 이 파일을 각 `checkpoint-<step>` 디렉터리에 쓰므로, 지정한 디렉터리에 없으면 번호가 가장 큰 체크포인트의 상태를 읽고 어느 파일을 읽었는지 명령이 알려 줍니다. 디렉터리에는 기반 모델의 이름이 없습니다. `--base-model`을 넘기세요. 이전 버전의 transformers는 모델을 불러온 경로를 `config.json`에 기록했습니다. 그 값이 있고 이름을 넘기지 않았다면 그 값을 쓰고 '추론됨'으로 표시합니다. `adapter_config.json`이 있는 디렉터리는 거부합니다. 그런 디렉터리에는 `import-adapter`를 쓰세요.

### 1.4 스텝별 숫자 로그(JSONL 또는 CSV)

```bash
vrsi import-scalars STORE train_log.jsonl --run sft-1 [--step iteration] [--epoch epoch] [--columns loss,lr]
                    [--trainer megatron-lm] [--base-model NAME] [--train ID]
```

자체 로그를 쓰는 도구(Megatron-LM, 직접 만든 루프)를 위한 것입니다. 숫자를 JSONL(한 줄에 객체 하나) 또는 CSV(헤더 행 포함, `.tsv`는 탭 구분)로 내보낸 뒤 그 파일을 가져옵니다. 한 열이 스텝입니다(`step` 또는 `--step`으로 지정한 열). 값이 숫자인 나머지 열은 모두 `train_log` 레코드의 지표가 됩니다. 텍스트, 빈 셀, 중첩된 값은 가져오지 않습니다. 0 이상의 정수 스텝 번호가 없는 줄은 건너뛰고 세며, 명령이 그 수를 출력합니다.

`--train` 없이 실행하면 지정한 내용(`--trainer`, `--base-model`, `--base`, `--label`)으로 새 `train` 레코드를 먼저 기록합니다. 파일 자체는 학습 설정에 대해 아무것도 말해 주지 않습니다. `--train ID`를 주면 숫자가 그 학습에 추가됩니다. 예를 들어 학습 로그 옆에 평가 로그를 추가할 수 있습니다. TensorBoard 이벤트 파일과 Weights & Biases 실행은 읽지 않습니다.

### 1.5 그 밖의 학습 루프

```python
tr = rec.train(base=base, peft={"type": "LORA", "r": 16, "alpha": 32, "targets": ["q_proj", "v_proj"]},
               quant={"bits": 4, "type": "nf4"}, hp={"lr": 2e-4, "batch": 8}, data={"n": len(examples)})
for step, loss in loop():
    rec.train_log(tr, step, {"loss": loss})
rec.train_end(tr, steps=step)
rec.artifact(adapter_bytes, kind="adapter", parents=[base], op="train", train=tr)
```

### 1.6 제한

* 학습 중에는 1 GiB를 넘는 가중치 파일의 해시를 계산하지 않습니다. 해시 계산이 학습 루프를 막기 때문입니다(`hash_limit`로 변경 가능). 그런 체크포인트에는 artifact 레코드가 없습니다. 여러 파일로 나뉜 가중치도 해시하지 않습니다.
* 기반 가중치는 자동으로 해시하지 않습니다. 이미 기록했다면 `base=`를 넘기세요.
* 로컬 모델 경로는 마지막 요소만 저장하므로 사용자 이름이 들어간 디렉터리는 로그에 들어가지 않습니다.
* transformers 5.27과 peft 0.22로 CPU에서 실제 LoRA 학습을 돌려 테스트했습니다. bitsandbytes 모델의 양자화 읽기는 설정 객체를 대상으로 테스트했으며, GPU에서는 아직 실행하지 않았습니다.
* `import-train`과 `import-scalars`는 `train_end` 레코드를 쓰지 않습니다. 디렉터리나 로그 파일로는 학습이 어떻게 끝났는지 알 수 없기 때문입니다.
* `import-train`은 실제 전체 미세조정의 출력 디렉터리로 테스트했습니다(transformers 5.27, CPU).
* 대시보드는 이름이 `loss`인 지표로 손실 곡선을 그립니다. 다른 이름(예: `lm loss`)을 쓰는 로그는 모두 저장되고 집계되지만 곡선은 그려지지 않습니다.

## 2. 에이전트 하네스의 도구 호출

### 2.1 Claude Code

```bash
vrsi hook claude-code STORE --settings [--run NAME]   # creates the store, prints the settings
vrsi hook claude-code STORE --flush  [--run NAME]     # write waiting tool calls into the log now
```

출력된 `hooks` 블록을 `.claude/settings.json`(프로젝트) 또는 `~/.claude/settings.json`에 합치세요. 그 뒤로는:

* `PostToolUse`, `PostToolUseFailure`, `PermissionDenied`가 각각 `tool_call` 레코드 1건을 만들며 결과는 `ok`, `error`, `denied`입니다.
* 레코드에는 도구 이름, MCP 서버, 에이전트 유형, 결과, Claude Code가 측정한 소요 시간, 입력과 결과의 크기, 그리고 입력, 결과, 세션 id, 호출 id의 키 기반 해시가 들어갑니다. 입력, 결과, 작업 디렉터리, 대화 기록 경로는 저장하지 않습니다.
* 훅 프로세스는 준비한 레코드를 스토어의 `spool/`에 덧붙이기만 합니다(약 50밀리초, 백그라운드). Claude가 한 턴을 마치거나(`Stop`) 세션이 끝나면(`SessionEnd`), 대기 중인 레코드를 해시 체인 로그에 한 세그먼트로 기록합니다. 그 전까지는 로그, 대시보드, 내보내기에 나타나지 않습니다. `--flush`로 바로 기록할 수 있습니다.
* 훅은 아무것도 출력하지 않고 항상 종료 코드 0으로 끝나며 `async`로 등록되므로, 도구 호출을 막거나 바꿀 수 없습니다. 실패는 스토어의 `hook-errors.log`에 한 줄로 남습니다.

이 훅 이벤트로는 관측할 수 없어 기록되지 않는 것: 실행 중 사용자가 취소한 호출, 권한 대화상자에서 사용자가 거부한 호출, 훅이 실행되기 전에 거부된 호출(알 수 없는 도구, 잘못된 입력). 훅은 암호화된 스토어를 지원하지 않습니다.

### 2.2 Python 에이전트 루프 또는 다른 하네스

```python
@rec.tool(server="local")            # returns and raises exactly what the tool does
def search(query): ...

rec.tool_call("search", harness="my-agent", outcome="ok", session=sid, call=cid,
              args=arguments, result=output, latency_ms=12.5)
```

`args`와 `result`는 스토어의 키로 해시하고 크기를 잰 뒤 버립니다. 정규 JSON 형식으로 만들 수 없는 데이터는 해시와 크기를 기록하지 않습니다.

### 2.3 제한

* 바로 쓸 수 있는 훅 어댑터는 Claude Code뿐입니다. 다른 하네스는 자체 훅이나 플러그인에서 `rec.tool_call`을 호출하세요.
* 스토어에는 한 번에 하나의 기록자만 있을 수 있습니다. 훅에는 전용 스토어를 지정하고, 실행 중인 루프가 기록하는 스토어를 지정하지 마세요. 기록 시 스토어가 사용 중이면 스풀은 다음 번까지 남습니다.
* 도구 이름은 그대로 저장됩니다. 직접 정의하는 도구 이름에 개인 데이터를 넣지 마세요.

## 3. 평가 결과

### 3.1 lm-evaluation-harness

```bash
lm_eval --model ... --tasks TASK --output_path out --log_samples
vrsi import-lm-eval STORE out/.../samples_TASK_<time>.jsonl --run sft-1 --artifact sha256:... --split dev
                    [--filter NAME] [--scores] [--task NAME]
```

지정한 아티팩트(평가된 가중치 또는 어댑터)에 대해 지표마다 `eval` 레코드 하나를 모든 문서의 결과와 함께 기록합니다. 그 아티팩트는 예를 들어 `import-train`으로 이미 해당 실행에 기록되어 있어야 합니다. 각 줄에서 `doc_id`, 필터 이름, 지표 값만 읽습니다. 문서, 프롬프트, 응답은 로그에 들어가지 않으며, 문서 id는 다른 항목 id와 마찬가지로 키가 있는 해시로 저장됩니다.

* `--split`은 필수입니다. 이 문서들이 선택에 쓰였는지(`dev`) 따로 떼어 두었는지(`holdout`)는 파일로 알 수 없습니다.
* 값이 모두 0 또는 1인 지표는 문서별 통과 또는 실패로, 그 밖의 지표는 문서별 점수로 기록합니다. `--scores`를 주면 모든 지표를 점수로 기록합니다.
* lm-eval 필터가 `none`이 아니면 지표를 `metric@filter`로 기록합니다.
* 문서마다 단일 숫자가 없는 지표(`bleu`, `perplexity`)는 제외하고 출력에 이름을 표시합니다. 코퍼스 단위 값은 lm-eval의 `results_*.json`에 있으며 이 파일은 읽지 않습니다.
* lm-eval 0.4.13이 쓴 파일로 확인했습니다.

### 3.2 제한

* OpenCompass 결과 디렉터리는 아직 읽지 못합니다. 어떤 평가기든 `rec.eval`로 기록할 수 있습니다.
