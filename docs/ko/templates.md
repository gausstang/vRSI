# 템플릿: 한 종류의 RSI 루프를 연결하고 표시하기

[English](../templates.md) · [简体中文](../zh-CN/templates.md) · [日本語](../ja/templates.md) · **한국어** · [Español](../es/templates.md) · [Deutsch](../de/templates.md) · [Français](../fr/templates.md)

RSI 루프는 서로 다릅니다. 프롬프트를 고쳐 쓰는 루프도 있고, 가중치를 학습하는 루프도 있고, 도구를 호출하는 에이전트 하네스도 있습니다. **템플릿**은 한 종류의 루프를 기술합니다. 어떤 어댑터가 보고하는지, 다이어그램에 어떤 단계가 있는지입니다. CSV 파일 하나이며 데이터만 담습니다. 코드도, 수식도, 특정 컴퓨터에 관한 정보도 없습니다. 템플릿을 골라도 루프는 달라지지 않습니다. vRSI는 여전히 루프가 보고한 내용을 기록하고 보여 줄 뿐입니다.

## 1. 템플릿 사용

```bash
vrsi template list                               # built-in templates and yours
vrsi template show hf-lora                       # sources, adapters on this machine, stages
vrsi template use hf-lora ./store --run exp-1    # record the template for the run
```

`vrsi template use` 는 실행에 `template` 레코드(템플릿 식별자와 내용의 SHA-256)를 기록합니다. 레코더를 직접 호출하는 소스에 대해서는 템플릿이 밝힌 보고 범위를 `adapter` 레코드로 기록합니다. 그런 다음 소스별로 다음에 할 일을 출력합니다. 템플릿은 어댑터를 설치하거나 내려받지 않습니다.

| 표시 | 의미 |
|---|---|
| 내장 | 어댑터가 vRSI에 포함되어 있습니다. 실행할 명령이나 Python 호출이 표시됩니다 |
| 설치됨 | 설치한 패키지가 어댑터를 등록했습니다. 이름을 지정할 때만 그 코드를 로드합니다: `vrsi.attach(..., allow=["name"])` |
| 어댑터 없음 | 이 컴퓨터에는 해당 소스를 보고하는 것이 없습니다. [어댑터 SDK](adapter-sdk.md)로 만들기 시작하는 `vrsi adapter new ...` 명령이 표시됩니다. 실행은 나머지 소스가 보고하는 내용을 계속 기록합니다 |

Python에서는 `vrsi.attach` 가 같은 일을 하고 레코더와 어댑터 객체를 돌려줍니다.

```python
import vrsi

with vrsi.attach("hf-lora", "./store", run="exp-1") as run:
    trainer.add_callback(run.adapter("trainer"))   # trainer: your transformers.Trainer
    trainer.train()

with vrsi.attach("generic", "./store", run="exp-2") as run:
    a = run.rec.artifact("prompt v1", kind="prompt")   # run.rec is a vrsi.Recorder in observe mode
```

템플릿으로 설정된 실행은 대시보드가 그 템플릿으로 그립니다. 상자, 화살표, 위치, 아이콘은 템플릿에서, 수치는 실행의 레코드에서 옵니다(`vrsi serve`, `vrsi report`). 실행이 기록한 바로 그 버전만 사용하며, 이 컴퓨터에 그 버전이 없으면 그렇다고 알리고 다른 버전으로는 그리지 않습니다. 레코드만으로 도출한 다이어그램은 그 아래에 그대로 표시됩니다.

## 2. 내장 템플릿

