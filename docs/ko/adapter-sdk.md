# 어댑터 SDK: 내 루프를 vRSI에 연결하기

[English](../adapter-sdk.md) · [简体中文](../zh-CN/adapter-sdk.md) · [日本語](../ja/adapter-sdk.md) · **한국어** · [Español](../es/adapter-sdk.md) · [Deutsch](../de/adapter-sdk.md) · [Français](../fr/adapter-sdk.md)

어댑터는 RSI 루프 옆에 서서 루프가 한 일을 보고합니다. 루프에는 절대 참여하지 않습니다. 이 SDK를 쓰면 어댑터는 작은 클래스 하나가 됩니다. 무엇을 볼 수 있는지 선언하고, 루프의 이벤트마다 메서드를 하나씩 작성하고, 규칙을 지키는지 테스트 키트로 확인합니다. vRSI에 포함된 어댑터는 [학습과 도구 호출 기록](adapters.md)에 설명되어 있습니다.

## 1. 명령 두 개로 시작하기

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

생성된 테스트는 작은 대역 루프로 바로 통과합니다. 남은 일은 대역 루프를 실제 루프 호출로 바꾸고, 루프가 보고하는 내용을 훅에 채우는 것입니다.

## 2. 어댑터 클래스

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

훅 안에서 `self.rec`는 `vrsi.Recorder`입니다. 라이브러리의 모든 기록 호출을 쓸 수 있습니다. 어댑터에 넘긴 키워드 인자는 레코더로 전달됩니다(`run`, `name`, `metrics`, `labels`, `seed`, `background`, `encrypt` 등).

| 속성 | 의미 |
|---|---|
| `name` | 짧은 식별자. 로그에 기록됩니다 |
| `via` | 어댑터가 붙는 지점: `callback`(프레임워크의 콜백), `files`(루프가 쓰는 파일), `protocol`(루프와 서비스 사이의 통신), `api`(루프가 직접 하는 호출) |
| `observes` | 보고하는 레코드 유형: `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` |
| `roles` | 선택 사항. `model_call`과 함께: `proposer`, `evaluator`, `judge`, `other` |
| `version` | 선택 사항인 버전 문자열 |
| `source` | `"obs"`(기본값)는 실행 중인 루프를 지켜보는 어댑터, `"imp"`는 끝난 루프가 남긴 것을 읽는 어댑터 |

## 3. 계약

- **바이패스 전용.** 어댑터는 observe 모드로 기록하며 reuse 모드는 거부합니다. 모든 `on_...` 메서드는 본문이 무엇을 반환하든 `None`을 반환하므로 루프로 되돌아가는 것이 없습니다.
- **장애는 루프에 닿지 않습니다.** `on_...` 메서드 안의 예외, 가득 찬 디스크, 열 수 없는 저장소는 로그에 남고 `adapter.errors`에 집계될 뿐이며 루프는 계속됩니다. `strict=True`이면 대신 예외를 발생시킵니다. 개발 중에 사용하세요.
- **관측 범위 선언.** `observes`는 `adapter` 레코드로 로그에 기록됩니다([데이터 형식 §6.2](data-format.md)). 나열하지 않은 단계는 어댑터의 관측 범위 밖입니다. 나열했지만 레코드가 없는 단계는 보고된 것이 없었다는 뜻입니다. 대시보드는 이 둘을 구분할 수 있고 추측할 필요가 없습니다.
- 훅은 일반 메서드여야 합니다. `async def`와 제너레이터는 클래스를 정의할 때 거부됩니다. 이름이 `on_...`으로 시작하지 않는 메서드는 이 보호가 없는 일반 메서드입니다.

## 4. 루프에 연결하기

**루프에 콜백이 있거나 루프를 수정할 수 있는 경우:** 훅을 호출합니다.

```python
adapter = MyLoopAdapter("./vrsi-store", run="exp-1")
adapter.on_start(item_ids)
for ... in my_loop:
    adapter.on_candidate(text, parent_text, results, accepted)
adapter.close()
```

**루프에 콜백이 없는 경우:** 루프의 함수를 감쌉니다. 래퍼는 함수의 결과를 그대로 반환한 뒤 보고합니다. 함수의 예외는 그대로 전달되며 보고되지 않습니다.

