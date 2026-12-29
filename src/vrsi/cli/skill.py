"""``vrsi skill``: put the vRSI Agent Skills where a coding tool reads them, write them as that tool's plugin,
or write ``navigator.md``, the one file for any assistant."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from .. import skill
from ..i18n import tr as _
from .common import EXIT_ERROR, EXIT_OK, EXIT_USAGE


def cmd_list(a: argparse.Namespace) -> int:
    if a.json:
        print(json.dumps([dict(entry._asdict(), tool=name) for name, entry in skill.TOOLS.items()], indent=2))
        return EXIT_OK
    print("%-12s %-28s %-20s %-26s %s" % ("TOOL", "", _("in a project"), _("for the user"), _("plugin")))
    for name, entry in skill.TOOLS.items():
        print("%-12s %-28s %-20s %-26s %s" % (name, entry.label, entry.project, "~/" + entry.user,
                                              _("yes") if entry.plugin else "-"))
    return EXIT_OK


def cmd_install(a: argparse.Namespace) -> int:
    if (a.tool is None) == (a.to is None):
        print(_("error: %s") % _("name a tool, or a skills directory with --to (not both)"), file=sys.stderr)
        return EXIT_USAGE
    try:
        dest = a.to or skill.target(a.tool, "user" if a.user else "project", a.root)
        state = skill.install(dest, a.force)
    except FileExistsError as exc:
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_ERROR
    print({"installed": _("installed the skills: %s"), "updated": _("replaced the skills: %s"),
           "unchanged": _("already this version of the skills: %s")}[state] % dest)
    for name in skill.SKILLS:
        print("  " + os.path.join(dest, name))
    return EXIT_OK


def cmd_navigator(a: argparse.Namespace) -> int:
    try:
        state = skill.write_navigator(a.to, a.force)
    except FileExistsError as exc:
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_ERROR
    print({"installed": _("wrote %s"), "updated": _("replaced %s"),
           "unchanged": _("already this version of navigator.md: %s")}[state] % a.to)
    print(_("tell the coding assistant to read it, for example with one line in AGENTS.md or CLAUDE.md"))
    return EXIT_OK


def cmd_plugin(a: argparse.Namespace) -> int:
    try:
        written = skill.write_plugin(a.tool, a.out, a.force)
    except FileExistsError as exc:
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_ERROR
    for path in written:
        print(_("wrote %s") % path)
    print(_("to install it, run:"))
    for line in skill.plugin_commands(a.tool, os.path.abspath(a.out)):
        print("  " + line)
    return EXIT_OK


def register(sub: Any) -> None:
    """Add ``vrsi skill`` and its actions to the command parser."""
    kp = sub.add_parser("skill", help=_("the vRSI skills for coding assistants: install them for a tool or write a plugin"))
    ksub = kp.add_subparsers(dest="skill_cmd", metavar="<action>")
    help_ = _("list the coding tools and the directories they read skills from")
    sp = ksub.add_parser("list", help=help_, description=help_)
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_list)
    help_ = _("copy the skills into the directory a coding tool reads (default: inside the current project)")
    sp = ksub.add_parser("install", help=help_, description=help_)
    sp.add_argument("tool", nargs="?", choices=list(skill.TOOLS))
    sp.add_argument("--user", action="store_true",
                    help=_("install for the user (below the home directory) instead of the project"))
    sp.add_argument("--root", help=_("the project directory, or with --user the home directory (default: the real one)"))
    sp.add_argument("--to", help=_("instead of a tool: any skills directory; each skill goes into the subdirectory of its name"))
    sp.add_argument("--force", action="store_true", help=_("replace files of the skills that differ"))
    sp.set_defaults(fn=cmd_install)
    help_ = _("write navigator.md: the one file that tells any coding assistant how to use vRSI")
    sp = ksub.add_parser("navigator", help=help_, description=help_)
    sp.add_argument("--to", default=skill.NAVIGATOR,
                    help=_("file to write (default: navigator.md in the current directory)"))
    sp.add_argument("--force", action="store_true", help=_("replace the file if it differs"))
    sp.set_defaults(fn=cmd_navigator)
    help_ = _("write the skills as a plugin (or extension) that the tool installs with its own command")
    sp = ksub.add_parser("plugin", help=help_, description=help_)
    sp.add_argument("tool", choices=[name for name, entry in skill.TOOLS.items() if entry.plugin])
    sp.add_argument("out", help=_("directory to write into (created if missing)"))
    sp.add_argument("--force", action="store_true", help=_("replace files of the skills that differ"))
    sp.set_defaults(fn=cmd_plugin)