| 템플릿 | 루프 | 어댑터 | 상태 |
|---|---|---|---|
| `generic` | 레코더를 직접 호출하는 루프: 제안, 후보, 평가, 비교, 결정, 채택됨 | `record-api` | `experimental` |
| `selftrain` | 자신의 다음 가중치를 학습하는 루프. 학습 단계는 선택이며 Hugging Face 콜백으로 보고 | `record-api`, `hf-trainer` | `experimental` |
| `hf-lora` | Hugging Face Trainer와 LoRA / QLoRA를 쓰는 학습 한 번. 완료된 어댑터 디렉터리도 가져올 수 있습니다 | `hf-trainer`, `peft-dir` | `experimental` |
| `claude-code` | Claude Code 세션의 도구 호출(결과별) | `claude-code` | `experimental` |
| `sft-data` | 라운드마다 데이터 레시피를 바꾸는 지도 미세조정: 데이터, 학습, 가중치, 평가, 결정. 학습과 평가는 파일에서 가져올 수 있습니다 | `record-api`, `hf-trainer`, `train-dir`, `scalar-log`, `lm-eval-samples` | `experimental` |
| `kernel-opt` | 커널 최적화: 커널 버전, 테스트 형상별 정확성과 지연, 결정, 홀드아웃 형상의 정확성([가이드](kernel-optimisation.md)) | `record-api` | `experimental` |

여섯 템플릿 모두 `experimental` 입니다. 사용하는 어댑터는 테스트되었지만([학습과 도구 호출 기록](adapters.md) 참조), 특정 프레임워크 버전에 대해 처음부터 끝까지 실행해 본 템플릿은 아직 없습니다. `tested_with` 에 그 버전을 적은 경우에만 `verified` 가 됩니다.

## 3. 내 템플릿

```bash
vrsi template new my-loop --from generic         # your copy, version 1
vrsi template export my-loop my-loop.csv         # edit this file in a spreadsheet or an editor
vrsi template validate my-loop.csv               # lists every problem, saves nothing
vrsi template import my-loop.csv                 # saved as version 2
vrsi template show my-loop --store ./store --run exp-1   # the stages with the numbers of a run
```

내 템플릿은 내 디렉터리에 보관됩니다(`VRSI_TEMPLATES`, 없으면 설정 디렉터리 아래 `vrsi/templates`. 명령 하나에만 쓰려면 `--library DIR`). 저장은 덮어쓰지 않습니다. 가져올 때마다 새 파일 `<id>/<number>-<hash>.csv` 가 생기고, 번호가 가장 큰 것이 현재 버전입니다. 내장 템플릿은 읽기 전용입니다. 바꾸려면 새 식별자로 복사하세요. 템플릿 공유는 이 CSV 파일 하나를 보내는 것입니다.

## 4. 파일

셀이 `[name]` 하나뿐인 행이 섹션을 시작하고, 다음 행이 그 섹션의 헤더이며, 그 뒤의 행이 데이터입니다. 구분자는 쉼표, 세미콜론, 탭을 받아들이고 바이트 순서 표시가 있어도 없어도 됩니다. 어느 로캘의 스프레드시트에서 저장해도 읽을 수 있습니다.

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

| 섹션 | 열 | 의미 |
|---|---|---|
| `[template]` | `key,value` | `format`, `id`, `name`(레이블 키). 선택: `family`, `status`, `tested_with` |
| `[sources]` | `source,adapter,via,required,observes,roles` | 루프를 관측하는 지점마다 한 행: 어댑터 이름, 연결 방식, 템플릿에 필수인지, 보고하는 레코드 유형(및 모델 호출 역할) |
| `[params]` | `source,param,type,required,default` | 소스의 선택 설정: `str`, `int`, `float`, `bool`, `path`. `path` 는 특정 컴퓨터에 속하므로 기본값이 없습니다 |
| `[stages]` | `stage,label,record_type,where,expected,icon,x,y,group` | 다이어그램의 상자: 상자가 담는 레코드 유형, 선택 필터, 루프가 보고할 것으로 기대되는지, 위치 |
| `[edges]` | `from,to,kind,label` | 상자 사이의 화살표: `flow`, `feedback`, `about` |
| `[tiles]` | `stage,metric,field,unit,order` | 상자에 표시하는 수치: `count`, 또는 숫자 필드 하나의 `latest`, `mean`, `min`, `max`, `sum` |
| `[labels]` | `key,en,zh-CN,ja,ko,es,de,fr` | 표시되는 모든 문구(최대 일곱 언어). 영어는 필수이고 다른 언어가 비어 있으면 영어를 표시합니다 |
| `[icons]` | `icon,path` | 단계에 쓸 내 이미지: 이름과 내 컴퓨터에 있는 PNG 또는 JPEG 파일의 경로 |
| `[alerts]` | `alert,label,level,on,stage,from,to,metric,field,is,op,value` | 대시보드에서 단계나 화살표에 표시를 하기 위한 내 규칙(4.1절) |

