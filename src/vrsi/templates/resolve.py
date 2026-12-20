"""From a template's ``[sources]`` to adapters on this machine, and :func:`attach`.

A template names adapters; it never installs or downloads one. For every source
this module says where the adapter is: shipped with vRSI (``builtin``), registered
by a separately installed package (``installed``) or absent (``missing``). An
installed adapter is code of another package, so :func:`attach` loads it only
when the caller names it in ``allow``.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Union

from .. import sdk
from ..adapters import autoresearch, gepa, hf, lm_eval, openevolve, peft, penguin, scalars, shinka, train_dir, verl
from ..core.recorder import Recorder
from ..hooks import claude_code
from .format import Template
from .library import load

__all__ = ["attach", "Attached", "resolve", "BUILTIN", "RECORD_API"]

#: Adapter name of a loop that calls the record interface itself (``via`` is ``api``).
RECORD_API = "record-api"
#: Adapters shipped with vRSI: how each one is used. ``make`` builds the object a
#: framework takes; ``command`` is what the user runs for adapters that work from a
#: command, with ``{store}`` and ``{run}`` filled in.
BUILTIN: Dict[str, Dict[str, Any]] = {
    RECORD_API: {"via": "api"},
    gepa.GepaAdapter.name: {"via": "callback", "make": gepa.GepaAdapter},
    hf.ADAPTER_NAME: {"via": "callback", "make": hf.trainer_callback},
    peft.ADAPTER_NAME: {"via": "files", "command": "vrsi import-adapter {store} DIR --run {run}"},
    train_dir.ADAPTER_NAME: {"via": "files", "command": "vrsi import-train {store} DIR --run {run}"},
    scalars.ADAPTER_NAME: {"via": "files", "command": "vrsi import-scalars {store} FILE --run {run}"},
    lm_eval.ADAPTER_NAME: {"via": "files", "command": "vrsi import-lm-eval {store} FILE --run {run} "
                                                      "--artifact ID --split SPLIT"},
    autoresearch.ADAPTER_NAME: {"via": "files", "command": "vrsi import-autoresearch {store} FILE --run {run}"},
    penguin.ADAPTER_NAME: {"via": "files", "command": "vrsi import-penguin {store} FILE --run {run}"},
    openevolve.ADAPTER_NAME: {"via": "files", "command": "vrsi import-openevolve {store} CHECKPOINT --run {run}"},
    shinka.ADAPTER_NAME: {"via": "files", "command": "vrsi import-shinka {store} programs.sqlite --run {run}"},
    verl.ADAPTER_NAME: {"via": "files", "command": "vrsi import-verl {store} DIR --run {run}"},
    claude_code.HARNESS: {"via": "callback", "command": "vrsi hook claude-code {store} --run {run} --settings"},
}


_PY_TYPES: Dict[str, Any] = {"str": str, "path": str, "int": int, "float": (int, float), "bool": bool}


def _from_cell(typ: str, cell: str) -> Any:
    """A ``default`` cell as the Python value of its parameter type."""
    if typ == "bool":
        return cell == "yes"
    return {"int": int, "float": float}.get(typ, str)(cell)


def resolve(template: Template) -> List[Dict[str, Any]]:
    """One entry per source of *template*: the source row plus ``state`` (``builtin``,
    ``installed``, ``missing`` or ``mismatch`` when the adapter attaches in another
    way than the template says) and, depending on the state, ``command`` (what to
    run), ``package`` and ``package_version``, or ``hint`` (how to write the adapter)."""
    installed = {e["name"]: e for e in sdk.installed()}
    out = []
    for row in template.sources:
        entry: Dict[str, Any] = dict(row)
        name = row["adapter"]
        if name in BUILTIN:
            entry["state"] = "builtin" if BUILTIN[name]["via"] == row["via"] else "mismatch"
            if "command" in BUILTIN[name]:
                entry["command"] = BUILTIN[name]["command"]
        elif name in installed:
            entry.update(state="installed", package=installed[name]["package"],
                         package_version=installed[name]["package_version"])
        else:
            entry.update(state="missing", hint="vrsi adapter new %s --via %s" % (name, row["via"]))
        out.append(entry)
    return out


class Attached:
    """A run set up from a template: its recorder and the adapters of its sources.

    ``rec`` is the run's :class:`~vrsi.Recorder` in observe mode. ``sources`` is
    :func:`resolve` for the template. ``missing`` lists the sources without an
    adapter on this machine; the run still records what the other sources report.
    """

    def __init__(self, template: Template, rec: Recorder, allow: Sequence[str]) -> None:
        self.template = template
        self.rec = rec
        self.sources = resolve(template)
        self.missing = [s for s in self.sources if s["state"] == "missing"]
        self._allow = tuple(allow)
        self._made: List[Any] = []

    def adapter(self, source: str, **params: Any) -> Any:
        """The object that connects *source* to the loop: for a built-in callback
        adapter what the framework takes (for ``hf-trainer`` a ``TrainerCallback``),
        for an installed adapter an instance of its :class:`vrsi.sdk.Adapter` class.
        *params* go to the adapter. Raises ``LookupError`` for a source that has no
        such object, and ``PermissionError`` for an installed adapter not in ``allow``.
        """
        entry = next((s for s in self.sources if s["source"] == source), None)
        if entry is None:
            raise LookupError("template %s has no source %r" % (self.template.id, source))
        name = entry["adapter"]
        if entry["state"] == "builtin" and "make" in BUILTIN[name]:
            make: Callable[..., Any] = BUILTIN[name]["make"]
            return make(self.rec, **self._params(source, params))
        if entry["state"] == "installed":
            if name not in self._allow:
                raise PermissionError(
                    "adapter %r is code of the package %s %s; pass allow=[%r] to attach() to load it"
                    % (name, entry["package"], entry["package_version"], name))
            made = sdk.load(name)(self.rec, **self._params(source, params))
            self._made.append(made)
            return made
        if entry["state"] == "missing":
            raise LookupError("no adapter %r on this machine; start one with: %s" % (name, entry["hint"]))
        raise LookupError("source %r (adapter %s) gives no object: %s"
                          % (source, name, entry.get("command", "the loop calls the recorder itself")))

    def _params(self, source: str, given: Dict[str, Any]) -> Dict[str, Any]:
        """*given* checked against the ``[params]`` rows of *source*, defaults filled in."""
        rows = {r["param"]: r for r in self.template.params if r["source"] == source}
        unknown = sorted(set(given) - set(rows))
        if unknown:
            raise TypeError("source %r takes no parameter %s (template %s defines: %s)"
                            % (source, ", ".join(unknown), self.template.id, ", ".join(rows) or "none"))
        out = dict(given)
        for name, row in rows.items():
            if name in out:
                if not isinstance(out[name], _PY_TYPES[row["type"]]) or (
                        row["type"] != "bool" and isinstance(out[name], bool)):
                    raise TypeError("parameter %r of source %r must be %s" % (name, source, row["type"]))
            elif row["default"]:
                out[name] = _from_cell(row["type"], row["default"])
            elif row["required"] == "yes":
                raise TypeError("source %r needs the parameter %r" % (source, name))
        return out

    def close(self) -> None:
        for made in self._made:
            made.close()
        self.rec.close()

    def __enter__(self) -> "Attached":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def attach(template: Union[str, Template], store: str, *, run: str, library: Optional[str] = None,
           allow: Sequence[str] = (), **options: Any) -> Attached:
    """Set up run *run* in *store* from a template and return its :class:`Attached`.

    Writes the ``template`` record (which template, which version) and, for every
    source the loop reports itself (``via`` ``api``), the ``adapter`` record with
    what the template says that source reports. *options* go to the
    :class:`~vrsi.Recorder`, which always records in observe mode here.
    """
    tpl = load(template, library) if isinstance(template, str) else template
    rec = Recorder(store, run=run, mode="observe", **options)
    rec.declare_template(tpl.id, tpl.hash)
    for row in tpl.sources:
        if row["via"] == "api":
            rec.declare_adapter(row["adapter"], via="api", observes=row["observes"].split(),
                                roles=row["roles"].split())
    return Attached(tpl, rec, allow)
