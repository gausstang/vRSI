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

**코드에서 하는 도구 호출(programmatic tool calling).** 모델이 여러분의 도구를 호출하는 프로그램을 쓰더라도(예:
Claude API의 programmatic tool calling) 각 호출은 실행을 위해 여러분의 코드로 돌아옵니다. 실행하는 곳에서, API가
알려 주는 호출자와 함께 기록하세요:

```python
for block in response.content:
    if block.type == "server_tool_use":          # e.g. code_execution: the code run, its code as a keyed hash
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, via="direct")
    elif block.type == "tool_use":
        output = run_tool(block.name, block.input)
        from_code = block.caller.type != "direct"
        rec.tool_call(block.name, harness="my-agent", call=block.id, args=block.input, result=output,
                      via="code" if from_code else "direct",
                      parent=block.caller.tool_id if from_code else None)
```

그러면 한 번의 코드 실행에서 나온 호출들은 같은 `parent`를 가지며, 이는 그 코드 실행 기록의 `call`과 같습니다.
대시보드는 이를 도구별로 "코드에서" 열에 셉니다. 그 결과는 프로그램으로 갔고 모델의 컨텍스트에는 들어가지 않았습니다.
데코레이터 `@rec.tool`은 호출이 어떻게 이루어졌는지 알 수 없으므로 `via`를 생략합니다.

### 2.3 제한

* 바로 쓸 수 있는 훅 어댑터는 Claude Code뿐입니다. 다른 하네스는 자체 훅이나 플러그인에서 `rec.tool_call`을 호출하세요.
* Claude Code 훅은 Claude Code가 실행하는 모든 도구 호출을 봅니다. Claude가 Bash로 실행한 스크립트가 스스로 프로그램이나 서비스를 호출하면, 훅은 `Bash` 호출 하나를 기록합니다. 스크립트가 그 안에서 한 일은 로그에 없습니다.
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

## 4. 루프의 실험 로그

### 4.1 autoresearch 루프

autoresearch 루프는 코딩 에이전트가 프로그램을 바꾸고, 벤치마크를 한 번 돌리고, 숫자가 좋아지면 변경을 유지하게 합니다. 그 로그는 사후에 가져옵니다.

```bash
vrsi import-autoresearch STORE results.tsv     --run NAME [--metric COLUMN] [--higher-is-better] [--descriptions]
vrsi import-autoresearch STORE .auto/log.jsonl --run NAME [--descriptions]
```

* `results.tsv`는 karpathy/autoresearch의 `program.md`가 에이전트에게 쓰라고 하는 파일입니다. 열은 `commit`, 지표(`val_bpb`), `memory_gb`, `status`(`keep`, `discard`, `crash`), `description`입니다. 어느 열이 지표이고 어느 방향이 더 좋은지는 파일에 없습니다. `commit`, `status`, `description`이 아닌 첫 열을 지표로 쓰고, 따로 지정하지 않으면 작은 값이 더 좋다고 봅니다.
* `.auto/log.jsonl`은 pi-autoresearch의 로그입니다. 지표와 방향을 로그가 직접 밝힙니다. `config` 줄은 도구에서와 같이 새 기준선 세그먼트를 시작합니다.

기록되는 것(모두 가져옴 표시):

* 실험마다 종류 `code`인 `artifact` 하나. **로그에는 코드가 없으므로 아티팩트 id는 코드가 아니라 이름의 해시입니다**. 행에 자기 커밋이 있으면 그 커밋 id의, 없으면 실행 이름과 번호의 해시입니다(pi-autoresearch는 유지하는 것만 커밋합니다). 레이블에 어느 쪽인지 적습니다. 부모는 그 행 이전에 마지막으로 유지된 실험입니다. 로그에 적혀 있지 않으므로 `parents`에는 추론 표시를 합니다.
* 측정값이 있는 행마다 `eval` 하나. 벤치마크가 낸 숫자 하나를 항목이 하나인 항목 색인에 기록합니다. 충돌한 실행은 측정값이 없으므로 `eval`도 없습니다.
* 행마다 `decision` 하나. `keep`은 수락, 그 밖의 상태는 거부이며, 실행 번호와 상태를 이유에 넣습니다. 결정과 함께 기록하는 비교는 측정값 하나씩의 쌍이므로 `n` = 1이라고 밝힙니다. 유지한 코드를 다시 측정한 행은 같은 아티팩트에 두 번째 평가를 더합니다.

