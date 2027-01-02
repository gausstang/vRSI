# 릴리스(메인테이너용)

[English](../releasing.md) · [简体中文](../zh-CN/releasing.md) · [日本語](../ja/releasing.md) · **한국어** · [Español](../es/releasing.md) · [Deutsch](../de/releasing.md) · [Français](../fr/releasing.md)

> **자동으로 게시되는 것은 없습니다.** PyPI나 npm에 게시하면 코드가 공개되며 되돌릴 수 없습니다(PyPI 버전 번호는
> 다시는 재사용할 수 없습니다). 모든 릴리스에는 메인테이너의 명시적인 결정이 필요합니다.

## 체크리스트

1. `main`에서 모든 CI 작업이 통과. [test-environment.md](test-environment.md)의 엣지 기기 수동 점검 완료.
2. `scripts/test-matrix.sh`가 로컬에서 통과. `python scripts/make_conformance.py && git diff --exit-code conformance/`.
3. `src/vrsi/_version.py`, `npm/package.json` **그리고** `packages/vrsi-center`(`_version.py`와 그 `pyproject.toml`의
   `vrsi==` 줄)의 버전을 올립니다. 모두 일치해야 합니다(npm은 사전 릴리스를 자기 방식으로 씁니다. Python의 `0.1.0a1`은
   `npm/package.json`에서 `0.1.0-alpha.1`입니다. 테스트와 Release 워크플로가 이를 확인합니다).
   `CHANGELOG.md`의 "Unreleased"를 날짜와 함께 새 버전으로 옮깁니다. 일본어, 한국어, 스페인어, 독일어, 프랑스어 문서를
   영어 페이지에 맞춰 최신으로 만듭니다(릴리스 사이에는 영어와 중국어 간체만 최신으로 유지합니다.
   [engineering.md](engineering.md) 참조). 코드 블록은 모든 언어에서 동일하게 둡니다. 제품 카드([spec-card.md](spec-card.md))에
   새 버전과 날짜를 적고 수치를 다시 측정합니다(`python tools/audit/footprint.py`). `src/vrsi/skill/navigator.md`에서 버전을 적은 두 곳에도 새 버전을 적습니다(테스트가 둘 다 확인합니다).
4. 빌드하고 점검합니다:
   ```bash
   python -m build && python -m build --outdir dist packages/vrsi-center && python -m twine check dist/*
   (cd npm && npm pack --dry-run)
   ```
5. 태그: `git tag -s v0.1.0a1 -m "vRSI 0.1.0a1" && git push origin v0.1.0a1`.
6. **Release** 워크플로를 태그를 지정해 수동으로 실행합니다(Actions → Release → Run workflow). sdist, wheel, npm
   tarball을 빌드하고, SBOM과 체크섬을 만들고, 워크플로 산출물로 업로드합니다. 게시 작업은 `publish` 입력이 `true`이고
   **동시에** 메인테이너가 보호된 `pypi` / `npm` 환경을 승인할 때만 실행됩니다.

## 한 번만 하는 설정(메인테이너가 게시를 결정했을 때)

* **PyPI**: `gausstang/vRSI`, 워크플로 `release.yml`, 환경 `pypi`에 대한
  [Trusted Publisher](https://docs.pypi.org/trusted-publishers/)와 함께 프로젝트를 만듭니다. API 토큰은 GitHub에 저장되지 않습니다.
* **npm**: 패키지 `@vrsi/vrsi`에 대해 같은 저장소와 워크플로로 npm trusted publishing을 설정하거나, `npm` 환경의
  `NPM_TOKEN` 시크릿으로 자동화 토큰을 추가합니다. 게시에는 `--provenance`를 사용합니다.
* 저장소 설정에서 "Required reviewers"를 메인테이너로 지정한 환경 `pypi`와 `npm`을 만듭니다.
* 먼저 TestPyPI에서 시험합니다(`repository-url: https://test.pypi.org/legacy/`).

npm provenance와 PyPI attestation은 게시 시점에 소스 저장소가 공개 상태일 것을 요구합니다. 첫 릴리스 전에 저장소의
공개 범위를 결정하세요.

## 변경 감사, 목록, 서명

고객은 서명된 목록에 비추어 패키지를 확인합니다 ([verify-package.md](verify-package.md)).

* 빌드 전: `python tools/change_audit/change_audit.py check --release` 가 통과해야 합니다 ([engineering.md](engineering.md)).
* 빌드 후: `python tools/release/make_release.py manifest dist` 가 `dist/vrsi-<version>.manifest.json` 을 씁니다. Release 워크플로도 같은 일을 합니다.
* 관리자 자신의 컴퓨터에서: `python tools/release/make_release.py sign dist/vrsi-<version>.manifest.json vrsi-release.key` 가 `.sig` 파일을 씁니다. 목록에 변경 감사 문제가 있으면 거부합니다. 목록과 `.sig` 파일을 패키지와 함께 전달합니다.
* 한 번만: `python tools/release/make_release.py keygen vrsi-release.key vrsi-release.pub` 가 릴리스 키를 만듭니다 (`vrsi[crypto]` 필요). `vrsi-release.key` 와 그 암호문구는 오프라인에 백업과 함께 보관하고, 저장소나 CI 에는 절대 두지 않습니다. `vrsi-release.pub` 과 그 지문을 두 곳 이상에 공개합니다. 키를 잃어버리거나 유출하면 새 키를 만들고 모든 고객에게 알려야 합니다.
