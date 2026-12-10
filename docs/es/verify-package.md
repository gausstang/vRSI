# Verificar un paquete de vRSI

[English](../verify-package.md) · [简体中文](../zh-CN/verify-package.md) · [日本語](../ja/verify-package.md) · [한국어](../ko/verify-package.md) · **Español** · [Deutsch](../de/verify-package.md) · [Français](../fr/verify-package.md)

Cómo comprobar que un paquete de vRSI que ha recibido está completo, sin cambios y procede de los mantenedores de
vRSI. El verificador es un único archivo Python. Necesita Python 3.8 o posterior y nada más, no usa la red, no envía
nada y no importa ni ejecuta vRSI.

> La clave de versión se creó el 2026-12-10. Su huella es
> `4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`
> y la clave pública es el archivo [`vrsi-release.pub`](../../vrsi-release.pub) del repositorio de código. Las publicaciones se firman
> con esta clave desde la 0.1.0a1: el manifiesto y su firma están adjuntos a la página de la publicación en [GitHub](https://github.com/gausstang/vRSI/releases).

## 1. Qué necesita

| | archivo | de dónde |
|---|---|---|
| el paquete | `vrsi-<version>-py3-none-any.whl`, `vrsi-<version>.tar.gz`, `vrsi-<version>.tgz` (npm) | de donde lo obtuvo |
| el manifiesto y su firma | `vrsi-<version>.manifest.json`, `vrsi-<version>.manifest.json.sig` | con el paquete |
| el verificador | `vrsi_verify.py` (`tools/verify/` en el código fuente) | **otro canal** |
| la clave pública y su huella | `vrsi-release.pub`, 64 dígitos hexadecimales | **otro canal** |

Quien puede cambiar el paquete por el camino también puede cambiar un verificador o una clave que viajen con él.
Obténgalos de un segundo lugar, por ejemplo el repositorio de código, y compare la huella con la que publican los
mantenedores.

## 2. Antes de instalar

```bash
python vrsi_verify.py package vrsi-0.1.0a2.manifest.json vrsi-0.1.0a2-py3-none-any.whl \
    --key vrsi-release.pub --fingerprint <64 dígitos hexadecimales>
```

```
Versión: vrsi 0.1.0a2
OK      el manifiesto está firmado por la clave con huella 5f0c...
OK      vrsi-0.1.0a2-py3-none-any.whl
VERIFICADO: completo, sin cambios y firmado por la clave indicada.
```

Se pueden indicar varios archivos de paquete a la vez.

## 3. Después de instalar

```bash
python vrsi_verify.py installed vrsi-0.1.0a2.manifest.json --key vrsi-release.pub --fingerprint <64 dígitos hexadecimales>
```

compara cada archivo del paquete `vrsi` instalado con la lista de archivos del wheel en el manifiesto y nombra cada
archivo cambiado, ausente o añadido. Ejecútelo con el Python que tiene vRSI instalado, o indique el directorio del
paquete con `--path`. El código de bytes de `__pycache__` se genera en su máquina y no se compara.

## 4. Resultados

| estado de salida | significado |
|---|---|
| 0 | verificado: los archivos coinciden con el manifiesto y el manifiesto está firmado por la clave indicada |
| 1 | fallo: un archivo difiere, es desconocido o falta, la firma es incorrecta o la clave no es la esperada. No use el paquete |
| 2 | no se puede ejecutar: un archivo no se puede leer o no es lo que debe ser |
| 3 | solo integridad: los archivos coinciden con el manifiesto, pero no se dio ninguna clave, así que nada indica quién escribió el manifiesto |

`--json` da el mismo resultado para programas. `--lang en|zh|ja|ko|es|de|fr` fija el idioma; por defecto sigue
`VRSI_LANG` y después la configuración regional del sistema.

## 5. Qué muestra la comprobación y qué no

Muestra que los bytes que tiene son los bytes que firmó quien posee la clave de versión. El manifiesto indica además
el estado de la auditoría de cambios del código con el que se construyeron los paquetes (`change_audit`: número de
registros de cambio, registros sin revisión, problemas; véase [engineering.md](engineering.md)); la herramienta de
los mantenedores se niega a firmar cuando ese estado tiene problemas.

No muestra que el software carezca de fallos, y no sirve cuando la propia clave de versión fue robada o cuando el
verificador y la huella llegaron del mismo lugar que un paquete falsificado.

## 6. Formatos

* **Manifiesto** `vrsi-release/1`, JSON: `name`, `version`, `created`, `change_audit` y `artifacts`, cada uno con
  `file`, `kind` (`wheel`, `sdist`, `npm`, `sbom`), `size`, `sha256`; un wheel tiene además `files`: `path`, `size`,
  `sha256` de cada archivo que contiene.
* **Firma** `vrsi-signature/1`, JSON: `algorithm` (`ed25519`), `key_sha256`, `signature` (base64). Es la firma
  Ed25519 (RFC 8032) de los bytes exactos del archivo de manifiesto.
* **Clave pública**: una línea, `vrsi-ed25519 <base64 de los 32 bytes de la clave>`.
* **Huella**: SHA-256 de los 32 bytes de la clave, en hexadecimal.

Una segunda opinión sin el verificador: `sha256sum` sobre un archivo de paquete da el `sha256` del manifiesto, y
con el paquete `cryptography`:

```python
import base64, json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
key = Ed25519PublicKey.from_public_bytes(base64.b64decode(open("vrsi-release.pub").read().split()[1]))
sig = base64.b64decode(json.load(open("vrsi-0.1.0a2.manifest.json.sig"))["signature"])
key.verify(sig, open("vrsi-0.1.0a2.manifest.json", "rb").read())   # lanza InvalidSignature si es incorrecta
```