로그만으로는 보이지 않지만 이것으로 보이는 것: `vrsi items STORE --metric val_bpb`는 모든 측정값을 순서대로 나열하고, 각 결정은 근거가 된 두 평가를 밝히며, 그 모두가 측정값 하나 대 하나임을 보여 줍니다. vRSI는 잡음 추정을 더하지 않습니다.

### 4.2 제한

* `results.tsv`는 실제 세션이 쓴 파일로 실행했습니다: karpathy/autoresearch 커밋 `228791fb`를 2026-12-22에 opencode 2.6.7로 16 GB RTX 5070 Ti 한 장에서 돌렸고, 기준선 한 번과 실험 네 번(유지 셋, 폐기 둘)이었습니다. 그 GPU에서 돌도록 기준선 전에 `train.py`를 바꿨습니다. 배치를 줄였고, 그 GPU용 빌드가 없는 미리 컴파일된 커널 대신 PyTorch의 어텐션을 썼습니다. 저장된 값 다섯 개와 결정 다섯 개는 파일과 같습니다. 그 파일에 없는 것: 충돌한 실험. 리더는 karpathy/autoresearch의 `program.md`(2026-12-20 기준)에 맞춰 작성했습니다.
* `.auto/log.jsonl`은 실험적입니다. pi-autoresearch 2.4.0의 소스에 맞춰 작성했고, 그 소스가 쓰는 형식대로 손으로 만든 로그 파일로 테스트했습니다. **pi-autoresearch가 실제 세션에서 쓴 로그로는 아직 실행하지 않았습니다.**
* 가져오기는 사후에 만든 기록입니다. 해시 체인은 가져온 시점부터 가져온 내용을 보호하지만, 로그 파일이 그 전에 편집되었는지는 보여 줄 수 없습니다.
* 행의 설명은 에이전트가 쓴 자유 텍스트입니다. `--descriptions`를 줄 때만 아티팩트 레이블에 200자로 잘라 저장합니다.
* pi-autoresearch의 `confidence`는 그 도구 자체의 숫자입니다. 결정의 이유에 그 도구의 값이라고 밝혀 복사하며, vRSI가 다시 계산하지 않습니다.
* 가져오지 않는 것: 메모리 사용량, 소요 시간, 보조 지표, 훅 줄, 에이전트가 댄 이유, 각 실험의 시각(레코드에는 가져온 시각이 들어갑니다). 빠진 것은 출력에 표시합니다.
* pi-autoresearch의 다중 목표 모드에서는 `metric`의 숫자만 가져옵니다.
* 브랜치를 손으로 되감으면 두 로그 어디에도 나타나지 않습니다. 그러면 그 뒤 행들의 추론된 부모가 틀리게 됩니다.
* 같은 지표 이름이 한 부분에서는 작을수록 좋고 다른 부분에서는 클수록 좋은 로그는 거부합니다.

## 5. 실행 중인 탐색

### 5.1 GEPA

GEPA(`gepa.optimize`, `optimize_anything`, DSPy의 GEPA 옵티마이저)는 단계마다 `callbacks` 목록의 객체를 호출합니다. vRSI의 어댑터가 그런 객체입니다.

```python
from vrsi.adapters.gepa import GepaAdapter

with GepaAdapter("./vrsi-store", run="gepa-1") as adapter:      # kind="prompt" by default; "code", "skill" ...
    result = gepa.optimize(seed_candidate=..., trainset=..., valset=..., callbacks=[adapter], ...)
```

듣기만 합니다. 어댑터가 하는 일은 탐색에 전혀 닿지 않으며, 콜백이 던진 예외는 GEPA가 직접 잡습니다. 탐색이 실행되는 동안 기록되는 것:

