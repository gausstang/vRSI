# vRSI 설치

[English](../installation.md) · [简体中文](../zh-CN/installation.md) · [日本語](../ja/installation.md) · **한국어** · [Español](../es/installation.md) · [Deutsch](../de/installation.md) · [Français](../fr/installation.md)

vRSI에는 **필수 의존성이 없습니다**. 코어는 Python 표준 라이브러리만으로 동작하므로, 노트북, CI 러너, 망 분리 서버,
ARM 엣지 보드에서 모두 같은 방법으로 설치합니다.

## 1. 요구 사항

| | 최소 | 비고 |
|---|---|---|
| Python | **3.8** | 3.8부터 3.14까지 테스트함. 3.15(사전 릴리스)는 코어를 테스트함. 아래 "왜 3.8인가"를 참고. |
| `sqlite3` 모듈 | 선택 | `vrsi export --format sqlite`에만 필요. 일부 최소 구성 Python 빌드에는 빠져 있습니다. |
| OS | Linux, macOS, Windows | 파일 잠금은 `fcntl`(POSIX) 또는 `msvcrt`(Windows)를 사용합니다. |
| CPU | 무엇이든 | 순수 Python이며 컴파일된 코드가 없습니다. x86-64와 ARM64(aarch64)에서 테스트했습니다. 32비트 ARM, RISC-V, PyPy는 **테스트하지 않았습니다**([제품 카드](spec-card.md) 참조). |
| Node.js | 18 | 선택적인 npm 패키지에만 필요. |

선택적 추가 기능:

| extra | 설치되는 것 | 얻는 기능 | 플랫폼 참고 |
|---|---|---|---|
| `vrsi[crypto]` | `cryptography>=49` (Python 3.8에서는 `>=47`) | 저장 시 암호화(AES-256-GCM / ChaCha20-Poly1305, Argon2id 또는 scrypt) | Linux(glibc와 musl), macOS, Windows의 x86-64와 aarch64용 wheel 제공 |
| `vrsi[parquet]` | `pyarrow>=14.0.1` | Spark/Hive/Trino용 Hive 파티션 Parquet 내보내기 | 최신 pyarrow는 Python ≥ 3.10 필요(pyarrow 26은 ≥ 3.11). aarch64 wheel 있음 |
| `vrsi[yaml]` | `pyyaml>=6.0.1` | PenguinHarness `scoreboard.yaml` 읽기(`vrsi import-penguin`) | wheel이 없는 곳에서는 순수 Python 대체 구현 사용 |
| `vrsi[all]` | 셋 모두 | | |

중앙 노드와, 하위 노드가 메트릭을 보내는 명령은 별도의 패키지 `vrsi-center`입니다
(`python -m pip install vrsi-center`, [중앙 노드](center.md)). 이 패키지가 없으면 `vrsi`에는 다른 컴퓨터에 연결하는 코드가 없습니다.

### 왜 "모든 Python 3"이 아니라 3.8인가

Python 3.0부터 3.7까지는 지원이 종료되었고(3.7은 2023년 6월), 현재의 `pip`, `setuptools`, `hatchling`, PyPI 업로드 도구는
그 위에서 더 이상 동작하지 않으며, GitHub 호스팅 CI도 더 이상 제공하지 않습니다. 3.0 지원을 주장하는 패키지는 그곳에서
빌드할 수도, 최신 pip로 설치할 수도, 테스트할 수도 없으므로 그 주장은 거짓이 됩니다. 3.8은 설치부터 테스트까지 전 과정을
확인할 수 있는 가장 오래된 버전이며, 이를 유지하기 위해 코드는 더 새로운 문법 기능을 모두 피합니다.
`requires-python = ">=3.8"` 덕분에, 더 오래된 인터프리터의 pip는 임포트 시점에 실패하는 대신 깔끔하게 거부합니다.

## 2. PyPI에서(릴리스 이후)

> vRSI는 알파 버전으로 PyPI와 npm에 게시되어 있습니다. pip는 요청할 때만 사전 릴리스를 설치합니다.
> 아래 명령에 `--pre`를 붙이거나 버전을 지정하세요(`vrsi==0.1.0a6`).

```bash
python -m pip install vrsi              # core
python -m pip install "vrsi[crypto]"    # + encryption
python -m pip install "vrsi[parquet]"   # + Parquet
python -m pip install "vrsi[yaml]"      # + reading YAML files
vrsi doctor                             # check the environment
```

CLI를 격리해서 설치:

```bash
pipx install vrsi
uv tool install vrsi
```

uv 또는 Poetry로 관리하는 프로젝트에서는: `uv add vrsi` / `poetry add vrsi`.
Conda: 아직 conda-forge 패키지가 없습니다. conda 환경 안에서는 `python -m pip install vrsi`를 사용하세요(컴파일된 코드가
없으므로 안전합니다).

## 3. Git 저장소에서

저장소는 공개되어 있으므로 GitHub 계정이나 자격 증명이 필요하지 않습니다.

```bash
python -m pip install "git+https://github.com/gausstang/vRSI.git"
python -m pip install "vrsi[crypto] @ git+https://github.com/gausstang/vRSI.git@main"
```

개발용 편집 가능 설치:

```bash
git clone git@github.com:gausstang/vRSI.git && cd vRSI
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m pytest
```

## 4. 오프라인 / 망 분리 설치

