# 엔지니어링 안내서

[English](../engineering.md) · [简体中文](../zh-CN/engineering.md) · [日本語](../ja/engineering.md) · **한국어** · [Español](../es/engineering.md) · [Deutsch](../de/engineering.md) · [Français](../fr/engineering.md)

vRSI 는 위에서 아래로 내려가는 방식으로 개발합니다. 아래의 각 단계는 그 위 단계 때문에 존재하고, 위 단계에 비추어 검사합니다. 위의 어느 단계가 요구하는지 말할 수 없는 변경은 하지 않습니다.

## 1. 단계

| # | 단계 | 무엇을 정하는가 | 어디에 적는가 | 누가 결정하는가 |
|---|---|---|---|---|
| 1 | 사명 | 안전한 RSI 모니터링과 범용 RSI 데이터 흐름 커뮤니티. vRSI 는 사실대로 기록하고 보여 주며, 판정하지 않고 루프에 참여하지 않는다 | [README](../../README.ko.md) | 프로젝트 책임자 |
| 2 | 요구사항 | 언제나 성립해야 하는 것 (2절) | 이 파일 | 프로젝트 책임자 |
| 3 | 아키텍처 | 패키지와 서로 가져올 수 있는 범위, 데이터 형식 | [CONTRIBUTING](../../CONTRIBUTING.md), [data-format.md](data-format.md) | 관리자. 형식은 책임자 |
| 4 | 변경 | 이유, 대상 파일, 사용자에게 보이는 효과 | `audit/changes/` 의 변경 기록, `CHANGELOG.md` | 작성자 |
| 5 | 코드와 테스트 | 구현과 그것이 동작한다는 증명 | `src/`, `tests/` | 작성자 |
| 6 | 검증 | 품질 관문 (4절) | 변경 기록 안의 결과 | 도구 |
| 7 | 검토 | 두 번째 사람이 변경을 받아들인다 | 변경 기록 안의 검토 | 검토자 |
| 8 | 릴리스 | 어떤 패키지 파일이 릴리스인가 | 서명된 목록 ([releasing.md](releasing.md)) | 프로젝트 책임자 |
| 9 | 고객 | 받은 패키지가 릴리스된 패키지이다 | [verify-package.md](verify-package.md) | 고객 |

## 2. 요구사항

| 번호 | 요구사항 | 검사하는 것 |
|---|---|---|
| R1 | 규정 준수 우선 (GDPR): 기본적으로 원본 내용을 기록하지 않는다. 개인 데이터는 로컬에 남고 지울 수 있다 | `tests/dashboard/test_gdpr_dashboard_cli.py`, `docs/gdpr.md` |
| R2 | 사실 그대로이며 변조가 드러나는 기록: 로그의 모든 변경이 탐지된다 | `tests/core/test_store.py`, `tests/core/test_conformance.py` |
| R3 | 텔레메트리 없음. 네트워크는 사용자가 시작할 때만 쓰고, TLS 1.3 과 고정된 인증서를 쓴다 | `tests/test_layout.py`, `packages/vrsi-center/tests/test_center.py` |
| R4 | 두 대시보드 모두 로그인이 필요하다. 비밀번호는 솔트를 넣은 scrypt 해시로 저장한다 | `tests/security/test_accounts.py` |
| R5 | 코어는 서드파티 의존성이 없고 ARM 을 포함해 Python 3.8 이상에서 동작한다 | `pyproject.toml`, `scripts/test-matrix.sh` |
| R6 | 데이터 형식은 엄격하고 버전이 있다: 알 수 없는 타입은 거부한다 | `tests/core/test_schema.py`, `docs/data-format.md` |
| R7 | 표시되는 모든 숫자는 원본 기록까지 추적할 수 있다 | `tests/core/test_trace.py` |
| R8 | 소스는 책임별로 배치한다. 패키지는 규칙이 허용하는 것만 가져온다 | `tests/test_layout.py` |
| R9 | 화면, 명령줄, 문서는 일곱 개 언어로 제공한다 | `tests/test_i18n.py` |
| R10 | 죽은 코드, 무효한 코드, 설명할 수 없는 코드가 없다 | `pyproject.toml` (lint 규칙), 3절의 검토 항목 |
| R11 | 모든 변경을 기록하고 검사하고 검토한다 | `tools/change_audit/change_audit.py`, `tests/tools/test_change_audit.py` |
| R12 | 고객은 패키지가 완전하고 변경되지 않았으며 관리자가 만든 것인지 확인할 수 있다 | `tools/verify/vrsi_verify.py`, `tests/tools/test_verify_package.py` |
| R13 | 프로젝트 책임자의 결정 없이는 아무것도 공개하지 않는다 | `docs/releasing.md`, `.github/workflows/release.yml` |
| R14 | 모든 변경은 제품 사양 카드와 릴리스 노트를 갱신한다. 갱신하지 않으면 변경 기록에 그 이유를 적는다 | `tools/change_audit/change_audit.py`, `docs/spec-card.md` |
| R15 | 하나의 출력 규칙: 명령은 결과를 표준 출력에, 오류를 표준 오류에 출력한다. 그 밖의 모든 출력은 `logging.getLogger(__name__)`를 거치며 형식은 하나다(`docs/debugging.md`, "로그") | ruff 규칙 `T20`, `TID251`, `LOG`, `G`(`pyproject.toml`), `tests/test_logging.py` |