* 후보마다, 제안마다 `artifact` 하나. **GEPA가 거부한 제안에도 만듭니다**. id는 후보의 정규 JSON(구성 요소 이름과 텍스트)의 SHA-256이며 텍스트는 저장하지 않습니다. GEPA 자체의 상태 파일은 거부된 제안의 텍스트를 남기지 않으므로, 그 해시는 실행을 라이브로 기록했을 때만 존재합니다.
* 제안마다: 같은 미니배치에서 부모와 제안의 점수를 항목별로(분할 `search`), 그리고 GEPA의 결정과 GEPA가 댄 이유. 예를 들어 "New subsample score 1.0 not better than old score 3.0"이나 "Passed acceptance ... but was not selected by the selection strategy"입니다.
* GEPA의 풀에 추가된 후보마다: 평가된 각 검증 항목에서의 점수(분할 `dev`).
* 병합마다: 병합된 후보와 두 부모, 그리고 추가되었는지 여부.
* 끝에서: GEPA가 최선으로 반환한 후보를 시드와 비교하고, 검증 점수가 있는 다른 모든 후보를 그 선택의 패밀리로 기록합니다. 그리고 `run_end` 기록을 씁니다: 결과 `done`, 그 후보, GEPA가 쓴 지표 호출 수와 반복 수. 오류로 탐색이 끝나면(GEPA의 오류 이벤트가 계속하지 않는다고 알리면) `run_end`는 예외의 클래스 이름과 함께 `error`가 됩니다.

GEPA의 이벤트에는 예산(`max_metric_calls`와 그 밖의 중지 조건)이 없습니다. 기록하려면 어댑터에 넘기세요: `GepaAdapter(store, run=..., budget={"evals": 500})`. 그러면 개요에 실행이 그 예산의 얼마를 썼는지 표시됩니다.

GEPA의 W&B와 MLflow 추적도 이 숫자들을 보여 주지만, 여기서는 각 숫자가 누구나 다시 계산할 수 있는 해시 체인 로그의 한 줄입니다: `vrsi verify`, `vrsi compare`, `vrsi items STORE --metric score`.

라이브로 기록하지 않은 끝난 실행은 `tools/replay/import_gepa_state.py`가 GEPA의 `gepa_state.bin`을 읽습니다. 어느 쪽으로 하든 후보는 같은 아티팩트 id를 받습니다.

### 5.2 제한

* GEPA 0.1.4에서 언어 모델 없는 장난감 작업에 대한 실제 `gepa.optimize` 탐색으로 실행했습니다: 반복마다 제안 하나, 선택 전략을 쓴 반복마다 여러 제안, 그리고 병합. 스토어의 검증 점수, 계보, 최선 후보는 GEPA가 돌려준 것과 같습니다(`tests/adapters/test_gepa_live.py`; CI는 GEPA 0.1.4를 설치하는 `all` extras 작업에서 실행하고, 그 밖에서는 GEPA가 설치된 곳에서 실행합니다). **언어 모델로, `optimize_anything`을 통해, DSPy 안에서는 아직 실행하지 않았습니다.**
* 기록하지 않는 것: 프롬프트, 모델 출력, 궤적, 반성용 데이터셋, 토큰 비용과 예산, GEPA가 제안을 하지 않은 미니배치 평가, 병합의 미니배치 점수.
* 한 반복의 점수는 반복이 끝날 때 GEPA 자체의 기록(`state.full_program_trace`)에서 읽습니다. 그 기록과 반복의 이벤트가 어긋나면 그 반복은 아무것도 쓰지 않고 실패를 `adapter.errors`에 셉니다.
* 텍스트가 같은 두 후보는 아티팩트 하나입니다. 처음 기록될 때의 부모를 유지합니다.
* 학습 예제와 검증 예제의 id는 키가 있는 해시로 저장합니다. `public_ids=True`면 평문으로 저장합니다.
* 한 미니배치에서 두 번 뽑힌 예제는 상태 파일 가져오기 도구와 같이 한 번(첫 점수)만 기록합니다.

## 6. 평가 파일

### 6.1 PenguinHarness 스코어보드

PenguinHarness는 Benchmark마다 `scoreboard.yaml` 하나를 둡니다. 각 항목은 Agent State 버전 하나의 평가로, 실행한 모델과 Case마다 각 Run의 점수(0에서 100), 그리고 모델이 쓴 평균이 나란히 있습니다. PenguinHarness는 이 평균을 쓰인 그대로 보여 주며, 그 리더는 아무것도 다시 계산하지 않는다고 밝힙니다. 파일은 사후에 가져옵니다.