연결된 기기에서 한 번 빌드하고, 파일을 복사한 다음, 인덱스 없이 설치합니다.

```bash
# connected machine
python -m pip install build
python -m build                      # -> dist/vrsi-0.1.0a6-py3-none-any.whl and dist/vrsi-0.1.0a6.tar.gz
# optional extras for the TARGET platform, e.g. an aarch64 board with Python 3.12:
python -m pip download "cryptography>=49" -d wheelhouse \
    --only-binary=:all: --platform manylinux_2_28_aarch64 --python-version 3.12
# target machine
python -m pip install --no-index --find-links ./dist --find-links ./wheelhouse "vrsi[crypto]"
```

코어 wheel은 `py3-none-any`입니다. 모든 OS, CPU, Python ≥ 3.8에 파일 하나면 됩니다.

## 5. ARM 엣지 기기

코어는 Python 외에 아무것도 필요로 하지 않으며 컴파일된 코드도 없습니다. ARM64 Linux는 호스팅된 테스트 실행으로 확인하지만, 아래 표의 보드 자체는 테스트하지 **않았습니다**([제품 카드](spec-card.md) 참조). 대상 보드에 대한 참고:

| 기기 | 일반적인 OS | Python | 비고 |
|---|---|---|---|
| NVIDIA Jetson AGX Thor | JetPack 7(Ubuntu 24.04, aarch64) | 3.12 | 코어, crypto, parquet wheel 모두 사용 가능 |
| NVIDIA Jetson Orin | JetPack 6(Ubuntu 22.04) | 3.10 | 위와 같음 |
| NVIDIA DGX Spark / GB10 | DGX OS(Ubuntu 24.04, aarch64) | 3.12 | 위와 같음 |
| Rockchip RK3588 보드 | 벤더 제공 Debian 12 / Ubuntu 22.04, aarch64 | 3.11 / 3.10 | 위와 같음. 32비트 유저랜드에서는 코어만 사용 |
| Raspberry Pi 4/5 | Raspberry Pi OS 64비트(Debian 12) | 3.11 | 위와 같음 |
| Alpine / musl 이미지 | | | `cryptography`와 `pyarrow`는 musllinux wheel을 제공 |

엣지 사용을 위한 권장 사항:

* 저장소는 네트워크 공유가 아니라 로컬 플래시에 쓰세요. 기본값 `fsync="segment"`는 레코드마다 OS로 플러시하고, 로테이션과
  닫기 시점에 fsync합니다. 전원이 갑자기 끊기는 보드에서는 `Recorder(..., fsync="always")`를 사용하세요. 잘린 마지막 행은
  다음에 열 때 복구되고 기록됩니다(`seg.torn`).
* 매우 느린 저장 장치에서는 `Recorder(..., background=True)`를 사용해 기록이 루프를 막지 않게 하고, 멈추는 것보다 레코드를
  잃는 편이 낫다면 `on_full="drop"`을 사용하세요(버린 개수는 집계됩니다).
* 대시보드는 기기에서 실행하고 SSH 터널(`ssh -L 8765:127.0.0.1:8765 board`)로 접속하세요. 공개 인터페이스에 바인딩하면
  안 됩니다(어차피 vRSI가 거부합니다).
* `vrsi export --incremental`을 사용하고, 파일은 여러분의 도구로 복사하세요. `vrsi-center uplink`를 시작했을 때 보내는 지표 표([중앙 노드](center.md)) 말고는 vRSI가 네트워크로 데이터를 보내지 않습니다.

## 6. Node.js / npm 패키지

npm 패키지 `@vrsi/vrsi`는 의존성이 없는 작은 JavaScript 보조 패키지입니다. **Python을 설치하지 않으며**, **설치 스크립트도
없습니다**.

```bash
npm install @vrsi/vrsi            # library: JCS, store reader, chain verifier, bitsets
npm install -g @vrsi/vrsi         # CLI
```

* `vrsi verify|cat|info`는 Node에서 네이티브로 동작합니다(암호화되지 않은 저장소. 암호화된 저장소는 암호문 수준에서 검증됩니다).
* 그 밖의 모든 명령은 `python -m vrsi`로 전달됩니다. `PATH`의 `python3`/`python`이 vRSI를 설치한 것이 아니라면
  `VRSI_PYTHON=/path/to/python`을 설정하세요.
* Node.js 18 이상이 필요합니다. 두 패키지는 같은 파일을 읽고 같은 적합성 스위트를 통과합니다.

## 7. 설치 확인

```bash
vrsi --version
vrsi doctor             # Python, platform, optional modules, Argon2id support
vrsi demo /tmp/vrsi-demo && vrsi verify /tmp/vrsi-demo
python -c "import vrsi; print(vrsi.__version__)"
```

패키지는 설치되어 있지만 컴파일된 바인딩이 로드되지 않으면(사전 릴리스 Python에서 관찰됨) `vrsi doctor`는
`cryptography: BROKEN`이라고 보고합니다. 그러면 암호화는 비활성화되고 나머지는 모두 계속 동작합니다.

## 8. 제거

```bash
python -m pip uninstall vrsi
```

저장소는 그냥 디렉터리입니다. 직접 삭제하세요. 제로 트러스트 앵커 키는 저장소 밖,
`~/.config/vrsi/anchor.key`(또는 `VRSI_ANCHOR_KEY`)에 있다는 점을 기억하세요.