새 요구사항에는 다음 번호와 검사 수단을 붙입니다. 검사가 아직 약한 요구사항은 7절에 적습니다.

## 3. 변경의 일생

1. **이유.** 위의 요구사항, 발견 사항 (예: 감사 보고서의 번호), 또는 프로젝트 책임자의 결정. 변경 기록에 적습니다.
2. **논리적으로 하나의 변경.** 검토자가 전부 읽을 수 있는 크기로 합니다.
3. **변경과 함께 테스트.** 수정에는 그 수정이 없으면 실패하는 테스트를 붙입니다.
4. **문서**: 사용자에게 보이는 변경은 일곱 개 언어의 문서와 `CHANGELOG.md` 를 고칩니다.
5. **기록.** `python tools/change_audit/change_audit.py record --id 20261208-short-name --title ... --reason ... --author ...`
   가 품질 관문을 실행하고 기록을 씁니다. 관문이 하나라도 실패하면 아무것도 기록하지 않습니다.
6. **검토**: 작성자가 아닌 사람이 고위험으로 표시된 파일부터 읽고, 그다음
   `python tools/change_audit/change_audit.py review ID --reviewer NAME --notes ...` 를 실행합니다.
7. `change_audit.py check` 가 통과할 때만 **인계**하고, `check --release` 가 통과할 때만 **릴리스**합니다.

검토자가 확인하는 것:

* 이유가 타당하고, 변경이 이유가 요구하는 범위를 넘지 않는다
* 추가된 모든 줄이 어떤 경우에는 실행되고, 그 목적을 코드나 주석에서 알 수 있다
* 새 의존성이 없고, 새 네트워크 사용이 없고, 기록에 원본 내용이 없고, 로그에 개인 데이터가 없다
* 오류는 발생한 곳에서 처리하고, 무엇을 해야 하는지 메시지로 알려 준다
* 테스트가 동작을 검사한다 (코드가 틀리면 실패한다)
* 문서가 코드가 하는 일과 같다

## 4. 품질 관문

| 관문 | 명령 | 실행 시점 |
|---|---|---|
| 아래 네 가지, 그다음 변경 감사 | `python tools/change_audit/change_audit.py gates` | 풀 리퀘스트 전 (기록과 CI와 같은 확인) |
| 테스트, 분기 커버리지 하한 포함 (`pyproject.toml`의 `fail_under`) | `python -m pytest -q --cov` | 기록할 때마다; CI는 지원하는 모든 Python과 시스템에서 (커버리지는 한 작업에서) |
| lint (보안 규칙 포함) | `ruff check src tests scripts tools examples packages` | 기록할 때마다. CI |
| 타입 | `mypy` | 기록할 때마다. CI |
| 보안 검사 | `bandit -q -r src/vrsi packages/vrsi-center/src -ll` | 기록할 때마다. CI (CI 는 `pip-audit` 도 실행) |
| 배치 | `tests/test_layout.py` | 테스트와 함께 |
| 형식 적합성 | `python scripts/make_conformance.py` 실행 후 `conformance/` 에 차이가 없음 | CI. 저장소나 정규형을 바꿀 때는 직접 |
| Python 3.8 ~ 3.15 | `scripts/test-matrix.sh` | 릴리스 전 |
| 견고성과 성능 | `tools/audit/` 의 스크립트 | 릴리스 전 |
| 변경 감사 | `python tools/change_audit/change_audit.py check` | CI. `tools/hooks/pre-push`. 릴리스 전에는 `--release` |