```bash
pip install "vrsi[yaml]"                                  # reading YAML needs PyYAML
vrsi import-penguin STORE scoreboard.yaml --run NAME [--agent ID] [--model PROVIDER/MODEL_ID@THINKING] [--split dev]
```

스토어의 실행 하나에는 에이전트 하나의 모델 설정 하나에 대한 평가만 넣습니다. 에이전트나 모델이 다르면 점수가 같은 것을 재지 않기 때문입니다. 파일에 여럿이 있으면 명령이 멈추고 그것들을 나열합니다. `--agent`와 `--model`로 고르세요.

기록되는 것(모두 가져옴 표시):

* Agent State 버전마다 종류 `other`인 `artifact` 하나. **스코어보드에는 버전의 내용이 없으므로 아티팩트 id는 이름(에이전트 id와 버전)의 해시입니다**. 레이블에 그렇게 적습니다. 부모는 그 버전의 첫 평가 전에 마지막으로 평가된 다른 버전입니다. 파일에 적혀 있지 않으므로 `parents`에는 추론 표시를 합니다.
* 서로 다른 Case id 목록마다 항목 색인 하나.
* 평가마다 Run 위치별로 `eval` 하나. 그 Run의 점수를 점수가 있는 모든 Case에 대해 담습니다. `seed`에는 Case 목록에서 Run의 위치(1, 2, ...)가 들어갑니다. PenguinHarness에는 시드가 없고, 한 평가의 Run들을 구별하는 것이 위치이기 때문입니다. `evaluator`에는 모델 설정이 들어갑니다.

**파일의 평균은 저장하지 않습니다.** 스토어의 모든 평균은 Run 점수로 계산하므로 `vrsi items STORE --metric score`와 `vrsi compare`는 누구나 다시 계산할 수 있는 숫자에 근거합니다. 명령은 또 파일의 평균 가운데, 그것이 나타내는 점수들의 평균과 PenguinHarness가 정한 반올림(소수 둘째 자리)보다 크게 다른 것이 몇 개인지 출력합니다. Case의 점수와 그 Run들, 평가의 점수와 그 Case 점수들을 비교합니다. 세기만 하며, 거부하거나 고치지 않습니다.

### 6.2 제한

* 실험적: `@penguinharness/rsi-workbench` 0.2.0의 스코어보드 형식(리더 `scoreboard.ts`와 Skills)에 맞춰 작성했고, 그 패키지에 들어 있는 예제 Benchmark의 스코어보드(패키지 스스로 예제 데이터라고 부르는 것)와 손으로 만든 파일로 테스트했습니다. **실제 PenguinHarness 평가가 쓴 스코어보드로는 아직 실행하지 않았습니다.**
* `decision`은 쓰지 않습니다. 파일에 있는 것은 평가이지 결정이 아닙니다. 버전이 수락되었는지는 적혀 있지 않고, PenguinHarness가 거부한 후보는 아예 들어가지 않습니다.
* 가져오기는 사후에 만든 기록입니다. 해시 체인은 가져온 시점부터 가져온 내용을 보호하지만, 파일이 그 전에 편집되었는지는 보여 줄 수 없습니다.
* 같은 파일을 다시 가져오면 그 평가가 두 번 더해집니다. 스코어보드는 새 실행에 한 번만 가져오세요.
* 가져오지 않는 것: 비용, 소요 시간, 세션 id, 요약, 각 평가의 시각(레코드에는 가져온 시각이 들어가며, 파일의 순서는 유지됩니다).
* PenguinHarness 자체 리더가 형식에 맞지 않아 버리는 항목은 같은 규칙으로 건너뛰며, Case를 두 번 적은 항목도 건너뜁니다. 그 수를 명령이 출력합니다.
* 두 버전을 비교할 때 Run 1과 Run 1을 짝짓는 것은 파일 안의 위치를 따른 것입니다. Run은 독립된 반복이므로 다른 짝짓기도 똑같이 타당합니다.

## 7. 진화 탐색의 프로그램

