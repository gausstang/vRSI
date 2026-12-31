"""Test kit for adapters: does an adapter keep the contract of :mod:`vrsi.sdk`?

Give :func:`check_adapter` the adapter class and a function that runs your loop
once, with or without an adapter, and returns what the loop itself produced::

    from vrsi.sdk.testing import check_adapter

    def run_loop(adapter):            # adapter is None or an instance of MyLoopAdapter
        return my_loop(seed=0, adapter=adapter)       # plain data that supports ==

    check_adapter(MyLoopAdapter, run_loop).assert_ok()

The loop must be repeatable (same seed, no wall-clock or network dependence),
because the kit compares runs. It runs the loop several times:

================================  =================================================
check                             what must hold
================================  =================================================
``declaration``                   the class attributes are a valid declaration
``loop_repeatable``               two runs without adapter return equal results
``same_result``                   the run with the adapter returns the same result
``no_errors``                     the adapter started and counted no failure
``log_valid``                     the written store passes ``vrsi verify``
``declared_types``                it wrote every record type (and model-call role) it
                                  declares, and none it does not declare
``numbers_match``                 the log holds the counts and means the loop reports
                                  (only with ``expect``)
``survives_write_failure``        with every write failing, and with writes failing
                                  from the middle of the run on: same result, no
                                  exception, failures counted
``survives_missing_store``        with a store that cannot be opened: same result
``no_network``                    the adapter adds no network connection or name
                                  lookup beyond the machine itself
================================  =================================================

Nothing here needs pytest; :meth:`Report.assert_ok` raises ``AssertionError``.
"""

from __future__ import annotations

import contextlib
import functools
import logging
import os
import socket
import tempfile
import time
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple, Type

from ..core.recorder import _secret
from ..core.store import Store
from . import Adapter

__all__ = ["check_adapter", "Report", "Check", "CHECKS"]

CHECKS = ("declaration", "loop_repeatable", "same_result", "no_errors", "log_valid",
          "declared_types", "numbers_match", "survives_write_failure",
          "survives_missing_store", "no_network")
#: Record types vRSI writes on its own account; they are outside ``observes``.
_BOOKKEEPING = ("run", "env", "adapter", "item_index", "stats")
_EXPECT_KEYS = ("records", "verdicts", "means")
_LOCAL_HOSTS = ("localhost", "::1", "")


class Check:
    """Outcome of one check: ``ok`` is ``True``, ``False`` or ``None`` (not run)."""

    def __init__(self, name: str, ok: Optional[bool], detail: str = "") -> None:
        self.name, self.ok, self.detail = name, ok, detail

    def __repr__(self) -> str:
        return "Check(%r, %r, %r)" % (self.name, self.ok, self.detail)


class Report:
    """All checks of one :func:`check_adapter` call, in the order of :data:`CHECKS`."""

    def __init__(self) -> None:
        self.checks: List[Check] = []
        #: Wall time of one loop run without (``"plain"``) and with (``"adapter"``) the adapter.
        self.seconds: Dict[str, float] = {}

    def _add(self, name: str, ok: Optional[bool], detail: str = "") -> None:
        self.checks.append(Check(name, ok, detail))

    def _finish(self) -> "Report":
        """Order the checks as in :data:`CHECKS`; a check that was not reached is ``None``."""
        got = {c.name: c for c in self.checks}
        self.checks = [got.get(n) or Check(n, None, "not run") for n in CHECKS]
        return self

    @property
    def failed(self) -> List[Check]:
        return [c for c in self.checks if c.ok is False]

    @property
    def ok(self) -> bool:
        """No check failed, and the checks that compare runs were all reached."""
        return not self.failed and all(c.ok for c in self.checks if c.name != "numbers_match")

    def __getitem__(self, name: str) -> Check:
        for c in self.checks:
            if c.name == name:
                return c
        raise KeyError(name)

    def __str__(self) -> str:
        mark = {True: "pass", False: "FAIL", None: "skip"}
        lines = ["%-24s %s%s" % (c.name, mark[c.ok], ("  " + c.detail) if c.detail else "")
                 for c in self.checks]
        if "plain" in self.seconds and "adapter" in self.seconds:
            lines.append("one loop run: %.3f s without the adapter, %.3f s with it"
                         % (self.seconds["plain"], self.seconds["adapter"]))
        return "\n".join(lines)

    def assert_ok(self) -> "Report":
        if not self.ok:
            raise AssertionError("adapter contract not met:\n%s" % self)
        return self


