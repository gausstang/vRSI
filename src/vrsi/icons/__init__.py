"""Icons of diagram stages: the set shipped with vRSI and images of the user's own.

The built-in icons are the SVG files in ``vrsi/icons/builtin``. A user's own icon
is a PNG or JPEG file on their machine that a template names by path; vRSI only
reads it. Either kind reaches the page as a ``data:`` address inside the data the
page already loads, so the server needs no extra route and the offline report
needs no file beside it.
"""

from __future__ import annotations

import base64
import os
from typing import List

__all__ = ["names", "builtin", "image", "DEFAULT", "MAX_IMAGE_BYTES"]

_DIR = os.path.join(os.path.dirname(__file__), "builtin")
#: Icon of a stage that names none.
DEFAULT = "stage"
#: Largest image file of the user's own that is read.
MAX_IMAGE_BYTES = 256 * 1024
# The first bytes that say what an image file is; the file name is not trusted.
_SIGNATURES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"))


def names() -> List[str]:
    """Names of the built-in icons."""
    return sorted(f[:-4] for f in os.listdir(_DIR) if f.endswith(".svg"))


def _data(mime: str, raw: bytes) -> str:
    return "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii"))


def builtin(name: str) -> str:
    """The built-in icon *name* as a ``data:`` address. Raises ``KeyError`` for an unknown name."""
    if name not in names():
        raise KeyError(name)
    with open(os.path.join(_DIR, name + ".svg"), "rb") as fh:
        return _data("image/svg+xml", fh.read())


def image(path: str) -> str:
    """The user's image file at *path* as a ``data:`` address.

    Raises ``ValueError`` saying why when it is not a regular file, larger than
    :data:`MAX_IMAGE_BYTES`, or neither PNG nor JPEG by its first bytes.
    """
    if not os.path.isfile(path):
        raise ValueError("not a file")
    if os.path.getsize(path) > MAX_IMAGE_BYTES:
        raise ValueError("larger than %d KiB" % (MAX_IMAGE_BYTES // 1024))
    with open(path, "rb") as fh:
        raw = fh.read(MAX_IMAGE_BYTES + 1)
    if len(raw) > MAX_IMAGE_BYTES:  # it grew between the size check and the read
        raise ValueError("larger than %d KiB" % (MAX_IMAGE_BYTES // 1024))
    for signature, mime in _SIGNATURES:
        if raw.startswith(signature):
            return _data(mime, raw)
    raise ValueError("neither PNG nor JPEG")