OpenEvolve와 ShinkaEvolve는 탐색이 만들어 낸 것을 프로그램의 집합으로 보관합니다. 각 프로그램에는 id, 코드, 부모의 id, 평가가 돌려준 숫자가 있습니다. 둘 다 사후에 같은 레코드로 가져옵니다.

```bash
vrsi import-openevolve STORE out/checkpoints/checkpoint_100 --run NAME [--trace out/evolution_trace.jsonl] [--metric combined_score] [--lower-is-better]
vrsi import-shinka     STORE results/programs.sqlite        --run NAME
```

기록되는 것(모두 가져옴 표시):

* 프로그램마다 종류 `code`인 `artifact` 하나. **id는 프로그램 코드의 SHA-256입니다**. 코드는 두 프레임워크 모두 저장합니다. 코드가 같은 두 프로그램은 아티팩트 하나입니다. 부모는 프레임워크가 적어 둔 것입니다.
* 프로그램과 지표마다 `eval` 하나. 프레임워크가 저장한 숫자를 항목이 하나인 항목 색인에 기록합니다. **이 프레임워크들은 프로그램마다 숫자 하나를 보관할 뿐 테스트 케이스별 결과를 보관하지 않으므로**, 두 프로그램의 비교는 양쪽 측정 하나씩에 근거합니다(`n` = 1). vRSI는 잡음 추정을 더하지 않습니다.
* **점수가 나오기 전에 평가가 실패한** 프로그램은 주 지표의 `eval` 하나를 그 `outcome`(`error` 또는 `timeout`; 파일에 있으면 오류 종류도)과 함께, 숫자 없이 받습니다. 따라서 실패로 세어지고 결코 점수 0으로 세어지지 않습니다.
* 프레임워크가 최선으로 추적하는 프로그램(`best_program_id`)에 대해, 파일에 있는 그 가장 오래된 조상과 비교한 `decision` 하나.

두 프레임워크 모두 예산(반복 수, 세대 수, API 비용 한도)이나 실행이 어떻게 끝났는지를 이 파일들에 쓰지 않으므로, 이들에 대해서는 `run.budget`도 `run_end`도 기록하지 않습니다.

### 7.1 OpenEvolve

체크포인트 디렉터리에는 **그 순간 집단에 있는** 프로그램이 들어 있습니다. 집단 한도 때문에 빠진 프로그램은 없고, 체크포인트의 프로그램이 이제 없는 부모를 가리킬 수 있습니다. 그런 경우가 몇 개인지 명령이 출력합니다.

실행에서 `evolution_trace.enabled: true`로 했다면 그 `evolution_trace.jsonl`을 `--trace`로 넘기세요. 각 줄은 부모, 자식, 둘의 지표를 밝히므로, 체크포인트에서 사라진 프로그램이 점수와 계보상의 위치와 함께 돌아옵니다. 트레이스에 그 코드가 들어 있는 것은 실행에서 `include_code: true`로 했을 때뿐입니다. 그렇지 않으면 그런 프로그램은 id로 기록합니다(그때 아티팩트 id는 이름의 해시이며, 레이블에 그렇게 적습니다).

지표 하나를 가져오며, `--metric`으로 다른 것을 지정하지 않으면 `combined_score`입니다. OpenEvolve는 `combined_score`로 순위를 매기며 클수록 좋습니다. 다른 지표는 어느 방향이 좋은지 파일에 없으므로, 해당하면 `--lower-is-better`로 지정하세요.

OpenEvolve는 평가에서 예외가 난 프로그램에 `{"error": 0.0}`을 저장하고, 시간이 다 되었으면 `"timeout": true`를 붙입니다. 이런 프로그램은 실패(`outcome` `error` 또는 `timeout`)로 기록됩니다. 평가기 아티팩트가 켜져 있으면 프로그램의 `artifacts_json`에 있는 `error_type`이 오류 종류(예외의 클래스 이름, 또는 `crash`, `memory_limit` ...)를 알려 줍니다. 오류 메시지는 읽지 않습니다.

### 7.2 ShinkaEvolve

