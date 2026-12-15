# 빠른 시작

[English](../quickstart.md) · [简体中文](../zh-CN/quickstart.md) · [日本語](../ja/quickstart.md) · **한국어** · [Español](../es/quickstart.md) · [Deutsch](../de/quickstart.md) · [Français](../fr/quickstart.md)

어떤 노트북에서든 5분이면 됩니다. Python 3.8 이상만 있으면 되고 GPU, 로컬 모델, API 키는 필요 없습니다. vRSI는
모델을 직접 호출하지 않습니다. 모델은 여러분의 루프가 API나 다른 방법으로 호출하고, 그 결과를 vRSI에 넘겨줍니다.

이 페이지의 모든 명령은 2026-12-15에 Linux, Python 3.13에서 vRSI 0.1.0a4으로 실행했습니다.

## 1. 설치

하나를 고르세요. 이 버전은 알파이므로 pip와 uv에 사전 릴리스를 받아들이라고 알려 줘야 합니다.

```bash
pip install --pre vrsi
uv pip install --prerelease=allow vrsi
```

Node.js 사용자는 선택적으로 `npm install @vrsi/vrsi`를 쓸 수 있습니다. 검증기와 같은 `vrsi` 명령이 설치됩니다
(`npx vrsi ...`로 실행). `verify`는 Node.js에서 실행되고, 나머지 명령은 Python 패키지로 넘겨지므로 Python 패키지도
설치되어 있어야 합니다.

설치를 확인합니다.

```bash
vrsi doctor
```

버전, 플랫폼, 마지막에 `ok`가 출력됩니다.

## 2. 시뮬레이션 실행 보기

```bash
vrsi demo ./demo-store
vrsi verify ./demo-store
```

`demo`는 프롬프트를 개선하는 루프의 시뮬레이션 실행을 기록합니다(합성 데이터이며 시뮬레이션으로 표시됨).
`verify`는 해시 체인을 검사하고 `OK: 264 records in 1 segments, head ...`를 출력합니다.

## 3. 대시보드 열기

```bash
vrsi serve ./demo-store
```

출력된 주소(`http://127.0.0.1:PORT/`)를 같은 컴퓨터의 브라우저에서 열고 사용자 이름 `admin`, 비밀번호 `admin`으로
로그인합니다. 페이지 아래쪽 *계정*에서 **둘 다 바로 바꾸세요**. 새 비밀번호는 8자 이상이어야 합니다. 바꿀 때까지
페이지와 터미널에 경고가 나옵니다. 대시보드는 이 컴퓨터에서만 수신하며 데이터를 바꾸지 않습니다. Ctrl+C로
멈춥니다.

## 4. 오프라인 보고서 만들기

```bash
vrsi report ./demo-store --out report.html
```

서버와 네트워크 없이 열리는 HTML 파일 하나입니다.

## 5. 같은 항목을 평가마다 따라가기

```bash
vrsi items ./demo-store --metric acc
```

평가마다 로그 순서대로 후보, 평균, 결정, 그리고 이전 평가에 비해 오르거나 내린 항목 수를 보여 줍니다. 그 아래에는
첫 결과와 마지막 결과로 묶은 항목 그룹이 나옵니다(예: "처음엔 오답, 마지막엔 정답"). 이 버전에서는 `--metric`이
필수이며, `acc`는 데모의 메트릭입니다.

## 6. 자신의 루프 기록하기

`loop.py`로 저장하고 실행합니다. 두 결과 목록은 여러분의 평가기가 돌려주는 값을 대신합니다.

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

`items`는 평가 두 개와 "처음엔 오답, 마지막엔 정답 3개"를 보고합니다.

루프가 API로 모델을 호출한다면 `with` 블록 안에서 호출할 때마다 한 줄을 추가하세요. 저장되는 것은 제공자, 모델
이름, 토큰 수뿐이며 메시지는 저장되지 않습니다.

```python
response = client.messages.create(...)                  # your own call, here with the Anthropic SDK
rec.model_call("anthropic", "your-model-name", response=response)

response = client.chat.completions.create(...)          # or with the OpenAI SDK
rec.model_call("openai", "your-model-name", response=response)
```

## 7. 프로그램이 여러 프로세스를 실행하는 경우