vRSI에는 아이콘 세트가 포함되어 있습니다. 내장 템플릿을 `vrsi template show` 로 보면 `icon` 열에 이름이 나옵니다. 내 아이콘을 쓰려면 `[icons]` 에 이름과 PNG 또는 JPEG 파일 경로(최대 256 KiB. 상대 경로는 템플릿 라이브러리 기준)를 한 행 추가하고 그 이름을 `[stages]` 에서 사용하세요. vRSI는 파일을 읽기만 합니다. 표시할 수 없는 이미지는 페이지에 알리고 기본 아이콘으로 대체합니다.

### 4.1 내 규칙: `[alerts]`

vRSI는 기록하고 보여 줄 뿐입니다. 실행에 문제가 있는지를 말하는 규칙은 없으며, 내장 템플릿에도 없습니다. 대시보드가
무언가를 표시하게 하려면 템플릿의 `[alerts]` 섹션에 규칙을 직접 씁니다. 그러면 실행의 상태 기계([debugging.md](debugging.md)
11절)가 각 규칙을 그 규칙이 읽은 수치와 함께 나열하고, 성립하는 규칙의 단계나 화살표에 색을 입힙니다. 페이지에는 이것이
템플릿 작성자의 규칙이라고 표시됩니다. 규칙은 보이는 것만 바꿉니다. 루프를 멈추거나, 통과 여부를 정하거나, 바꾸는 일은
절대 없습니다.

규칙은 실행의 레코드에서 **수치 하나**를 읽어 **고정값 하나**와 비교하고, 수준 하나를 지정합니다.

| 열 | 의미 |
|---|---|
| `alert` | 규칙의 이름. 파일 안에서 유일 |
| `label` | `[labels]`의 키: 규칙에 표시할 문구 |
| `level` | `info`, `warn`, `alarm`: 파랑, 주황, 빨강. 선택은 사용자가 하며 vRSI는 여기에 의미를 부여하지 않습니다 |
| `on` | 규칙이 읽는 것: `stage`, `move`, `quiet`, `streak`(아래) |
| `op`, `value` | 비교: `lt` <, `le` ≤, `gt` >, `ge` ≥, `eq` =, `ne` ≠, 그리고 비교할 수치 |

| `on` | 읽는 것 | 사용하는 칸 |
|---|---|---|
| `stage` | 단계의 수치 하나. 타일에 표시되는 것과 똑같음 | `stage`, `metric`(`count`, `latest`, `mean`, `min`, `max`, `sum`), `field`(`count`에는 쓰지 않음) |
| `move` | 로그가 한 단계에서 다른 단계로 바로 넘어간 횟수 | `from`, `to` |
| `quiet` | 실행 전체 또는 한 단계의 최신 레코드 이후 지난 초 | `stage`(선택) |
| `streak` | 한 단계의 최신 레코드 가운데 어떤 필드가 주어진 문자열인 것이 연속으로 몇 개인지. `!text`는 그 문자열이 아닌 모든 것 | `stage`, `field`, `is` |

그 종류의 규칙이 쓰지 않는 칸은 비워 둡니다. 예:

```
[alerts]
alert,label,level,on,stage,from,to,metric,field,is,op,value
low,a_low,warn,stage,evaluate,,,latest,mean,,lt,0.6
rej,a_rej,alarm,streak,decide,,,,verdict,!accept,ge,3
back,a_back,info,move,,evaluate,candidate,,,,gt,0
quiet,a_quiet,alarm,quiet,,,,,,,gt,600
```

첫째 규칙은 최신 평가의 평균이 0.6 미만인 동안 성립합니다. 둘째는 최근 세 번의 결정이 `accept`가 아니었을 때,
셋째는 평가 바로 다음에 새 후보가 이어진 순간부터, 넷째는 10분 동안 레코드가 도착하지 않았을 때 성립합니다.

* 수치가 아직 없는 규칙(레코드가 없는 평균 등)은 *아직 읽을 것이 없음*으로 표시됩니다. 성립하지도, 성립하지 않지도
  않습니다.
* `quiet` 규칙은 실시간 대시보드만 평가합니다. 읽는 시각이 필요하기 때문입니다. 오프라인 보고서와 되돌아보기 슬라이더는
  평가하지 않습니다. 이를 위해 실시간 페이지는 30초마다 상태 기계를 다시 읽습니다.
* 라운드 단위 규칙("N 라운드 동안 개선 없음")은 없습니다. 데이터 형식이 라운드를 나타내지 않기 때문입니다. 결정에 대한
  `streak`가 레코드로 말할 수 있는 가장 가까운 것입니다.
* 규칙은 템플릿 버전의 일부입니다. 규칙이 다른 템플릿은 해시도 다릅니다. `[alerts]`가 없는 템플릿은 이 섹션이 생기기
  전의 해시를 그대로 유지합니다.
* 규칙은 템플릿을 가진 컴퓨터의 대시보드가 읽습니다. 중앙 노드로 보내지 않습니다.

## 5. 파일 규칙

- 읽기는 엄격합니다. 알 수 없는 섹션, 열, 키, 레코드 유형, 필드가 있거나 파일이 정의하지 않은 단계, 소스, 레이블을 참조하면 파일 전체가 유효하지 않습니다. 유효하지 않은 파일에서는 아무것도 저장되지 않으며, 모든 문제가 섹션, 행, 열과 함께 나열됩니다.
- 스프레드시트가 수식으로 실행할 셀(`=`, `+`, `-`, `@` 로 시작하는 셀. 전각 문자 포함)은 이스케이프하지 않고 거부합니다. 빼기 기호로 시작할 수 있는 것은 숫자 열뿐입니다.
- `where` 는 같음 비교만 지원하며 해당 레코드 유형의 텍스트 필드에 씁니다: `role=proposer`, `verdict=accept`, `kind=adapter`. 조건이 여러 개면 `;` 로 잇습니다.
- 타일은 상자에 담긴 레코드의 사실 그대로입니다. `field` 는 해당 레코드 유형의 숫자 필드이거나 `metrics.loss` 같은 `map.key` 입니다. 값이 없으면 타일은 비어 있고 0이 되지 않습니다.
- 내용 해시는 행의 내용을 대상으로 하며 배치는 대상이 아닙니다. 다른 구분자, 따옴표, 행 순서로 다시 저장해도 바뀌지 않습니다. 로그의 `template` 레코드가 이 해시를 담으므로, 읽는 쪽은 실행이 어느 버전으로 설정되었는지 알 수 있습니다.
- 한도: 파일당 1 MiB, 단계 500개, 간선 2000개, 셀당 2000자.

## 6. 아직 없는 것

- 페이지에서는 아직 템플릿을 편집할 수 없습니다. export와 import로 변경하세요.
- GEPA, ACE, OpenEvolve, ShinkaEvolve, LLaMA-Factory 템플릿은 아직 없습니다. 필요한 어댑터가 아직 없기 때문입니다.
- 루프가 쓰는 파일 디렉터리를 감시하는 명령은 아직 없습니다.