`programs.sqlite`는 맞든 틀리든 실행의 모든 프로그램을 보관합니다. 프로그램마다 지표 두 개를 저장된 그대로 가져옵니다: `combined_score`와 `correct`(프로그램이 작업의 검증을 통과했는지). ShinkaEvolve가 다른 섬을 위해 만드는 첫 프로그램의 사본은 같은 코드이고 다시 평가되지 않았으므로, 아티팩트도 측정값도 더하지 않습니다. 데이터베이스는 읽기 전용으로 엽니다.

ShinkaEvolve는 부모 옆에 어떤 프로그램을 프롬프트에 넣었는지도 씁니다(`archive_inspiration_ids`, `top_k_inspiration_ids`). 이들은 아티팩트의 `shown` 목록, 즉 모델이 그 프로그램을 쓸 때 부모 말고 보여 준 것이 됩니다. 이미 기록된 프로그램만 나열하며, 그 프로그램 자신이나 부모는 나열하지 않습니다. 같은 코드의 두 프로그램은 아티팩트 하나이므로 한 번만 나열합니다.

평가가 실패한 프로그램은 `combined_score` 0.0, `correct` false로 저장됩니다. 최근 버전은 프로그램 메타데이터(`evaluation_failed`)에 이를 표시하므로, 그런 프로그램은 이 두 숫자 대신 실패(`outcome` `error`)로 기록됩니다. 프로그램을 전혀 만들지 못한 제안(ShinkaEvolve의 `attempt_log`)은 기록할 후보가 없으므로 읽지 않습니다.

### 7.3 실행 중인 탐색 따라가기: `vrsi watch`

`vrsi watch`는 같은 파일을 **탐색이 실행되는 동안** 옆에서 도는 자신의 프로세스에서 읽고, 프레임워크가 쓴 지 몇 초 뒤에 새로운 것을 기록합니다:

```bash
vrsi watch STORE openevolve out                     --run NAME [--interval 5] [--metric combined_score] [--lower-is-better]
vrsi watch STORE shinka     results/programs.sqlite --run NAME [--interval 5]
```

* **탐색은 바뀌지 않습니다.** 아무것도 import하지 않고, 설정에 아무것도 더하지 않고, 그 디렉터리에 아무것도 쓰지 않습니다. 워처는 `--interval`초(기본 5)마다 파일을 읽고, 데이터베이스는 읽기 전용으로 엽니다. Ctrl+C(또는 SIGTERM)로 멈추면 두 번의 읽기 사이에서 멈추고 저장소를 깔끔하게 닫습니다. `--once`는 한 번 읽고 멈춥니다.
* **프레임워크가 나중에 지우는 상태도 봅니다.** OpenEvolve에서는 `checkpoints/checkpoint_<N>`이 나타날 때마다 오래된 것부터, 그 `metadata.json`이 완성되면 읽습니다(OpenEvolve는 이 파일을 마지막에 씁니다). 그래서 나중 체크포인트에 더는 없는 프로그램도 코드와 계보상의 위치와 함께 기록됩니다. 실행 후 마지막 체크포인트만 읽으면 잃어버립니다. `evolution_trace.jsonl`이 있으면 그것도 읽습니다. 장난감 작업에서 OpenEvolve 0.4.1을 실행했을 때(30회 반복, 3회마다 체크포인트, 개체군 한도 6, 트레이스 끔) 워처는 31개 프로그램 중 27개와 최선 프로그램의 변화 7번을 기록했습니다. 마지막 체크포인트에는 프로그램 6개뿐입니다.
* **최선 프로그램이 바뀔 때마다 하나의 결정입니다.** 관찰된 시각과 함께, 프레임워크가 최선으로 추적하는 프로그램이 바뀔 때마다 기록된 가장 오래된 조상에 대한 `decision`을 하나 씁니다(게이트 `<framework>-best-program`).
* **기록에는 `obs`**(실행이 계속되는 동안 얻음) 표시를 하며 `imp`가 아닙니다. `adapter` 기록은 파일을 통해 왔음(`via` = `files`)을 알려 줍니다.
* **상태 파일을 두지 않습니다.** 무엇이 기록되었는지는 로그가 말해 줍니다. 그 실행에 그 코드와 지표의 측정이 파일이 주는 수만큼 아직 없을 때만 측정을 씁니다. 멈춘 워처는 같은 명령으로 다시 시작할 수 있고 새로운 것만 씁니다. 같은 파일에 `vrsi import-openevolve`와 `vrsi import-shinka`를 다시 실행해도 마찬가지입니다.
* 실행 중에 워처는 다른 `Recorder`처럼 저장소의 쓰기 잠금을 잡습니다. 전용 저장소(적어도 전용 실행)를 주세요. 대시보드와 다른 읽기 도구는 동시에 동작합니다.

