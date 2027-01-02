# vRSI 디버깅

[English](../debugging.md) · [简体中文](../zh-CN/debugging.md) · [日本語](../ja/debugging.md) · **한국어** · [Español](../es/debugging.md) · [Deutsch](../de/debugging.md) · [Français](../fr/debugging.md)

## 1. 첫 단계

```bash
vrsi --version
vrsi doctor                  # Python, OS/CPU, sqlite3, cryptography (ok / missing / BROKEN), Argon2id, pyarrow
vrsi info STORE              # store id, format, segments, head seq, encryption, runs
vrsi verify STORE            # exit 0 = valid, 1 = problems found (listed), 3 = could not run
vrsi verify STORE --json     # machine-readable report
```

모든 명령의 종료 코드: `0` 정상, `1` 검사 실패(verify, validate, 해당하는 경우 임계값 미만의 evidence),
`2` 사용법 오류, `3` 런타임 오류(저장소 없음, 잘못된 키, 권한 문제 등), `141` 출력이 끝나기 전에 파이프를 읽는 쪽이
파이프를 닫음(`vrsi cat STORE | head`). 이것은 오류가 아닙니다.

한 줄짜리 `error:` 메시지 대신 Python 전체 트레이스백을 보려면:

```bash
VRSI_DEBUG=1 vrsi verify STORE          # Windows PowerShell: $env:VRSI_DEBUG=1; vrsi verify STORE
```

### 로그

명령은 결과를 표준 출력에, 오류(`error: ...`)를 표준 오류에 씁니다. 그 밖의 모든 것, 즉 실행 중에 일어나는 일은
표준 `logging` 모듈로 갑니다: 서버가 시작됨, 로그인이 기본값 그대로임, 기록을 쓰지 못함, 센터가 표를 거부함, 링크가
끊김 등입니다. 명령 `vrsi`와 `vrsi-center`는 이 로그를 기록 하나에 한 줄씩 표준 오류에 씁니다:

```
2026-12-27T12:40:01Z WARNING vrsi.core.recorder: failed to record eval (loop continues)
```

시각은 UTC이고, 그 뒤에 수준(`DEBUG`, `INFO`, `WARNING`, `ERROR`), 로거, 메시지가 옵니다. 모든 모듈은 자기 이름
(`vrsi.core.recorder`, `vrsi.dashboard.server`, `vrsi_center.server`, ...)으로 로그를 남기므로 로거 `vrsi`와
`vrsi_center`가 모두를 담습니다. 두 변수로 바꿀 수 있습니다:

| 변수 | 값 | 기본값 |
|---|---|---|
| `VRSI_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO`; `VRSI_DEBUG`가 설정되면 `DEBUG` |
| `VRSI_LOG_FORMAT` | `text`, 또는 `json`: 한 줄에 객체 하나, `ts`, `level`, `logger`, `msg`, 트레이스백이 든 `exc` | `text` |

`DEBUG`에서는 대시보드와 센터가 모든 요청(메서드, 경로, 상태; 클라이언트 주소는 절대 아님)을, 센터는 자신이 닫은
연결마다 트레이스백을 로그에 남깁니다. 로그에는 페이로드, 프롬프트, 키, 비밀번호가 들어가지 않습니다.

vRSI를 import하는 프로그램은 다른 라이브러리와 마찬가지로 로깅을 직접 설정합니다. 이때 vRSI는 핸들러를 추가하지
않습니다. 아무 설정이 없어도 Python은 `WARNING`과 `ERROR`를 표준 오류에 보여 줍니다. 더 보려면:

```python
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger("vrsi").setLevel(logging.DEBUG)
```

## 2. 루프 안에서의 기록 문제

* `Recorder(strict=True)`(기본값)는 잘못된 입력에 예외를 발생시킵니다. 통합 작업 중에는 이것이 알맞습니다.
* `Recorder(strict=False)`는 문제를 `vrsi` 로거에 기록하고 루프를 계속 돌립니다. 운영 실행에서 사용하세요.
* `@rec.evaluator` 래퍼는 `strict` 설정과 상관없이 vRSI 때문에 예외를 발생시키지 않습니다. 항상 여러분의 평가기 결과를
  그대로 반환합니다.
* `Recorder(background=True)`는 스레드에서 씁니다. 검증 오류는 `flush()`/`close()`에서 드러납니다.
  `on_full="drop"`이면 버려진 레코드 수가 `rec.dropped`에 들어가고 닫을 때 보고됩니다.
