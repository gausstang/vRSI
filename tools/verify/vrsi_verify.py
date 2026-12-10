#!/usr/bin/env python3
"""Check a vRSI package you received: is it complete, unchanged, and from the vRSI maintainers?

One file, standard library only, Python 3.8+. It does not import vRSI and uses no network.
Get this file, the public key and the key's fingerprint from a channel other than the one that
brought you the package: a changed package could bring a changed checker.

    python vrsi_verify.py package   MANIFEST FILE... [--key KEY] [--fingerprint HEX]
    python vrsi_verify.py installed MANIFEST         [--key KEY] [--fingerprint HEX] [--path DIR]

Exit status: 0 verified, 1 failed, 2 cannot run (bad arguments, unreadable file),
3 files match the manifest but no key was given, so nobody vouches for the manifest.

Formats are described in docs/verify-package.md.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import os
import sys

MANIFEST_FORMAT = "vrsi-release/1"
SIGNATURE_FORMAT = "vrsi-signature/1"
KEY_PREFIX = "vrsi-ed25519"
OK, FAILED, UNUSABLE, UNSIGNED = 0, 1, 2, 3

# ---------------------------------------------------------------------------------------------
# Ed25519 signature verification (RFC 8032, section 5.1.7), on public data only.
# Python has no Ed25519 in its standard library, and this file must run with nothing installed.
# Verification handles no secret, so the usual objection to pure-Python curve arithmetic (timing
# leaks of a private key) does not apply. tests/tools/test_verify_package.py checks it against
# the RFC's test vectors and against the `cryptography` package.
# ---------------------------------------------------------------------------------------------
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)
_BY = 4 * pow(5, _P - 2, _P) % _P


def _recover_x(y, sign):
    """The x of a curve point from its y and the sign bit, or None when there is no such point."""
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


def _decode_point(raw):
    """32 bytes to a point in extended coordinates (X, Y, Z, T), or None."""
    y = int.from_bytes(raw, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _add(a, b):
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    aa = (y1 - x1) * (y2 - x2) % _P
    bb = (y1 + x1) * (y2 + x2) % _P
    cc = 2 * t1 * t2 * _D % _P
    dd = 2 * z1 * z2 % _P
    e, f, g, h = bb - aa, dd - cc, dd + cc, bb + aa
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _multiply(scalar, point):
    result = (0, 1, 1, 0)
    while scalar > 0:
        if scalar & 1:
            result = _add(result, point)
        point = _add(point, point)
        scalar >>= 1
    return result


def _same_point(a, b):
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


_BASE = (_recover_x(_BY, 0), _BY, 1, _recover_x(_BY, 0) * _BY % _P)


def ed25519_verify(public_key, message, signature):
    """True when *signature* (64 bytes) is the Ed25519 signature of *message* under *public_key* (32 bytes)."""
    if len(public_key) != 32 or len(signature) != 64:
        return False
    a = _decode_point(public_key)
    r = _decode_point(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if a is None or r is None or s >= _L:
        return False
    k = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(), "little") % _L
    return _same_point(_multiply(s, _BASE), _add(r, _multiply(k, a)))


# ---------------------------------------------------------------------------------------------
# Messages in the seven languages of vRSI.
# ---------------------------------------------------------------------------------------------
LANGS = ("en", "zh", "ja", "ko", "es", "de", "fr")
MESSAGES = {
    "cannot_read": {
        "en": "cannot read {path}: {why}", "zh": "无法读取 {path}：{why}", "ja": "{path} を読めません: {why}",
        "ko": "{path} 을(를) 읽을 수 없습니다: {why}", "es": "no se puede leer {path}: {why}",
        "de": "{path} kann nicht gelesen werden: {why}", "fr": "impossible de lire {path} : {why}",
    },
    "bad_manifest": {
        "en": "{path} is not a vRSI release manifest ({why})", "zh": "{path} 不是 vRSI 发布清单（{why}）",
        "ja": "{path} は vRSI のリリース一覧ではありません ({why})", "ko": "{path} 은(는) vRSI 릴리스 목록이 아닙니다 ({why})",
        "es": "{path} no es un manifiesto de versión de vRSI ({why})",
        "de": "{path} ist kein vRSI-Release-Manifest ({why})",
        "fr": "{path} n'est pas un manifeste de version vRSI ({why})",
    },
    "release": {
        "en": "Release: {name} {version}", "zh": "版本：{name} {version}", "ja": "リリース: {name} {version}",
        "ko": "릴리스: {name} {version}", "es": "Versión: {name} {version}", "de": "Release: {name} {version}",
        "fr": "Version : {name} {version}",
    },
    "sig_ok": {
        "en": "OK      the manifest is signed by the key with fingerprint {fp}",
        "zh": "通过    清单由指纹为 {fp} 的密钥签名",
        "ja": "OK      一覧は指紋 {fp} の鍵で署名されています",
        "ko": "통과    목록은 지문 {fp} 의 키로 서명되었습니다",
        "es": "OK      el manifiesto está firmado por la clave con huella {fp}",
        "de": "OK      das Manifest ist mit dem Schlüssel mit Fingerabdruck {fp} signiert",
        "fr": "OK      le manifeste est signé par la clé d'empreinte {fp}",
    },
    "compare_fp": {
        "en": "        Compare this fingerprint with the one the maintainers publish, or pass it with --fingerprint.",
        "zh": "        请把这个指纹与维护者公布的指纹核对，或用 --fingerprint 传入。",
        "ja": "        この指紋を保守者が公開している指紋と照合するか、--fingerprint で渡してください。",
        "ko": "        이 지문을 관리자가 공개한 지문과 비교하거나 --fingerprint 로 전달하세요.",
        "es": "        Compare esta huella con la que publican los mantenedores, o pásela con --fingerprint.",
        "de": "        Vergleichen Sie diesen Fingerabdruck mit dem veröffentlichten oder übergeben Sie ihn mit --fingerprint.",
        "fr": "        Comparez cette empreinte à celle publiée par les mainteneurs, ou passez-la avec --fingerprint.",
    },
    "sig_bad": {
        "en": "FAILED  the signature does not fit the manifest and the key",
        "zh": "失败    签名与清单和密钥不相符",
        "ja": "失敗    署名が一覧と鍵に合いません",
        "ko": "실패    서명이 목록 및 키와 맞지 않습니다",
        "es": "FALLO   la firma no corresponde al manifiesto y a la clave",
        "de": "FEHLER  die Signatur passt nicht zu Manifest und Schlüssel",
        "fr": "ÉCHEC   la signature ne correspond pas au manifeste et à la clé",
    },
    "fp_bad": {
        "en": "FAILED  the key has fingerprint {fp}, not the expected {want}",
        "zh": "失败    密钥指纹是 {fp}，不是预期的 {want}",
        "ja": "失敗    鍵の指紋は {fp} で、期待した {want} ではありません",
        "ko": "실패    키 지문이 {fp} 이며 예상한 {want} 이(가) 아닙니다",
        "es": "FALLO   la clave tiene la huella {fp}, no la esperada {want}",
        "de": "FEHLER  der Schlüssel hat den Fingerabdruck {fp}, nicht den erwarteten {want}",
        "fr": "ÉCHEC   la clé a l'empreinte {fp}, et non {want} comme attendu",
    },
    "no_key": {
        "en": "NOT CHECKED  no --key given: the files are compared with the manifest, but nothing shows who wrote the manifest",
        "zh": "未检查  没有给出 --key：文件会与清单比对，但无法证明清单是谁写的",
        "ja": "未確認  --key がありません: ファイルは一覧と照合しますが、一覧を誰が書いたかは分かりません",
        "ko": "미확인  --key 가 없습니다: 파일은 목록과 비교하지만 목록을 누가 썼는지는 알 수 없습니다",
        "es": "SIN COMPROBAR  falta --key: los archivos se comparan con el manifiesto, pero nada indica quién lo escribió",
        "de": "NICHT GEPRÜFT  kein --key: die Dateien werden mit dem Manifest verglichen, aber nichts zeigt, wer es schrieb",
        "fr": "NON VÉRIFIÉ  pas de --key : les fichiers sont comparés au manifeste, mais rien ne dit qui l'a écrit",
    },
    "file_ok": {
        "en": "OK      {file}", "zh": "通过    {file}", "ja": "OK      {file}", "ko": "통과    {file}",
        "es": "OK      {file}", "de": "OK      {file}", "fr": "OK      {file}",
    },
    "file_changed": {
        "en": "FAILED  {file}: content differs from the manifest", "zh": "失败    {file}：内容与清单不一致",
        "ja": "失敗    {file}: 内容が一覧と違います", "ko": "실패    {file}: 내용이 목록과 다릅니다",
        "es": "FALLO   {file}: el contenido difiere del manifiesto",
        "de": "FEHLER  {file}: Inhalt weicht vom Manifest ab",
        "fr": "ÉCHEC   {file} : le contenu diffère du manifeste",
    },
    "file_unknown": {
        "en": "FAILED  {file}: not in the manifest", "zh": "失败    {file}：清单里没有这个文件",
        "ja": "失敗    {file}: 一覧にありません", "ko": "실패    {file}: 목록에 없습니다",
        "es": "FALLO   {file}: no está en el manifiesto", "de": "FEHLER  {file}: nicht im Manifest",
        "fr": "ÉCHEC   {file} : absent du manifeste",
    },
    "file_missing": {
        "en": "FAILED  {file}: in the manifest but not found", "zh": "失败    {file}：清单里有，但找不到文件",
        "ja": "失敗    {file}: 一覧にありますが見つかりません", "ko": "실패    {file}: 목록에 있지만 찾을 수 없습니다",
        "es": "FALLO   {file}: está en el manifiesto pero no se encuentra",
        "de": "FEHLER  {file}: im Manifest, aber nicht gefunden",
        "fr": "ÉCHEC   {file} : dans le manifeste mais introuvable",
    },
    "installed_ok": {
        "en": "OK      {n} installed files in {dir} match the manifest",
        "zh": "通过    {dir} 中已安装的 {n} 个文件与清单一致",
        "ja": "OK      {dir} のインストール済みファイル {n} 個が一覧と一致します",
        "ko": "통과    {dir} 에 설치된 파일 {n} 개가 목록과 일치합니다",
        "es": "OK      {n} archivos instalados en {dir} coinciden con el manifiesto",
        "de": "OK      {n} installierte Dateien in {dir} stimmen mit dem Manifest überein",
        "fr": "OK      {n} fichiers installés dans {dir} correspondent au manifeste",
    },
    "not_installed": {
        "en": "vRSI is not installed for this Python; use --path", "zh": "当前 Python 没有安装 vRSI；请使用 --path",
        "ja": "この Python に vRSI がインストールされていません。--path を使ってください",
        "ko": "이 Python 에 vRSI 가 설치되어 있지 않습니다. --path 를 사용하세요",
        "es": "vRSI no está instalado para este Python; use --path",
        "de": "vRSI ist für dieses Python nicht installiert; --path verwenden",
        "fr": "vRSI n'est pas installé pour ce Python ; utilisez --path",
    },
    "no_wheel": {
        "en": "the manifest lists no wheel with its files", "zh": "清单里没有带文件列表的 wheel",
        "ja": "一覧にファイル一覧付きの wheel がありません", "ko": "목록에 파일 목록이 있는 wheel 이 없습니다",
        "es": "el manifiesto no contiene ningún wheel con sus archivos",
        "de": "das Manifest enthält kein Wheel mit Dateiliste",
        "fr": "le manifeste ne contient aucun wheel avec ses fichiers",
    },
    "result_ok": {
        "en": "VERIFIED: complete, unchanged, and signed by the given key.",
        "zh": "校验通过：完整、未被改动，并由给定密钥签名。",
        "ja": "検証済み: 完全で、変更がなく、指定の鍵で署名されています。",
        "ko": "검증 완료: 완전하고 변경되지 않았으며 지정한 키로 서명되었습니다.",
        "es": "VERIFICADO: completo, sin cambios y firmado por la clave indicada.",
        "de": "VERIFIZIERT: vollständig, unverändert und mit dem angegebenen Schlüssel signiert.",
        "fr": "VÉRIFIÉ : complet, inchangé et signé par la clé indiquée.",
    },
    "result_unsigned": {
        "en": "INTEGRITY ONLY: the files match the manifest. Origin NOT verified (no key).",
        "zh": "仅完整性：文件与清单一致。来源未校验（没有密钥）。",
        "ja": "完全性のみ: ファイルは一覧と一致します。出所は未検証です (鍵なし)。",
        "ko": "무결성만 확인: 파일이 목록과 일치합니다. 출처는 검증되지 않았습니다 (키 없음).",
        "es": "SOLO INTEGRIDAD: los archivos coinciden con el manifiesto. Origen NO verificado (sin clave).",
        "de": "NUR INTEGRITÄT: die Dateien stimmen mit dem Manifest überein. Herkunft NICHT geprüft (kein Schlüssel).",
        "fr": "INTÉGRITÉ SEULEMENT : les fichiers correspondent au manifeste. Origine NON vérifiée (pas de clé).",
    },
    "result_failed": {
        "en": "FAILED: do not use this package.", "zh": "校验失败：请不要使用这个软件包。",
        "ja": "失敗: このパッケージを使わないでください。", "ko": "실패: 이 패키지를 사용하지 마세요.",
        "es": "FALLO: no use este paquete.", "de": "FEHLGESCHLAGEN: dieses Paket nicht verwenden.",
        "fr": "ÉCHEC : n'utilisez pas ce paquet.",
    },
}


def pick_language(explicit=None):
    """The language of the messages: --lang, then VRSI_LANG, then the locale variables, then English."""
    for value in (explicit, os.environ.get("VRSI_LANG"), os.environ.get("LC_ALL"), os.environ.get("LANG")):
        code = (value or "")[:2].lower()
        if code in LANGS:
            return code
    return "en"


class Unusable(Exception):
    """An input cannot be read or is not what it must be; carries a message key and its fields."""

    def __init__(self, key, **fields):
        super().__init__(key)
        self.key = key
        self.fields = fields


# ---------------------------------------------------------------------------------------------
# Reading the inputs
# ---------------------------------------------------------------------------------------------
def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        raise Unusable("cannot_read", path=path, why=e.strerror or str(e))


def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    except OSError as e:
        raise Unusable("cannot_read", path=path, why=e.strerror or str(e))
    return h.hexdigest()


def load_manifest(path):
    """The manifest's exact bytes (what the signature covers) and its checked content."""
    raw = _read(path)
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        raise Unusable("bad_manifest", path=path, why=str(e))
    if not isinstance(doc, dict) or doc.get("format") != MANIFEST_FORMAT:
        raise Unusable("bad_manifest", path=path, why="format is not " + MANIFEST_FORMAT)
    artifacts = doc.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise Unusable("bad_manifest", path=path, why="no artifacts")
    for a in artifacts:
        if not (isinstance(a, dict) and isinstance(a.get("file"), str) and isinstance(a.get("sha256"), str)
                and isinstance(a.get("files", []), list)):
            raise Unusable("bad_manifest", path=path, why="malformed artifact entry")
        for f in a.get("files", []):
            if not (isinstance(f, dict) and isinstance(f.get("path"), str) and isinstance(f.get("sha256"), str)):
                raise Unusable("bad_manifest", path=path, why="malformed file entry")
    return raw, doc


