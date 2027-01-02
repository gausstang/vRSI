# vRSI — 보이고 검증 가능한 재귀적 자기 개선

**자기 개선 AI 루프를 위한 로컬, 무의존성, 변조 감지, 시각화 데이터 흐름.**

[English](README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · **한국어** · [Español](README.es.md) · [Deutsch](README.de.md) · [Français](README.fr.md)

[빠른 시작](docs/ko/quickstart.md) · [설치](docs/ko/installation.md) · [데이터 형식](docs/ko/data-format.md) · [학습과 도구 호출](docs/ko/adapters.md) ·
[어댑터 SDK](docs/ko/adapter-sdk.md) ·
[코딩 어시스턴트](docs/ko/coding-tools.md) ·
[템플릿](docs/ko/templates.md) · [커널 최적화](docs/ko/kernel-optimisation.md) ·
[중앙 노드](docs/ko/center.md) ·
[디버깅](docs/ko/debugging.md) · [보안과 제로 트러스트](docs/ko/security.md) · [GDPR](docs/ko/gdpr.md) ·
[테스트 환경](docs/ko/test-environment.md) ·
[패키지 검증](docs/ko/verify-package.md) · [엔지니어링 안내서](docs/ko/engineering.md) ·
[제품 카드](docs/ko/spec-card.md) · [FAQ](docs/ko/faq.md)

> 상태: **0.1.0a7(알파)**. 데이터 형식 `vrsi/0.1`은 초안입니다. 마이너 버전은 선택 필드만 추가합니다.

**목차:** [개요](#개요) · [vRSI가 할 수 있는 것과 할 수 없는 것](#vrsi가-할-수-있는-것과-할-수-없는-것) · [요구 사항](#요구-사항) ·
[설치](#설치) · [사용 방법](#사용-방법) · [코드 정보](#코드-정보) · [데이터셋 정보](#데이터셋-정보) · [방법론](#방법론) ·
[증거 수준](#증거-수준) · [CLI](#cli) · [개발](#개발) · [인용](#인용) · [라이선스와 기여](#라이선스와-기여)

## 개요

재귀적 자기 개선(RSI) 루프는 후보(프롬프트, 메모리, 스킬, 설정, 어댑터 등)를 제안하고, 항목별로 평가한 뒤, 채택하거나
거부합니다. vRSI는 그 루프를 추가 전용의 해시 체인 로그로 기록하고, 모든 루프가 언젠가는 틀리게 되는 두 가지 질문에 답합니다.

1. **정확히 무슨 일이 있었는가?** 모든 평가를 항목별로 보관하므로, 각 결정을 그 근거가 되는 사실과 함께 보여 줍니다.
   모든 분할의 점수를 나란히, 새로 맞힌 항목과 새로 틀린 항목 수, p 값을 표시합니다. vRSI는 이 사실을 충실히 기록하고 보고할 뿐,
   모델이 개선되었는지는 판단하지 않습니다. 증거 수준 E0~E4는 명확히 표시되는 선택적 해석이며 기본값은 꺼짐입니다.
2. **루프가 스스로를 속이지 않고 자신의 이력을 재사용할 수 있는가?** 옵트인 방식의 재사용 모드는, 풀 전용이며 스냅샷에
   고정된 쿼리(평가 캐시, 불확실성을 고려한 부모 선택, 고쳐진/깨진 항목, 회귀 가드)를 분할별 누출 규칙 아래에서 제공합니다.
   홀드아웃은 예산이 정해진 통과/실패 게이트를 통해서만 쓸 수 있습니다.

## vRSI가 할 수 있는 것과 할 수 없는 것

0.1.0a7 기준입니다. 같은 표가 [제품 카드](docs/ko/spec-card.md) 8절에도 있습니다.

**지금 할 수 있는 것**

* 길이에 상관없이 자기 개선 루프를 검증 가능한 로그로 기록합니다. 계보가 있는 후보, 항목별 평가, 결정, 모델 호출
  (토큰 수만), 학습 실행, 도구 호출. 형식은 라운드 수나 끝점을 정하지 않습니다.
* API로 호출하는 어떤 모델과도 함께 씁니다(OpenAI, Anthropic, 로컬 서버, 그 밖의 무엇이든). vRSI는 모델을 직접
  호출하지 않으며 GPU, 로컬 모델, API 키가 필요 없습니다. 호출은 루프가 하고 결과를 넘겨줍니다.
* 루프를 보여 줍니다. 로컬 대시보드와 오프라인 HTML 보고서로 모든 분할의 점수, 평가에 걸친 같은 항목(처음엔 오답,
  나중엔 정답), 실행의 상태 기계를 보여 주며, 모든 숫자를 로그 줄까지 추적할 수 있습니다.
* 항목 집합으로 평가되고 루프가 그 뒤에 프롬프트, 메모리, 스킬, 설정, 가중치를 바꾸는 경우, 텍스트 모델과 시각
  언어 모델을 똑같이 기록합니다.
* 학습(전체 미세 조정, LoRA, QLoRA)을 기록하고, 끝난 학습 디렉터리, 단계별 숫자 로그, lm-evaluation-harness 결과를
  가져옵니다([안내](docs/ko/adapters.md)).
* 실행 중인 GEPA 탐색을 콜백으로 기록하고, autoresearch 루프의 실험 로그를 가져옵니다
  ([안내](docs/ko/adapters.md) 4절과 5절).
* 커널 최적화를 기록합니다: 템플릿 `kernel-opt` 로 커널 버전마다 테스트 형상별 정확성과 지연을 남깁니다
  ([가이드](docs/ko/kernel-optimisation.md)). vRSI는 커널을 컴파일, 실행, 계시하지 않습니다.
* 스토어를 검사하고(`vrsi verify`), 내보내고(JSON Lines, CSV, SQLite, Parquet, Grafana), 별도 패키지
  `vrsi-center`로 중앙 노드에 메트릭만 보냅니다.

**가장 잘 맞는 것**

평가가 유한한 루프, 즉 고정된 항목 집합과 점수가 있는 루프입니다. 대시보드, 항목 보기, 비교는 "고정된 항목
집합으로 평가한다"를 중심으로 만들어졌습니다.

**지금 할 수 없는 것**

| | 상태 |
|---|---|
| 로봇, 체화된 시각 언어 행동 모델, 에지 기기 | **예약된 인터페이스만 있고 구현은 없습니다.** 그런 모델은 종류 `other`와 자체 네임스페이스가 있는 `x` 필드로 적어 둘 수 있지만 어댑터가 없으며, 행동 궤적, 센서 데이터, 실제 로봇 에피소드는 기록하지 않습니다 |
| 개방형 루프(고정된 평가 없이 새로움이나 아카이브로 진행) | 과정은 기록할 수 있지만, 새로움, 아카이브 범위, 행동 다양성을 보여 주는 **보기는 대시보드에 없습니다** |
| OpenAI 또는 Anthropic SDK 호출용 기성 어댑터 | 없습니다. 호출할 때마다 `rec.model_call(...)` 한 줄을 추가합니다 |
| 대시보드에서의 매우 큰 실행 | 대시보드는 스토어 전체를 메모리에 둡니다(후보당 약 35 KB, 후보 100,000개에서 약 3.5 GB). 기록과 `vrsi verify`는 영향을 받지 않습니다 |
| 판정, 결정, 제어 | 절대 하지 않습니다. vRSI는 모델이 나아졌는지 판정하지 않고, 루프를 대신해 채택하거나 기각하지 않으며, 대시보드에는 제어 버튼이 없습니다. 이는 설계이며 바뀌지 않습니다 |
| 호스팅 서비스, 텔레메트리 | 없습니다. vRSI는 호스팅 서비스도, 에이전트 프레임워크도, 최적화기도 아닙니다 |

vRSI는 법률 자문이 아닙니다. 데이터의 관리자는 여전히 여러분입니다.

## 원칙

* **기본은 로컬 전용.** 원격 측정도, 업데이트 확인도 없습니다. 스토어 대시보드는 `127.0.0.1` / `::1`에만 바인딩합니다. `vrsi-center uplink`를 시작하지 않으면 어디로도 아무것도 보내지 않으며, 시작해도 지정한 중앙 노드로 숫자만 보냅니다.
* **비침습적.** 관찰 모드(기본값)는 루프에 아무것도 되돌려 주지 않습니다. 평가기 래퍼는 여러분의 평가기가 반환한 값을
  그대로 반환합니다. 기록 실패를 치명적이지 않게 만들 수 있습니다.
* **기본값이 데이터 최소화.** 원문 텍스트는 절대 기록하지 않습니다. 항목 ID는 기본적으로 HMAC 가명입니다. 선택적인
  페이로드 저장소는 주체별 키를 쓰며, 암호학적 파기로 삭제할 수 있습니다. GDPR 제30조 기록을 생성합니다.
* **검증 가능.** RFC 8785 정규 JSON 행, 세그먼트를 가로지르는 SHA-256 체인, 체크포인트, JSON Schema, 그리고 Python 구현과
  JavaScript 구현이 모두 바이트 단위로 통과하는 적합성 스위트.
* **이식성.** 순수 Python 표준 라이브러리. Python 3.8부터 3.15(CPython. PyPy도 동작할 것으로 보이지만 아직 테스트하지 않음), x86-64와 ARM64(Raspberry Pi, RK3588,
  Jetson), Linux, macOS, Windows. 선택적 추가 기능: `crypto`(암호화), `parquet`(Spark/Hive용 내보내기).
* **원할 때 제로 트러스트.** 엄격 모드(기본값은 꺼짐. 그래서 디버깅이 쉬움)는 읽을 때마다 다시 검증하고, 저장소 밖에 둔 키로
  이력을 앵커링하며, 최소 권한을 강제하고, 실패 시 닫힙니다.

## 요구 사항

| | |
|---|---|
| Python | CPython 3.8부터 3.15까지. PyPy에서도 동작할 것이지만 테스트하지 않았습니다 |
| 필수 Python 패키지 | **없음**: 코어는 표준 라이브러리만 씁니다 |
| 선택 Python 패키지 | 저장 시 암호화용 `cryptography>=49`(Python 3.8에서는 `>=47`), extra `crypto`; Parquet 내보내기용 `pyarrow>=14.0.1`, extra `parquet`; PenguinHarness 스코어보드 읽기용 `pyyaml>=6.0.1`, extra `yaml`; 중앙 노드용 별도 패키지 `vrsi-center` |
| Node.js(선택) | 18 이상. npm 패키지 `@vrsi/vrsi`(두 번째 독립 검증기)에만 필요하며, 의존성이 없습니다 |
| 운영 체제 | Linux, macOS, Windows; x86-64와 ARM64 |
| 하드웨어 | GPU, 네트워크, 모델, API 키 모두 필요 없음; 기록하는 프로세스에 CPU 코어 하나와 약 25 MiB 메모리; 디스크 1.4 MB와 스토어 자체(실측값: [제품 카드](docs/ko/spec-card.md)) |
| 개발 | `pip install -e ".[dev]"`로 pytest, pytest-cov, ruff, mypy, build, twine, bandit, pip-audit가 설치됩니다 |

## 설치

```bash
pip install --pre vrsi                    # core: no dependencies (--pre because the version is an alpha)
uv pip install --prerelease=allow vrsi    # the same with uv
pip install --pre "vrsi[crypto]"          # + optional at-rest encryption (cryptography)
pip install --pre "vrsi[parquet]"         # + Parquet export (pyarrow)
pip install --pre "vrsi[yaml]"            # + reading YAML files such as a PenguinHarness scoreboard (PyYAML)
npm install @vrsi/vrsi                    # Node.js verifier + CLI front-end (forwards to Python)
```

5분 만에 시작하기: [docs/ko/quickstart.md](docs/ko/quickstart.md).
자세한 내용, 오프라인 설치, 엣지 기기는 [docs/ko/installation.md](docs/ko/installation.md)를 참고하세요.

## 사용 방법

여러 프로세스가 한 스토어에 쓰는 경우를 포함한 더 긴 안내는 [docs/ko/quickstart.md](docs/ko/quickstart.md)에 있습니다.

### 1. GPU, 모델, API 키 없이 사용해 보기

```bash
vrsi demo ./demo-store          # a simulated RSI run (synthetic data, labelled simulated=true)
vrsi verify ./demo-store        # check chain, schema, sequence, checkpoints
vrsi serve ./demo-store         # local read-only dashboard; open the printed URL and log in (new: admin / admin)
vrsi report ./demo-store --out report.html   # self-contained offline HTML report
vrsi report ./demo-store --aggregate-only --out overview.html   # cross-run counts only, no hashes
# dashboard, report and command line speak en, zh-CN, ja, ko, es, de, fr: switch in the page, or set --lang / VRSI_LANG
```

대시보드, 보고서, 명령줄 출력은 en, zh-CN, ja, ko, es, de, fr을 지원합니다. 페이지에서 바꾸거나 `--lang` 또는 환경 변수
`VRSI_LANG`으로 지정합니다.

### 2. 루프에서 사용하기

```python
import vrsi

with vrsi.Recorder("./vrsi-store", run="exp-1",
                   metrics=[{"name": "acc", "lower_is_better": False, "score_type": "binary"}]) as rec:
    dev = rec.item_index("dev", item_ids)                 # ids are pseudonymised (HMAC) by default
    parent = rec.artifact(prompt_v1, kind="prompt")       # only the SHA-256 is stored, never the text
    rec.eval(parent, dev, results_v1, metric="acc", seed=1)   # list[bool] -> bitset; ints -> counts; floats -> scores

    child = rec.artifact(prompt_v2, kind="prompt", parents=[parent], op="rewrite")
    rec.eval(child, dev, results_v2, metric="acc", seed=1)
    rec.model_call("openai", "gpt-x", response=api_response)  # token usage only, never messages

    dev_facts = rec.facts(child, base=parent, metric="acc")["splits"][0]   # per split: n, scores, gained, lost, p, ci
    accept = dev_facts["effect"] > 0 and dev_facts["p"] < 0.05           # the loop's own rule, not vRSI's
    rec.decide(child, "accept" if accept else "reject", base=parent, metric="acc")
```

### 3. 기존 평가 함수를 동작을 바꾸지 않고 감싸기

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

### 4. 재사용 모드(명시적으로 켬, 기능별)

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

### 5. 기록한 데이터 불러오기

스토어는 평범한 JSON Lines 파일(`log/NNNNNN.jsonl`, 한 줄에 레코드 하나)이 든 디렉터리이며, 어떤 JSON 리더로도 읽을 수
있습니다. 검사하면서 읽거나 다른 도구에 넘기려면 다음과 같이 합니다.

```bash
vrsi verify ./vrsi-store --json                        # integrity check first (exit code 1 on failure)
vrsi cat ./vrsi-store --type eval                      # the records of one type
vrsi export ./vrsi-store --format csv --out ./export   # also jsonl, sqlite, parquet, grafana; with SQL table definitions
vrsi metrics ./vrsi-store --out metrics.csv            # numbers only, one table
```

```python
import csv, glob                                       # any tool that reads CSV works the same way
for path in sorted(glob.glob("export/eval-*.csv")):    # one file per record type and range of sequence numbers
    with open(path, newline="", encoding="utf-8-sig") as f:
        evals = list(csv.DictReader(f))
```

레코드 유형별 필드는 [docs/ko/data-format.md](docs/ko/data-format.md)와 JSON Schema
[schema/vrsi-0.1.schema.json](schema/vrsi-0.1.schema.json)에 정해져 있습니다.

### 6. 프레임워크가 이미 쓴 파일 가져오기

끝난 학습 디렉터리, lm-evaluation-harness 샘플, autoresearch 로그, PenguinHarness 스코어보드, OpenEvolve 체크포인트,
ShinkaEvolve 데이터베이스, verl 검증 파일은 [CLI](#cli) 표의 `vrsi import-*` 명령으로 읽습니다
([안내](docs/ko/adapters.md)).

## 증거 수준

증거 수준은 기록된 사실에 대한 **vRSI의 해석**이며 사실의 일부가 아닙니다. **기본값은 꺼짐**이고, 이때 로그, 대시보드,
보고서에는 사실(판정, 분할별 점수, 새로 맞힌 항목과 새로 틀린 항목 수, p 값)만 담깁니다.
켜려면 `Recorder(..., interpret=True)`(각 결정과 함께 수준을 저장), 대시보드의 "vRSI의 해석 표시" 스위치,
`vrsi serve --interpretation` / `vrsi report --interpretation`, 또는 `vrsi evidence`를 사용합니다.
수준이 표시되는 곳에는 항상 vRSI의 해석이라고 표시됩니다.

| 수준 | 의미 |
|---|---|
| E0 | 후보에 평가가 있음(점 추정만) |
| E1 | 홀드아웃이 아닌 분할에서 쌍 비교 향상이 양수. 항목 수가 가장 많은 분할이 판정하므로, 미니배치에서의 향상이 더 큰 집합에서 부정되면 E0에 머무름 |
| E2 | dev 향상이 유의함: 정확 부호 검정(이진) 또는 대응 t 검정(연속형)에서 p < α이고 신뢰구간이 0보다 위(후보 패밀리가 선언된 경우 보정된 p). `exact`로 선언된 지표는 향상이 양수이면 충분 |
| E3 | 시드가 다른 dev 반복이 2회 이상이고, 각각 양수이며, 합친 결과가 유의함 |
| E4 | 선언한 홀드아웃 예산 안에서, 홀드아웃에서도 유의함 |

각 증거 결과는 **다음 수준에 도달하지 못한 이유**를 나열하므로, 대시보드가 다음에 무엇을 실행해야 하는지 정확히 알려 줄 수 있습니다.

## CLI

| 명령 | 용도 |
|---|---|
| `vrsi init STORE [--encrypt]` | 저장소 만들기 |
| `vrsi verify STORE [--json]` | 체인, 정규 형식, 스키마, 순번, 세그먼트, 체크포인트 검증(실패 시 종료 코드 1) |
| `vrsi cat STORE [--type T] [--since N] [--until N]` | 레코드 출력 |
| `vrsi items STORE --metric M` | 같은 항목을 여러 평가에 걸쳐 보기: 각 평가에 기록된 결과를 로그 순서대로 표시 |
| `vrsi compare STORE --cand H --base H --metric M` | 후보와 기준의 비교에 대해 기록된 사실(모든 분할을 나란히 표시) |
| `vrsi evidence STORE --cand H --base H --metric M` | 같은 사실에 vRSI의 해석(증거 수준)을 더해 표시 |
| `vrsi export STORE --format jsonl\|csv\|sqlite\|parquet\|grafana --out DIR [--incremental]` | MySQL, Postgres, Hive/Spark, Grafana용 파일 |
| `vrsi serve STORE` / `vrsi report STORE` | 로컬 대시보드 / 오프라인 HTML 보고서 |
| `vrsi import-adapter STORE DIR --run R [--quant-bits 4]` | PEFT 어댑터 디렉터리(LoRA, QLoRA) 가져오기: 설정, 손실 곡선, 가중치 파일 해시 |
| `vrsi import-train STORE DIR --run R [--base-model NAME]` | 전체 미세조정의 출력 디렉터리 가져오기: 손실 곡선, 가중치 파일 해시 |
| `vrsi import-scalars STORE FILE --run R [--step COLUMN] [--train ID]` | JSONL 또는 CSV 파일에서 스텝별 숫자 학습 로그 가져오기 |
| `vrsi import-lm-eval STORE FILE --run R --artifact ID --split SPLIT` | lm-evaluation-harness 샘플 파일에서 문서별 결과 가져오기 |
| `vrsi import-autoresearch STORE FILE --run R [--descriptions]` | autoresearch 루프의 실험 로그(`results.tsv` 또는 `.auto/log.jsonl`) 가져오기: 실험, 측정값, 유지 또는 폐기([안내](docs/ko/adapters.md)) |
| `vrsi import-penguin STORE scoreboard.yaml --run R` | PenguinHarness 스코어보드의 평가 가져오기: 케이스별 각 실행의 점수, 저장된 평균은 가져오지 않음; `vrsi[yaml]` 필요([안내](docs/ko/adapters.md)) |
| `vrsi import-openevolve STORE CHECKPOINT --run R [--trace FILE]` | OpenEvolve 체크포인트의 프로그램 가져오기: 코드 해시, 계보, 프로그램마다 점수 하나; 트레이스로 체크포인트에서 사라진 프로그램을 보충([안내](docs/ko/adapters.md)) |
| `vrsi import-shinka STORE programs.sqlite --run R` | ShinkaEvolve 데이터베이스의 프로그램 가져오기: 코드 해시, 계보, 프로그램별 점수와 정확성([안내](docs/ko/adapters.md)) |
| `vrsi watch STORE openevolve\|shinka PATH --run R` | 실행 중인 OpenEvolve 또는 ShinkaEvolve 탐색의 파일을 별도 프로세스에서 따라가며 새로운 것을 기록; 탐색은 바꾸지 않음([가이드](docs/ko/adapters.md)) |
| `vrsi import-verl STORE DIR --run R` | verl 학습의 샘플별 검증 파일(`<step>.jsonl`) 가져오기: 학습 단계에 걸친 각 샘플([안내](docs/ko/adapters.md)) |
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | 새 어댑터 시작: 어댑터 클래스와 계약 테스트([가이드](docs/ko/adapter-sdk.md)) |
| `vrsi adapter list` | 설치된 패키지가 등록한 어댑터 목록 |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | 템플릿 목록, 보기, 복사, 가져오기, 내보내기, 사용: RSI 루프 종류마다 CSV 파일 하나([가이드](docs/ko/templates.md)) |
| `vrsi skill list\|install\|plugin\|navigator` | 어떤 코딩 어시스턴트에게든 vRSI 사용법을 알려 주는 파일 하나인 `navigator.md`를 쓰거나, 코딩 어시스턴트용 vRSI 스킬(루프 기록, 어댑터 작성)을 Codex, Claude Code, WorkBuddy, opencode, VS Code, Trae, Antigravity, Gemini CLI가 읽는 곳에 두거나, 플러그인으로 쓰기([가이드](docs/ko/coding-tools.md)) |
| `vrsi metrics STORE [--out FILE]` | 스토어의 지표를 CSV 표 하나로 출력: 숫자만, 레코드 내용 없음 |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | 여러 하위 노드를 위한 중앙 노드, 하위 노드의 전송 프로세스, 둘 사이 링크용 키와 인증서([가이드](docs/ko/center.md)) |
| `vrsi hook claude-code STORE --settings` | 훅으로 Claude Code의 도구 호출 기록([안내](docs/ko/adapters.md)) |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | GDPR 도구 |
| `vrsi zerotrust status\|harden [STORE]` | 제로 트러스트 상태와 강화 |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | 스키마, SQL DDL, 환경 점검, 모의 실행 |
| `vrsi crash-report list` / `show` / `delete` | 로컬 크래시 덤프 읽기와 삭제(기본값은 꺼짐, `VRSI_CRASH_DUMP=1`로 켬, 아무것도 전송하지 않음) |

`vrsi`가 동작하는 곳이면 어디서나 `python -m vrsi ...`도 동작합니다. 전역 플래그: `--zero-trust`, `--require-encryption`, `--crash-dump`.

## 코드 정보

vRSI는 Python(표준 라이브러리만)으로 작성되었고, 두 번째 검증기는 JavaScript로 작성되었습니다. 소스 구성:

| 경로 | 내용 |
|---|---|
| `src/vrsi/core/` | 레코더(`recorder.py`), 추가 전용 해시 체인 스토어(`store.py`), RFC 8785 정규 JSON(`canonical.py`), 해시·가명·UUIDv7 id(`ids.py`), 항목 비트셋(`bitset.py`), 대응 통계(`stats.py`), 분할별 기록된 사실(`facts.py`), 스키마 검사(`schema.py`), GDPR 도구(`gdpr.py`), 선택적 페이로드 저장소(`payload.py`) |
| `src/vrsi/cli/` | `vrsi` 명령줄 |
| `src/vrsi/dashboard/` | 로컬 대시보드 서버, 프로세스 다이어그램과 그 상태 기계, 오프라인 보고서; 웹 파일은 `static/` |
| `src/vrsi/adapters/`, `src/vrsi/hooks/`, `src/vrsi/sdk/` | 학습 도구와 RSI 프레임워크용 가져오기 도구와 라이브 어댑터, Claude Code 훅, 어댑터 SDK와 계약 테스트 |
| `src/vrsi/exporters/`, `src/vrsi/metrics/` | JSON Lines, CSV, SQLite, Parquet, Grafana로 내보내기; 지표 표 |
| `src/vrsi/interpret/`, `src/vrsi/reuse/` | 선택적 증거 수준과 명시적으로 켜는 재사용 모드, 둘 다 코어 밖 |
| `src/vrsi/security/` | 로그인, 제로 트러스트 모드, 선택적 암호화 |
| `src/vrsi/templates/`, `src/vrsi/icons/`, `src/vrsi/skill/`, `src/vrsi/locale/` | RSI 루프 종류별 템플릿(각각 CSV 파일 하나), 아이콘, 코딩 도우미용 스킬, 7개 언어 메시지 |
| `packages/vrsi-center/` | 별도 패키지: 중앙 노드, 지표 업링크, TLS 1.3 연결용 인증서 |
| `npm/` | Node.js 패키지 `@vrsi/vrsi`: 리더와 검증기, CLI 프런트엔드 |
| `schema/`, `conformance/` | 형식의 JSON Schema; 두 구현이 모두 통과해야 하는 적합성 모음 |
| `examples/` | 실행할 수 있는 루프: `live_selftrain`(CPU), `live_llm`(로컬 모델 서버), `kernel_opt` |
| `tests/` | pytest 모음; `tests/adapters/data/`에는 실제 도구의 파일이 테스트 데이터로 들어 있습니다 |
| `tools/` | 변경 감사, 견고성·자원 사용 감사, 릴리스 매니페스트와 서명, 패키지 검사, 논문 1.0 재현 |
| `audit/` | 변경마다 검토된 변경 기록 하나와 감사 대상 전체 파일의 기준선 |

## 데이터셋 정보

vRSI는 소프트웨어이지 데이터셋이 아닙니다. 학습 데이터나 평가 데이터를 함께 배포하지 않으며 수집하지도 않습니다. 다루는
데이터는 여러분의 루프가 로컬 스토어에 쓰는 기록입니다. 저장소에는 다음 데이터 파일이 있습니다.

| 데이터 | 위치 | 설명 |
|---|---|---|
| 시뮬레이션 실행 | `vrsi demo STORE`가 생성 | 합성 RSI 실행(레코드 264개), 모든 레코드에 `simulated=true` 표시; vRSI를 써 보는 용도로만 |
| 적합성 모음 | `conformance/` | 유효한 스토어 하나(세그먼트 2개에 레코드 31개, 최종 체인 헤드와 레코드 유형은 `valid/basic.expected.json`), 검증이 실패해야 하는 스토어 여섯 개(필드 편집, 줄 삭제, 줄 순서 바꿈, 정규형이 아닌 줄, 끝 부분 손상, 잘린 체크포인트), 정규화와 비트셋 테스트 벡터; `scripts/make_conformance.py`가 생성 |
| 실제 도구의 테스트 데이터 | `tests/adapters/data/` | 실제 도구(transformers, lm-evaluation-harness, autoresearch, verl, OpenEvolve, ShinkaEvolve, PenguinHarness)가 쓴 파일이나 그 형식대로 손으로 만든 파일; 각 파일의 출처, 버전, 라이선스는 해당 [README](tests/adapters/data/README.md)에 있습니다 |

스토어가 여러분의 실행에 대해 담는 것: 후보의 SHA-256 해시(텍스트는 담지 않음), HMAC 가명으로 바꾼 항목 id(기본값),
모든 평가의 항목별 결과, 결정, 모델 호출의 토큰 수, 학습 수치, 도구 호출 메타데이터. 원시 텍스트는 로그에 쓰지 않습니다.
호스트 이름, 사용자 이름, 디렉터리는 로그 밖의 지울 수 있는 로컬 컨텍스트 파일에 들어갑니다. 형식:
[docs/ko/data-format.md](docs/ko/data-format.md); 데이터 보호: [docs/ko/gdpr.md](docs/ko/gdpr.md).

vRSI 논문에서 보고한 테스트 결과는 Zenodo에 따로 보관되어 있습니다:
[doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## 방법론

vRSI는 기록하고 보고할 뿐 결정하지 않습니다. 데이터에 일어나는 일을 순서대로 적습니다.

1. **기록.** 루프가 `Recorder`를 호출합니다(또는 어댑터가 호출합니다). 후보는 내용의 SHA-256으로, 부모와 그것을 만든
   연산과 함께 저장합니다. 평가는 선언된 항목 색인에 맞춰 항목별로 저장합니다. 불리언은 비트셋으로, 정수는 개수로,
   부동소수점 수는 점수로 저장합니다. 항목 id는 스토어의 `keys/` 디렉터리에 있는 키로 HMAC 가명으로 바꿉니다.
2. **인코딩.** 각 레코드는 정규 JSON(RFC 8785, 숫자는 RFC 7493을 따름) 한 줄이며, UUIDv7 id, 순번, 그리고 이전 줄의
   SHA-256인 `prev`를 가집니다. 줄은 세그먼트 파일에 추가되고, 각 세그먼트는 체크포인트 레코드로 닫힙니다. 쓰기는
   스토어마다 작성자 하나로 잠깁니다.
3. **검증.** `vrsi verify`는 모든 줄을 읽고 순서대로 검사합니다: 유효한 JSON, 정규 바이트, `prev`가 이전 줄의 해시와
   같은지, 순번, 스키마, 세그먼트 구조, 체크포인트. 편집, 삭제, 삽입, 순서 변경된 줄과 손상된 끝 부분은 모두
   보고됩니다. Python과 JavaScript 검증기는 따로 작성되었으며 둘 다 적합성 모음을 바이트 단위로 통과합니다.
4. **사실.** 같은 항목에 대한 후보와 기준에 대해 vRSI는 결과를 항목별로 짝지어 분할마다 보고합니다: 항목 수, 두 점수,
   새로 맞힌 항목과 새로 틀린 항목, 평균 차이와 그 95 % 구간, 단측 p 값(이진 지표는 불일치 쌍에 대한 정확 부호 검정
   (McNemar), 연속 지표는 대응 t 검정). 루프가 후보 패밀리를 선언하면 Benjamini-Hochberg로 보정한 p도 보여 줍니다.
   통계는 합칠 수 있는 형태(개수와 합계)로 저장하므로 여러 실행의 결과를 결합할 수 있습니다.
5. **표시와 내보내기.** 대시보드, 오프라인 보고서, `vrsi items`, 내보내기는 로그만으로 계산하며, 모든 숫자는 그것이
   나온 로그 줄로 이어집니다. 증거 수준은 이 사실들을 선택적으로 읽는 방식이며 vRSI의 해석이라고 표시됩니다.

루프 자체의 결정 규칙은 루프 안에 남습니다. vRSI는 루프가 내린 결정을 기록할 뿐, 스스로 결정하지 않습니다.

## vRSI의 엔지니어링

vRSI는 다른 사람이 검증할 수 있어야 하는 기록을 남기므로, vRSI 자신의 엔지니어링도 검증할 수 있게 합니다.
[엔지니어링 핸드북](docs/ko/engineering.md)의 각 요구 사항은 그것을 강제하는 테스트나 도구를 명시하며, 요구 사항이
확인 수단을 잃으면 테스트가 실패합니다.

* **모든 변경을 감사합니다.** 테스트, lint, 엄격한 타입 검사, 보안 검사를 통과해야만 변경을 기록할 수 있고, 그다음
  작성자가 아닌 사람이 리뷰합니다. CI와 pre-push 훅은 어떤 변경 기록으로도 설명되지 않는 파일을 거부합니다
  ([`audit/`](audit/), `tools/change_audit/`).
* **모든 변경은 제품 카드와 릴리스 노트를 갱신합니다.** 갱신하지 않으면 기록에 그 이유를 적습니다
  ([spec-card.md](docs/ko/spec-card.md), [CHANGELOG.md](CHANGELOG.md)).
* **출력 규칙은 하나.** 명령은 결과를 표준 출력에, 오류를 표준 오류에 씁니다. 그 밖의 모든 것은 Python `logging`을
  거쳐 한 가지 형식(텍스트 또는 JSON)으로 나갑니다. lint 규칙이 흩어진 `print` 호출을 막습니다.
* **형식은 어긋나지 않습니다.** CI가 JSON Schema와, 올바른 로그와 변조된 로그로 이루어진 적합성 스위트를 다시 만들고
  조금이라도 다르면 실패합니다.
* **사용자가 설치하는 그대로 테스트합니다.** 테스트는 빌드한 wheel을 대상으로 Linux(x86-64와 ARM64), macOS,
  Windows의 Python 3.8부터 3.14, Alpine(musl)에서 실행하고, JavaScript 테스트는 Node 18부터 22에서 실행합니다.
* **코어는 작고 로컬에 머뭅니다.** 코어에는 서드파티 의존성도, 다른 기기에 접속하는 코드도 없습니다. 어떤 패키지가
  무엇을 import해도 되는지는 구조 테스트가 강제합니다.
* **검증 가능한 릴리스.** 각 릴리스에는 서명된 매니페스트가 붙습니다. 표준 라이브러리만 쓰는 스크립트 하나가 패키지가
  완전하고, 바뀌지 않았고, 유지 관리자에게서 왔는지 확인합니다([verify-package.md](docs/ko/verify-package.md)).
* **코딩 어시스턴트 대응.** 흔히 쓰는 코딩 도구용 스킬이 vRSI 사용법과 어댑터 작성법을 알려 줍니다
  ([coding-tools.md](docs/ko/coding-tools.md)).

## 개발

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

[CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [docs/ko/test-environment.md](docs/ko/test-environment.md)를 참고하세요.

## 인용

연구에 vRSI를 사용한다면 소프트웨어 보관본을 인용해 주세요. 인용 메타데이터는 [CITATION.cff](CITATION.cff)에 있습니다
(GitHub에서는 "Cite this repository"에 표시됩니다).

```bibtex
@software{vrsi,
  author    = {{vRSI contributors}},
  title     = {{vRSI: Visible and Verifiable Recursive Self-Improvement}},
  version   = {0.1.0a4},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25225469},
  url       = {https://github.com/gausstang/vRSI}
}
```

소프트웨어와 함께 보고한 테스트 결과: [doi:10.5281/zenodo.25226217](https://doi.org/10.5281/zenodo.25226217).

## 라이선스와 기여

vRSI는 Apache License 2.0으로 배포됩니다. [LICENSE](LICENSE)와 [NOTICE](NOTICE)를 보세요.

기여를 환영합니다. [CONTRIBUTING.md](CONTRIBUTING.md)에 개발 환경 준비, 변경이 통과해야 하는 검사(테스트, ruff, mypy,
bandit), 모든 변경에 필요한 변경 기록([docs/ko/engineering.md](docs/ko/engineering.md))을 설명해 두었습니다. 버그 신고와
기능 요청은 [이슈 트래커](https://github.com/gausstang/vRSI/issues)로, 보안 문제는 [SECURITY.md](SECURITY.md)에 적힌
방법대로 비공개로 알려 주세요.