* 무엇이 기록되었는지 보려면: `vrsi cat STORE --type eval --since 0 | head`(키를 주면 복호화합니다).
* 손으로 쓰거나 변환한 파일은 가져오기 전에 검증하세요: `vrsi validate records.jsonl`.

## 3. `vrsi verify`의 메시지와 대처

| 메시지 | 의미 | 대처 |
|---|---|---|
| `torn tail (N bytes without newline)` | 쓰는 도중에 프로세스나 기기가 죽음 | 무해함. 다음 기록기가 잘라 내고, 제거한 바이트를 `seg.torn` 필드에 기록합니다 |
| `hash chain broken (prev mismatch)` | 행이 편집, 삽입, 삭제되었거나 순서가 바뀜 | 저장소가 변조된 것으로 취급하고 백업에서 복원하세요. 해당 seq 주변을 `vrsi cat`으로 비교하세요 |
| `seq N, expected M` | 행이 빠졌거나 중복됨 | 위와 같음 |
| `line is not in RFC 8785 canonical form` | 도구(정렬 출력기, 편집기, `jq`)가 파일을 다시 씀 | 저장소를 제자리에서 편집하지 마세요. 내보내고, 변환하고, 다시 가져오세요 |
| `checkpoint sidecar mismatch` / `checkpoint count` / `last-hash mismatch` | 닫힌 세그먼트가 잘리거나 변경됨 | 해당 세그먼트를 복원하세요 |
| `segment gap: 000004 follows 000002` | 세그먼트 파일 하나가 통째로 없음 | 복원하세요. 아니면 `vrsi gdpr shred-segment`를 잘못 사용한 것입니다(파기는 파일을 남겨 둡니다) |
| `wrapped data key file was altered` | `keys/NNNNNN.dek`가 교체됨 | 키 파일을 복원하세요. 파기된 세그먼트는 변경됨이 아니라 파기됨으로 표시됩니다 |
| `zero-trust: closed segment is not anchored` | 엄격 모드는 앵커를 기대하지만 세그먼트가 앵커 없이 기록됨 | 엄격 모드를 켜기 전에 기록된 것입니다. 받아들이거나 엄격 모드에서 다시 내보내세요 |
| `zero-trust: anchor MAC mismatch (history rewritten ...)` | 체인은 내부적으로 일관되지만 외부 앵커 키와 맞지 않음 | 저장소가 다시 쓰였다고 가정하세요. 올바른 앵커 키를 쓰고 있는지도 확인하세요 |
| 스키마 메시지(`eval: missing field ...`) | 레코드가 `vrsi/0.1` 스키마를 위반함 | 기록한 쪽을 찾으세요. `vrsi verify --shallow`는 체인만 검사합니다 |

## 4. 흔한 런타임 오류

| 오류 | 원인 | 해결 |
|---|---|---|
| `store is locked by another writer` | 저장소당 기록기는 하나(OS 파일 잠금) | 다른 프로세스를 멈추세요. 읽는 쪽(`cat`, `serve`, `verify`)은 잠금이 필요 없습니다. 프로세스마다 또는 실행 디렉터리마다 저장소를 하나씩 쓰세요 |
| `not a vRSI store (missing vrsi.json)` | 경로가 틀림 | `vrsi.json`이 들어 있는 디렉터리를 가리키세요 |
| `store is encrypted; unlock it ...` | 키가 주어지지 않음 | `VRSI_PASSPHRASE=...`, `--passphrase-file`, 또는 `--key-file` |
| `DecryptionError` / 인증 실패 | 암호문구가 틀렸거나 암호문이 수정됨 | 암호문구를 확인하세요. 맞다면 데이터가 수정된 것입니다 |
| `encryption unavailable` / `cryptography: BROKEN` | extra가 설치되지 않았거나 이 Python에서 바인딩이 실패함 | `pip install "vrsi[crypto]"`. 사전 릴리스 Python에서는 정식 릴리스를 사용하세요 |
| `existing store is not encrypted; encryption cannot be added later` | 암호화는 `init` 때 선택함 | 새 암호화 저장소를 만들어 다시 기록하거나, 내보낸 뒤 평문 저장소를 보호된 상태로 두세요 |
| `zero-trust: unsafe store permissions` | 엄격 모드인데 그룹/모두가 접근할 수 있는 파일이 있음 | `vrsi zerotrust harden STORE`(0700/0600으로 설정) |
| `zero-trust: the anchor key must live outside the store` | `VRSI_ANCHOR_KEY`가 저장소 안을 가리킴 | 키를 옮기세요. 예: `~/.config/vrsi/anchor.key` |
| `PayloadDisabled` | 페이로드 저장소는 기본적으로 꺼져 있음 | 원본 내용이 정말 필요할 때만 `vrsi payload enable STORE`. 먼저 docs/gdpr.md를 읽으세요 |
| `--format parquet` 실패 | `pyarrow`가 없거나 이 Python/CPU용 wheel이 없음 | Python ≥ 3.10에서 `pip install "vrsi[parquet]"`, 또는 CSV로 내보내 다른 곳에서 변환하세요 |