**스토어 하나에 쓰는 쪽은 하나.** 한 번에 하나의 `Recorder`만 스토어를 쓰기용으로 열 수 있습니다. vRSI는 스토어
안의 `.lock` 파일 잠금으로 이를 강제합니다. 모든 레코드가 빈틈없는 하나의 일련번호(`seq`)의 다음 번호와 직전
레코드의 해시를 받기 때문입니다. 쓰는 쪽이 둘이면 같은 번호가 두 번 만들어집니다.

**기록하는 프로세스는 결정하는 프로세스.** 즉 후보를 만들고, 결과를 모으고, 채택하거나 기각하는 제어 루프입니다.
워커, 평가용 하위 프로세스, 모델 서버는 스토어를 열지 않습니다. 결과(항목별 결과, 토큰 수)를 제어 프로세스에
돌려주고, 제어 프로세스가 `rec.eval(...)`과 `rec.model_call(...)`로 기록합니다. 제어 프로세스 안의 스레드는 그
하나의 `Recorder`를 함께 써도 됩니다.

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

**두 번째로 쓰는 쪽은 거부되며 합쳐지지 않습니다.** 같은 스토어에 대한 두 번째 `Recorder`는 다른 프로세스든 같은
프로세스든 곧바로 다음 오류로 실패합니다.

```
vrsi.core.store.StoreLocked: store is locked by another writer: ./my-store/.lock
```

`StoreLocked`는 `vrsi.StoreError`의 하위 클래스입니다. 아무것도 기록되지 않습니다. 잠금은 첫 번째 `Recorder`를
닫거나 그 프로세스가 끝날 때(충돌 후 포함) 풀립니다. 그러면 스토어를 다시 열 수 있고, 새 레코드는 같은 일련번호를
이어 갑니다. 읽기는 쓰기가 아닙니다. `vrsi serve`, `verify`, `report`, `items`, `metrics`, `vrsi-center uplink`는
루프가 아직 쓰고 있는 스토어도 읽습니다.

**`Recorder`는 자신을 연 프로세스에서만 씁니다.** Linux의 `multiprocessing`은 기본적으로 워커를 `fork`로 시작하며,
그렇게 만들어진 자식 프로세스는 부모가 열어 둔 `Recorder`를 잠금과 함께 물려받습니다. 자식이 그 복사본으로 쓰려
하면 거부됩니다. 그렇지 않으면 두 프로세스가 같은 일련번호를 쓰고 해시 체인이 깨지기 때문입니다.

```
vrsi.core.store.StoreLocked: this store writer belongs to process 4101; process 4117 cannot write through it. ...
```

쓸 수 없는 다른 레코드와 마찬가지로 `Recorder`는 이를 `rec.errors`에 세고 로그에 남긴 뒤 루프를 계속 진행시킵니다.
`strict=True`이면 오류가 발생합니다. 스토어에는 아무것도 들어가지 않으며, 자식에서 복사본을 닫아도 부모의 잠금과
레코드는 그대로입니다. 위 예처럼 제어 프로세스에서 기록하세요.

**서로 독립된 여러 루프: 각각 스토어 하나.** 두 실험이나 GPU별 루프는 각자 자기 디렉터리를 씁니다:
`vrsi.Recorder("./store-a", ...)`와 `vrsi.Recorder("./store-b", ...)`. 한 페이지에서 보려면 스토어마다
`vrsi-center uplink`를 하나씩, 그리고 중앙 노드를 하나 실행하세요([안내](center.md)). 중앙 노드는 모든 스토어의
숫자를 나란히 보여 줍니다.

이 버전은 여러 프로세스가 한 스토어에 쓰는 것을 지원하지 않습니다.

## 이 버전이 하지 않는 것

* 로봇, 체화된 시각 언어 행동 모델, 에지 기기: 예약된 인터페이스만 있고 구현은 없습니다.
* 고정된 평가가 없는 개방형 루프는 기록할 수 있지만, 대시보드에 그에 맞춘 보기가 없습니다.
* 대시보드는 스토어 전체를 메모리에 둡니다(후보당 약 35 KB).
* vRSI는 루프를 대신해 판정하거나 결정하지 않습니다.

전체 목록은 [README](../../README.ko.md#vrsi가-할-수-있는-것과-할-수-없는-것)에 있습니다.

## 다음

[설치 자세히](installation.md) · [학습과 도구 호출](adapters.md) · [템플릿](templates.md) ·
[코딩 도우미용 스킬](coding-tools.md) · [디버깅](debugging.md) · [보안](security.md) ·
[제품 카드](spec-card.md) · [FAQ](faq.md)