def load_public_key(path):
    """The 32 key bytes from a line `vrsi-ed25519 <base64>`."""
    parts = _read(path).decode("ascii", "replace").split()
    try:
        key = base64.b64decode(parts[1], validate=True) if len(parts) >= 2 and parts[0] == KEY_PREFIX else b""
    except ValueError:
        key = b""
    if len(key) != 32:
        raise Unusable("cannot_read", path=path, why="not a vRSI public key")
    return key


def load_signature(path):
    """The 64 signature bytes from the signature file next to the manifest."""
    try:
        doc = json.loads(_read(path).decode("utf-8"))
        ok = isinstance(doc, dict) and doc.get("format") == SIGNATURE_FORMAT and doc.get("algorithm") == "ed25519"
        sig = base64.b64decode(doc["signature"], validate=True) if ok else b""
    except (ValueError, KeyError, TypeError):
        sig = b""
    if len(sig) != 64:
        raise Unusable("cannot_read", path=path, why="not a vRSI signature")
    return sig


def fingerprint(key):
    """How a public key is named: the SHA-256 of its 32 bytes, in hex."""
    return hashlib.sha256(key).hexdigest()


# ---------------------------------------------------------------------------------------------
# The checks. Each returns a list of (message key, fields, passed).
# ---------------------------------------------------------------------------------------------
def check_origin(manifest_raw, manifest_path, key_path, signature_path, want_fingerprint):
    """Is the manifest signed by the key, and is the key the expected one? Without a key: not checked."""
    if not key_path:
        return [("no_key", {}, None)]
    key = load_public_key(key_path)
    fp = fingerprint(key)
    want = (want_fingerprint or "").replace(":", "").replace(" ", "").lower()
    if want and want != fp:
        return [("fp_bad", {"fp": fp, "want": want}, False)]
    if not ed25519_verify(key, manifest_raw, load_signature(signature_path or manifest_path + ".sig")):
        return [("sig_bad", {}, False)]
    lines = [("sig_ok", {"fp": fp}, True)]
    if not want:
        lines.append(("compare_fp", {}, True))
    return lines


