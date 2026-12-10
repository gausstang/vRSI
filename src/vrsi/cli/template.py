"""``vrsi template``: list, inspect, copy, import, export and use templates."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Callable, List

from .. import i18n
from ..i18n import tr as _
from ..templates import (
    Template,
    TemplateError,
    attach,
    default_library,
    listing,
    load,
    read_file,
    resolve,
    save,
    stage_values,
    versions,
    write_file,
)
from .common import EXIT_ERROR, EXIT_FAIL, EXIT_OK, key_options, open_store, read_policy, read_secret


def _problems(exc: TemplateError) -> None:
    for section, row, column, message in exc.problems:
        where = " ".join(filter(None, ["[%s]" % section if section else "",
                                       _("row %d") % row if row else "", column]))
        print("%s%s" % (where + ": " if where else "", message), file=sys.stderr)
    print(_("template not valid: %d problems") % len(exc.problems), file=sys.stderr)


def _source_lines(sources: List[Any], store: str, run: str) -> List[str]:
    """One line per source: where its adapter is and what the user does next."""
    out = []
    for s in sources:
        head = "%-14s %-16s " % (s["source"], s["adapter"])
        if s["state"] == "builtin":
            text = _("built in")
            if "command" in s:
                text += "; " + _("run: %s") % s["command"].format(store=store, run=run)
            elif s["via"] == "callback":
                text += "; " + _("in Python: vrsi.attach(...).adapter(%r)") % s["source"]
            else:
                text += "; " + _("the loop records through the Recorder itself")
        elif s["state"] == "installed":
            text = _("installed with %s %s; loaded only when named in allow=") % (s["package"], s["package_version"])
        elif s["state"] == "mismatch":
            text = _("built in, but it does not attach via %s") % s["via"]
        else:
            text = _("no adapter on this machine; start one with: %s") % s["hint"]
            if s["required"] == "no":
                text += " " + _("(optional source)")
        out.append(head + text)
    return out


def cmd_list(a: argparse.Namespace) -> int:
    rows = listing(a.library)
    if a.json:
        print(json.dumps(rows, indent=2))
        return EXIT_OK
    lang = i18n.active()
    for row in rows:
        tpl = load(row["id"], a.library)
        origin = _("built in") if row["origin"] == "builtin" else _("yours, %s versions") % row["versions"]
        print("%-16s %-14s %s  (%s)" % (row["id"], tpl.meta.get("status", ""),
                                         tpl.label(tpl.meta["name"], lang), origin))
    print(_("your templates are kept in %s") % (a.library or default_library()))
    return EXIT_OK


def cmd_show(a: argparse.Namespace) -> int:
    tpl = load(a.id, a.library)
    sources = resolve(tpl)
    values = None
    if a.store:
        from ..core.trace import LogIndex
        index = LogIndex(open_store(a))
        values = {v["stage"]: v for v in stage_values(
            tpl, (loc["rec"] for loc in index.loc.values() if loc["rec"].get("run") == a.run))}
    if a.json:
        print(json.dumps({"id": tpl.id, "hash": tpl.hash, "meta": tpl.meta, "sources": sources,
                          "stages": tpl.stages, "edges": tpl.edges, "tiles": tpl.tiles,
                          "values": values and list(values.values())},
                         indent=2, ensure_ascii=False))
        return EXIT_OK
    lang = i18n.active()
    print("%s  %s" % (tpl.id, tpl.label(tpl.meta["name"], lang)))
    print("sha256:%s" % tpl.hash)
    for key in ("family", "status", "tested_with"):
        if tpl.meta.get(key):
            print("%s: %s" % (key, tpl.meta[key]))
    print(_("sources:"))
    for line in _source_lines(sources, a.store or "STORE", a.run or "RUN"):
        print("  " + line)
    print(_("stages:"))
    for row in tpl.stages:
        line = "  %-12s %-28s %s%s" % (row["stage"], tpl.label(row["label"], lang), row["record_type"],
                                       " [%s]" % row["where"] if row["where"] else "")
        if values is not None:
            got = values[row["stage"]]
            line += "  " + _("%d records") % got["records"]
            for tile in got["tiles"]:
                if tile["metric"] != "count" and tile["value"] is not None:
                    name = tpl.label(tile["unit"], lang) if tile["unit"] else "%s(%s)" % (tile["metric"], tile["field"])
                    line += "; %s = %.6g" % (name, tile["value"])
        print(line.rstrip())
    return EXIT_OK


def cmd_validate(a: argparse.Namespace) -> int:
    try:
        tpl = read_file(a.file)
    except TemplateError as exc:
        _problems(exc)
        return EXIT_FAIL
    print(_("valid: template %s, sha256:%s") % (tpl.id, tpl.hash))
    return EXIT_OK


def _saved(tpl: Template, library: Any) -> int:
    before = len(versions(tpl.id, library))
    path = save(tpl, library)
    after = len(versions(tpl.id, library))
    print((_("saved %s as version %d: %s") % (tpl.id, after, path)) if after > before
          else _("unchanged: %s is already the current version of %s") % (path, tpl.id))
    return EXIT_OK


def cmd_new(a: argparse.Namespace) -> int:
    if versions(a.id, a.library):
        print(_("error: %s") % (_("you already have a template named %s; change it with export and import") % a.id),
              file=sys.stderr)
        return EXIT_ERROR
    try:
        return _saved(load(a.base, a.library).with_id(a.id), a.library)
    except TemplateError as exc:
        _problems(exc)
        return EXIT_FAIL


def cmd_import(a: argparse.Namespace) -> int:
    try:
        tpl = read_file(a.file)
    except TemplateError as exc:
        _problems(exc)
        return EXIT_FAIL
    return _saved(tpl, a.library)


def cmd_export(a: argparse.Namespace) -> int:
    if os.path.exists(a.file):
        print(_("error: %s") % (_("%s exists; choose another file name") % a.file), file=sys.stderr)
        return EXIT_ERROR
    write_file(load(a.id, a.library), a.file)
    print(_("wrote %s") % a.file)
    return EXIT_OK


def cmd_use(a: argparse.Namespace) -> int:
    with attach(a.id, a.store, run=a.run, library=a.library, passphrase=read_secret(a),
                zero_trust=read_policy(a)) as got:
        print(_("run %s is set up from template %s (sha256:%s)") % (a.run, got.template.id, got.template.hash[:12]))
        for line in _source_lines(got.sources, a.store, a.run):
            print("  " + line)
        missing = [s for s in got.missing if s["required"] == "yes"]
    if missing:
        print(_("%d required sources have no adapter yet; the run records what the others report")
              % len(missing))
    return EXIT_OK


def _reporting_unknown(fn: Callable[[argparse.Namespace], int]) -> Callable[[argparse.Namespace], int]:
    """*fn*, with a template that does not exist reported as an error instead of a traceback."""
    def run(a: argparse.Namespace) -> int:
        try:
            return fn(a)
        except LookupError as exc:
            print(_("error: %s") % exc.args[0], file=sys.stderr)
            return EXIT_ERROR
    return run


def register(sub: Any) -> None:
    """Add ``vrsi template`` and its actions to the command parser."""
    tp = sub.add_parser("template", help=_("templates: how one kind of RSI loop is connected and shown"))
    tsub = tp.add_subparsers(dest="template_cmd", metavar="<action>")

    def action(name: str, help_: str, fn: Any) -> argparse.ArgumentParser:
        sp: argparse.ArgumentParser = tsub.add_parser(name, help=help_, description=help_)
        sp.add_argument("--library", help=_("directory of your templates (else VRSI_TEMPLATES or the default)"))
        sp.set_defaults(fn=_reporting_unknown(fn))
        return sp

    sp = action("list", _("list the built-in templates and yours"), cmd_list)
    sp.add_argument("--json", action="store_true")
    sp = action("show", _("show a template: sources, adapters on this machine, stages"), cmd_show)
    sp.add_argument("id", help=_("identifier of the template"))
    sp.add_argument("--store", help=_("with --run: also show the numbers of that run's records"))
    sp.add_argument("--run")
    sp.add_argument("--json", action="store_true")
    key_options(sp)
    sp = action("validate", _("check a template file without saving it"), cmd_validate)
    sp.add_argument("file")
    sp = action("new", _("start your own template as a copy of another"), cmd_new)
    sp.add_argument("id", help=_("identifier of the new template"))
    sp.add_argument("--from", dest="base", default="generic",
                    help=_("template to copy (default: generic)"))
    sp = action("import", _("check a template file and save it as a new version in your library"), cmd_import)
    sp.add_argument("file")
    sp = action("export", _("write a template to a CSV file, to edit it in a spreadsheet or pass it on"), cmd_export)
    sp.add_argument("id", help=_("identifier of the template"))
    sp.add_argument("file")
    sp = action("use", _("set up a run from a template: records the template and what its sources report"),
                cmd_use)
    sp.add_argument("id", help=_("identifier of the template"))
    sp.add_argument("store", help=_("path to a vRSI store directory"))
    sp.add_argument("--run", required=True)
    key_options(sp)
