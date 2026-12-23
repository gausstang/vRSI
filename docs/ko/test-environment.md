# 테스트 환경 요구 사항

[English](../test-environment.md) · [简体中文](../zh-CN/test-environment.md) · [日本語](../ja/test-environment.md) · **한국어** · [Español](../es/test-environment.md) · [Deutsch](../de/test-environment.md) · [Français](../fr/test-environment.md)

vRSI의 코어는 의존성 없는 순수 Python이므로 테스트 환경이 작습니다. 어떤 테스트에도 **GPU, 모델, API 키, 네트워크 접근이
필요하지 않습니다**. 데모와 테스트는 모의 데이터를 사용합니다.

## 1. 기여자를 위한 최소 구성

| 구성 요소 | 요구 사항 |
|---|---|
| Python | 3.8 – 3.14 중 아무거나(3.12 권장) |
| pip 패키지 | `pip install -e ".[dev]"` → pytest, pytest-cov, ruff, mypy(+ 스키마 테스트용으로 선택적인 `jsonschema`, `tests/adapters/test_gepa_live.py`의 실제 GEPA 탐색용으로 선택적인 `gepa`; Python 3.10 이상 필요) |
| Node.js | npm 패키지 테스트(`cd npm && npm test`)에 18, 20 또는 22. npm 의존성 없음 |
| 디스크 / RAM | 디스크 200 MB 미만, RAM 512 MB 미만 |
| 시간 | Python 스위트는 약 1분, npm 스위트는 몇 초 |
| OS | Linux, macOS 또는 Windows |

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check src tests scripts
mypy src
(cd npm && npm test)
```

## 2. 전체 릴리스 매트릭스

릴리스는 아래의 모든 칸에서 테스트됩니다. CI(`.github/workflows/ci.yml`)가 GitHub 호스팅 부분을 실행하고, 나머지는
`scripts/test-matrix.sh`로 직접 실행합니다(인터프리터를 받는 데 `uv`를 사용).

### Python 버전 × extra

| Python | 코어 | `[crypto]` | `[parquet]` | 0.1.0의 상태 |
|---|---|---|---|---|
| 3.8 | ✔ | ✔ | –(pyarrow wheel은 예전 버전에서 끝남. 필수 아님) | 통과 |
| 3.9 | ✔ | ✔ | 선택 | 통과(코어, crypto) |
| 3.10 | ✔ | ✔ | ✔ | 통과(코어, crypto) |
| 3.11 | ✔ | ✔ | ✔ | 통과(코어, crypto) |
| 3.12 | ✔ | ✔ | ✔ | 통과(코어, crypto) |
| 3.13 | ✔ | ✔ | ✔ | 통과(코어, crypto) |
| 3.14 | ✔ | ✔ | ✔ | 통과(코어, crypto) |
| 3.15(사전 릴리스) | ✔ | 실패 허용 | 실패 허용 | 코어 통과. `cryptography` 바인딩이 아직 동작하지 않아 crypto 테스트는 건너뜀 |
| PyPy 3.10 / 3.11 | ✔ | ✔ | – | **아직 테스트하지 않음** |

Parquet 테스트(`tests/exporters/test_export.py::test_parquet*`)는 `pyarrow`가 없으면 자동으로 건너뜁니다. 릴리스마다 적어도 하나의
Python ≥ 3.11에서 실행하세요.

### 운영 체제 × CPU

| 플랫폼 | 러너 / 기기 | 실행할 것 |
|---|---|---|
| Linux x86-64(glibc) | `ubuntu-latest` | 전체 매트릭스 |
| Linux ARM64 | `ubuntu-24.04-arm` | 3.8, 3.12, 3.14(crypto 포함) |
| macOS ARM64 | `macos-latest` | 3.10, 3.14 |
| Windows x86-64 | `windows-latest` | 3.8, 3.12, 3.14(`msvcrt` 잠금을 시험. POSIX 권한 없음) |
| Linux musl | `python:3.12-alpine` 컨테이너 | 코어 + crypto |
| 엣지(수동, 릴리스 전) | NVIDIA Jetson AGX Thor(JetPack 7) 또는 GB10/DGX Spark. RK3588 보드 1대(Debian 12) | `pytest -q`, `vrsi demo`, `vrsi verify`, `ssh -L`로 접속하는 `vrsi serve` |

### Node.js

| Node | 내용 |
|---|---|
| 18, 20, 22 | Linux에서 `npm test`(적합성 스위트, JCS 벡터, 검증기). 22는 Windows에서도 |

## 3. 스위트가 다루는 범위

* **단위 테스트와 속성 테스트**(`tests/`): 정규 JSON(RFC 8785 벡터), UUIDv7 단조성, 비트셋, 병합 가능한
  통계, 정확 검정, e-과정, 저장소 쓰기 / 잘린 꼬리 복구 / 로테이션 / 잠금, 암호화(두 AEAD, 두 KDF,
  파기), 스키마, 레코더 API, 증거 수준 E0–E4, 재사용 누출 규칙과 실패 시 열림 동작, 내보내기와 DDL,
  GDPR 도구, 대시보드(로그인, Host 검사, CSP, 잠금), CLI 종료 코드, 제로 트러스트 정책.
* **적합성 스위트**(`conformance/`): 결정적인 유효 저장소 하나와, 기대 판정이 붙은 변조된 저장소 여섯 개, 그리고
  정규화와 비트셋 벡터. Python 구현과 JavaScript 구현이 모두 동일한 결과를 내야 합니다.
  `python scripts/make_conformance.py`로 다시 생성하며, diff는 비어 있어야 합니다.
* **설치된 패키지 모드**: `VRSI_TEST_INSTALLED=1 pytest`는 `src/`가 아니라 빌드된 wheel을 대상으로 테스트를 실행합니다
  (`scripts/test-matrix.sh`가 사용). 패키징 실수를 잡아냅니다.

## 4. 빌드와 패키징 점검(릴리스 전)

```bash
python -m build                       # sdist + wheel
python -m twine check dist/*
python -m pip install dist/vrsi-*.whl && vrsi doctor
(cd npm && npm pack --dry-run)        # check the file list: no tests, no keys, no stores
```

## 5. 연구 실험용 하드웨어(테스트용 아님)

테스트 스위트는 이 중 어느 것도 필요로 하지 않습니다. vRSI 위에서 하는 연구 실험을 위해 프로젝트는 GB10 기기 1대
(통합 메모리 128 GB)와 RTX 5070 Ti 16 GB가 달린 데스크톱 1대를 사용합니다. 라이브러리 사용자는 둘 다 필요 없습니다.
vRSI는 CPU만 있는 노트북이나 ARM 보드에서 동작합니다.