## 5. 재사용 모드

모든 재사용 응답은 `Advice`이며, `outcome`은 `ok`, `denied`, `budget_exhausted`, `timeout`, `error` 중 하나이고,
ok가 아니면 `value=None`입니다. `adv.ok`가 거짓이면 루프는 자신의 기본 동작으로 계속해야 합니다. vRSI는 루프를 막지 않습니다.
`denied`의 이유와 `error`의 트레이스백은 `vrsi` 로거에 기록됩니다.

* `denied`: 그 기능이 `reuse=[...]`에 없거나, 레코더가 관찰 모드이거나, 누출 규칙이 쿼리를 거부했거나(예: `holdout_gate` 밖에서의
  홀드아웃 쿼리), 제로 트러스트 모드에서 로그가 검증에 실패한 경우.
* `budget_exhausted`: 선언한 `holdout_budget`을 다 썼습니다.
* `timeout`: 쿼리가 재사용 타임아웃보다 오래 걸렸습니다(기본 2초. 바꾸려면 `rec.reuse.timeout = 5.0`).
* 응답된 모든 쿼리는 스냅샷 seq와 응답의 해시와 함께 `read` 레코드로 기록됩니다. 따라서
  `vrsi cat STORE --type read`로 루프가 무엇을 보았는지 정확히 확인할 수 있습니다.

## 6. 대시보드

```bash
vrsi serve STORE                 # prints http://127.0.0.1:PORT/   log in there (a new dashboard: admin / admin)
vrsi serve STORE --port 8765
```

* `401 log in first`, 또는 대시보드 대신 로그인 페이지가 나옴: 사용자 이름과 비밀번호로 로그인하세요(새 대시보드는 `admin` / `admin`. “계정”에서 둘 다 변경하세요). 서버를 다시 시작하면 모든 로그인이 끝납니다.
* `421 Misdirected Request`: `Host` 헤더가 `127.0.0.1`, `localhost`, `[::1]` 중 하나가 아닙니다. 그중 하나를 쓰세요.
  SSH 터널을 통할 때는 `http://127.0.0.1:LOCALPORT/`를 사용합니다.
* 올바른 비밀번호도 거부되고, 서버가 `dashboard locked after N failed authentication attempts`를 출력함(제로 트러스트 모드, 10회 실패): 서버를 다시 시작하세요. 제로 트러스트가 아니면 비밀번호를 다섯 번 연속 틀릴 때 그 사용자 이름이 1분 동안 잠깁니다.
* 긴 세션 뒤에 로그인 페이지로 돌아감: 로그인은 8시간 동안 유효합니다. 다시 로그인하세요. 비밀번호를 잊은 경우: 서버를 멈추고 `<store>/keys/dashboard-users.json`을 삭제한 뒤 다시 시작하세요. 로그인은 다시 `admin` / `admin`입니다.
* 제로 트러스트 모드는 실패 시 닫힙니다. 검증에 실패하면 대시보드는 데이터 대신 오류를 보여 줍니다.
* 아무것도 로드되지 않고 브라우저 콘솔에 CSP가 언급됨: 무언가가 외부 리소스를 로드하려 했습니다. vRSI의 페이지는 그러지
  않으므로 브라우저 확장 프로그램을 확인하세요.
* `0.0.0.0`이나 LAN 주소로의 바인딩은 설계상 거부됩니다. 원격에서 보려면 SSH 터널을 사용하세요.

### 안전하지 않은 디버그 스위치

로그인이 방해가 되는 짧은 디버깅 세션(예: JSON 엔드포인트에 `curl`을 스크립트로 돌릴 때)을 위해:

```bash
vrsi serve STORE --insecure-debug-no-auth
```

이 스위치는 로그인과 Host 검사를 끄고, 시작할 때 stderr에 큰 경고를 출력합니다.

