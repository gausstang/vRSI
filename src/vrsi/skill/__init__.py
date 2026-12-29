"""The Agent Skills that teach a coding assistant to use vRSI, and where each coding tool reads them.

Each skill is a directory beside this file, named in ``SKILLS``: ``SKILL.md`` in the open Agent
Skills layout, plus reference files it names. ``vrsi`` teaches recording a loop, ``vrsi-adapter``
writing an adapter with ``vrsi.sdk``. ``navigator.md`` beside them is the one file for an assistant
that reads no skills: it is copied into a project as it is. All tools below read that same layout; they differ only in
the directory they look in and in the manifest a plugin needs. Nothing here runs inside a coding
tool, reaches another machine or is loaded by the recording code: it copies files when asked.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from .._version import __version__

__all__ = ["SKILL_NAME", "SKILLS", "SOURCE", "NAVIGATOR", "TOOLS", "Tool", "skill_files", "target", "install",
           "write_navigator", "write_plugin", "plugin_commands"]

SKILL_NAME = "vrsi"  # the first skill, and the name of the plugin that holds all of them
SKILLS = (SKILL_NAME, "vrsi-adapter")
SOURCE = os.path.dirname(__file__)  # holds one directory per skill
NAVIGATOR = "navigator.md"  # the single file, beside the skill directories
DESCRIPTION = ("Record a self-improving AI loop with the vRSI Python library so that it can be verified and shown, "
               "and write adapters for it.")
MARKETPLACE = "vrsi-local"
OWNER = {"name": "vRSI contributors"}


class Tool(NamedTuple):
    label: str
    project: str  # skills directory inside a project, with "/" separators
    user: str  # skills directory below the user's home directory
    plugin: Optional[str]  # which plugin layout the tool installs from, or None: it has none for skills


# Directories and plugin layouts as each tool's own documentation gave them on 2026-12-09; the pages are
# listed in docs/coding-tools.md. A tool that changes its directory needs a new row here and nothing else.
TOOLS: Dict[str, Tool] = {
    "codex": Tool("Codex", ".agents/skills", ".agents/skills", "codex"),
    "claude-code": Tool("Claude Code", ".claude/skills", ".claude/skills", "claude"),
    "workbuddy": Tool("WorkBuddy / CodeBuddy Code", ".codebuddy/skills", ".codebuddy/skills", "codebuddy"),
    "opencode": Tool("opencode", ".opencode/skills", ".config/opencode/skills", None),
    "vscode": Tool("VS Code (GitHub Copilot)", ".github/skills", ".copilot/skills", None),
    "trae": Tool("Trae", ".trae/skills", ".trae/skills", None),
    "trae-cn": Tool("Trae (China edition)", ".trae/skills", ".trae-cn/skills", None),
    "antigravity": Tool("Antigravity", ".agents/skills", ".gemini/config/skills", None),
    "gemini": Tool("Gemini CLI", ".gemini/skills", ".gemini/skills", "gemini"),
}

# What the user runs after write_plugin(), by plugin layout; {out} is the directory written. Each was run
# against the tool itself on 2026-12-09 (versions in docs/coding-tools.md).
PLUGIN_COMMANDS: Dict[str, Tuple[str, ...]] = {
    "claude": ("claude plugin marketplace add {out}", "claude plugin install %s@%s" % (SKILL_NAME, MARKETPLACE)),
    "codebuddy": ("codebuddy plugin marketplace add {out}",
                  "codebuddy plugin install %s@%s" % (SKILL_NAME, MARKETPLACE)),
    "codex": ("codex plugin marketplace add {out}", "codex plugin add %s@%s" % (SKILL_NAME, MARKETPLACE)),
    "gemini": ("gemini extensions install {out}",),
}


def skill_files() -> List[str]:
    """Paths of the files of every skill relative to a skills directory (``vrsi/SKILL.md`` ...),
    with "/" separators, sorted."""
    found = []
    for name in SKILLS:
        for d, _dirs, files in os.walk(os.path.join(SOURCE, name)):
            for f in files:
                found.append(os.path.relpath(os.path.join(d, f), SOURCE).replace(os.sep, "/"))
    return sorted(found)


def target(tool: str, scope: str = "project", root: Optional[str] = None) -> str:
    """The skills directory *tool* reads: in the project *root* (default: the current directory)
    or, with scope ``user``, below the home directory *root* (default: the user's). Each skill
    goes into the subdirectory of its name."""
    if tool not in TOOLS:
        raise ValueError("unknown tool %r; choose one of: %s" % (tool, ", ".join(TOOLS)))
    if scope not in ("project", "user"):
        raise ValueError("scope must be 'project' or 'user'")
    entry = TOOLS[tool]
    base = root or (os.getcwd() if scope == "project" else os.path.expanduser("~"))
    return os.path.join(base, *(entry.project if scope == "project" else entry.user).split("/"))


def _read(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def _copy(wanted: List[Tuple[str, bytes]], force: bool) -> str:
    """Write each (path, content) pair. ``"installed"``, ``"unchanged"`` or ``"updated"``; a file that
    differs raises ``FileExistsError`` before anything is written, unless *force*."""
    current = [_read(path) for path, _data in wanted]
    differing = [path for (path, data), now in zip(wanted, current) if now is not None and now != data]
    if differing and not force:
        raise FileExistsError("%s differs from this version of vRSI's file; use --force to replace it" % differing[0])
    if all(now == data for (_path, data), now in zip(wanted, current)):
        return "unchanged"
    for path, data in wanted:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
    return "updated" if differing else "installed"


def install(dest: str, force: bool = False) -> str:
    """Copy every skill into the skills directory *dest* (for example the one :func:`target`
    names), each into the subdirectory of its name.

    Returns ``"installed"``, ``"unchanged"`` or ``"updated"``. A file there that differs from a
    skill's is somebody's edit or another version: it raises ``FileExistsError`` before anything
    is written unless *force*, which replaces the skills' own files and leaves every other file alone.
    """
    wanted: List[Tuple[str, bytes]] = []
    for rel in skill_files():
        data = _read(os.path.join(SOURCE, *rel.split("/")))
        assert data is not None  # listed by skill_files() a moment ago
        wanted.append((os.path.join(dest, *rel.split("/")), data))
    return _copy(wanted, force)


def write_navigator(path: str = NAVIGATOR, force: bool = False) -> str:
    """Copy ``navigator.md`` to *path* (default: into the current directory), with the same answers
    and the same refusal of a differing file as :func:`install`."""
    data = _read(os.path.join(SOURCE, NAVIGATOR))
    assert data is not None  # part of the package
    return _copy([(path, data)], force)


def _manifest() -> Dict[str, Any]:
    return {"name": SKILL_NAME, "version": __version__, "description": DESCRIPTION}


def _plugin_files(kind: str) -> Tuple[str, Dict[str, Any]]:
    """For a plugin layout: the directory (relative to the output directory) that holds the plugin
    with its ``skills/`` directory, and the manifest files to write, by relative path."""
    plugin_dir = "plugins/" + SKILL_NAME
    entry = {"name": SKILL_NAME, "source": "./" + plugin_dir, "description": DESCRIPTION}
    if kind == "gemini":  # an extension is one directory; `gemini extensions install` takes it as it is
        return "", {"gemini-extension.json": _manifest()}
    if kind == "codex":
        return plugin_dir, {
            ".agents/plugins/marketplace.json": {
                "name": MARKETPLACE,
                "plugins": [{"name": SKILL_NAME, "source": {"source": "local", "path": "./" + plugin_dir},
                             "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                             "category": "Coding"}]},
            plugin_dir + "/.codex-plugin/plugin.json": dict(_manifest(), skills="./skills/", author=OWNER,
                                                           license="Apache-2.0"),
        }
    # Claude Code, and CodeBuddy Code (the engine of WorkBuddy), which uses the same two files under its own name
    folder = {"claude": ".claude-plugin", "codebuddy": ".codebuddy-plugin"}[kind]
    return plugin_dir, {
        folder + "/marketplace.json": {"name": MARKETPLACE, "owner": OWNER, "description": DESCRIPTION,
                                       "plugins": [entry]},
        "%s/%s/plugin.json" % (plugin_dir, folder): dict(_manifest(), author=OWNER, license="Apache-2.0"),
    }


def _kind(tool: str) -> str:
    kind = TOOLS[tool].plugin if tool in TOOLS else None
    if kind is None:
        raise ValueError("no plugin form for %r; tools with one: %s"
                         % (tool, ", ".join(t for t, e in TOOLS.items() if e.plugin)))
    return kind


def plugin_commands(tool: str, out: str) -> List[str]:
    """The commands of *tool* itself that install what :func:`write_plugin` wrote into *out*."""
    return [line.format(out=out) for line in PLUGIN_COMMANDS[_kind(tool)]]


def write_plugin(tool: str, out: str, force: bool = False) -> List[str]:
    """Write into the directory *out* what *tool* installs as a plugin (or extension): its manifest
    files and the skills. Returns the manifest paths written. Raises ``ValueError`` for a tool that
    has no plugin form for a skill; for those, :func:`install` is the whole integration."""
    plugin_dir, manifests = _plugin_files(_kind(tool))
    texts = {os.path.join(out, *rel.split("/")): (json.dumps(body, indent=2) + "\n").encode("utf-8")
             for rel, body in manifests.items()}
    if not force:
        for path, data in texts.items():
            if _read(path) not in (None, data):
                raise FileExistsError("%s exists with other content; use --force to replace it" % path)
    install(os.path.join(out, *plugin_dir.split("/"), "skills") if plugin_dir else os.path.join(out, "skills"), force)
    for path, data in texts.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
    return sorted(texts)
