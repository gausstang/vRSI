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

> 상태: **0.1.0a5(알파)**. 데이터 형식 `vrsi/0.1`은 초안입니다. 마이너 버전은 선택 필드만 추가합니다.

재귀적 자기 개선(RSI) 루프는 후보(프롬프트, 메모리, 스킬, 설정, 어댑터 등)를 제안하고, 항목별로 평가한 뒤, 채택하거나
거부합니다. vRSI는 그 루프를 추가 전용의 해시 체인 로그로 기록하고, 모든 루프가 언젠가는 틀리게 되는 두 가지 질문에 답합니다.

1. **정확히 무슨 일이 있었는가?** 모든 평가를 항목별로 보관하므로, 각 결정을 그 근거가 되는 사실과 함께 보여 줍니다.
   모든 분할의 점수를 나란히, 새로 맞힌 항목과 새로 틀린 항목 수, p 값을 표시합니다. vRSI는 이 사실을 충실히 기록하고 보고할 뿐,
   모델이 개선되었는지는 판단하지 않습니다. 증거 수준 E0~E4는 명확히 표시되는 선택적 해석이며 기본값은 꺼짐입니다.
2. **루프가 스스로를 속이지 않고 자신의 이력을 재사용할 수 있는가?** 옵트인 방식의 재사용 모드는, 풀 전용이며 스냅샷에
   고정된 쿼리(평가 캐시, 불확실성을 고려한 부모 선택, 고쳐진/깨진 항목, 회귀 가드)를 분할별 누출 규칙 아래에서 제공합니다.
   홀드아웃은 예산이 정해진 통과/실패 게이트를 통해서만 쓸 수 있습니다.

## vRSI가 할 수 있는 것과 할 수 없는 것

0.1.0a5 기준입니다. 같은 표가 [제품 카드](docs/ko/spec-card.md) 8절에도 있습니다.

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

## 설치

```bash
pip install --pre vrsi                    # core: no dependencies (--pre because the version is an alpha)
uv pip install --prerelease=allow vrsi    # the same with uv
pip install --pre "vrsi[crypto]"          # + optional at-rest encryption (cryptography)
pip install --pre "vrsi[parquet]"         # + Parquet export (pyarrow)
npm install @vrsi/vrsi                    # Node.js verifier + CLI front-end (forwards to Python)
```

5분 만에 시작하기: [docs/ko/quickstart.md](docs/ko/quickstart.md).
자세한 내용, 오프라인 설치, 엣지 기기는 [docs/ko/installation.md](docs/ko/installation.md)를 참고하세요.

## GPU, 모델, API 키 없이 사용해 보기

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

## 루프에서 사용하기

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

기존 평가기를 동작을 바꾸지 않고 감쌉니다.

```python
@rec.evaluator(dev, metric="acc", name="exact-match")
def evaluate(prompt):            # returns list[bool] aligned with `dev`, or {item_id: bool}
    ...
```

재사용 모드(기능별 옵트인):

```python
rec = vrsi.Recorder("./store", mode="reuse", holdout_budget=5,
                    reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate", "advise"])
adv = rec.reuse.contrast(parent, child, split="search", metric="acc")
if adv.ok:                       # timeouts/errors return outcome != "ok" and the loop keeps its default
    feedback = adv.value["fixed_ids"], adv.value["broken_ids"]
gate = rec.reuse.holdout_gate(child, base=parent, metric="acc")   # only {"pass": bool}, spends budget
```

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
| `vrsi adapter new NAME [--dir DIR] [--via callback]` | 새 어댑터 시작: 어댑터 클래스와 계약 테스트([가이드](docs/ko/adapter-sdk.md)) |
| `vrsi adapter list` | 설치된 패키지가 등록한 어댑터 목록 |
| `vrsi template list\|show\|validate\|new\|import\|export\|use` | 템플릿 목록, 보기, 복사, 가져오기, 내보내기, 사용: RSI 루프 종류마다 CSV 파일 하나([가이드](docs/ko/templates.md)) |
| `vrsi skill list\|install\|plugin` | 코딩 어시스턴트용 vRSI 스킬(루프 기록, 어댑터 작성)을 Codex, Claude Code, WorkBuddy, opencode, VS Code, Trae, Antigravity, Gemini CLI가 읽는 위치에 두거나 플러그인으로 내보내기([가이드](docs/ko/coding-tools.md)) |
| `vrsi metrics STORE [--out FILE]` | 스토어의 지표를 CSV 표 하나로 출력: 숫자만, 레코드 내용 없음 |
| `vrsi-center serve DIR` · `vrsi-center uplink STORE --center HOST:PORT ...` · `vrsi-center cert NAME` | 여러 하위 노드를 위한 중앙 노드, 하위 노드의 전송 프로세스, 둘 사이 링크용 키와 인증서([가이드](docs/ko/center.md)) |
| `vrsi hook claude-code STORE --settings` | 훅으로 Claude Code의 도구 호출 기록([안내](docs/ko/adapters.md)) |
| `vrsi gdpr record\|erase\|retention\|shred-segment STORE` | GDPR 도구 |
| `vrsi zerotrust status\|harden [STORE]` | 제로 트러스트 상태와 강화 |
| `vrsi schema` / `vrsi ddl --dialect mysql` / `vrsi doctor` / `vrsi demo` | 스키마, SQL DDL, 환경 점검, 모의 실행 |
| `vrsi crash-report list` / `show` / `delete` | 로컬 크래시 덤프 읽기와 삭제(기본값은 꺼짐, `VRSI_CRASH_DUMP=1`로 켬, 아무것도 전송하지 않음) |

`vrsi`가 동작하는 곳이면 어디서나 `python -m vrsi ...`도 동작합니다. 전역 플래그: `--zero-trust`, `--require-encryption`, `--crash-dump`.

## 개발

```bash
git clone https://github.com/gausstang/vRSI && cd vRSI
python -m pip install -e ".[dev]"
python -m pytest            # Python tests
(cd npm && npm test)        # JavaScript tests against the shared conformance suite
scripts/test-matrix.sh      # every local Python 3.8-3.15, with and without extras (needs uv)
```

[CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [docs/ko/test-environment.md](docs/ko/test-environment.md)를 참고하세요.

## 라이선스

Apache License 2.0. [LICENSE](LICENSE)와 [NOTICE](NOTICE)를 참고하세요. 연구에 vRSI를 사용한다면 [CITATION.cff](CITATION.cff)를 참고하세요.