```python
loop.evaluate = adapter.watch(loop.evaluate, adapter.on_evaluated)
# on_evaluated(result, *args, **kwargs) is called after each loop.evaluate(*args, **kwargs)
```

**루프가 끝났고 파일만 남은 경우:** `via = "files"`와 `source = "imp"`를 설정하고, 파일을 읽어 훅을 호출합니다. 그러면 모든 레코드가 가져온 것으로 표시됩니다.

**한 실행에 어댑터가 여럿인 경우:** 레코더 하나를 공유하고, 각자 자신의 선언을 기록합니다.

```python
with vrsi.Recorder("./vrsi-store", run="exp-1") as rec:
    loop_adapter = MyLoopAdapter(rec)
    trainer_cb = vrsi.adapters.hf.trainer_callback(rec)
```

## 5. 테스트 키트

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

키트는 실행들을 비교하므로 `run_loop`는 재현 가능해야 합니다(시드 고정). 키트는 루프를 어댑터 없이, 어댑터와 함께, 모든 쓰기가 실패하는 상태로, 실행 중간부터 쓰기가 실패하는 상태로, 저장소를 열 수 없는 상태로 실행합니다.

| 검사 | 성립해야 하는 것 |
|---|---|
| `declaration` | 클래스 속성이 유효한 선언이다 |
| `loop_repeatable` | 어댑터 없이 두 번 실행한 결과가 같다 |
| `same_result` | 어댑터와 함께 실행한 결과가 같다 |
| `no_errors` | 어댑터가 시작되었고 장애를 하나도 집계하지 않았다 |
| `log_valid` | 기록된 저장소가 `vrsi verify`를 통과한다 |
| `declared_types` | 선언한 레코드 유형과 모델 호출 역할을 모두 기록했고, 선언하지 않은 것은 기록하지 않았다 |
| `numbers_match` | 로그의 개수와 평균이 루프가 스스로 보고한 값과 일치한다(`expect`를 준 경우에만) |
| `survives_write_failure` | 쓰기 실패 시: 같은 결과, 예외 없음, 장애 집계됨 |
| `survives_missing_store` | 저장소를 열 수 없을 때: 같은 결과 |
| `no_network` | 어댑터가 기기 밖으로 나가는 연결이나 이름 조회를 추가하지 않는다 |

`print(report)`는 §1의 표와, 어댑터가 있을 때와 없을 때 루프 한 번의 실행 시간을 보여 줍니다. `workdir=`를 주면 기록된 저장소를 확인용으로 남깁니다.

## 6. 어댑터를 별도 패키지로 배포하기

어댑터가 vRSI 저장소 안에 있을 필요는 없습니다. 클래스를 엔트리 포인트 그룹 `vrsi.adapters`에 등록하세요.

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

목록 조회는 패키지 메타데이터만 읽습니다. `sdk.load()`는 패키지를 임포트하므로, 직접 설치하기로 한 패키지에만 호출하세요.

## 7. 선언 읽기

```python
from vrsi.sdk import declared
declared(view, run)
# {"adapters": [...], "observes": ["artifact", "decision", "eval"], "roles": None}   or None
```

뷰어와 도구를 위한 것입니다. `None`은 그 실행에 선언이 없다는 뜻이며, 관측 범위에 대해 알려진 것이 없습니다. 어댑터가 역할을 지정하지 않고 모델 호출을 보고하면 `roles`는 `None`입니다. 대시보드 요약에는 같은 객체가 `adapters`로 들어 있습니다.

## 8. 한계

- 콜백도, 파일도, 표준 프로토콜도, 감쌀 수 있는 코드도 없는 닫힌 환경은 관측할 수 없습니다. 그 내부에서 기록 API를 직접 호출하는 방법뿐입니다.
- 키트가 보여 주는 것은 키트가 수행한 실행에서 어댑터가 루프를 바꾸지 않았다는 사실입니다. 이것은 테스트이지 증명이 아닙니다.
- `no_network`는 같은 프로세스에서 Python `socket` 모듈을 통해 이루어진 연결과 이름 조회를 셉니다. 자식 프로세스나 네이티브 라이브러리의 통신은 보이지 않습니다.
- vRSI에 포함된 어댑터(`hf-trainer`, `peft-dir`, `claude-code`)는 선언을 기록하지만 아직 `Adapter`의 하위 클래스는 아닙니다.