def check_artifacts(doc, paths):
    """Each given package file against the manifest entry with the same file name."""
    known = {a["file"]: a for a in doc["artifacts"]}
    lines = []
    for path in paths:
        name = os.path.basename(path)
        if name not in known:
            lines.append(("file_unknown", {"file": name}, False))
        elif sha256_file(path) != known[name]["sha256"]:
            lines.append(("file_changed", {"file": name}, False))
        else:
            lines.append(("file_ok", {"file": name}, True))
    return lines


def find_installed():
    """Directory of the installed `vrsi` package, found without importing (so without running) it."""
    try:
        spec = importlib.util.find_spec("vrsi")
    except (ImportError, ValueError):
        spec = None
    if spec is None or not spec.origin:
        raise Unusable("not_installed")
    return os.path.dirname(spec.origin)


def check_installed(doc, package_dir):
    """The files of the installed package against the wheel's file list: changed, missing and added files."""
    wheels = [a for a in doc["artifacts"] if a.get("files") and a["file"].endswith(".whl")]
    if not wheels:
        raise Unusable("no_wheel")
    top = os.path.basename(os.path.normpath(package_dir))
    # a release has one wheel per package (vrsi, vrsi_center): the one that holds this package's folder counts
    expected = {f["path"]: f["sha256"] for w in wheels for f in w["files"] if f["path"].split("/")[0] == top}
    found = set()
    for d, dirs, files in os.walk(package_dir):
        dirs[:] = [x for x in dirs if x != "__pycache__"]  # byte code is made on the machine, not shipped
        for name in files:
            rel = os.path.relpath(os.path.join(d, name), os.path.dirname(os.path.normpath(package_dir)))
            found.add(rel.replace(os.sep, "/"))
    lines = []
    for rel in sorted(found - set(expected)):
        lines.append(("file_unknown", {"file": rel}, False))
    for rel in sorted(set(expected) - found):
        lines.append(("file_missing", {"file": rel}, False))
    for rel in sorted(found & set(expected)):
        full = os.path.join(os.path.dirname(os.path.normpath(package_dir)), *rel.split("/"))
        if sha256_file(full) != expected[rel]:
            lines.append(("file_changed", {"file": rel}, False))
    if not lines:
        lines.append(("installed_ok", {"n": len(expected), "dir": package_dir}, True))
    return lines


