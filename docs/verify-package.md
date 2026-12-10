# Verifying a vRSI package

**English** · [简体中文](zh-CN/verify-package.md) · [日本語](ja/verify-package.md) · [한국어](ko/verify-package.md) · [Español](es/verify-package.md) · [Deutsch](de/verify-package.md) · [Français](fr/verify-package.md)

How to check that a vRSI package you received is complete, unchanged, and comes from the vRSI maintainers. The
checker is one Python file. It needs Python 3.8 or later and nothing else, uses no network, sends nothing, and does
not import or run vRSI.

> The release key was created on 2026-12-10. Its fingerprint is
> `4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`
> and the public key is the file [`vrsi-release.pub`](../vrsi-release.pub) in the source repository. Releases are signed
> with this key, starting with 0.1.0a1: the manifest and its signature are attached to the release's page on [GitHub](https://github.com/gausstang/vRSI/releases).

## 1. What you need

| | file | from |
|---|---|---|
| the package | `vrsi-<version>-py3-none-any.whl`, `vrsi-<version>.tar.gz`, `vrsi-<version>.tgz` (npm) | wherever you got it |
| the manifest and its signature | `vrsi-<version>.manifest.json`, `vrsi-<version>.manifest.json.sig` | with the package |
| the checker | `vrsi_verify.py` (`tools/verify/` in the source) | **another channel** |
| the public key and its fingerprint | `vrsi-release.pub`, 64 hex digits | **another channel** |

Someone who can change the package on its way to you can also change a checker or a key that travels with it. Take
them from a second place, for example the source repository, and compare the fingerprint with the one the
maintainers publish.

## 2. Before installing

```bash
python vrsi_verify.py package vrsi-0.1.0a2.manifest.json vrsi-0.1.0a2-py3-none-any.whl \
    --key vrsi-release.pub --fingerprint <64 hex digits>
```

```
Release: vrsi 0.1.0a2
OK      the manifest is signed by the key with fingerprint 5f0c...
OK      vrsi-0.1.0a2-py3-none-any.whl
VERIFIED: complete, unchanged, and signed by the given key.
```

Several package files can be given at once.

## 3. After installing

```bash
python vrsi_verify.py installed vrsi-0.1.0a2.manifest.json --key vrsi-release.pub --fingerprint <64 hex digits>
```

compares every file of the installed `vrsi` package with the wheel's file list in the manifest and names each file
that was changed, is missing, or was added. Run it with the Python that has vRSI installed, or give the package
directory with `--path`. Byte code in `__pycache__` is made on your machine and is not compared.

## 4. Results

| exit status | meaning |
|---|---|
| 0 | verified: the files match the manifest, and the manifest is signed by the given key |
| 1 | failed: a file differs, is unknown or missing, the signature is wrong, or the key is not the expected one. Do not use the package |
| 2 | cannot run: a file cannot be read or is not what it must be |
| 3 | integrity only: the files match the manifest, but no key was given, so nothing shows who wrote the manifest |

`--json` gives the same result for programs. `--lang en|zh|ja|ko|es|de|fr` sets the language; the default follows
`VRSI_LANG`, then the system locale.

## 5. What the check shows, and what it does not

It shows that the bytes you hold are the bytes the holder of the release key signed. The manifest also states the
change-audit state of the source the packages were built from (`change_audit`: number of change records, records
without review, problems; see [engineering.md](engineering.md)); the maintainers' tool refuses to sign when that
state has problems.

It does not show that the software has no faults, and it cannot help when the release key itself was stolen or
when the checker and the fingerprint came from the same place as a forged package.

## 6. Formats

* **Manifest** `vrsi-release/1`, JSON: `name`, `version`, `created`, `change_audit`, and `artifacts`, each with
  `file`, `kind` (`wheel`, `sdist`, `npm`, `sbom`), `size`, `sha256`; a wheel also has `files`: `path`, `size`,
  `sha256` of every file inside.
* **Signature** `vrsi-signature/1`, JSON: `algorithm` (`ed25519`), `key_sha256`, `signature` (base64). It is the
  Ed25519 signature (RFC 8032) of the manifest file's exact bytes.
* **Public key**: one line, `vrsi-ed25519 <base64 of the 32 key bytes>`.
* **Fingerprint**: SHA-256 of the 32 key bytes, in hex.

A second opinion without the checker: `sha256sum` on a package file gives the `sha256` in the manifest, and with the
`cryptography` package:

```python
import base64, json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
key = Ed25519PublicKey.from_public_bytes(base64.b64decode(open("vrsi-release.pub").read().split()[1]))
sig = base64.b64decode(json.load(open("vrsi-0.1.0a2.manifest.json.sig"))["signature"])
key.verify(sig, open("vrsi-0.1.0a2.manifest.json", "rb").read())   # raises InvalidSignature when wrong
```
