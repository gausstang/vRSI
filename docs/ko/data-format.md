# vRSI 데이터 형식 명세 `vrsi/0.1`

[English](../data-format.md) · [简体中文](../zh-CN/data-format.md) · [日本語](../ja/data-format.md) · **한국어** · [Español](../es/data-format.md) · [Deutsch](../de/data-format.md) · [Français](../fr/data-format.md)

상태: **초안. vRSI 0.1.x에 대해 규범적**. 핵심어 MUST, MUST NOT, SHOULD, MAY는 RFC 2119의 의미로 사용합니다.
이 문서는 번역본입니다. [영어판](../data-format.md)과 다르면 영어판이 우선합니다.

기계가 읽을 수 있는 스키마는 [`schema/vrsi-0.1.schema.json`](../../schema/vrsi-0.1.schema.json)(JSON Schema draft 2020-12)이며,
`src/vrsi/core/schema.py`에서 생성됩니다. 언어 중립적인 적합성 스위트는 [`conformance/`](../../conformance)에 있습니다.

## 1. 목표

이 형식은 재귀적 자기 개선(RSI) 루프의 데이터 흐름을 기록합니다. 후보(산출물), 그 계보, 항목별 평가 결과, 쌍 통계,
채택/거부 결정, 모델 호출 메타데이터, 그리고 루프가 데이터를 재사용할 때 수행하는 읽기입니다. 다음을 목표로 설계되었습니다.

* **변조 감지**: 추가 전용의 해시 체인 로그. 편집, 삭제, 순서 변경, 잘림은 모두 감지할 수 있습니다.
* **최소한이며 GDPR 친화적**: 기본적으로 원문 텍스트 없음. 사람과 관련될 수 있는 식별자는 키가 있는 가명입니다.
* **이식성**: RFC 8785 정규 형식의 UTF-8 JSON 행. 호스트 바이트 순서도, pickle도, 라이브러리 고유 인코딩도 없습니다.
  ARM 보드에서 쓴 로그는 x86에서도, SHA-256이 있는 어떤 언어에서도 바이트 단위로 검증됩니다.
* **병합 가능**: 모든 요약 통계는 합이므로, 여러 실행이나 기기의 데이터를 `GROUP BY ... SUM()`으로 집계할 수 있습니다.
* **모델과 제공자에 중립**: 모델 호출은 OpenTelemetry GenAI 이름에 대응시킨 정규화된 메타데이터로 기술합니다.

## 2. 저장소 구조

*저장소*는 하나의 디렉터리입니다.

```
vrsi.json                store manifest (no secrets)
log/000001.jsonl         segment 1 (one record per line)
log/000001.ckpt          sidecar written when segment 1 is closed
log/000002.jsonl         ...
keys/                    secrets, owner-only, NEVER exported or committed
  pseudonym.key          32-byte HMAC key for pseudonyms
  000001.dek             wrapped data key of segment 1 (encrypted stores only)
  payload/<subject>.key  payload keys (payload store only)
payload/                 optional payload store, absent unless enabled
context/                 local debugging context files (§6.2 `env`); not part of the log, never exported
spool/                   하네스 훅이 보고했지만 아직 로그에 기록되지 않은 도구 호출(docs/ko/adapters.md)
hook-errors.log          훅 실패 한 번에 한 줄: 시각, 이벤트, 예외 클래스
.lock                    single-writer lock file
.gitignore               ignores keys/, payload/, index files, .lock
```

세그먼트 파일 이름은 `000001`에서 시작하는 십진수 여섯 자리이며 빈 번호가 없습니다. 현재 세그먼트가 `segment_max_bytes`
(기본 64 MiB)를 넘을 때, 그리고 기록기가 시작할 때마다 새 세그먼트가 열립니다(기록기는 자신이 만들지 않은 세그먼트에
추가하지 않습니다).

### 2.1 매니페스트 `vrsi.json`

| 키 | 타입 | 의미 |
|---|---|---|
| `format` | 문자열 | `"vrsi/0.1"` |
| `store` | UUIDv7 문자열 | 저장소 ID. 모든 `seg` 레코드에도 기록됨 |
| `created` | 타임스탬프 문자열 | 생성 시각(§3.4) |
| `writer` | 문자열 | 저장소를 만든 소프트웨어 |
| `segment_max_bytes` | 정수 | 로테이션 임계값 |
| `enc` | 객체 또는 `null` | 암호화 설정(§8). 암호화하지 않으면 `null` |
| `payload` | 객체 | `{"enabled": bool, "encrypted": bool}` |

매니페스트는 설정이지 증거가 아닙니다. 검증기는 무결성 판단에 이를 신뢰해서는 안 됩니다(MUST NOT. §9 참고).

### 2.2 체크포인트 사이드카 `NNNNNN.ckpt`

세그먼트가 닫힐 때 쓰이는 JSON 객체: `seg`, `lines`(체크포인트 레코드를 포함한 행 수), `bytes`,
`last`(세그먼트 마지막 행의 SHA-256 16진수), `next_seq`, 그리고 제로 트러스트 모드에서는 `mac`(§9). 사이드카가 존재하고
그 `last`나 `lines`가 세그먼트와 맞지 않으면 검증기는 오류를 보고해야 합니다(MUST). 사이드카가 JSON 객체가 아니거나
그 `seg`, `bytes`, `next_seq`가 세그먼트와 맞지 않는 경우에도 검증기는 오류를 보고하는 것이 좋습니다(SHOULD).

## 3. 행과 인코딩

### 3.1 정규 JSON

각 행은 **JSON Canonicalization Scheme, RFC 8785**로 직렬화하고 UTF-8로 인코딩한 JSON 객체 하나이며, 뒤에 `\n`(0x0A)이
하나만 옵니다. BOM도 `\r`도 없습니다. 따라서:

* 객체 키는 UTF-16 코드 유닛 순으로 정렬되며, 공백은 출력되지 않습니다.
* 문자열은 `"`, `\`, U+0000-U+001F만 이스케이프합니다(`\b \f \n \r \t`는 짧은 형식, 나머지는 소문자 16진수 `\u00xx`).
* 숫자는 ECMAScript `Number.prototype.toString` 형식을 씁니다(`1`, `0.1`, `1e+21`, `5e-324`. `-0`은 `0`으로 씁니다).

검증기는 파싱한 각 행을 다시 직렬화해, 바이트가 다르면 거부해야 합니다(MUST). 파서는 중복 키를 거부해야 합니다(MUST).

### 3.2 숫자(I-JSON, RFC 7493)

* 정수는 `|n| <= 2^53 - 1`을 만족해야 합니다(MUST). 더 큰 정수는 십진 문자열로 인코딩해야 합니다(MUST. `tns`가 그렇습니다).
  여기에는 `(2^53-1, 1e21)` 범위의 정수 값도 포함됩니다. RFC 8785는 이를 그냥 숫자로 출력합니다.
* `NaN`, `Infinity`, `-Infinity`는 나타나서는 안 됩니다(MUST NOT).
* 정수가 아닌 수는 IEEE 754 binary64입니다.

### 3.3 해시와 식별자

| 형식 | 패턴 | 용도 |
|---|---|---|
| 콘텐츠 해시 | `sha256:` + 소문자 16진수 64자리 | 개인과 무관한 내용(코드, 프롬프트 템플릿, 설정, 가중치)의 키 없는 SHA-256 |
| 가명 | `hmac:` + 소문자 16진수 64자리 | 저장소의 `keys/pseudonym.key`를 쓴 HMAC-SHA256. 사람과 관련될 수 있는 모든 것에 사용 |
| 체인 해시 | 소문자 16진수 64자리 | 원시 행의 SHA-256(`prev`, `last`) |
| 레코드 ID | UUIDv7(RFC 9562), 소문자, 하이픈 포함 | 전역적으로 유일하고 시간순. 내보내기의 멱등성 키 |

가명 처리된 데이터도 여전히 개인정보입니다(EDPB 가이드라인 01/2025). 가명 키는 로그, 내보내기, 보고서에 기록해서는
안 됩니다(MUST NOT). `run.pkey`는 지문(`sha256("vrsi-pkey-fp|" || key)`)을 담고 있어, 소비자는 키를 알지 못한 채 두 저장소가
가명 영역을 공유하는지 알 수 있습니다.

### 3.4 시간

`ts`는 정확히 `YYYY-MM-DDTHH:MM:SS.nnnnnnnnnZ` 형식의 UTC입니다(나노초, 항상 9자리). `tns`는 같은 순간을 Unix 에포크 이후의
정수 나노초로 나타낸 것으로, 십진 **문자열**로 씁니다(2^53을 넘기 때문). 둘은 일치해야 합니다(MUST).

### 3.5 비트셋

항목별 이진 결과는 비트셋입니다. 항목 *i*(항목 인덱스 안의 0부터 시작하는 위치)는 바이트 `floor(i / 8)`의 비트 `i mod 8`
(최하위 비트 먼저)입니다. 바이트 문자열은 `ceil(n / 8)`바이트이며, `n`을 넘는 패딩 비트는 0이어야 합니다(MUST). 전송 형식은
패딩이 있는 표준 base64(RFC 4648 §4)입니다. 예: `n = 10`, 항목 {0, 3, 8}이 설정됨: 바이트 `09 01`, base64 `CQE=`.

## 4. 해시 체인과 순번

* `seq`는 저장소 전체에 걸친 빈틈없는 전역 카운터이며 0에서 시작합니다. 이것은 **스냅샷** 역할도 합니다. "스냅샷 *s*에서의
  저장소"는 `seq < s`인 모든 레코드를 뜻합니다. 로그는 추가 전용이므로 스냅샷은 결코 바뀌지 않습니다.
* `prev`는 세그먼트 경계를 넘어, **이전 행의 원시 바이트**(개행 제외)의 SHA-256(16진수)입니다.
  저장소의 첫 행은 `prev` = 0이 64개입니다.
* 해시는 저장된 그대로의 행에 대해 계산됩니다. 암호화된 레코드에서는 암호문 봉투(§8)에 대해 계산됩니다.

검증기는 행 순서대로 다음을 검사해야 합니다(MUST): 유효한 JSON 객체일 것. 정규 바이트일 것. `prev`가 이전 행의 해시와 같을 것.
`seq`가 기대하는 카운터와 같을 것. 스키마 유효성(§6). 유일한 `id`. 세그먼트 구조(§5).

## 5. 세그먼트 구조

* 모든 세그먼트의 1행은 `seg` 레코드여야 하며(MUST), 그 `seg`는 파일 번호와, `store`는 매니페스트 ID와 같아야 합니다.
* 닫힌 세그먼트는 `checkpoint` 레코드로 끝납니다. 그 세그먼트에서 그 뒤에 레코드가 올 수 없습니다. `count`는 체크포인트
  앞의 세그먼트 행 수이고, `last`는 그 앞 행의 해시입니다(체크포인트의 `prev`와 같음).
* 체크포인트가 없는 세그먼트는 활성 세그먼트(마지막 것)이거나, 충돌한 기록기가 남긴 것입니다. 후자는 오류가 아니라
  경고로 보고됩니다. 체인이 여전히 그 내용을 증명하기 때문입니다.
* **잘린 꼬리**: 기록기가 행 중간에 충돌하면, 마지막 세그먼트의 끝 바이트에는 개행이 없습니다. 그것들은 커밋된 적이 없습니다.
  다음 기록기가 그것을 잘라 내고, 제거한 바이트의 `{"seg", "bytes", "sha256"}`를 새 `seg` 레코드의
  `torn` 필드에 기록합니다. 복구 전에는 검증기가 잘린 꼬리를 오류로 보고합니다.

## 6. 레코드

### 6.1 봉투(모든 레코드)

| 필드 | 타입 | 필수 | 의미 |
|---|---|---|---|
| `v` | `"vrsi/0.1"` | 예 | 형식 버전 |
| `t` | 문자열 | 예 | 레코드 유형(§6.2) |
| `id` | UUIDv7 | 예 | 유일한 레코드 ID |
| `run` | 이름 | 예(`seg`, `checkpoint` 제외) | 실행 ID. `[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}` |
| `seq` | 정수 | 예 | 전역 순번(§4) |
| `ts`, `tns` | 문자열 | 예 | 시간(§3.4) |
| `prev` | hex64 | 예 | 체인 해시(§4) |
| `pd` | `none` / `pseudo` / `ref` | 예 | 개인정보 등급: 없음. 가명을 포함. 페이로드 참조를 포함 |
| `src` | `obs` / `inf` / `imp` | 예 | 출처: 실행 중 관찰됨. 어댑터가 추론함. 사후에 가져옴 |
| `x` | 객체 | 아니요 | 확장. 키는 `namespace/name`(예: `org.example/notes`), 최대 32개 |
| `inferred` | 필드 이름 목록 | 아니요 | 이 레코드에서 어댑터가 관측하지 않고 추론한 필드. 각 항목은 레코드에 있는 필드여야 하며, 엔벨로프 필드는 제외 |

**엄격함.** 알 수 없는 필드는 오류입니다. 알 수 없는 값은 **생략**하며, 기본값으로 채우지 않습니다(제공자가 보고하지 않으면
`0` 대신 `tok.cache_r`을 아예 쓰지 않습니다). 레코드는 불변입니다. 정정은 새 레코드로 합니다.

`pd` 규칙: `hmac:` 값을 하나라도 담은 레코드는 `pd` = `pseudo`(또는 `ref`)여야 합니다(MUST). 페이로드 참조를 담은 레코드는
`pd` = `ref`여야 합니다(MUST).

### 6.2 레코드 유형

#### `seg` — 세그먼트 헤더(저장소가 기록)
| 필드 | 타입 | 필수 | 의미 |
|---|---|---|---|
| `seg` | int ≥ 1 | 예 | 세그먼트 번호 |
| `store` | UUIDv7 | 예 | 저장소 ID |
| `writer` | 문자열 ≤128 | 예 | 기록기 소프트웨어와 런타임 |
| `enc` | `{alg, kid, dek}` | 아니요 | 암호화된 저장소에 존재: 알고리즘, 키 ID, 래핑된 키 파일의 SHA-256 |
| `anchored` | bool | 아니요 | 제로 트러스트: 이 세그먼트의 체크포인트가 앵커 MAC을 담고 있음 |
| `torn` | `{seg, bytes, sha256}` | 아니요 | 이전 세그먼트에서 제거된, 커밋되지 않은 바이트 |

#### `run` — 실행 선언
| 필드 | 타입 | 필수 | 의미 |
|---|---|---|---|
| `mode` | `observe` / `reuse` | 예 | observe = vRSI는 아무것도 되돌려 주지 않음. reuse = 풀 전용 쿼리 활성화 |
| `name` | 문자열 ≤256 | 아니요 | 사람이 읽는 레이블 |
| `framework` | `{name, version}` | 아니요 | 관찰 대상 RSI 시스템 |
| `reuse` | 기능 목록 | 아니요 | 활성화된 재사용 기능(§7). 관찰 모드에서는 비어 있어야 함(MUST) |
| `metrics` | `{name, lower_is_better, score_type, min?, max?, exact?}`의 목록 | 아니요 | 지표 선언. `score_type` ∈ binary, continuous, levels. `exact: true`는 점수가 결정적이며 dev 항목이 표본이 아니라 전체 대상임(예: 하나의 최적화 인스턴스)을 선언합니다. 이 경우 dev에서 향상이 양수이면 유의성 검정 없이 E2가 되며, E2가 최고 수준입니다 |
| `holdout_budget` | int | 아니요 | 허용되는 계량된 홀드아웃 사용 횟수(§7.3) |
| `budget` | 객체 | 아니요 | 시작할 때 루프에 주어진 것: `usd`, `tokens`, `evals`, `secs`, `iterations` 중 아무것이나(하나 이상); `run_end` 참조 |
| `retention_days` | int | 아니요 | 페이로드 보존 기간 |
| `seed` | int | 아니요 | 실행 시드 |
| `config` | 콘텐츠 해시 | 아니요 | 실행 설정의 해시 |
| `pkey` | 콘텐츠 해시 | 아니요 | 가명 키 지문(§3.3) |
| `labels` | 이름→문자열 ≤256의 맵 | 아니요 | 자유 레이블(여기에 개인정보를 넣지 말 것) |
| `latents` | `{space, dtype, shape, encoder, layer?, pooling?}`의 목록 | 아니요 | 잠재 공간 선언(§6.3) |

#### `item_index` — 한 분할의 순서 있는 항목 목록
| 필드 | 타입 | 필수 | 의미 |
|---|---|---|---|
| `split` | `[a-z][a-z0-9_-]{0,31}` | 예 | `search`, `dev`, `holdout`에는 정해진 누출 규칙이 있음(§7.2). 다른 이름도 허용 |
| `ver` | int ≥ 1 | 예 | (실행, 분할) 안에서의 버전 |
| `n` | int | 예 | 항목 수. `len(items)`와 같아야 함(MUST) |
| `items` | 목록 | 예 | 항목 ID: 기본은 가명, `pd` = `none`이면 공개 ID |
| `hash` | 콘텐츠 해시 | 예 | `items`의 정규 JSON에 대한 SHA-256 |

이 인덱스를 참조하는 모든 결과의 비트 *i*는 항목 `items[i]`입니다.

#### `artifact` — 후보
| 필드 | 타입 | 필수 | 의미 |
|---|---|---|---|
| `hash` | 콘텐츠 해시 또는 가명 | 예 | 후보의 콘텐츠 주소. 내용 자체는 절대 저장되지 않음 |
| `kind` | prompt, memory, skill, config, code, weights, adapter, workflow, data, other | 예 | |
| `parents` | ID 목록(≤64) | 예 | 계보의 간선. `hash`를 포함해서는 안 됨(MUST NOT) |
| `op` | 이름 | 아니요 | 그것을 만든 연산(mutation, crossover, reflect 등) |
| `gen` | int | 아니요 | 세대 |
| `ctx` | 콘텐츠 해시 | 아니요 | 제안기 컨텍스트의 해시 |
| `label` | 문자열 ≤200 | 아니요 | 사람이 읽는 레이블 |
| `size` | int | 아니요 | 내용 크기(바이트) |
| `train` | UUIDv7 | no | 이 아티팩트를 만든 학습의 `train` 레코드 id |
| `shown` | id 목록(≤64) | 아니요 | 제안자가 이것을 만들 때 보여 준, **부모를 제외한** 기록된 다른 아티팩트: 영감, 아카이브나 최선 후보 목록에서 가져온 예. `hash`나 `parents`의 id를 담아서는 안 됨(MUST NOT); id는 고유함. 없음 = 작성자가 밝히지 않음 |

#### `eval` — 한 항목 인덱스에 대한 한 산출물의 한 번의 평가
| 필드 | 타입 | 필수 | 의미 |
|---|---|---|---|
| `artifact` | ID | 예 | 평가된 산출물 |
| `evaluator` | 문자열 ≤256 | 예 | 평가기 ID(콘텐츠 해시 권장). 짝지은 두 평가의 평가기가 다르면 읽는 쪽에서 경고([debugging.md](debugging.md) 12절) |
| `split`, `index` | 분할, UUIDv7 | 예 | 분할 이름과 `item_index` 레코드의 `id` |
| `metric` | 이름 | 예 | |
| `n` | int | 예 | 인덱스의 `n`과 같음 |
| `k` | int ≥ 1 | 예 | 항목당 샘플 수 |
| `bits` / `counts` / `scores` | | 정확히 하나, 실패 시 제외 | 항목별 결과: 비트셋(`k` = 1 필요); 성공 횟수 0..k; 숫자. 평가가 실패하면 없음 |
| `mask` | 비트셋 | 아니요 | 실제로 평가된 항목. 없으면 전부 |
| `seed` | int | 아니요 | 반복 시드(증거 수준 E3에는 서로 다른 시드가 2개 이상 필요) |
| `mean` | 숫자 | 예, 실패 시 제외 | 평가된 항목의 평균(counts: 성공 수 / (k · 항목 수)). 평가가 실패하면 없음 |
| `cost` | `{usd, secs, tok_in, tok_out}` | 아니요 | |
| `outcome` | `ok` / `error` / `timeout` / `invalid` / `infra` | 아니요 | 평가가 끝난 방식; 없음 = `ok`. 다른 값은 모두 후보가 **점수를 받지 못했음**을 뜻함 |
| `error` | 클래스 이름 ≤128 | 아니요 | 실패한 평가를 끝낸 오류의 클래스나 종류(`ZeroDivisionError`, `TimeoutError`); 메시지는 절대 아님. `outcome`이 `ok`가 아닐 때만 |
| `attempt` | int ≥ 1 | 아니요 | 이 평가가 이 항목들에 대한 몇 번째 시도를 기록하는지. 1 = 첫 번째. 없음 = 기록기가 밝히지 않음 |
| `after` | UUIDv7 | 아니요 | 이 시도가 뒤따르는 시도의 `eval` 레코드의 `id`. `attempt` ≥ 2일 때만 |
| `feedback` | `{kind, items?, hints?}` | 아니요 | 평가 대상 시스템이 다시 시도하기 전에 이전 시도에 대해 무엇을 보았는지. `attempt` ≥ 2일 때만 |

**시도와 피드백.** 시스템이 항목에 답하게 하고, 무언가를 보여 주고, 다시 답하게 하는 루프는 시도마다 `eval` 하나를
씁니다. 같은 `artifact`와 같은 항목 인덱스에 `attempt`가 1, 2, ... 이며, 뒤의 시도는 각각 바로 앞의 시도를 `after`로
가리킵니다. `feedback.kind`는 `none`(다시 물었을 뿐 아무것도 보여 주지 않음), `verdict`(맞았는지만 알려 줌),
`error`(오류 메시지나 검사기의 출력), `hint`(힌트), `reference`(참조 답안), `critique`(모델이나 사람의 검토), `other` 중
하나입니다. `feedback.items`는 무언가를 본 항목들의 비트셋입니다. 없으면 기록기가 어느 항목인지 밝히지 않은 것입니다.
`feedback.hints`는 정확히 그 항목들에 대해 인덱스 순서대로, 각 항목에 보여 준 것의 콘텐츠 해시(또는 가명, 그때는
`pd` = `pseudo`)를 나열합니다. 힌트의 본문은 절대 저장되지 않습니다. 이 필드들은 루프가 보고하는 사실입니다. vRSI는
여기서 아무것도 도출하지 않으며, 시도는 기록된 결과로만 비교합니다.

**점수 전에 실패.** 평가가 결과 없이 끝난 후보는 `outcome`이 `ok`가 아닌 `eval`로 기록합니다: `error`(오류를 냈거나
오류로 종료함), `timeout`(시간이 다 됨), `invalid`(점수를 매기기 전에 검사가 거부함. 예를 들어 컴파일되지 않았거나 가드가
거부함), `infra`(후보가 아니라 기기나 서비스가 실패함). 이런 기록에는 `bits`, `counts`, `scores`, `mask`, `mean`이
없습니다. 프레임워크가 "결과 없음"을 나타내려고만 쓴 점수(예: 0.0)는 점수로 기록하지 않습니다. `error`는 오류의 클래스나
종류를 말합니다. 메시지는 개인 데이터나 후보의 내용을 담을 수 있으므로 절대 저장하지 않습니다. 읽는 쪽은 실패한 평가를
점수가 있는 평가와 따로 둡니다. 셈은 하되(몇 개의 후보가 어떻게 실패했는지) 모든 평균, 비교, 통계에서 뺍니다. 결과를 낸
평가 안에서 일부 항목이 실패한 것은 평가기가 매긴 그대로 결과에 남습니다. 후보를 전혀 만들지 못한 제안은 평가할
`artifact`가 없으므로 `eval`이 아니며, `family_size`(§ `decision`)에 셉니다.

#### `stats` — 병합 가능한 쌍 통계, `d_i = cand_i − base_i`
`base`, `cand`, `split`, `metric`, `index`, `n`, `sum_d`(Σd), `sum_d2`(Σd²), `n10`(기준은 맞고 후보는 틀림),
`n01`(후보는 맞고 기준은 틀림), 선택적인 `log_e`(로그 e-값), `e_n`, `evals`(사용한 기준 평가와 후보 평가의 ID, 이 순서. 이전 로그는 후보 평가만 나열).
낮을수록 좋은 지표에서는, 양수가 항상 "후보가 더 좋음"을 뜻하도록 차이의 부호를 뒤집습니다.
`base`는 `cand`와 달라야 합니다(MUST). `n10 + n01 ≤ n`. `log_e`를 제외한 모든 필드는 병합할 때 성분별로 더해집니다.
`decision`이 참조하는 `stats` 레코드는, 그것이 가리키는 단일 `index`에서의 쌍 비교 하나를 기술합니다.
증거 수준 E3를 위해 합쳐진 반복은 거기에 기록되지 않습니다.

#### `decision`
`artifact`, `verdict`(accept / reject / hold), `by`(rsi / human / gate), 선택적인 `base`, `gate`, `evidence`(E0–E4),
`stats`(`stats` 레코드의 ID), `reason`(500자 이하. 개인정보 없음), `holdout_left`, `family`, `family_size`,
`p_adj`. vRSI는 루프의 결정을 기록합니다. 결정을 내리지는 않습니다.

`evidence`는 기록된 사실에 대한 **vRSI의 해석**이며 기록된 사실이 아닙니다. 기본적으로 존재하지 않습니다. 해석을 명시적으로
켠 경우(`Recorder(interpret=True)`)가 아니면 기록기는 이 필드를 써서는 안 됩니다(MUST NOT). 판독기는 이 필드를 요구해서는 안 되며
(MUST NOT), 사실(`verdict`, `stats`, `p_adj`, `eval` 레코드)과 구분하여 해석으로 제시해야 합니다(MUST). 판독기는 요청 시 사실에서
수준을 계산할 수 있으며, 이때는 자신의 `alpha`(기본 0.05)를 사용하므로 저장된 수준에 쓰인 값과 다를 수 있습니다.

**한 단계에 여러 후보.** 루프가 한 단계(제안기의 한 라운드, 한 배치)에서 같은 기준에 대해 여러 후보를 시험하면,
그 단계의 결정들은 하나의 `family` 이름을 공유합니다. `family_size`(≥ 1)는 그 단계의 가설 수이며,
**후보를 만들지 못한 제안도 포함합니다**(그것들은 p = 1로 셉니다). 그래서 보정을 로그만으로 다시 계산할 수 있습니다.
`p_adj`는 패밀리 안에서 `artifact`의 Benjamini–Hochberg 보정된 단측 dev p-값입니다.
`p_adj`가 있으면, 증거 수준 E2는 단일 검정의 `p < alpha` 대신 `p_adj ≤ alpha`(루프 자신의 수준. 예를 들어 그 BH의 `q`)를
요구합니다. 패밀리가 없으면 E2는 단일 검정이며, 많은 후보를 시도했을 때 증거를 과대평가합니다.

**실행 전체에 걸친 선택.** 루프가 마지막에 dev 분할에서 최선의 후보를 고를 때, 그 선택을 하나의 결정(최선의 후보 대 시작 아티팩트)으로 더 기록하고,
그 `family`에는 해당 분할에서 채점된 모든 후보를 넣습니다. 최종 선택의 E2는 선택에 대해 보정된 p 값을 사용합니다.

**부정된 향상.** E1에는 홀드아웃이 아닌 분할에서 쌍 비교 향상이 양수여야 합니다. 그런 분할 여러 개에 쌍 비교가 있으면 항목 수가 가장 많은 분할이
판정합니다(같으면 dev). 더 작은 분할(예: 3개 항목의 미니배치)에서의 향상을 더 큰 분할이 확인하지 않으면 E0에 머무르고, 증거 결과에
`contradicted: true`가 붙습니다.

#### `model_call` — LLM 호출 한 번의 메타데이터
| 필드 | OTel GenAI 속성 | 의미 |
|---|---|---|
| `provider` | `gen_ai.provider.name` | 정규화됨: openai, anthropic, gcp.gemini, deepseek, mistral_ai, local 등 |
| `model` / `model_resp` | `gen_ai.request.model` / `gen_ai.response.model` | 요청한 모델과 실제 모델 |
| `tok.in` | `gen_ai.usage.input_tokens` | 캐시된 입력을 **포함**(Anthropic의 `input_tokens` + 캐시 읽기 + 캐시 쓰기) |
| `tok.out` | `gen_ai.usage.output_tokens` | |
| `tok.cache_r` / `tok.cache_w` | `gen_ai.usage.cache_read.input_tokens` / `cache_creation.input_tokens` | |
| `tok.reason` | `gen_ai.usage.reasoning.output_tokens` | |
| `params` | 요청 속성 | temperature, top_p, top_k, max_tokens, seed, reasoning_effort |
| `finish`, `latency_ms` | 응답 속성 | |
| `msgs_ref` | (메시지) | 페이로드 참조만. 메시지 텍스트는 절대 로그에 없음 |
| `engine`, `weights_hash`, `role`, `artifact`, `cost` | — | 추론 엔진, 로컬 가중치 해시, proposer/evaluator/judge, 관련 산출물 |

#### `train` — 학습 한 번의 시작(전체 미세조정, LoRA, QLoRA 등)
모든 필드는 선택 사항입니다. 없는 필드는 관측되지 않았다는 뜻입니다. vRSI는 방법 라벨을 저장하지 않습니다. `peft` 객체가 있으면 어댑터를 학습한 것입니다. `peft.type`이 `LORA`이고 `quant` 객체도 있으면 흔히 QLoRA라고 부르는 방식입니다.

| 필드 | 타입 | 의미 |
|---|---|---|
| `base` | id | 학습의 출발점이 된 가중치의 아티팩트 id |
| `base_model` | string ≤256 | 학습 도구가 알려 준 기반 모델 이름. 로컬 경로는 마지막 요소만 |
| `base_rev` | string ≤128 | 기반 모델의 리비전 |
| `trainer` | {name, version} | 학습 라이브러리 |
| `peft` | object | 어댑터 설정: `type`(필수, 예: `LORA`), `r`, `alpha`, `dropout`, `targets`(대상 모듈), `bias`, `task`, `dora`, `rslora`, `save`(modules_to_save), `config`(`adapter_config.json`의 SHA-256) |
| `quant` | object | 학습 중 기반 모델의 양자화: `bits`(필수), `type`(예: `nf4`), `double`, `compute`, `lib` |
| `hp` | object | 하이퍼파라미터: `lr`, `epochs`, `max_steps`, `batch`, `grad_accum`, `weight_decay`, `warmup`, `optimizer`, `scheduler`, `max_grad_norm`, `precision`, `seed` |
| `data` | object | 학습 데이터: `n`(예시 수), `fingerprint`, `artifact`(기록된 `data` 아티팩트의 id). 예시 자체는 저장하지 않습니다 |
| `params` | object | 파라미터 수: `total`, `trainable` |
| `steps` | int | 계획된 최적화 스텝 수 |
| `device` | string ≤64 | 모델이 올라간 장치 |
| `label` | string ≤200 | 사람이 붙이는 라벨 |

#### `train_log` — 학습이 한 스텝에서 기록한 수치
| 필드 | 타입 | 의미 |
|---|---|---|
| `train` | UUIDv7 | `train` 레코드의 id |
| `step` | int | 최적화 스텝 |
| `epoch` | number | 에폭(소수 가능) |
| `metrics` | {name: number} | 이름별 수치(`loss`, `learning_rate`, `grad_norm`, `eval_loss` 등) |
| `nonfinite` | list of names | NaN 또는 무한대였던 수치의 이름. JSON은 그런 수를 담을 수 없으므로 이름을 남깁니다 |

#### `train_end` — 학습이 종료를 보고함
`train_end` 레코드가 없는 `train` 레코드는 종료를 보고하지 않은 것입니다. 충돌했거나, 강제 종료되었거나, 아직 실행 중입니다.

| 필드 | 타입 | 의미 |
|---|---|---|
| `train` | UUIDv7 | `train` 레코드의 id |
| `outcome` | enum | `ok` 또는 `error` |
| `steps` | int | 수행한 최적화 스텝 수 |
| `epoch` | number | 에폭(소수 가능) |
| `secs` | number | 경과 시간(초) |
| `error` | string ≤128 | `outcome`이 `error`일 때의 예외 클래스 이름. 메시지는 저장하지 않습니다 |

#### `tool_call` — 에이전트 하네스의 도구 호출 한 번
인자와 결과는 절대 저장하지 않습니다. `args`, `result`, `session`, `call`, `parent`는 HMAC 가명(§3.3)이므로, 이 중 하나라도 있으면 `pd`는 `pseudo`입니다. `args` 값이 같으면 입력이 같다는 뜻입니다.

**코드에서 한 호출(programmatic tool calling).** 모델은 도구를 호출하는 프로그램을 쓸 수 있습니다. 예를 들어 Claude API의 programmatic tool calling에서는 그런 호출의 각 `tool_use` 블록이 `caller.tool_id`에 코드 실행을 밝힙니다. 결과는 프로그램이 받고, 모델의 컨텍스트에는 프로그램 자신의 출력만 들어갑니다. `via` `code`는 그런 호출을 표시하고 `parent`는 코드 실행 id의 키 해시를 담으므로, 하니스가 그 실행을 id와 함께 기록하면 `parent`는 그 코드 실행 자신의 기록의 `call`과 같습니다. `via`가 없으면 로그는 호출이 어떻게 이루어졌는지 말하지 않습니다.

| 필드 | 타입 | 의미 |
|---|---|---|
| `harness` | name | 하네스 이름(예: `claude-code`) |
| `tool` | string ≤256 | 하네스가 부르는 도구 이름 |
| `server` | string ≤128 | 도구를 제공하는 MCP 서버 |
| `agent` | string ≤128 | 호출한 에이전트 또는 서브에이전트 유형 |
| `outcome` | enum | `ok`(실행 후 반환), `error`(실행 후 실패), `denied`(실행 전 거부) |
| `interrupt` | bool | 실패가 도구가 보고한 오류가 아니라 중단이었음 |
| `session` | pseudonym | 하네스 세션 id의 가명 |
| `call` | pseudonym | 하네스 호출 id의 가명 |
| `args`, `args_size` | pseudonym, int | 직렬화한 인자의 가명과 바이트 수 |
| `result`, `result_size` | pseudonym, int | 직렬화한 결과의 가명과 바이트 수 |
| `latency_ms` | number | 하네스가 측정한 소요 시간 |
| `artifact` | id | 에이전트가 실행하던 후보(알 수 있는 경우) |
| `via` | enum | `direct`(모델이 호출을 요청함) 또는 `code`(모델이 쓴 프로그램이 호출함; 결과는 그 프로그램으로 갔고 모델의 컨텍스트에는 들어가지 않음) |
| `parent` | 가명 | 호출을 한 코드 실행의, 하니스 쪽 id의 가명; `via`가 `code`일 때만 |
| `at` | string (ns) | 하네스가 호출을 보고한 Unix 시각(ns). 레코드가 그보다 늦게 기록된 경우에만(훅 스풀) |

#### `run_end` — 루프가 실행이 어떻게 끝났는지 알림
`run_end` 기록이 없는 실행은 끝을 알리지 않은 것입니다. 충돌했거나, 강제로 종료됐거나, 아직 실행 중이거나, 프레임워크가 말해 주지 않는 경우입니다. 이 기록은 루프가 실행이 끝났다고 말할 때(`Recorder.end(...)` 또는 프레임워크의 종료 이벤트를 본 어댑터)만 쓰이며, 레코더가 닫혔다는 이유로는 쓰이지 않습니다. 재개되었다가 다시 끝난 실행은 `run_end`를 하나 더 쓰며, 마지막 것이 유효합니다.

| 필드 | 타입 | 의미 |
|---|---|---|
| `outcome` | enum | `done`(루프 자체의 중지 규칙), `budget`(루프가 예산이 다 떨어졌다고 말함), `stopped`(밖에서 멈춤), `error` |
| `error` | string ≤128 | `outcome`이 `error`일 때 예외의 클래스 이름; 메시지는 절대 아님 |
| `best` | 아티팩트 id | 루프가 마지막에 고른 아티팩트(밝힌 경우) |
| `used` | 객체 | 실행이 쓴 것, `run.budget`과 같은 단위: `usd`, `tokens`, `evals`, `secs`, `iterations`(하나 이상) |
| `budget` | 객체 | 루프가 끝에서야 밝히는 예산, 같은 단위; 시작할 때 알려진 예산은 `run.budget`에 넣음 |

vRSI는 예산을 지켰는지 판단하지 않습니다. 개요는 루프가 알린 결과 옆에 쓴 비율을 보여 줍니다.

#### `latent` — 벡터 또는 텐서에 대한 참조
`hash`(바이트의 SHA-256), `space`(인코더 가중치, 층, 풀링, 정규화, 차원, 토크나이저를 식별하는 해시),
`dtype`(f16, bf16, f32, f64, i8, u8), `shape`, 선택적인 `store`(페이로드 참조), `artifact`, `item`.
개인정보에서 계산된 벡터는 개인정보입니다(임베딩 역변환은 현실적으로 가능합니다). 그래서 바이트는 페이로드 저장소에만
있습니다. 서로 다른 `space` 값의 벡터를 비교해서는 안 됩니다(MUST NOT).

#### `read` — 재사용 쿼리 하나(§7)
`query`, `snapshot`(seq), `outcome`(ok, timeout, error, denied, budget_exhausted), `latency_ms`, 선택적인 `split`,
`result`(정규 응답의 SHA-256. ok일 때만), `budget_left`.

#### `env` — 로그의 각 부분이 어디서, 무엇으로 기록되었는지
레코더가 저장소를 열 때마다(*세션*) 한 건씩 기록됩니다. `level` 외의 필드는 모두 선택이며, 읽을 수 없으면 생략됩니다.

| 필드 | 타입 | 의미 |
|---|---|---|
| `level` | `basic` / `host` | `host`: 이 세션에 로컬 컨텍스트 파일이 있음 |
| `host` | 가명 | 호스트 이름의 키 기반 가명. "같은 기계"인지 "다른 기계"인지만 알 수 있음 |
| `os` | `{system, release, machine}` | 운영체제와 CPU 아키텍처 |
| `py` | `{impl, version}` | Python 구현과 버전 |
| `vrsi` | 문자열 | vRSI 버전 |
| `cpus`, `pid` | 정수 | CPU 수, 프로세스 ID |
| `pkgs` | 이름→버전 | 프로세스가 이미 임포트한 알려진 ML 패키지의 버전 |
| `git` | 16진수 | 작업 디렉터리에 체크아웃된 커밋 |
| `detail` | 가명 | 로컬 컨텍스트 파일의 키 기반 해시(가명 키로 계산한 HMAC-SHA256) |

**로컬 컨텍스트 파일.** 호스트 이름, 사용자 이름, 작업 디렉터리, 저장소 경로, 스크립트 경로, 인터프리터 경로, 명령줄(비밀로 보이는 값은 `***`로 대체), 허용 목록의 환경 변수는 저장소 디렉터리의 `context/<detail의 16진수>.json`에 기록되며, 로그에는 절대 기록되지 않습니다. 이 파일은 해시 체인에 포함되지 않고, 내보내서는 안 되며(MUST NOT), 언제든 삭제할 수 있습니다(MAY). 삭제는 `target` = `context`, `ref` = `detail` 값을 가진 `erase` 레코드로 기록됩니다. 키 기반 해시가 `detail`과 다른 컨텍스트 파일을 리더는 표시해서는 안 됩니다(MUST NOT). 암호화된 저장소에는 컨텍스트 파일을 만들어서는 안 됩니다(MUST NOT). `host` 또는 `detail`이 있는 레코드의 `pd`는 `pseudo`여야 합니다(MUST). 수집은 수동적입니다: 하위 프로세스, 네트워크, DNS 조회를 쓰지 않습니다.

#### `adapter` — 어댑터가 관측할 수 있는 것
어댑터와 실행마다 레코드 하나이며, 어댑터가 시작될 때 기록됩니다. 이것은 어댑터가 자신의 관측 범위를 스스로 밝힌 것이지 측정값이 아닙니다. 읽는 쪽은 이를 이용해, 어댑터가 볼 수 없는 루프의 부분과 볼 수 있지만 레코드가 없는 부분을 구분합니다. `adapter` 레코드가 없는 실행은 아무것도 밝히지 않은 것입니다.

| 필드 | 유형 | 의미 |
|---|---|---|
| `name` | 이름 | 어댑터의 식별자 |
| `version` | 문자열, 선택 | 어댑터의 버전 |
| `via` | `callback` / `files` / `protocol` / `api` | 어댑터가 루프에 붙는 지점 |
| `observes` | 목록 | 어댑터가 보고하는 레코드 유형. `artifact`, `eval`, `decision`, `model_call`, `latent`, `train`, `train_log`, `train_end`, `tool_call`, `run_end` 중에서 |
| `roles` | 목록, 선택 | `model_call`에 대해: 어댑터가 보고하는 호출의 역할. 없으면 모든 역할 |

#### `template` — 실행이 어느 템플릿으로 설정되었는지
템플릿으로 실행을 설정할 때 기록됩니다([템플릿](templates.md)). 루프에 대한 어떤 기술을 골랐는지를 밝히는 것이며, 루프가 한 일이 아닙니다. 같은 템플릿과 해시는 실행마다 한 번만 기록됩니다. 바뀐 템플릿으로 다시 설정하면 레코드가 하나 더 기록되고 가장 새 레코드가 유효합니다. `template` 레코드가 없는 실행은 템플릿으로 설정되지 않은 것입니다.

| 필드 | 유형 | 의미 |
|---|---|---|
| `template` | 템플릿 식별자 | 템플릿의 식별자: 소문자, 숫자, `_`, `-`. 문자로 시작하며 최대 64자 |
| `hash` | 16진수 64자리 | 템플릿 내용의 SHA-256. `vrsi template show` 가 출력하는 값과 같습니다. 템플릿 파일 자체는 로그에 없습니다 |

#### `erase` — 삭제 이벤트
`target`(payload, subject, segment_key, context), `ref`(페이로드 참조, 주체 가명, 또는 `segment:NNNNNN`),
`reason`(retention, request, other), `key_destroyed`.

#### `checkpoint` — 세그먼트 트레일러(저장소가 기록)
`count`, `last`, 선택적인 `mac`(제로 트러스트 앵커, §9).

### 6.3 JSON Schema로 표현할 수 없는 의미 규칙

1. `item_index.n == len(items)`. `eval.n`은 참조한 인덱스의 `n`과 같음. 비트셋 길이는 `n`과 일치.
2. `eval`은 `bits`, `counts`, `scores` 중 정확히 하나를 가짐. `bits`는 `k == 1`을 요구. 모든 횟수는 ≤ `k`.
3. `eval`은 `bits`, `counts`, `scores` 중 정확히 하나와 `mean`을 가진다. 단 `outcome`이 `ok`가 아니면 그 어느 것도, `mask`도 가지지 않는다. `error`는 그런 결과일 때만. `stats.n10 + stats.n01 ≤ stats.n`; `base ≠ cand`; `decision.base ≠ decision.artifact`; 아티팩트는 자기 자신의 부모가 아니다; `artifact.shown`은 고유한 id를 가지며 `hash`도 부모도 아니고, 그중 하나가 가명이면 `pd`는 `pseudo`.
4. `pd` 일관성(§6.1). 관찰 모드에서 `run.reuse`는 비어 있음. `ts`와 `tns`는 일치.
5. `train_log`는 `metrics` 또는 `nonfinite`를 가지며, 같은 이름이 양쪽에 없어야 한다; `train_end.error`는 `outcome`이 `error`일 때만; `train.params.trainable ≤ total`; `run_end.error`는 `outcome`이 `error`일 때만이고, `run_end.best`가 가명이면 `pd`는 `pseudo`; `session`, `call`, `args`, `result`, `parent` 중 하나를 가진 `tool_call`은 `pd`가 `pseudo`이고, `parent`는 `via`가 `code`일 때만 나타난다.
6. `adapter.observes`와 `adapter.roles`에는 같은 값이 두 번 들어가지 않는다. `roles`는 `observes`에 `model_call`이 있을 때만 허용된다.
7. `eval.after`와 `eval.feedback`은 `attempt` ≥ 2일 때만 허용된다. `after`는 그 레코드 자신의 `id`가 아니다.
   `feedback.items`의 길이는 `n`이다. `feedback.hints`에는 `feedback.items`가 필요하고, 거기에 설정된 항목마다 하나씩 들어간다.

## 7. 재사용 의미론

### 7.1 보장

재사용 모드는 실행별, 기능별 옵트인입니다. vRSI는 RSI 루프가 하는 **풀** 쿼리에만 답합니다. 루프를 호출하지도, 루프에
무언가를 밀어 넣지도, 루프를 편집하지도 않습니다. 모든 쿼리는 불변의 스냅샷을 읽고, 스냅샷과 응답의 해시와 함께 `read`
레코드로 기록되므로, 어떤 응답이든 재현할 수 있습니다. 타임아웃이나 오류가 나면 응답은 "조언 없음"이고, 루프는 자신의
기본 동작으로 계속합니다.

기능: `eval_cache`, `parent_select`, `contrast`, `regression_guard`, `holdout_gate`, `advise`.

### 7.2 분할별 누출 규칙

| 분할 | 쿼리가 반환할 수 있는 것 |
|---|---|
| `search` | 항목 ID를 포함한 항목별 세부 정보 |
| `dev` | 위치와 정오만(항목 ID 없음) |
| `holdout` | `holdout_gate`의 `{"pass": bool}`만. 예산을 소비함 |
| 그 밖 | `dev`처럼 취급 |

### 7.3 홀드아웃 계량

`run.holdout_budget`은 홀드아웃 분할의 적응적 사용에 한도를 둡니다. 응답된 `holdout_gate` 하나는 한 단위를 소비합니다
(`query = holdout_gate`이고 `outcome = ok`인 `read` 레코드). 예산이 소진되면 쿼리는
`budget_exhausted`를 반환하고, 이후 후보에 대해서는 증거 수준 E4를 얻을 수 없게 됩니다.

## 8. 저장 시 암호화(선택, 기본값은 꺼짐)

* 암호화된 레코드는 봉투 `{"v","t":"enc","seq","prev","kid","ct"}`로 기록됩니다. `seg`와 `checkpoint`는 평문으로
  남습니다(개인정보를 담지 않음). `ct`는 AEAD(평문 = 정규 형식의 안쪽 레코드)의 base64입니다.
* 알고리즘: AES-256-GCM(기본값) 또는 ChaCha20-Poly1305. RSA 없음.
* 논스: 4바이트 빅엔디언 세그먼트 번호 || 8바이트 빅엔디언 `seq`. 세그먼트마다 새 256비트 데이터 키가 있으므로, 한 키 아래에서
  논스가 재사용되는 일은 없습니다.
* 연관 데이터: `ct`를 뺀 봉투의 정규 JSON(버전, seq, prev, 키 ID를 묶음).
* 키 계층: 암호문구 → Argon2id(t=3, p=4, m=64 MiB. RFC 9106의 두 번째 권장 옵션)로 유도한 KEK. Argon2id를 쓸 수 없으면
  scrypt(N=2^17, r=8, p=1). 또는 32바이트 원시 키 파일. 세그먼트별 데이터 키는 KEK로 래핑되어
  (AES-256-GCM, AAD `vrsi-dek|store|seg|alg`) 체인 밖의 `keys/NNNNNN.dek`에 놓입니다. `seg.enc.dek`는 그 파일의 해시를 담습니다.
* 안쪽 레코드의 `seq`와 `prev`는 봉투의 것과 같아야 합니다(MUST).
* `.dek` 파일을 삭제하면 그 세그먼트가 암호학적으로 파기됩니다. 체인은 여전히 검증되고, 내용은 읽을 수 없습니다.
* 암호화는 내용을 숨기지만, 레코드 수, 크기, 타이밍은 숨기지 않습니다.

## 9. 제로 트러스트 앵커링(선택, 기본값은 꺼짐)

키 없는 해시 체인은 내부 일관성을 증명하지만, 디렉터리 전체를 다시 쓸 수 있는 공격자는 그것을 다시 계산할 수 있습니다.
제로 트러스트 엄격 모드에서 닫힌 각 세그먼트의 `checkpoint.mac`은
`HMAC-SHA256(anchor_key, "vrsi-anchor|" || store_id || "|" || seg || "|" || last)`(16진수)이며, 사이드카는 최종 헤드에 대한 같은 MAC을
담습니다. 앵커 키는 저장소 밖에 보관해야 합니다(MUST. 기본값 `~/.config/vrsi/anchor.key`). 키를 가진 검증기는
불일치를 오류로 보고해야 합니다(MUST). 엄격한 검증기는 MAC이 없는 닫힌 세그먼트를 오류로 보고해야 합니다(MUST).
활성(아직 닫히지 않은) 세그먼트는 닫힐 때까지 체인으로만 보호됩니다.

## 10. 내보내기

| 형식 | 구조 | 비고 |
|---|---|---|
| JSONL | `records-<since>-<until>.jsonl` | 정규 레코드, 복호화됨 |
| CSV | `<type>-<since>-<until>.csv` + `schema.{mysql,postgres,sqlite,hive}.sql` | 유형별 테이블 하나. 중첩 객체는 `parent_child`로 평탄화. 목록은 JSON 텍스트 |
| SQLite | `vrsi.sqlite` | 증분. `vrsi_meta.until`이 진행 상황을 기록 |
| Parquet | `<type>/run=<run>/date=<YYYY-MM-DD>/part-<since>-<until>.parquet` | Spark/Hive/Trino용 Hive 파티셔닝. `vrsi[parquet]` 필요 |
| Grafana | `grafana-dashboard.json` | Grafana의 SQLite 데이터 소스용. vRSI는 Grafana를 실행하거나 접속하지 않음 |

모든 내보내기는 스냅샷 범위를 담은 `_manifest.json`을 씁니다. 다시 가져오기는 `id`로 멱등합니다. 키와 페이로드는 절대
내보내지 않습니다. 암호화된 저장소를 내보내려면 명시적인 `--allow-plaintext`가 필요합니다.

## 11. 버전 관리

* 마이너 버전(`vrsi/0.x` → `0.y`)은 선택 필드, 레코드 유형 또는 열거 값(예: 새 `artifact.kind`)을 추가할 수만 있습니다. 이름 변경, 타입 변경, 삭제는 절대 하지 않습니다.
* 한 버전 안에서는 검증이 엄격하게 유지됩니다. 그 버전이 정의하지 않은 열거 값은 오류입니다. 값이 추가되기 전까지 라이터는 가장 가까운 정의된 값
  (`artifact.kind`의 경우 `other`)을 사용해야 하며(MUST), 정확한 유형을 확장 맵에 넣을 수 있습니다(MAY). 예: `"x": {"org.example/kind": "policy_checkpoint"}`.
* 리더는 모르는 `v`를 추측하지 말고 거부해야 합니다(MUST).
* 각 버전에는 그 JSON Schema와 적합성 스위트가 함께 제공됩니다. 설계 노트에서 논의된 0.1 초안 이후의 추가 사항: `seg`
  헤더 레코드, 전역 `seq`, `x` 확장 맵, `latent`, 제로 트러스트 `mac`/`anchored` 필드.
* 2026-12-10에 `vrsi/0.1`에 추가됨(모두 선택): `eval.attempt`, `eval.after`, `eval.feedback`. 이 필드가 없는 로그는
  그대로이며 유효합니다. 그 날짜 이전에 만들어진 리더는 이 필드를 쓰는 로그를 거부합니다.
* 2026-12-30에 `vrsi/0.1`에 추가됨(둘 다 선택): `tool_call.via`와 `tool_call.parent`(코드에서 한 호출, programmatic
  tool calling). 이것이 없는 로그는 그대로 유효합니다. 이 날짜 이전에 만든 읽기 도구는 이것을 쓰는 로그를 거부합니다.
* 2026-12-30에 `vrsi/0.1`에 추가됨(선택): `artifact.shown`(제안자에게 부모 말고 보여 준 것). 이것이 없는 로그는
  그대로 유효합니다. 이 날짜 이전에 만든 읽기 도구는 이것을 쓰는 로그를 거부합니다.
* 2026-12-31에 `vrsi/0.1`에 추가됨(선택): `eval.outcome`과 `eval.error`(점수 전에 실패한 평가); `outcome`이 `ok`가
  아니면 결과와 `mean`이 없습니다. 이것이 없는 로그는 그대로 유효합니다. 이 날짜 이전에 만든 읽기 도구는 이것을 쓰는
  로그를 거부합니다.
* 2026-12-31에 `vrsi/0.1`에 추가됨(선택): `run.budget`과 기록 유형 `run_end`(실행이 끝난 방식, 최선 아티팩트, 쓴 것).
  이것이 없는 로그는 그대로 유효합니다. 이 날짜 이전에 만든 읽기 도구는 이것을 쓰는 로그를 거부합니다.

## 12. 구체적인 예

`conformance/valid/basic/log/000001.jsonl`의 연속된 두 행(각각 디스크에서는 물리적으로 한 행입니다):

```json
{"gen":1,"hash":"sha256:fe221f023205bf17e3047ff94eed1ff70e5c7b1367f43550bca4d081d5aa77ab","id":"019b76da-a812-700a-8000-00000000000b","kind":"prompt","op":"append","parents":["sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882"],"pd":"none","prev":"95821d0606e55fcf3a0451bff7a8bae9d22e6e25537eb6f70a584c8e968b8302","run":"conformance","seq":5,"size":33,"src":"obs","t":"artifact","tns":"1767225600016500000","ts":"2026-01-01T00:00:00.016500000Z","v":"vrsi/0.1"}
{"artifact":"sha256:e04e9c3e8e335b79552009d4cf98ccaaef8bda6e499a42b7fee289741ab60882","bits":"SQE=","cost":{"secs":1.25},"evaluator":"exact-match@1","id":"019b76da-a815-700c-8000-00000000000d","index":"019b76da-a809-7004-8000-000000000005","k":1,"mean":0.4444444444444444,"metric":"acc","n":9,"pd":"none","prev":"8624a9ab7f33251e0a9ab54f482cc29054376c2c1652fb13272c5577ec551040","run":"conformance","seed":1,"seq":6,"split":"dev","src":"obs","t":"eval","tns":"1767225600019500000","ts":"2026-01-01T00:00:00.019500000Z","v":"vrsi/0.1"}
```

`eval` 행의 `bits` = `SQE=` = 바이트 `49 01` = `n` = 9 중 항목 {0, 3, 6, 8}이 해결됨. 따라서 `mean` = 4/9.
둘째 행의 `prev`는 첫째 행 바이트의 SHA-256입니다.
