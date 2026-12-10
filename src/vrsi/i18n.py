"""Interface languages for the command line, the dashboard and the report.

The library itself always speaks English: nothing here changes what the Python
API returns unless a caller activates a language. ``vrsi`` on the command line
activates the language named by ``VRSI_LANG``, else by the system locale
(``LC_ALL``, ``LC_MESSAGES``, ``LANG``), else English.

Catalogs are JSON files in ``vrsi/locale/`` that map the English text to its
translation. A text without a translation is shown in English.
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
from typing import Callable, Dict, Iterator, Optional

__all__ = ["LANGUAGES", "resolve_lang", "from_env", "activate", "active", "using", "tr", "translator"]

LANGUAGES = ("en", "zh-CN", "ja", "ko", "es", "de", "fr")
_LOCALE_DIR = os.path.join(os.path.dirname(__file__), "locale")
_default = "en"
_local = threading.local()


def _match(raw: str) -> Optional[str]:
    want = raw.split(".", maxsplit=1)[0].split("@", maxsplit=1)[0].replace("_", "-").lower()
    if not want:
        return None
    for code in LANGUAGES:
        if code.lower() == want:
            return code
    for code in LANGUAGES:
        if code.lower().split("-")[0] == want.split("-")[0]:
            return code
    return None


def resolve_lang(lang: Optional[str] = None) -> Optional[str]:
    """*lang*, else the ``VRSI_LANG`` environment variable, else ``None``.
    Accepts ``zh``, ``zh_CN.UTF-8``, ``DE`` and similar; raises ``ValueError``
    for a language that is not shipped."""
    raw = lang if lang is not None else os.environ.get("VRSI_LANG")
    if not raw:
        return None
    code = _match(raw)
    if code is None:
        raise ValueError("unsupported language %r; choose one of: %s" % (raw, ", ".join(LANGUAGES)))
    return code


def from_env() -> str:
    """Language for command line output: ``VRSI_LANG``, else the system locale,
    else English. Never raises; an unknown language means English."""
    for var in ("VRSI_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        raw = os.environ.get(var)
        if raw:
            return _match(raw) or "en"
    return "en"


def activate(lang: Optional[str]) -> None:
    """Set the process-wide language (``None`` or an unknown code means English)."""
    global _default
    _default = (_match(lang) if lang else None) or "en"


def active() -> str:
    return getattr(_local, "lang", None) or _default


@contextlib.contextmanager
def using(lang: Optional[str]) -> Iterator[None]:
    """Use *lang* for this thread inside the block; ``None`` keeps the current one."""
    prev = getattr(_local, "lang", None)
    if lang:
        _local.lang = _match(lang) or "en"
    try:
        yield
    finally:
        _local.lang = prev


def translator(locale_dir: str) -> Callable[[str], str]:
    """A function that translates a text with the catalogs in *locale_dir* (``<language>.json``)
    into the active language. A separately installed package that prints messages of its
    own (``vrsi-center``) brings its catalogs and gets its function here."""
    catalogs: Dict[str, Dict[str, str]] = {}

    def translate(text: str) -> str:
        lang = active()
        if lang == "en":
            return text
        cat = catalogs.get(lang)
        if cat is None:
            try:
                with open(os.path.join(locale_dir, lang + ".json"), encoding="utf-8") as fh:
                    cat = json.load(fh)
            except (OSError, ValueError):
                cat = {}
            catalogs[lang] = cat
        return cat.get(text, text)

    return translate


#: Translation of a text of vRSI itself in the active language, or the text itself.
tr = translator(_LOCALE_DIR)
