"""This package's own messages in the seven languages of vRSI (``locale/``).

The language is the one active in :mod:`vrsi.i18n`; a text without a translation is
shown in English.
"""

from __future__ import annotations

import os

from vrsi.i18n import translator

__all__ = ["tr"]

tr = translator(os.path.join(os.path.dirname(__file__), "locale"))
