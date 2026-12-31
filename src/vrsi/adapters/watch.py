"""Follow the files of a running loop and record what is new, from a process of its own.

``vrsi watch`` is the bypass side of the file readers: it runs next to the loop,
reads the files the framework writes anyway, a few seconds after it writes them,
and records what is new in the store. The loop is not changed, not imported and
not slowed down beyond the reads of its files; the watcher writes nothing into the
framework's directory. Records carry ``src`` = ``obs``: they were taken while the
run went on, through its files (the ``adapter`` record says ``via`` = ``files``).

What a watcher adds over reading the files once after the run: states the
framework overwrites or removes later are recorded while they exist. OpenEvolve
keeps only a population of programs in each checkpoint; the watcher reads every
checkpoint as it appears, so a program that a later checkpoint no longer holds is
still recorded.

A watcher keeps no state file. The log says what is recorded already (see
:class:`vrsi.adapters.programs.ProgramWriter`), so a watcher that was stopped
starts again where it was. It holds the store's writer lock while it runs.

Sources:

* :class:`ShinkaSource`: ``programs.sqlite`` of a ShinkaEvolve run, opened read-only
  at every poll.
* :class:`OpenEvolveSource`: the output directory of an OpenEvolve run; every
  ``checkpoints/checkpoint_<N>`` whose ``metadata.json`` is complete (OpenEvolve
  writes it last), oldest first, and ``evolution_trace.jsonl`` when it exists.

A source returns ``None`` while its files do not yet hold a usable program; the
watcher then waits for the next poll.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from typing import Any, Callable, Dict, List, Optional

from .openevolve import read_openevolve
from .programs import ProgramWriter
from .shinka import read_shinka

__all__ = ["ShinkaSource", "OpenEvolveSource", "Watcher", "SOURCES"]

log = logging.getLogger(__name__)

_CHECKPOINT = re.compile(r"checkpoint_(\d+)")
REASON = "the program %s tracks as the best at this moment (%s)"


class ShinkaSource:
    """``programs.sqlite`` of a ShinkaEvolve run."""

    framework = "shinkaevolve"

    def __init__(self, path: str) -> None:
        self.path = path
        from .shinka import ADAPTER_NAME, METRICS
        self.adapter, self.metrics = ADAPTER_NAME, METRICS

    def read(self) -> Optional[Dict[str, Any]]:
        if not os.path.isfile(self.path):
            return None
        try:
            return read_shinka(self.path)
        except ValueError as e:  # not yet a database with a program, or locked for a moment by the writer
            log.debug("%s not usable yet: %s", self.path, e)
            return None


class OpenEvolveSource:
    """Output directory of an OpenEvolve run (holds ``checkpoints/``)."""

    framework = "openevolve"

    def __init__(self, path: str, *, metric: str = "combined_score", lower_is_better: bool = False) -> None:
        from .openevolve import ADAPTER_NAME
        self.path, self.metric, self.lower_is_better = path, metric, lower_is_better
        self.adapter = ADAPTER_NAME
        self.metrics = [{"name": metric, "lower_is_better": lower_is_better, "score_type": "continuous"}]
        self._seen: List[int] = []
        self._programs: Dict[str, Dict[str, Any]] = {}  # program id -> first reading of it
        self._best: Optional[str] = None
        self._upto = -1  # iteration of the newest checkpoint read

    def _checkpoints(self) -> List[int]:
        root = os.path.join(self.path, "checkpoints")
        try:
            names = os.listdir(root)
        except OSError:
            return []
        found = []
        for name in names:
            m = _CHECKPOINT.fullmatch(name)
            if m:
                found.append(int(m.group(1)))
        return sorted(found)

    def read(self) -> Optional[Dict[str, Any]]:
        trace = os.path.join(self.path, "evolution_trace.jsonl")
        numbers = self._checkpoints()
        for n in numbers:
            if n in self._seen:
                continue
            directory = os.path.join(self.path, "checkpoints", "checkpoint_%d" % n)
            try:
                with open(os.path.join(directory, "metadata.json"), encoding="utf-8") as f:
                    json.load(f)
            except (OSError, ValueError):
                if n == numbers[-1]:
                    break  # still being written: read at a later poll
                log.warning("checkpoint_%d left out: no complete metadata.json, and a later checkpoint exists", n)
                self._seen.append(n)
                continue
            try:
                got = read_openevolve(directory, trace=trace if os.path.isfile(trace) else None,
                                      metric=self.metric, lower_is_better=self.lower_is_better)
            except ValueError as e:
                log.warning("checkpoint_%d left out: %s", n, e)
                self._seen.append(n)
                continue
            for p in got["programs"]:
                had = self._programs.setdefault(p["id"], p)
                if (had["code"] is None and p["code"] is not None) or (not had["values"] and p["values"]) or \
                        (not had["values"] and not had.get("failed") and p.get("failed")):
                    self._programs[p["id"]] = p  # a later checkpoint holds its code or its numbers
            self._best = got["best"] or self._best
            self._seen.append(n)
            self._upto = max(self._upto, n)
        # a program the trace names after the newest checkpoint read waits for the next checkpoint, which
        # may hold its code; one recorded by the hash of its name could not take its code's hash later
        ready = [p for p in self._programs.values() if p["code"] is not None or p["order"] <= self._upto]
        if not ready:
            return None
        ordered = sorted(ready, key=lambda p: (p["order"], p["id"]))
        return {"framework": self.framework, "adapter": self.adapter, "programs": ordered,
                "metrics": self.metrics, "main": self.metric, "best": self._best}


SOURCES: Dict[str, Callable[..., Any]] = {"shinka": ShinkaSource, "openevolve": OpenEvolveSource}


class Watcher:
    """Reads *source* every *interval* seconds and writes what is new through recorder *rec*.

    The run of *rec* must declare ``source.metrics``. :meth:`poll` reads once;
    :meth:`run` polls until :meth:`stop` is called (from a signal handler or another
    thread) or, with ``polls``, that many times.
    """

    def __init__(self, rec: Any, source: Any, *, interval: float = 5.0) -> None:
        if interval <= 0:
            raise ValueError("interval must be more than 0 seconds")
        self.rec, self.source, self.interval = rec, source, interval
        self._writer: Optional[ProgramWriter] = None
        self._stop = threading.Event()
        self.totals = {"polls": 0, "programs": 0, "artifacts": 0, "evals": 0, "failed": 0, "decisions": 0,
                       "by_id_only": 0, "parent_missing": 0}

    def poll(self) -> Dict[str, int]:
        """Read the files once and write what is new. Returns the counts of this poll."""
        got = self.source.read()
        self.totals["polls"] += 1
        if got is None:
            return {}
        if self._writer is None:
            self._writer = ProgramWriter(self.rec, self.source.framework, self.source.adapter, reason=REASON)
        out = self._writer.add(got)
        for k, v in out.items():
            self.totals[k] += v
        self.rec.flush()
        return out

    def run(self, *, polls: Optional[int] = None, report: Optional[Callable[[Dict[str, int]], None]] = None) -> None:
        while not self._stop.is_set():
            out = self.poll()
            if report is not None and any(out.get(k) for k in ("artifacts", "evals", "decisions")):
                report(out)
            if polls is not None and self.totals["polls"] >= polls:
                return
            self._stop.wait(self.interval)

    def stop(self) -> None:
        self._stop.set()