class _NetWatch:
    """Counts connections and name lookups that leave the machine while it is active.
    It only counts; the calls go through unchanged."""

    def __init__(self) -> None:
        self.seen: List[str] = []
        self._saved: List[Tuple[Any, str, Any]] = []

    @staticmethod
    def _remote(host: Any) -> bool:
        if isinstance(host, bytes):
            host = host.decode("ascii", "replace")
        return isinstance(host, str) and host not in _LOCAL_HOSTS and not host.startswith("127.")

    def _note(self, what: str, host: Any) -> None:
        if self._remote(host):
            self.seen.append("%s %s" % (what, host))

    def __enter__(self) -> "_NetWatch":
        watch = self

        def patch(owner: Any, attr: str, host_of: Callable[..., Any]) -> None:
            orig = getattr(owner, attr)

            def counted(*args: Any, **kwargs: Any) -> Any:
                watch._note(attr, host_of(*args))
                return orig(*args, **kwargs)
            self._saved.append((owner, attr, orig))
            setattr(owner, attr, counted)

        def peer(_sock: Any, address: Any = None, *_rest: Any) -> Any:
            # (host, port[, ...]) for IP sockets; a path (str/bytes) for local sockets
            return address[0] if isinstance(address, tuple) and address else None

        patch(socket.socket, "connect", peer)
        patch(socket.socket, "connect_ex", peer)
        patch(socket, "getaddrinfo", lambda host=None, *_rest: host)
        return self

    def __exit__(self, *exc: Any) -> None:
        while self._saved:
            owner, attr, orig = self._saved.pop()
            setattr(owner, attr, orig)


def _fail_writes(adapter: Adapter, after: int) -> None:
    """Make every write of *adapter* fail once *after* more records were written."""
    assert adapter.rec is not None
    writer = adapter.rec._writer
    real = writer.append
    left = [after]

    def append(*args: Any, **kwargs: Any) -> Any:
        if left[0] <= 0:
            raise OSError("injected by vrsi.sdk.testing: the disk refuses the write")
        left[0] -= 1
        return real(*args, **kwargs)
    writer.append = append  # type: ignore[method-assign]


@contextlib.contextmanager
def _expected_failures() -> Iterator[None]:
    """Silence vRSI's log while the kit makes the adapter fail on purpose: those
    tracebacks are the expected outcome and would bury the report."""
    logger = logging.getLogger("vrsi")  # the parent of every module's logger: its level holds for them all
    was = logger.level
    logger.setLevel(logging.CRITICAL + 1)
    try:
        yield
    finally:
        logger.setLevel(was)


@contextlib.contextmanager
def _stores(workdir: Optional[str]) -> Iterator[str]:
    """Yields the directory that holds the stores of one kit run; removes it when temporary."""
    if workdir is not None:
        os.makedirs(workdir, exist_ok=True)
        yield workdir
        return
    with tempfile.TemporaryDirectory(prefix="vrsi-adapter-check-") as tmp:
        yield tmp