def verdict(lines):
    """Exit status for the collected lines: any failure fails; a missing origin check is its own status."""
    states = [passed for _key, _fields, passed in lines]
    if False in states:
        return FAILED
    return UNSIGNED if None in states else OK


# ---------------------------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------------------------
def _parser():
    p = argparse.ArgumentParser(prog="vrsi_verify.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    for name, text in (("package", "check package files (wheel, sdist, npm tarball) against the manifest"),
                       ("installed", "check the installed vrsi package against the manifest")):
        s = sub.add_parser(name, help=text)
        s.add_argument("manifest", help="the release manifest (vrsi-<version>.manifest.json)")
        if name == "package":
            s.add_argument("files", nargs="+", help="package files to check")
        else:
            s.add_argument("--path", help="directory of the installed package (default: the one this Python finds)")
        s.add_argument("--key", help="the maintainers' public key file")
        s.add_argument("--signature", help="signature file (default: MANIFEST.sig)")
        s.add_argument("--fingerprint", help="the key fingerprint you expect (64 hex digits)")
        s.add_argument("--lang", choices=LANGS, help="language of the messages")
        s.add_argument("--json", action="store_true", help="machine-readable result")
    return p


def run(argv, out):
    """Run the checker; write the report to *out* and return the exit status."""
    args = _parser().parse_args(argv)
    lang = pick_language(args.lang)

    def text(key, fields):
        return MESSAGES[key][lang].format(**fields)

    doc = None
    try:
        raw, doc = load_manifest(args.manifest)
        lines = check_origin(raw, args.manifest, args.key, args.signature, args.fingerprint)
        if args.command == "package":
            lines += check_artifacts(doc, args.files)
        else:
            lines += check_installed(doc, args.path or find_installed())
        status = verdict(lines)
    except Unusable as e:
        lines, status = [(e.key, e.fields, False)], UNUSABLE
    summary = {OK: "result_ok", UNSIGNED: "result_unsigned", FAILED: "result_failed"}.get(status)
    if args.json:
        json.dump({
            "status": {OK: "verified", FAILED: "failed", UNUSABLE: "unusable", UNSIGNED: "integrity-only"}[status],
            "release": {"name": doc.get("name"), "version": doc.get("version")} if doc else None,
            "checks": [{"check": k, "passed": passed, **fields} for k, fields, passed in lines],
        }, out, ensure_ascii=False, indent=2)
        out.write("\n")
        return status
    if doc:
        out.write(text("release", {"name": doc.get("name"), "version": doc.get("version")}) + "\n")
    for key, fields, _passed in lines:
        out.write(text(key, fields) + "\n")
    if summary:
        out.write(text(summary, {}) + "\n")
    return status


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], sys.stdout))