```
################################################################################
#  WARNING: vRSI dashboard started with --insecure-debug-no-auth               #
#  Login and Host checks are OFF. Any local process or any web page open in a  #
#  browser on this machine (via DNS rebinding) can read this dashboard.        #
...
```

여전히 루프백에만 바인딩하고 여전히 읽기 전용입니다. `--zero-trust`와 함께 쓰면 거부됩니다. 공유 기기에서는 사용하지
마세요.

## 7. 제로 트러스트 모드

```bash
vrsi zerotrust status [STORE]     # what is always on, what strict mode adds, anchor key location, permission problems
vrsi --zero-trust verify STORE    # verify with anchors and permissions enforced
VRSI_ZERO_TRUST=1 python train.py # strict mode for the Recorder via environment
```

아주 긴 로그에서 엄격 모드가 너무 느리면, `verify`와 대시보드에서는 켜 두고, 명시적인 정책을 넘겨 레코더의 `verify_reads`를
끄고(`Recorder(..., zero_trust=vrsi.security.zerotrust.Policy.strict(verify_reads=False))`), 그 선택을 문서로 남기세요.

## 8. 버그 신고

`vrsi doctor --json`과 `vrsi verify STORE --json`을 실행해 둘 다 첨부하세요. **저장소 자체, 키 파일, 페이로드는 첨부하지
마세요**. 개인정보가 들어 있을 수 있습니다. `vrsi demo` 데이터로 만든 최소 재현이 가장 좋습니다. 보안 문제는 공개 이슈가
아니라 [SECURITY.md](../../SECURITY.md)의 비공개 채널로 보내 주세요.

### 크래시 덤프 (기본값은 꺼짐)

vRSI의 버그로 명령이 끝나면 한 줄짜리 `error:` 메시지 대신 Python 트레이스백이 나옵니다. 버그 신고를 위해 이를
남기려면 크래시 덤프를 켜고 명령을 다시 실행하세요.

```bash
VRSI_CRASH_DUMP=1 vrsi verify STORE     # or: vrsi --crash-dump verify STORE
                                        # Windows PowerShell: $env:VRSI_CRASH_DUMP=1; vrsi verify STORE
vrsi crash-report list                  # newest first
vrsi crash-report show                  # the newest, exactly as it is on disk; or give a name from the list
vrsi crash-report delete NAME           # or --all
```

