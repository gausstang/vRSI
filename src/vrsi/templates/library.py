"""Where templates live: the ones shipped with vRSI and the user's own library.

Built-in templates are files in ``vrsi/templates/builtin`` and are read-only. The
user's library is a directory (``VRSI_TEMPLATES``, else ``vrsi/templates`` under
the user's configuration directory). Saving never overwrites: every saved version
of a template is its own file ``<id>/<number>-<hash>.csv``, and the highest number
is the current one. Nothing here touches a store or the network.
"""

from __future__ import annotations

import os
import re
from typing import Dict, List, Optional

from .format import Template, parse

__all__ = ["builtin_ids", "default_library", "listing", "load", "load_version", "save", "read_file", "write_file", "versions"]

_BUILTIN_DIR = os.path.join(os.path.dirname(__file__), "builtin")
_VERSION_FILE = re.compile(r"([0-9]{4})-([0-9a-f]{12})\.csv")
_BOM = b"\xef\xbb\xbf"


def default_library() -> str:
    """Directory of the user's own templates."""
    env = os.environ.get("VRSI_TEMPLATES")
    if env:
        return env
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    if os.name == "nt":
        base = os.environ.get("APPDATA") or base
    return os.path.join(base, "vrsi", "templates")


def builtin_ids() -> List[str]:
    return sorted(f[:-4] for f in os.listdir(_BUILTIN_DIR) if f.endswith(".csv"))


def read_file(path: str) -> Template:
    """Parse the template file at *path*. Raises :class:`~vrsi.templates.format.TemplateError`."""
    with open(path, "rb") as fh:
        return parse(fh.read())


def write_file(template: Template, path: str) -> None:
    """Write *template* to *path* as UTF-8 with a byte order mark, which spreadsheet
    programs need to show non-Latin text. An existing file is not overwritten."""
    with open(path, "xb") as fh:
        fh.write(_BOM + template.text().encode("utf-8"))


def versions(template_id: str, library: Optional[str] = None) -> List[Dict[str, str]]:
    """Saved versions of a user template, oldest first: ``number``, ``hash`` (first 12
    hex digits) and ``path``."""
    folder = os.path.join(library or default_library(), template_id)
    out = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        m = _VERSION_FILE.fullmatch(name)
        if m:
            out.append({"number": m.group(1), "hash": m.group(2), "path": os.path.join(folder, name)})
    return out


def listing(library: Optional[str] = None) -> List[Dict[str, str]]:
    """Every template that can be loaded: ``id``, ``origin`` (``builtin`` or ``user``)
    and, for user templates, ``versions`` (how many were saved)."""
    out = [{"id": i, "origin": "builtin"} for i in builtin_ids()]
    root = library or default_library()
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        saved = versions(name, root)
        if saved:
            out.append({"id": name, "origin": "user", "versions": str(len(saved))})
    return out


def load(template_id: str, library: Optional[str] = None) -> Template:
    """The built-in template *template_id*, else the current version in the user's library."""
    if template_id in builtin_ids():
        return read_file(os.path.join(_BUILTIN_DIR, template_id + ".csv"))
    saved = versions(template_id, library)
    if not saved:
        raise LookupError("no template named %r (see: vrsi template list)" % template_id)
    return read_file(saved[-1]["path"])


def load_version(template_id: str, digest: str, library: Optional[str] = None) -> Optional[Template]:
    """The version of *template_id* whose content hash is *digest*: the built-in one or
    a saved one of the user's. ``None`` when this machine does not hold that version."""
    if template_id in builtin_ids():
        found = read_file(os.path.join(_BUILTIN_DIR, template_id + ".csv"))
        return found if found.hash == digest else None
    for entry in versions(template_id, library):
        if entry["hash"] == digest[:12]:
            found = read_file(entry["path"])
            if found.hash == digest:
                return found
    return None


def save(template: Template, library: Optional[str] = None) -> str:
    """Save *template* as a new version in the user's library and return its path.

    A template whose content equals the current version is not saved again. The
    identifier of a built-in template cannot be used: copy it under a new one.
    """
    if template.id in builtin_ids():
        raise ValueError("%r is a built-in template and read-only; save it under another id" % template.id)
    root = library or default_library()
    saved = versions(template.id, root)
    if saved and saved[-1]["hash"] == template.hash[:12]:
        return saved[-1]["path"]
    folder = os.path.join(root, template.id)
    os.makedirs(folder, exist_ok=True)
    number = int(saved[-1]["number"]) + 1 if saved else 1
    path = os.path.join(folder, "%04d-%s.csv" % (number, template.hash[:12]))
    write_file(template, path)
    return path
