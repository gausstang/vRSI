"""Adapter SDK: connect an RSI loop to vRSI in one small class.

An *adapter* sits beside a loop and reports what the loop did. It never takes
part in the loop. Subclass :class:`Adapter`, say what the adapter can see, and
write one ``on_...`` method per event of the loop::

    from vrsi.sdk import Adapter

    class MyLoopAdapter(Adapter):
        name = "my-loop"
        via = "callback"
        observes = ("artifact", "eval", "decision")

        def on_start(self, item_ids):
            self.dev = self.rec.item_index("dev", item_ids)

        def on_candidate(self, text, parent_text, results, accepted):
            parent = self.rec.artifact(parent_text, kind="prompt")
            cand = self.rec.artifact(text, kind="prompt", parents=[parent])
            self.rec.eval(cand, self.dev, results, metric="acc")
            self.rec.decide(cand, "accept" if accepted else "reject", base=parent, metric="acc")

    adapter = MyLoopAdapter("./vrsi-store")      # then call adapter.on_...() from the loop

The contract every adapter gets from the base class:

* **Bypass only.** The adapter records in observe mode. Every ``on_...`` method
  returns ``None`` whatever its body returns, so nothing flows back into the loop.
* **A failure never reaches the loop.** An exception inside an ``on_...`` method,
  or a store that cannot be opened, is logged and counted in :attr:`Adapter.errors`;
  the loop goes on. ``strict=True`` raises instead, for development and tests.
* **Declared reach.** ``observes`` (and ``roles`` for model calls) is written to
  the log as an ``adapter`` record. A viewer can then tell "this adapter cannot
  see that stage" from "nothing happened there".

:func:`vrsi.sdk.testing.check_adapter` tests an adapter against this contract.
Adapters shipped as separate packages register under the entry point group
``vrsi.adapters``; see :func:`installed` and :func:`load`.
"""

from __future__ import annotations

import functools
import inspect
import logging
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Type, Union

from ..core.recorder import Recorder
from ..core.schema import ADAPTER_VIA, MODEL_ROLES, NAME, OBSERVABLE_TYPES, Str

__all__ = ["Adapter", "installed", "load", "declared", "ENTRY_POINT_GROUP", "HOOK_PREFIX"]

log = logging.getLogger("vrsi")

#: Entry point group under which separately installed adapters register.
ENTRY_POINT_GROUP = "vrsi.adapters"
#: Methods whose name starts with this are the adapter's hooks: what the loop calls.
HOOK_PREFIX = "on_"
#: Recorder options an adapter decides itself; passing one is an error.
_FIXED_OPTIONS = ("mode", "reuse", "strict", "source")
_HOOK_MARK = "__vrsi_hook__"


def _as_hook(fn: Callable[..., Any]) -> Callable[..., None]:
    """Wrap one ``on_...`` method: no return value, and no exception unless ``strict``."""
    @functools.wraps(fn)
    def hook(self: "Adapter", *args: Any, **kwargs: Any) -> None:
        if self.rec is None:  # the store could not be opened; the adapter is switched off
            return
        try:
            fn(self, *args, **kwargs)
        except Exception:  # bypass rule: an adapter error never stops the loop unless strict; counted and logged
            self.errors += 1
            if self.strict:
                raise
            log.exception("vrsi: adapter %s failed in %s (loop continues)", self.name, fn.__name__)
    setattr(hook, _HOOK_MARK, True)
    return hook


