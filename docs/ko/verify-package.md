# vRSI 패키지 검증

[English](../verify-package.md) · [简体中文](../zh-CN/verify-package.md) · [日本語](../ja/verify-package.md) · **한국어** · [Español](../es/verify-package.md) · [Deutsch](../de/verify-package.md) · [Français](../fr/verify-package.md)

받은 vRSI 패키지가 완전하고 변경되지 않았으며 vRSI 관리자가 만든 것인지 확인하는 방법입니다. 검증 도구는 Python 파일 하나입니다. Python 3.8 이상만 있으면 되고, 네트워크를 쓰지 않으며, 아무것도 보내지 않고, vRSI 를 가져오거나 실행하지 않습니다.

> 릴리스 키는 2026-12-10에 만들어졌습니다. 지문은
> `4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`
> 이고, 공개 키는 소스 저장소의 파일 [`vrsi-release.pub`](../../vrsi-release.pub)입니다. 버전 0.1.0a1 은 이 키로 서명되었습니다.
> 매니페스트와 서명은 GitHub 의 [릴리스 v0.1.0a1](https://github.com/gausstang/vRSI/releases/tag/v0.1.0a1) 에 첨부되어 있습니다.

## 1. 필요한 것

| | 파일 | 출처 |
|---|---|---|
| 패키지 | `vrsi-<version>-py3-none-any.whl`, `vrsi-<version>.tar.gz`, `vrsi-<version>.tgz` (npm) | 받은 곳 |
| 목록과 그 서명 | `vrsi-<version>.manifest.json`, `vrsi-<version>.manifest.json.sig` | 패키지와 함께 |
| 검증 도구 | `vrsi_verify.py` (소스의 `tools/verify/`) | **다른 경로** |
| 공개 키와 그 지문 | `vrsi-release.pub`, 16진수 64자리 | **다른 경로** |

전달되는 도중에 패키지를 바꿀 수 있는 사람은 함께 오는 검증 도구나 키도 바꿀 수 있습니다. 이것들은 다른 곳, 예를 들어 소스 저장소에서 받고, 지문을 관리자가 공개한 것과 비교하세요.

## 2. 설치 전

```bash
python vrsi_verify.py package vrsi-0.1.0a1.manifest.json vrsi-0.1.0a1-py3-none-any.whl \
    --key vrsi-release.pub --fingerprint <16진수 64자리>
```

```
릴리스: vrsi 0.1.0a1
통과    목록은 지문 5f0c... 의 키로 서명되었습니다
통과    vrsi-0.1.0a1-py3-none-any.whl
검증 완료: 완전하고 변경되지 않았으며 지정한 키로 서명되었습니다.
```

패키지 파일 여러 개를 한 번에 줄 수 있습니다.

## 3. 설치 후

```bash
python vrsi_verify.py installed vrsi-0.1.0a1.manifest.json --key vrsi-release.pub --fingerprint <16진수 64자리>
```

설치된 `vrsi` 패키지의 모든 파일을 목록에 있는 wheel 의 파일 목록과 비교하고, 변경되었거나 없거나 추가된 파일을 하나씩 알려 줍니다. vRSI 가 설치된 Python 으로 실행하거나 `--path` 로 패키지 디렉터리를 지정하세요. `__pycache__` 의 바이트코드는 사용자의 컴퓨터에서 만들어지므로 비교하지 않습니다.

## 4. 결과

| 종료 상태 | 의미 |
|---|---|
| 0 | 검증 완료: 파일이 목록과 일치하고, 목록은 지정한 키로 서명되었다 |
| 1 | 실패: 파일이 다르거나, 목록에 없거나, 빠졌거나, 서명이 틀리거나, 키가 예상한 것이 아니다. 이 패키지를 사용하지 마세요 |
| 2 | 실행할 수 없음: 파일을 읽을 수 없거나 올바른 형식이 아니다 |
| 3 | 무결성만 확인: 파일은 목록과 일치하지만 키가 없어서 목록을 누가 썼는지 알 수 없다 |

`--json` 은 프로그램용으로 같은 결과를 냅니다. `--lang en|zh|ja|ko|es|de|fr` 로 언어를 정합니다. 기본값은 `VRSI_LANG`, 그다음 시스템 로캘입니다.

## 5. 검증이 보여 주는 것과 보여 주지 않는 것

가지고 있는 바이트가 릴리스 키 소유자가 서명한 바이트라는 것을 보여 줍니다. 목록에는 패키지를 빌드한 소스의 변경 감사 상태도 적혀 있습니다 (`change_audit`: 변경 기록 수, 검토되지 않은 기록, 문제 수. [engineering.md](engineering.md) 참고). 이 상태에 문제가 있으면 관리자의 도구는 서명을 거부합니다.

소프트웨어에 결함이 없다는 것은 보여 주지 않습니다. 릴리스 키 자체가 도난당했거나, 검증 도구와 지문이 위조된 패키지와 같은 곳에서 온 경우에도 도움이 되지 않습니다.

## 6. 형식

* **목록** `vrsi-release/1`, JSON: `name`, `version`, `created`, `change_audit`, `artifacts`. 각 항목에 `file`, `kind` (`wheel`, `sdist`, `npm`, `sbom`), `size`, `sha256`. wheel 에는 `files` 도 있습니다: 안에 든 각 파일의 `path`, `size`, `sha256`.
* **서명** `vrsi-signature/1`, JSON: `algorithm` (`ed25519`), `key_sha256`, `signature` (base64). 목록 파일의 바이트 그대로에 대한 Ed25519 서명 (RFC 8032) 입니다.
* **공개 키**: 한 줄, `vrsi-ed25519 <키 32바이트의 base64>`.
* **지문**: 키 32바이트의 SHA-256 (16진수).

검증 도구 없이 확인하는 방법: 패키지 파일에 `sha256sum` 을 실행하면 목록의 `sha256` 과 같습니다. 서명은 `cryptography` 패키지로 확인할 수 있습니다.

```python
import base64, json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
key = Ed25519PublicKey.from_public_bytes(base64.b64decode(open("vrsi-release.pub").read().split()[1]))
sig = base64.b64decode(json.load(open("vrsi-0.1.0a1.manifest.json.sig"))["signature"])
key.verify(sig, open("vrsi-0.1.0a1.manifest.json", "rb").read())   # 틀리면 InvalidSignature 발생
```