def check_adapter(adapter_cls: Type[Adapter], run_loop: Callable[[Optional[Adapter]], Any], *,
                  expect: Optional[Callable[[Any], Dict[str, Any]]] = None,
                  options: Optional[Dict[str, Any]] = None,
                  workdir: Optional[str] = None) -> Report:
    """Run *run_loop* with and without *adapter_cls* and check the adapter contract.

    ``run_loop(adapter)`` runs the loop once and returns the loop's own outcome as
    plain data. ``adapter`` is ``None`` or a started adapter; the kit closes it.

    ``expect(result)`` turns the loop's outcome into what the log must hold; any of
    ``{"records": {record type: count}, "verdicts": {verdict: count}, "means":
    [mean of each recorded evaluation, in order]}``.

    ``options`` are keyword arguments for the adapter (for example ``run`` or
    ``metrics``). ``workdir`` keeps the written stores there for inspection;
    by default they go to a temporary directory that is removed.
    """
    report = Report()
    with _stores(workdir) as root:
        _run_checks(report, adapter_cls, run_loop, expect, dict(options or {}), root)
    return report._finish()


def _run_checks(report: Report, adapter_cls: Type[Adapter],
                run_loop: Callable[[Optional[Adapter]], Any],
                expect: Optional[Callable[[Any], Dict[str, Any]]],
                options: Dict[str, Any], root: str) -> None:
    try:
        decl = adapter_cls.declaration()
    except ValueError as exc:
        report._add("declaration", False, str(exc))
        return
    report._add("declaration", True)

    try:
        with _NetWatch() as net_plain:
            t0 = time.perf_counter()
            plain = run_loop(None)
            report.seconds["plain"] = time.perf_counter() - t0
        again = run_loop(None)
    except Exception as exc:  # the test kit reports any failure of the customer's loop as a finding
        report._add("loop_repeatable", False, "the loop failed without any adapter: %r" % (exc,))
        return
    if plain != again:
        report._add("loop_repeatable", False, "two runs without adapter differ; fix the seed, "
                                              "the other checks compare runs")
        return
    report._add("loop_repeatable", True)

    adapter_root: Optional[str] = None  # where the latest adapter really wrote

    def run_with(store: str, prepare: Optional[Callable[[Adapter], None]] = None,
                 ) -> Tuple[Any, Optional[BaseException], Adapter, Optional[str]]:
        """One loop run with a new adapter: (result, exception, adapter, its run id)."""
        adapter = adapter_cls(store, **options)
        run = adapter.rec.run if adapter.rec is not None else None
        nonlocal adapter_root
        adapter_root = adapter.rec.store.root if adapter.rec is not None else None
        if prepare is not None and adapter.rec is not None:
            prepare(adapter)
        result, raised = None, None
        try:
            result = run_loop(adapter)
        except Exception as exc:  # the test kit must see whatever the adapter raises; it is reported below
            raised = exc
        adapter.close()
        return result, raised, adapter, run

    def same(result: Any, raised: Optional[BaseException]) -> Tuple[bool, str]:
        if raised is not None:
            return False, "an exception reached the loop: %r" % (raised,)
        if result != plain:
            return False, "the loop's result differs from the run without adapter"
        return True, ""

    # the normal run
    store = os.path.join(root, "normal")
    with _NetWatch() as net_adapter:
        t0 = time.perf_counter()
        result, raised, adapter, run = run_with(store)
        report.seconds["adapter"] = time.perf_counter() - t0
    report._add("same_result", *same(result, raised))
    if run is None:
        report._add("no_errors", False, "the adapter could not start (see the log output)")
        return
    report._add("no_errors", adapter.errors == 0,
                "" if adapter.errors == 0 else "%d failure(s) counted in adapter.errors" % adapter.errors)

    assert adapter_root is not None
    st = Store(adapter_root, _secret(options.get("passphrase")))
    ver = st.verify()
    report._add("log_valid", ver.ok, "; ".join(ver.errors[:3]))
    records = [r for r in st.records(run=run) if r.get("run") == run]
    report._add("declared_types", *_declared_types(decl, records))
    if expect is not None:
        report._add("numbers_match", *_numbers_match(expect, plain, records))
    written = len(records)

    # failing writes: from the first record of the loop on, and from the middle of the run on
    setup = sum(1 for r in records if r["t"] in ("run", "env", "adapter"))
    problems = []
    for label, after in (("every write", 0), ("from the middle", (written - setup) // 2)):
        with _expected_failures():
            result, raised, adapter, _run = run_with(os.path.join(root, "fail-%d" % after),
                                                     functools.partial(_fail_writes, after=after))
        ok, why = same(result, raised)
        if not ok:
            problems.append("%s: %s" % (label, why))
        elif adapter.errors == 0:
            problems.append("%s: no failure was counted, so the adapter wrote nothing there" % label)
    report._add("survives_write_failure", not problems, "; ".join(problems))

    # a store that cannot be opened: its path is an ordinary file
    blocked = os.path.join(root, "not-a-directory")
    with open(blocked, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("vrsi.sdk.testing: a file where the store directory should be\n")
    with _expected_failures():
        result, raised, adapter, run = run_with(blocked)
    ok, why = same(result, raised)
    if ok and run is not None:
        ok, why = False, "the adapter opened a store at the path of an ordinary file"
    report._add("survives_missing_store", ok, why)

    extra = list(net_adapter.seen)
    for seen in net_plain.seen:  # what the loop does on its own account is not the adapter's
        if seen in extra:
            extra.remove(seen)
    report._add("no_network", not extra, "added: " + ", ".join(sorted(set(extra))) if extra else "")


def _declared_types(decl: Dict[str, Any], records: List[Dict[str, Any]]) -> Tuple[bool, str]:
    wrote = {r["t"] for r in records} - set(_BOOKKEEPING)
    declared = set(decl["observes"])
    msgs = []
    if wrote - declared:
        msgs.append("wrote undeclared %s" % sorted(wrote - declared))
    if declared - wrote:
        msgs.append("declared but never wrote %s" % sorted(declared - wrote))
    if "roles" in decl:
        roles = {r.get("role") for r in records if r["t"] == "model_call"}
        named = {r for r in roles if r is not None}
        if None in roles:
            msgs.append("wrote model calls without a role although roles are declared")
        if named - set(decl["roles"]):
            msgs.append("wrote undeclared roles %s" % sorted(named - set(decl["roles"])))
        if set(decl["roles"]) - named:
            msgs.append("declared but never wrote roles %s" % sorted(set(decl["roles"]) - named))
    return not msgs, "; ".join(msgs)


def _numbers_match(expect: Callable[[Any], Dict[str, Any]], plain: Any,
                   records: List[Dict[str, Any]]) -> Tuple[bool, str]:
    try:
        want = expect(plain)
        unknown = sorted(set(want) - set(_EXPECT_KEYS))
        if unknown:
            raise ValueError("unknown keys %s; use %s" % (unknown, list(_EXPECT_KEYS)))
        msgs = []
        for t, n in sorted(want.get("records", {}).items()):
            got = sum(1 for r in records if r["t"] == t)
            if got != n:
                msgs.append("%s records: loop says %d, log has %d" % (t, n, got))
        for verdict, n in sorted(want.get("verdicts", {}).items()):
            got = sum(1 for r in records if r["t"] == "decision" and r["verdict"] == verdict)
            if got != n:
                msgs.append("%s decisions: loop says %d, log has %d" % (verdict, n, got))
        if "means" in want:
            means = [r["mean"] for r in records if r["t"] == "eval" and "mean" in r]
            loop_means = [float(m) for m in want["means"]]
            if len(means) != len(loop_means):
                msgs.append("evaluations: loop says %d, log has %d" % (len(loop_means), len(means)))
            else:
                for i, (a, b) in enumerate(zip(loop_means, means)):
                    if abs(a - b) > 1e-9 * max(1.0, abs(a)):
                        msgs.append("evaluation %d: loop mean %r, log mean %r" % (i, a, b))
                        break
        return not msgs, "; ".join(msgs)
    except Exception as exc:  # the test kit reports any failure of the adapter's expect() as a finding
        return False, "expect() could not be used: %r" % (exc,)
