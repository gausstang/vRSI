# 커널 최적화 루프 기록하기

[English](../kernel-optimisation.md) · [简体中文](../zh-CN/kernel-optimisation.md) · [日本語](../ja/kernel-optimisation.md) · **한국어** · [Español](../es/kernel-optimisation.md) · [Deutsch](../de/kernel-optimisation.md) · [Français](../fr/kernel-optimisation.md)

커널 최적화 루프는 후보 커널을 작성하고(직접, 언어 모델로, 또는 탐색으로), 정확성과 속도를 측정하고, 더 나으면 남기고, 남긴 커널에서 다시 시작합니다. 프롬프트나 스킬 최적화와 같은 루프이므로 vRSI는 이미 있는 레코드로 기록합니다. 이 페이지는 어떤 사실을 어떤 레코드에 넣는지와 자신의 벤치마크 하네스에 추가할 몇 줄을 보여 줍니다. CPU와 NVIDIA GPU에서 모두 실행되는 완전한 예제는 [examples/kernel_opt](../../examples/kernel_opt/README.md)에 있습니다.

vRSI는 커널을 컴파일, 실행, 계시, 검사하지 않으며 PyTorch, Triton, CUDA에 대한 의존성도 추가하지 않습니다. 측정은 하네스가 합니다. vRSI는 측정된 값을 기록하여, 나중에 모든 숫자를 테스트 형상까지 추적하고 해시 체인으로 확인할 수 있게 합니다.

## 1. 어떤 사실을 어떤 레코드에 넣는가

| 사실 | 레코드 | 참고 |
|---|---|---|
| 테스트 케이스(형상, 데이터 타입, 입력 범위) | `item_index`, 분할마다 하나 | 케이스마다 공개 ID, 예: `M4096_N4096_K4096_bf16`. `public=True` 는 ID를 평문으로 저장 |
| 탐색이 선택에 쓰는 케이스 | 분할 `dev` | |
| 탐색이 선택에 절대 쓰지 않는 케이스 | 분할 `holdout` | vRSI의 홀드아웃 예산과 누출 규칙이 다른 루프와 똑같이 적용됩니다 |
| 커널의 한 버전 | `artifact`, `kind="code"` | 내용은 커널 소스와 빌드 옵션입니다. SHA-256과 크기만 저장하고 소스는 저장하지 않습니다. `parents` 는 원래 버전, `op` 는 변경을 적습니다 |
| 케이스별 정답 여부 | `eval`, 지표 `correct` | 인덱스와 순서를 맞춘 불리언 목록 |
| 케이스별 수치 오차 | `eval`, 지표 `max_abs_err` | 선택 사항. 유한한 값이 있는 케이스만 기록(케이스 ID에서 값으로의 매핑) |
| 케이스별 속도 | `eval`, 지표 `latency_us` | `lower_is_better` 로 선언하여 비교에서 더 짧은 시간이 개선으로 계산되게 합니다 |
| 누가 측정했는가 | 각 `eval` 의 `evaluator` | 하네스와 머신을 합친 하나의 ID: 벤치마크 스크립트의 해시 + GPU + 드라이버 + 라이브러리 버전 |
| 남길지 버릴지 | `decision` | 루프의 판정과 이유. `base` 와 `metric` 을 주면 부모와의 짝 비교도 기록됩니다 |

`eval` 레코드 하나는 지표 하나를 담으므로, 커널을 한 번 평가하면 `eval` 레코드가 두세 개 생깁니다.

## 2. 하네스에 추가할 줄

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

`vrsi.attach("kernel-opt", ...)` 는 이 실행이 내장 템플릿 `kernel-opt` 를 쓴다고 기록하므로, 대시보드가 그 다이어그램을 그립니다: 커널 버전, dev 케이스의 정확성과 지연, 비교, 결정, 채택과 거부, 홀드아웃 케이스의 정확성. 템플릿 없이 쓰려면 같은 `metrics` 로 `vrsi.Recorder` 를 만드십시오. 레코드는 같습니다.

소스가 vRSI를 전혀 거치면 안 될 때는 직접 해시를 계산해 `rec.artifact(hash="sha256:<hex>", kind="code", ...)` 를 넘기십시오.

## 3. 보이는 것

- **평균적으로 빠르지만 한 케이스에서 틀리는 커널.** `vrsi items STORE --metric correct` 는 모든 평가의 모든 케이스를 나열합니다. 대시보드의 항목 표도 같습니다. 평균 속도 향상이 맞음에서 틀림으로 바뀐 케이스를 가리지 않습니다.
- **dev 케이스에서는 빠르지만 홀드아웃 케이스에서는 아니다.** 시작 커널과 남긴 커널을 홀드아웃 분할에서 평가하십시오. `vrsi items STORE --metric latency_us --split holdout` 과 둘의 비교가 케이스별로 보여 줍니다.
- **하네스나 머신의 변경.** 비교하는 두 평가가 서로 다른 평가자를 적고 있으면 vRSI는 대시보드, 보고서, `vrsi compare`, `vrsi items` 에서 경고합니다. 탐색 중에 고친 벤치마크 스크립트나 다른 GPU 또는 드라이버로 옮긴 실행이 속도 향상으로 통과하지 않고 드러납니다. 평가자 ID가 스크립트나 머신이 바뀔 때 함께 바뀌어야만 작동하므로, 위와 같이 스크립트 해시와 장치로 만드십시오.
- **모든 커널의 계보**: 어떤 버전에서 어떤 변경으로 만들어졌는지, 그리고 정확성과 속도.

## 4. 한계

- vRSI는 하네스가 보고한 것을 기록합니다. 측정이 타당한지(워밍업, 클록 고정, 입력 캐싱, 정답 판정의 허용 오차)는 하네스의 책임입니다.
- 지연을 기록하는 것은 이 루프에서 그것이 최적화하는 점수이기 때문입니다. vRSI는 학습이나 서빙 시스템의 성능을 관측하지 않습니다.
- 템플릿은 `experimental` 입니다. `examples/kernel_opt` 의 예제로 실행했지만 이름 있는 커널 탐색 프레임워크로는 아직 실행하지 않았습니다.