### 7.4 제한

* OpenEvolve 0.4.1과 ShinkaEvolve 0.0.8(PyPI `shinka-evolve`)로 실행했습니다: 각각 장난감 작업에서 실제 탐색 한 번, `openevolve-run`으로 12번 반복, `ShinkaEvolveRunner`로 10세대. 언어 모델 대신 모든 요청에 정해진 수정으로 답하는 로컬 대역을 썼습니다. 그 실행들이 쓴 체크포인트, 트레이스, 데이터베이스가 테스트 데이터입니다(`tests/adapters/data`). **실제 언어 모델이나 실제 작업으로 한 탐색의 출력으로는 아직 실행하지 않았습니다.** ShinkaEvolve에서는 임베딩, 메타 추천, 프롬프트 진화를 껐습니다.
* 가져오기는 사후에 만든 기록입니다. 해시 체인은 가져온 시점부터 가져온 내용을 보호하지만, 파일이 그 전에 편집되었는지는 보여 줄 수 없습니다. `vrsi watch`는 이 틈을 한 간격으로 줄이지만 없애지는 못합니다.
* 같은 파일을 다시 가져오거나 다시 지켜봐도 새로 쓰는 것은 없습니다. 읽은 뒤에 프레임워크가 제자리에서 바꾼 파일(나중에 갱신된 프로그램 행)은 다시 읽지 않습니다. 처음 기록한 것이 남습니다.
* `vrsi watch`는 위 장난감 작업에서 실행 중인 OpenEvolve 0.4.1 탐색 옆에서 실행했습니다. ShinkaEvolve는 실제 실행의 데이터베이스 사본에 행을 더하는 테스트에서만 지켜봤고, 실행 중인 `ShinkaEvolveRunner` 옆에서는 아직입니다.
* 프로그램별 결정은 쓰지 않습니다. 두 프레임워크 모두 개별 프로그램을 수락하거나 거부하지 않고, 평가한 프로그램을 모두 집단에 더하기 때문입니다. 기록하는 유일한 결정은 프레임워크의 최선 프로그램 선택입니다.
* 가져오지 않는 것: 프롬프트, 모델 응답, 변경 설명과 diff, 평가기의 산출물과 텍스트 피드백, 임베딩, 섬, 아카이브와 특징 격자, 모델 이름, 토큰 사용량, 비용, 시간. ShinkaEvolve에서는 작업이 자유롭게 정의하는 맵인 공개 지표와 비공개 지표도. OpenEvolve에서는 고른 지표 말고 모든 지표.
* OpenEvolve의 트레이스는 압축하지 않은 JSONL로 읽습니다. JSON, HDF5, 압축 형식과 실패한 반복의 파일은 읽지 않습니다.
* 코드가 부모와 같은 프로그램은 부모와 같은 아티팩트입니다.

## 8. 학습 단계에 걸친 검증 샘플

### 8.1 verl

`trainer.validation_data_dir`를 설정하면 verl은 검증할 때마다 그 디렉터리에 `<global step>.jsonl`을 씁니다. 생성된 샘플마다 한 줄이며, `input`(프롬프트), `output`, `gts`, `score`(샘플의 보상), 그리고 보상 함수가 돌려준 추가 숫자가 들어 있습니다. 디렉터리는 사후에 가져옵니다.

```bash
vrsi import-verl STORE path/to/validation_data_dir --run NAME [--metric score] [--lower-is-better]
vrsi items STORE --run NAME --metric score      # each sample over the steps
```

얻는 것은 학습 내내 각 검증 샘플이 거친 경로입니다. 0단계에서 틀리고, 100단계부터 맞고, 200단계에서 다시 틀리는 식입니다. 손실이나 보상 곡선은 가져오지 않습니다.