## 5. 변경 감사

```
audit/baseline.json     감사를 거친 시작 상태: 모든 파일의 SHA-256
audit/changes/ID.json   변경마다 기록 하나
```

기록의 내용: 번호, 제목, 이유, 종류, 작성자, 시각, 작업한 커밋, 변경된 각 파일의 변경 전후 SHA-256, 고위험으로 표시된 파일 (보안, 코어, 센터 노드, 형식, 릴리스 및 감사 도구, CI), 각 품질 관문의 결과, 검토 (검토자, 시각, 메모, 검토 당시 기록의 해시).

`check` 가 증명하는 것:

* 모든 파일이 기준선과 기록들이 이끄는 상태와 정확히 같다. 즉 기록 밖에서 변경, 추가, 삭제된 파일이 없다
* 기록들이 빈틈 없이 이어진다
* 검토된 기록이 그 뒤에 수정되지 않았다
* `--release` 를 붙이면: 모든 기록을 작성자가 아닌 사람이 승인했다

`check` 는 검토자가 꼼꼼히 읽었는지, 이름을 누가 입력했는지는 증명하지 않습니다. 신원은 릴리스 서명에서 나옵니다 ([verify-package.md](verify-package.md)). git 이나 호스팅 서비스 없이 동작합니다. git 을 쓸 때는 한 번 `git config core.hooksPath tools/hooks` 로 훅을 켭니다.

기록에는 작성자와 검토자의 이름이 들어갑니다. 이것은 개인 데이터이며, 프로젝트가 자신의 변경을 설명하기 위해 보관합니다. 기여자는 별칭을 쓸 수 있습니다.

## 6. 릴리스

절차와 릴리스 키: [releasing.md](releasing.md). 고객이 결과물로 하는 일: [verify-package.md](verify-package.md).

## 7. 알려진 부족한 점 (2026-12-29)

* 릴리스 키는 하나입니다 (2026-12-10부터, 지문은 [verify-package.md](verify-package.md)). 0.1.0a1 이후 모든 릴리스가
  이 키로 서명되었습니다. 키는 프로젝트 책임자의 기기에 있으며, 두 번째 서명자도 키를 교체하는 절차도 없습니다.
* 변경 기록의 이름은 입력한 것이며 서명되지 않았습니다.
* `pip-audit` (의존성의 알려진 권고) 은 네트워크가 필요해서 CI 에서만 실행합니다.
* 두 함수가 나머지보다 훨씬 복잡합니다 (`_semantic`, `verify_store`). 거기서는 R10 을 검토하기 어렵습니다.
* 릴리스와 릴리스 사이에는 일본어, 한국어, 스페인어, 독일어, 프랑스어 문서가 영어와 중국어 페이지보다 뒤처질 수 있습니다 (프로젝트 책임자의 결정, 2026-12-08). 번역의 내용을 비교하는 검사는 없습니다. 최신으로 맞추는 일은 릴리스 체크리스트의 한 단계입니다.
* 호스팅된 CI 는 2026-12-10 부터 공개 저장소에 푸시할 때마다 실행됩니다. 그 전에는 품질 관문이 변경을 기록할 때만 실행되었습니다.
* GitHub Actions는 커밋에 고정되어 있습니다 (버전은 옆의 주석에 있음). 업데이트는 Dependabot이 제안합니다.
  `tools/audit/`의 견고성·성능 스크립트는 CI가 아니라 릴리스 전에 손으로 실행합니다.