class Adapter:
    """Base class of every vRSI adapter. See the module text for the contract.

    Class attributes a subclass sets:

    ``name``      a short identifier of the adapter, for example ``"my-loop"``
    ``via``       where it attaches: ``callback``, ``files``, ``protocol`` or ``api``
    ``observes``  record types it reports, out of ``artifact``, ``eval``, ``decision``,
                  ``model_call``, ``latent``
    ``roles``     optional, with ``model_call``: the roles whose calls it reports
    ``version``   optional version text
    ``source``    ``"obs"`` for an adapter that watches a running loop (default),
                  ``"imp"`` for one that reads what a finished loop left behind

    ``target`` is the directory of the store, or a :class:`vrsi.Recorder` that
    several adapters of one run share (the adapter then leaves closing it to its
    owner). Further keyword arguments go to the recorder: ``run``, ``name``,
    ``metrics``, ``labels``, ``seed``, ``background``, ``encrypt`` and so on.
    """

    name: str = ""
    version: Optional[str] = None
    via: str = "callback"
    observes: Sequence[str] = ()
    roles: Sequence[str] = ()
    source: str = "obs"

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        for attr, fn in list(vars(cls).items()):
            if not attr.startswith(HOOK_PREFIX) or not inspect.isfunction(fn):
                continue
            if inspect.iscoroutinefunction(fn) or inspect.isasyncgenfunction(fn) \
                    or inspect.isgeneratorfunction(fn):
                # such a method only runs when the loop awaits or iterates its result,
                # which would hand the loop a value and an exception path
                raise TypeError("%s.%s: a hook must be a plain method (no async, no yield)"
                                % (cls.__name__, attr))
            setattr(cls, attr, _as_hook(fn))

    @classmethod
    def declaration(cls) -> Dict[str, Any]:
        """What this adapter declares, as it is written to the log. Raises ``ValueError``
        when the class attributes are not a valid declaration."""
        errs: List[str] = []
        Str(NAME, 128).check(cls.name, "name", errs)
        if cls.via not in ADAPTER_VIA:
            errs.append("via: %r not one of %s" % (cls.via, ADAPTER_VIA))
        observes, roles = list(cls.observes), list(cls.roles)
        if isinstance(cls.observes, str) or not observes:
            errs.append("observes: list at least one of %s" % OBSERVABLE_TYPES)
        for label, vals, allowed in (("observes", observes, OBSERVABLE_TYPES),
                                     ("roles", roles, MODEL_ROLES)):
            bad = [v for v in vals if v not in allowed]
            if bad:
                errs.append("%s: %s not in %s" % (label, bad, allowed))
            if len(set(vals)) != len(vals):
                errs.append("%s: entries must be unique" % label)
        if roles and "model_call" not in observes:
            errs.append("roles: only allowed when observes lists model_call")
        if cls.source not in ("obs", "imp"):
            errs.append("source: %r not one of ('obs', 'imp')" % (cls.source,))
        for attr in dir(cls):
            if attr.startswith(HOOK_PREFIX) and callable(getattr(cls, attr)) \
                    and not getattr(getattr(cls, attr), _HOOK_MARK, False):
                errs.append("%s: hooks must be methods defined in a subclass of Adapter" % attr)
        if errs:
            raise ValueError("adapter %s: %s" % (cls.__name__, "; ".join(errs)))
        out: Dict[str, Any] = {"name": cls.name, "via": cls.via, "observes": observes}
        if cls.version:
            out["version"] = str(cls.version)
        if roles:
            out["roles"] = roles
        return out

    def __init__(self, target: Union[str, Recorder], *, strict: bool = False, **options: Any) -> None:
        #: ``False`` (default): failures are logged and counted. ``True``: they raise.
        self.strict = strict
        #: Number of failures of this adapter so far (hooks, opening and closing the store).
        self.errors = 0
        #: The recorder to write with inside hooks; ``None`` when the store could not be opened.
        self.rec: Optional[Recorder] = None
        self._owns_recorder = not isinstance(target, Recorder)
        try:
            decl = self.declaration()
            if isinstance(target, Recorder):
                if options:
                    raise ValueError("recorder options %s cannot be given with a shared recorder"
                                     % sorted(options))
                if target.mode != "observe":
                    raise ValueError("an adapter records beside the loop: the shared recorder "
                                     "must be in observe mode")
                rec = target
            else:
                fixed = sorted(k for k in options if k in _FIXED_OPTIONS)
                if fixed:
                    raise ValueError("the adapter sets %s itself" % fixed)
                # strict recorder: a failed write raises inside the hook, where it is
                # counted once and, unless this adapter is strict, kept away from the loop
                rec = Recorder(target, mode="observe", strict=True, source=self.source, **options)
            try:
                rec.declare_adapter(**decl)
            except Exception:  # the store is closed first, then the error is raised again
                if self._owns_recorder:
                    _close_quietly(rec)
                raise
            self.rec = rec
        except Exception:  # bypass rule: an adapter that cannot start never stops the loop unless strict; counted and logged
            self.errors += 1
            if strict:
                raise
            log.exception("vrsi: adapter %s could not start; it records nothing (loop continues)",
                          self.name or type(self).__name__)

    def watch(self, fn: Callable[..., Any], hook: Callable[..., None]) -> Callable[..., Any]:
        """Return *fn* wrapped so that each call is also reported to *hook*.

        For loops without callbacks: ``loop.evaluate = adapter.watch(loop.evaluate,
        adapter.on_evaluated)``. The wrapper calls ``fn`` first and returns its
        result unchanged; then ``hook(result, *args, **kwargs)`` is called. An
        exception raised by ``fn`` passes through and is not reported.
        """
        if not getattr(hook, _HOOK_MARK, False):
            raise TypeError("watch() needs one of this adapter's %s... methods as hook" % HOOK_PREFIX)

        @functools.wraps(fn)
        def watched(*args: Any, **kwargs: Any) -> Any:
            result = fn(*args, **kwargs)
            hook(result, *args, **kwargs)
            return result
        return watched

    def close(self) -> None:
        """Flush and close the store (a shared recorder is left to its owner)."""
        rec, self.rec = self.rec, None
        if rec is None or not self._owns_recorder:
            return
        try:
            rec.close()
        except Exception:  # bypass rule: an adapter error never stops the loop unless strict; counted and logged
            self.errors += 1
            if self.strict:
                raise
            log.exception("vrsi: adapter %s could not close its store", self.name)

    def __enter__(self) -> "Adapter":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def _close_quietly(rec: Recorder) -> None:
    try:
        rec.close()
    except Exception:  # the first error is the one reported; this one is logged
        log.exception("vrsi: could not close the store after a failed adapter start")