- **로컬 전용.** 덤프는 `VRSI_CRASH_DIR`, 없으면 `~/.local/state/vrsi/crash/`(Windows에서는
  `%LOCALAPPDATA%\vrsi\crash\`, 사용자 자신의 폴더)에 놓이는 JSON 파일 하나이며, Linux와 macOS에서는 소유자만 읽을
  수 있습니다. 아무것도 전송되지 않으며, 이슈에 무엇을 첨부할지는 여러분이 정합니다. 최신 20개만 남기고 오래된
  것은 지웁니다.
- **담기는 것:** vRSI, 데이터 형식, Python의 버전, 운영체제와 프로세서, 명령어와 옵션, 설정된 `VRSI_*` 변수의 이름
  (값은 `VRSI_LANG`, `VRSI_ZERO_TRUST`, `VRSI_DEBUG`, `VRSI_CRASH_DUMP`, `VRSI_LOG_LEVEL`, `VRSI_LOG_FORMAT`만), 그리고 오류와 그 원인, 트레이스백(파일,
  줄, 함수. 코드 줄은 vRSI와 Python 자체 파일만).
- **담기지 않는 것:** 로그 레코드, 페이로드, 프롬프트, 키, 패스프레이즈, 비밀번호. 호스트 이름, 사용자 이름, 모든
  절대 경로(홈, 작업 디렉터리, 스토어, 명령에 넘긴 파일)는 `<host>`, `<user>`, `<path>`로, vRSI와 Python 자체
  디렉터리는 `<vrsi>`와 `<python>`으로 바꿉니다. 오류 메시지는 500자에서 자릅니다.
- **공유하기 전에 읽어 보세요.** 여러분의 데이터에서 나온 텍스트를 담아 발생한 오류 메시지에는 그 일부가 남아 있을
  수 있습니다. `vrsi crash-report show`는 공유될 내용을 그대로 출력합니다.
- 덤프는 버그인 오류만 씁니다. 사용법 오류, 한 줄짜리 `error:` 메시지(스토어 없음, 잘못된 키, ...), Ctrl+C는 쓰지
  않습니다. Python 인터프리터 자체의 충돌(세그먼테이션 오류)과 vRSI를 라이브러리로 쓰는 여러분 프로그램 안의 오류는
  다루지 않습니다.

## 9. 숫자 추적하기, 실행이 어디서 기록되었는지 찾기

대시보드와 보고서의 모든 숫자는 로그의 레코드에서 계산됩니다. 밑줄 친 숫자는 클릭할 수 있습니다. 패널에 그 숫자의 근거 레코드가 나열되고, 각각에 대해 파일과 줄 번호, 그 줄의 SHA-256, 앞 줄과 연결되는지 여부, 출처(관측, 추론, 가져옴), vRSI가 직접 계산한 필드, 그리고 항목별 결과로 저장값을 다시 계산한 결과("40 / 60 = 0.667. 기록값: 0.667. 일치합니다.")가 표시됩니다. 명령줄에서도 같습니다.

```bash
vrsi trace STORE 0193c1a2            # record id, unique id prefix (8+ characters) or seq number
vrsi trace STORE 412 --json          # the same as JSON
vrsi env STORE                       # host, user, directories, command line, runtime of every session
vrsi env STORE --no-host             # runtime facts only
vrsi env STORE --erase               # delete the local context files
```

```python
rec = vrsi.Recorder("store", run="exp-1", source="obs", context="host")   # the defaults
rec.eval(cand, dev, results, metric="acc", src="inf", inferred=["seed"])  # this record: seed was reconstructed
vrsi.Recorder("store", run="old-run", source="imp", context="off")        # importing finished logs
```

직접 확인할 수 있는 것: 표시된 세그먼트 파일의 *N*번째 줄이 그 레코드이며, 그 줄(줄바꿈 제외)의 `sha256sum`이 표시된 해시입니다.

**출처.** `src`는 레코드가 어떻게 수집되었는지 알려 줍니다. `obs`는 실행 중인 루프에서 직접 수집, `inf`는 어댑터가 재구성, `imp`는 실행 후 로그에서 불러옴. `inferred`는 재구성된 개별 필드의 이름입니다. "데이터 출처" 카드는 실행의 레코드를 출처별로 세고, 그 실행이 기록하지 않은 것(기준이 없는 결정, 시드가 없는 평가, 홀드아웃 분할 없음 등)을 나열합니다. 기록되지 않은 값은 "–"로 표시되며 vRSI가 채워 넣지 않습니다. vRSI는 루프나 어댑터가 보고한 내용을 기록하며, 루프 자체가 정직하게 평가했는지는 확인할 수 없습니다.

**실행 환경.** 레코더는 저장소를 열 때마다 `env` 레코드(운영체제, CPU 아키텍처, Python·vRSI·ML 패키지 버전, CPU 수, 프로세스 ID, git 커밋, 호스트 이름의 가명)를 기록하고, 기본 수준인 `host`에서는 로컬 파일 `STORE/context/<hex>.json`에 호스트 이름, 사용자 이름, 작업 디렉터리, 저장소 경로, 스크립트 경로, 인터프리터 경로, 명령줄, 몇 가지 환경 변수(`CUDA_VISIBLE_DEVICES`, `OMP_NUM_THREADS`, `SLURM_JOB_ID` 등)도 기록합니다. 이름에 key, token, secret, pass, auth, cred가 들어간 옵션의 값과 자격 증명처럼 보이는 인자는 `***`로 대체됩니다. 이는 최선의 노력일 뿐이므로 명령줄로 비밀을 넘기지 마세요. 수준은 `Recorder(context=...)` 또는 `VRSI_CONTEXT`로 고릅니다: `host`(기본값), `basic`(`env` 레코드만. 호스트 가명도 파일도 없음), `off`. 로컬 파일은 `vrsi env`와 라이브 대시보드에 표시되며, 내보내기에는 포함되지 않고 보고서에도 `vrsi report --include-host`를 주지 않으면 포함되지 않습니다. 암호화된 저장소에는 컨텍스트 파일이 만들어지지 않습니다.

## 10. 루프 공정도

대시보드와 보고서의 단일 실행 보기는 공정도로 시작합니다. 루프의 단계마다 상자가 하나 있고, 그 단계의 레코드에서 읽은 개수를 보여 주며, 화살표는 단계 사이에 흐른 데이터를 나타냅니다. 이 실행의 레코드만으로 그립니다.

| 단계 | 레코드 |
|---|---|
| `propose` | `model_call`, `role` = `proposer` |
| `candidate` | `artifact` |
| `evaluate` | `eval`; `model_call`, `role` = `evaluator` / `judge` |
| `compare` | `stats` |
| `decide` | `decision` |
| `accepted` | `decision`, `verdict` = `accept` |
| `reuse` | `read` |
| `model_other` | `model_call`, `role` = `other` / — |

* 그림은 **루프에 맞춰 달라집니다**. 후보, 평가, 비교, 결정, 수락됨은 항상 그립니다. 어떤 종류의 루프든 이 레코드를 공유하기 때문입니다. 제안, 재사용 질의, 기타 모델 호출은 실행에 그런 레코드가 있거나 실행이 그 단계를 선언한 경우(`reuse` 모드의 실행은 재사용 질의를 선언합니다)에만 상자가 되고, 그렇지 않으면 그림 아래 한 줄에 이름만 나옵니다. 전용 단계가 없는 레코드 유형(현재는 `latent`)은 실행에 그런 레코드가 생기면 유형 이름의 상자가 되므로, 새 레코드 유형은 대시보드를 바꾸지 않아도 나타납니다. 배치는 존재하는 상자와 화살표로부터 계산됩니다.
* 실행에 **어댑터 선언**(`vrsi.sdk.Adapter` 또는 `Recorder.declare_adapter`가 쓰는 `adapter` 레코드)이 있으면, 빈 상자는 둘 중 어느 경우인지 알려 줍니다. 어댑터가 그 유형을 보고하지만 아무것도 보고하지 않았거나('기록 없음', 선언된 유형은 첫 레코드 전에도 상자가 생깁니다), 그 유형이 어댑터의 보고 범위 밖입니다(촘촘한 점선 상자, '어댑터 범위 밖': 루프에 그 단계가 있을 수 있지만 vRSI는 볼 수 없습니다). 그림 아래 줄에 어댑터 이름과 선언된 레코드 유형이 표시됩니다. 선언이 없으면 어느 쪽인지 알 수 없으며 상자는 '기록 없음'만 표시합니다.
* **점선 상자**는 로그에 레코드가 없는 단계입니다. 루프가 그 단계를 건너뛰었는지, 실행했지만 보고하지 않았는지는 vRSI가 알 수 없으며 그림도 어느 쪽이라고 말하지 않습니다.
* **화살표**의 숫자는 '기록된 연결 수 / 전체'입니다. 예를 들어 `20 / 21`은 아티팩트 21개 중 20개에 평가가 한 번 이상 있다는 뜻입니다. 차이는 로그가 연결하지 않은 부분입니다. 점선 화살표는 연결이 전혀 없다는 뜻입니다.
* **강조된 상자**는 이 실행의 가장 최근 레코드를 쓴 단계입니다. 멈춘 루프에서는 마지막으로 무언가를 보고한 단계입니다.
* **상자를 클릭**하면 최신 레코드가 파일, 줄 번호, 해시와 함께 열립니다(9절).
* 어느 단계도 설명하지 않는 레코드 유형(`run`, `item_index`, `env` 등)은 그림 아래에 따로 세므로, 상자와 그 줄을 합치면 이 실행의 모든 레코드가 됩니다.
* 실시간 대시보드에서 그림은 서버가 새 레코드를 알릴 때마다 다시 읽습니다(`GET /api/v1/flow?run=...`. 알림은 `GET /api/v1/events` 스트림이며 로그 크기만 전달하고 레코드 내용은 담지 않습니다). 그 아래의 표는 다시 읽지 않으며, 뒤처지면 페이지가 그 사실을 알리고 새로 고침 버튼을 보여 줍니다. 그림은 읽기 전용입니다.

## 11. 실행의 상태 기계

단일 실행 보기에서는 공정도 위에 실행을 상태 기계로 보여 줍니다(`vrsi.dashboard.machine`). 실행의 로그에서 로그 순서대로
읽은 것이며, 그 밖의 정보는 쓰지 않습니다.

* **상태**는 단계입니다. 템플릿으로 설정된 실행에서는 상태가 바로 그 템플릿 버전의 단계이며, 위치와 수치도 템플릿
  그대로입니다. 레코드는 레코드 유형과 `where`가 맞는 모든 단계에 들어갑니다. 여러 단계에 맞는 레코드(내장 템플릿에서는
  수락하는 `decision`)는 템플릿의 순서대로 그 단계들을 지나갑니다. 템플릿의 어느 단계도 담지 않는 레코드 유형은
  *템플릿에 없음*으로 표시된 자체 상자를 받습니다. 템플릿이 없는 실행이거나 이 컴퓨터가 기록된 버전을 갖고 있지 않으면,
  상태는 10절의 단계 가운데 레코드가 있는 것들이며 처음 나타난 순서로 놓입니다.
* A에서 B로 가는 **화살표**에는 횟수가 붙습니다. 이 실행의 로그에서 A의 레코드 바로 다음에 B의 레코드가 온 횟수입니다.
  로그에서 무엇이 무엇 옆에 있는지를 말합니다. A가 B를 일으켰다는 뜻은 아닙니다. 동시에 로그를 쓰는 두 기록기(트레이너와
  평가기)는 각자의 단계 사이를 오가는 이동으로 나타납니다.
* 실행이 이미 있는 상태에 레코드가 들어오면 이동이 아니라 **머무름**입니다. 상자에는 실행이 그 상태에 들어간 횟수가
  표시되고, 툴팁에는 머무름 횟수도 나옵니다. 템플릿이 한 단계에서 자기 자신으로 가는 화살표를 그리면 머무름은 그
  화살표에서 셉니다.
* 템플릿이 있으면 모든 화살표는 **템플릿이 그것을 그리는지**를 알려 줍니다. 템플릿에는 있지만 로그에 한 번도 나타나지
  않은 화살표는 파선이며 `0`이 붙습니다. 실제로 일어났지만 템플릿이 그리지 않은 이동은 일점쇄선과 *템플릿에 없음*이라는
  문구로 그려집니다. 둘 다 로그와 템플릿에 관한 사실입니다. vRSI는 어느 쪽도 옳다거나 틀렸다고 하지 않습니다.
* **강조된 상자**(*현재*)는 최신 레코드의 상태입니다. 실시간 대시보드에서는 새 레코드가 도착하면 옮겨 갑니다.
* **상자나 화살표를 클릭**하면 최신 레코드들이 파일, 줄 번호, 해시와 함께 나옵니다(9절). 화살표의 경우 B에 도착한
  레코드들입니다.
* **되돌아보기.** 슬라이더와 두 개의 단계 버튼은 실행의 처음 *n*개 레코드 시점의 상태 기계를 보여 줍니다
  (`GET /api/v1/flow?run=...&upto=n`). *로그 따라가기*를 누르면 실시간 보기로 돌아갑니다. 단계는 레코드이지 라운드가
  아닙니다. 데이터 형식에는 레코드가 루프의 어느 라운드에 속하는지 말하는 필드가 없습니다(`artifact`는 `gen`을,
  `decision`은 `family`를 가질 수 있지만 다른 레코드에는 둘 다 없습니다). 그래서 vRSI는 로그를 라운드로 자르지 않습니다.
  오프라인 보고서는 한 시점만 담고 있으며 슬라이더가 없습니다. 10절의 공정도는 항상 실행 전체를 보여 줍니다.
* 실행 자체를 설명하는 레코드(`run`, `env`, `template` 등)는 템플릿의 단계가 담지 않는 한 어느 상태에도 들어가지
  않습니다.
* **색.** 두 종류의 표시를 구분합니다. *기록된 사실*은 있는 그대로 색을 입힙니다. 상태 안 결정들의 판정, `outcome`이
  `ok`가 아닌 레코드(`error`는 빨강, 나머지는 주황), 템플릿에 없는 이동과 레코드 유형(주황), 로그 검증 실패(빨강,
  다이어그램 아래), 최신 레코드 이후 지난 시간(일반 글자이며 임계값을 적용하지 않습니다). *템플릿 작성자의 규칙*은 각
  규칙이 읽은 수치와 함께 다이어그램 아래에 나열됩니다. 성립하는 규칙은 자기 수준의 색으로 된 막대와 깃발을 단계에
  붙이거나 화살표에 색을 입힙니다. vRSI 자체의 규칙은 없으며, 규칙이 루프에 작용하는 일은 절대 없습니다
  ([templates.md](templates.md) 4.1절).

## 12. 같은 항목을 여러 평가에 걸쳐 보기

자기 개선 루프는 항목별로 읽습니다. 같은 질문이 처음에는 틀리고 나중에는 맞거나, 그 반대입니다. `eval` 레코드는 항목마다
결과 하나를 담으므로 각 항목의 경과는 로그 안에 있습니다. "같은 항목을 여러 평가에 걸쳐 보기" 카드와 `vrsi items`
명령이 이 결과들을 나란히 놓습니다.

```
vrsi items STORE --metric acc                      # split dev, the latest 40 evaluations, 200 items
vrsi items STORE --metric acc --lineage sha256:... # only this candidate and its ancestors
vrsi items STORE --metric acc --path wrong_right   # only the items that were wrong first and right last
vrsi items STORE --metric acc --item q017 --evals 0 --limit 0 --json
```

* **열**은 선택한 실행, 분할, 메트릭의 `eval` 레코드이며 로그 순서대로 놓입니다. 각 열에는 레코드 id가 있습니다.
  페이지에서 열 번호를 누르면 파일, 줄 번호, 해시가 있는 로그 줄(9절)과, 저장된 항목별 결과로 다시 계산한 평균이
  열립니다.
* **행**은 항목입니다. 그 평가들이 가리키는 모든 항목 인덱스에 걸쳐 항목 id로 맞추고, 처음 나타난 순서로 놓습니다. 칸은
  그 평가가 그 항목에 대해 기록한 것입니다. 이진 결과면 정답 또는 오답, 횟수면 성공 수, 그 밖에는 점수입니다. 평가에 그
  항목의 결과가 없으면(인덱스에 없거나 `mask`로 제외됨) 비어 있습니다.
* **그룹**은 표시된 모든 평가가 이진일 때만 있습니다. 그룹은 항목의 처음과 마지막 기록 결과, 그리고 그 사이의 결과가
  다른지를 나타냅니다: `wrong_right`, `right_wrong`, `right_back`, `wrong_back`, `right`, `wrong`, `none`. 이것은 행에
  대한 설명이지 판단이 아니며, 표시된 평가만 대상으로 하고 잘려 나간 이전 평가는 포함하지 않습니다.
* **이웃한 두 평가 사이**에 대해, 명령과 열의 툴팁은 양쪽 모두에 결과가 있는 항목 수와 그 가운데 올라가거나 내려간 항목
  수를 알려 줍니다(수치로. 낮을수록 좋은 메트릭에서는 내려가는 것이 개선입니다).
* **시도와 힌트.** 루프는 어떤 평가가 같은 항목들에 대한 나중 시도라는 것, 어느 시도를 뒤따르는지, 그 사이에 시스템에
  무엇을 보여 주었는지를 기록할 수 있습니다(`eval.attempt`, `after`, `feedback`. [data-format.md](data-format.md) 6.2절,
  `Recorder.eval(..., attempt=2, after=first_id, feedback="hint", hints={item: text})`). 그런 열에는 ↻ 표시가 붙고,
  뒤따르는 대상 시도와 비교해 올라가거나 내려간 항목 수를 알려 줍니다. 시도 전에 무언가를 본 항목은 칸 위에 막대가
  있고(명령에서는 `*`), 본 것의 해시가 함께 나옵니다. 본문 자체는 절대 저장되지 않습니다. 그래서 "오답, 힌트 제시,
  정답"을 한 행에서 읽을 수 있고, 그 각 부분에서 해당 로그 줄을 열 수 있습니다.
* 기록기가 시도를 기록하지 않는 경우, 열은 **바로 앞 열과 같은 후보**를 평가할 때만 표시됩니다. 그때 보기는 "힌트 뒤에
  고쳐졌다"와 "다시 평가했다"를 구별할 수 없습니다. 형식에는 라운드 번호가 없습니다. 보기는 기록된 것만 보여 줍니다.
* **평가기가 다른 경우.** 두 평가를 비교할 때마다 `evaluator` 필드가 다른지(`evaluator_differs`, 두 값 포함)를 함께 표시합니다. 다르면 vRSI는 경고를 보여 줍니다. 페이지에서는 항목 표, 첫 산출물과 최신 산출물 표, 결정 표 위에 표시하고 열 번호나 변화 값에 ⚠를 붙입니다. `vrsi items`에서는 열 아래 한 줄로, `vrsi compare`와 `vrsi evidence`에서는 표준 오류 출력으로 내보내므로 표준 출력은 하나의 JSON 문서로 유지됩니다. 경고는 표시용일 뿐이며 수치, 기록된 결정, `stats` 레코드, 증거 수준은 경고가 없을 때와 같고, vRSI는 비교를 거부하지 않습니다. 두 평가기 ID가 같은 채점자를 뜻하는지는 읽는 사람이 판단하며, vRSI는 문자열만 비교합니다.
* 페이지와 오프라인 보고서는 최신 평가 40개와 처음 항목 200개를 담습니다. 명령은 전부 읽습니다. 항목 id는 로그에 있는
  그대로 나타납니다(기본값은 가명). 이 보기는 중앙 노드로 보내는 메트릭에도, `vrsi metrics`에도 포함되지 않습니다.
