"""The diagram of a run as its template describes it, filled with the run's records.

A run that was set up from a template (a ``template`` record) is drawn with the
stages, arrows and numbers of exactly that template version. The numbers are
plain facts of the records (:func:`vrsi.templates.stage_values`). The diagram
derived from the records alone (:mod:`vrsi.dashboard.flow`) stays beside it.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from .. import icons
from ..core.schema import OBSERVABLE_TYPES
from ..core.view import View
from ..sdk import declared
from ..templates import Template, default_library, load_version, stage_values
from .machine import run_records

__all__ = ["template_diagram", "recorded_template"]


def _icons(tpl: Template, library: str) -> Dict[str, Any]:
    """``{"images": {icon name: data address}, "problems": [...]}`` for the icons the
    stages of *tpl* use. A user's image that cannot be shown is listed as a problem and
    its stages get the default icon. A relative path is taken from the library directory."""
    own = {row["icon"]: row["path"] for row in tpl.icons}
    images: Dict[str, str] = {icons.DEFAULT: icons.builtin(icons.DEFAULT)}
    problems: List[Dict[str, str]] = []
    for name in sorted({row["icon"] for row in tpl.stages if row["icon"]}):
        if name in own:
            try:
                images[name] = icons.image(os.path.join(library, own[name]))
            except (OSError, ValueError) as exc:
                problems.append({"icon": name, "problem": str(exc.args[-1])})
        else:
            images[name] = icons.builtin(name)
    return {"images": images, "problems": problems}


def recorded_template(view: View, run: str, library: Optional[str] = None) -> Optional[Template]:
    """The exact template version *run* was set up with, when this machine holds it.
    ``None`` for a run without a ``template`` record and for a version that is not here."""
    held = view.templates.get(run)
    if not held:
        return None
    rec = held[-1]  # the newest record is the one in force
    return load_version(rec["template"], rec["hash"], library or default_library())


def template_diagram(view: View, index: Any, run: str, lang: str = "en", library: Optional[str] = None,
                     with_icons: bool = True, upto: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Diagram of *run* by its template, or ``None`` when the run has no ``template`` record.

    Returns ``{"run", "snapshot", "template", "hash", "found"}``. ``found`` is false
    when this machine does not hold the recorded version of the template; nothing is
    drawn from another version. Otherwise also ``name``, ``status``, ``nodes``,
    ``edges`` and, with *with_icons*, ``icons``. A node is the template's stage row
    with its texts in *lang* plus ``records``, ``recent`` (ids of its latest records),
    ``tiles`` (each with ``value``, ``of`` and its unit text) and ``reach``:
    ``declared`` when the run's adapters report the stage's record type, ``unseen``
    when they do not, ``None`` when the run has no adapter declaration or the record
    type is one vRSI writes itself. With *upto* the numbers are counted from the first
    *upto* records of the run only (:func:`vrsi.dashboard.machine.run_records`).
    """
    held = view.templates.get(run)
    if not held:
        return None
    rec = held[-1]  # the newest record is the one in force
    out: Dict[str, Any] = {"run": run, "snapshot": view.snapshot, "template": rec["template"],
                           "hash": rec["hash"], "found": False}
    root = library or default_library()
    tpl = load_version(rec["template"], rec["hash"], root)
    if tpl is None:
        return out
    reach = declared(view, run)
    values = stage_values(tpl, run_records(view, index, run, upto))
    nodes = []
    for row, got in zip(tpl.stages, values):
        node: Dict[str, Any] = {k: row[k] for k in ("stage", "record_type", "where", "expected")}
        node.update(label=tpl.label(row["label"], lang), icon=row["icon"] or icons.DEFAULT,
                    x=float(row["x"]), y=float(row["y"]), records=got["records"], recent=got["recent"],
                    tiles=[{"metric": t["metric"], "field": t["field"], "value": t["value"], "of": t["of"],
                            "unit": tpl.label(t["unit"], lang) if t["unit"] else ""} for t in got["tiles"]],
                    reach=None)
        if reach is not None and row["record_type"] in OBSERVABLE_TYPES:
            node["reach"] = "declared" if row["record_type"] in reach["observes"] else "unseen"
        nodes.append(node)
    out.update(found=True, name=tpl.label(tpl.meta["name"], lang), status=tpl.meta.get("status", ""),
               nodes=nodes,
               edges=[{"from": e["from"], "to": e["to"], "kind": e["kind"],
                       "label": tpl.label(e["label"], lang) if e["label"] else ""} for e in tpl.edges])
    if with_icons:
        out["icons"] = _icons(tpl, root)
        for node in nodes:  # a user's image that could not be read: the default icon
            if node["icon"] not in out["icons"]["images"]:
                node["icon"] = icons.DEFAULT
    return out