def declared(view: Any, run: str) -> Optional[Dict[str, Any]]:
    """What the adapters of *run* declared, merged: ``{"adapters", "observes", "roles"}``.

    ``observes`` is the sorted union of the declared record types; ``roles`` is the
    sorted union of declared model-call roles, or ``None`` when an adapter reports
    model calls without naming roles (then any role may appear). Returns ``None``
    for a run without any ``adapter`` record: nothing is known about its reach.
    """
    recs = view.adapters.get(run)
    if not recs:
        return None
    observes = set()
    roles: Optional[Set[str]] = set()
    for r in recs:
        observes.update(r["observes"])
        if "model_call" in r["observes"]:
            if "roles" not in r:
                roles = None
            elif roles is not None:
                roles.update(r["roles"])
    adapters = [{k: r[k] for k in ("name", "version", "via", "observes", "roles", "id", "seq", "src")
                 if k in r} for r in recs]
    return {"adapters": adapters, "observes": sorted(observes),
            "roles": sorted(roles) if roles is not None else None}


# -- separately installed adapters -------------------------------------------------------
def installed() -> List[Dict[str, str]]:
    """Adapters registered by installed packages under ``vrsi.adapters``.

    Reads package metadata only; no adapter code is imported or run. Each entry
    has ``name``, ``target`` (``module:Class``), ``package`` and ``package_version``.
    """
    from importlib import metadata
    out = []
    for dist in metadata.distributions():
        for ep in dist.entry_points:
            if ep.group == ENTRY_POINT_GROUP:
                out.append({"name": ep.name, "target": ep.value,
                            "package": str(dist.metadata["Name"]), "package_version": dist.version})
    return sorted(out, key=lambda e: (e["name"], e["package"]))


def load(name: str) -> Type[Adapter]:
    """Import and return the installed adapter class registered as *name*.

    This runs code of the package that registered the adapter, so call it only
    for a package you chose to install. Raises ``LookupError`` when no package,
    or more than one, registers the name.
    """
    import importlib
    found = [e for e in installed() if e["name"] == name]
    if not found:
        raise LookupError("no installed adapter named %r (see: vrsi adapter list)" % name)
    if len(found) > 1:
        raise LookupError("adapter name %r is registered by several packages: %s"
                          % (name, ", ".join(e["package"] for e in found)))
    module, _, attr = found[0]["target"].partition(":")
    obj: Any = importlib.import_module(module)
    for part in attr.split(".") if attr else ():
        obj = getattr(obj, part)
    if not (isinstance(obj, type) and issubclass(obj, Adapter)):
        raise TypeError("%s (package %s) is not a subclass of vrsi.sdk.Adapter"
                        % (found[0]["target"], found[0]["package"]))
    return obj