기록되는 것(모두 가져옴 표시):

* 줄에는 단계를 넘어 샘플을 따라다니는 id가 없습니다(verl 0.11.0.dev는 `uid`를 쓰지만 검증할 때마다 새 값입니다). 그래서 **샘플은 프롬프트로 알아봅니다**. 항목 id는 `input` 텍스트의 SHA-256이며, 다른 모든 항목 id처럼 키가 있는 가명으로 저장합니다. 프롬프트, 출력, 정답은 저장하지 않습니다. 파일은 단계마다 샘플을 다른 순서로 나열할 수 있으며, 같은 프롬프트 집합은 항목 색인 하나입니다.
* 단계마다 종류 `weights`인 `artifact` 하나. **파일에는 가중치가 없으므로 아티팩트 id는 이름(실행 이름과 단계)의 해시입니다**. 레이블에 그렇게 적습니다. 부모는 디렉터리에서 바로 앞 단계입니다. 파일에 적혀 있지 않으므로 `parents`에는 추론 표시를 합니다.
* 단계마다 모든 샘플의 숫자를 담은 `eval` 하나. 한 단계에서 같은 프롬프트가 여러 번 나오면(`val_kwargs.n`이 1보다 크거나, 데이터에 같은 프롬프트가 두 번 있는 경우) 두 번째 이후의 출현은 각각 추가 `eval`에 들어가고, `seed`에 출현 위치(1, 2, ...)가 들어갑니다.

### 8.2 제한

* verl 학습이 쓴 파일로 실행했습니다: 커밋 `531dd74a`의 verl 0.11.0.dev(2026-12-22), GSM8K에서 GRPO를 쓰는 `main_ppo`, Qwen2.5-0.5B-Instruct, 16 GB RTX 5070 Ti 한 장에서 6 학습 단계, 100줄짜리 파일 네 개. 모든 줄을 읽었고, 저장된 점수 400개는 파일과 줄마다 같습니다. **그 실행에서 verl은 모든 샘플에 0점을 주었습니다**. verl의 GSM8K 채점기는 `#### number` 형식의 답만 받아들이는데, 이 작은 모델은 그 형식으로 쓰지 않기 때문입니다. 똑같은 0들로는 점수가 올바른 샘플에 갔는지 보여 줄 수 없으므로, 같은 파일의 `score` 필드를 verl 자체 GSM8K 채점기의 `flexible` 모드로 다시 계산해 확인했습니다: 400개 중 162개 점수가 1이고, 저장된 점수 400개가 모두 파일과 같으며, 한 줄 어긋난 짝짓기라면 198곳에서 달라집니다. 실행하지 않은 것: 샘플마다 verl 자체 점수가 다른 학습, 다른 보상 함수, `val_kwargs.n`이 1보다 큰 경우, verl의 다른 트레이너. 가져오기 도구는 처음에 verl 0.9.0의 소스(`RayPPOTrainer._write_generations`)에 맞춰 작성했습니다.
* 프롬프트 텍스트가 같은 서로 다른 두 샘플은 구별할 수 없으며, 한 샘플의 두 번 출현으로 읽습니다.
* 단계 사이에 프롬프트가 바뀌는 샘플(예를 들어 날짜가 들어간 시스템 프롬프트)은 단계마다 다른 샘플이 되어 경로가 없습니다.
* `decision`은 쓰지 않습니다. verl은 결정을 내리지 않기 때문입니다. 가져오기는 사후에 만든 기록이며, 해시 체인은 가져온 시점부터 가져온 내용을 보호합니다.
* 샘플마다 숫자 하나를 가져옵니다: `score`, 또는 `--metric`으로 지정한 필드. 가져오지 않는 것: 생성된 출력, 정답, 다른 필드. verl이 텍스트로 쓴 값(보상 함수 추가 값의 일부 숫자 유형에서 그렇게 합니다)은 숫자로 읽지 않으며, 그런 줄은 건너뛴 것으로 셉니다.
* 같은 디렉터리를 다시 가져오면 그 측정값이 두 번 더해집니다. 새 실행에 한 번만 가져오세요.
