"""``vrsi watch``: follow the files of a running loop from a process of its own and record what is new."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from typing import Any, Dict

from ..core.recorder import Recorder
from ..i18n import tr as _
from .common import EXIT_OK, EXIT_USAGE, key_options, read_policy, read_secret

log = logging.getLogger(__name__)


def cmd_watch(a: argparse.Namespace) -> int:
    from ..adapters.watch import OpenEvolveSource, ShinkaSource, Watcher
    source: Any
    if a.framework == "openevolve":
        source = OpenEvolveSource(a.path, metric=a.metric or "combined_score", lower_is_better=a.lower_is_better)
    else:
        if a.metric or a.lower_is_better:
            print(_("--metric and --lower-is-better apply to openevolve only: ShinkaEvolve's metrics are fixed"),
                  file=sys.stderr)
            return EXIT_USAGE
        source = ShinkaSource(a.path)
    with Recorder(a.store, run=a.run, source="obs", passphrase=read_secret(a), zero_trust=read_policy(a),
                  metrics=source.metrics) as rec:
        watcher = Watcher(rec, source, interval=a.interval)
        before = {}
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM):  # stop between two reads: the store is closed cleanly
                before[sig] = signal.signal(sig, lambda *_args: watcher.stop())

        def report(out: Dict[str, int]) -> None:
            log.info("written: %d artifacts, %d measurements, %d failed evaluations, %d decisions "
                     "(%d programs seen for the first time)",
                     out["artifacts"], out["evals"], out["failed"], out["decisions"], out["programs"])

        if not a.once:
            log.info("watching %s every %g s; stop with Ctrl+C", a.path, a.interval)
        try:
            watcher.run(polls=1 if a.once else None, report=report)
        finally:
            for sig, handler in before.items():
                signal.signal(sig, handler)
    t = watcher.totals
    print(_("%d reads of the files, %d programs seen: %d artifacts, %d measurements, %d decisions written")
          % (t["polls"], t["programs"], t["artifacts"], t["evals"], t["decisions"]))
    if t["failed"]:
        print(_("%d evaluations failed before a score: recorded with their outcome, without a number") % t["failed"])
    if t["by_id_only"]:
        print(_("%d programs known by id only (no code in the files)") % t["by_id_only"])
    if t["parent_missing"]:
        print(_("%d programs name a parent that is not in the files") % t["parent_missing"])
    if not t["programs"]:
        print(_("no usable program in the files yet"))
    return EXIT_OK


def register(sub: Any) -> None:
    """Add the ``watch`` command to the top-level subparsers."""
    help_ = _("follow the files of a running loop from a separate process and record what is new "
              "(the loop is not changed)")
    sp: argparse.ArgumentParser = sub.add_parser("watch", help=help_, description=help_)
    sp.add_argument("store", help=_("path to a vRSI store directory"))
    sp.add_argument("framework", choices=["openevolve", "shinka"], help=_("framework that writes the files"))
    sp.add_argument("path", help=_(
        "openevolve: output directory of the run (holds checkpoints/); shinka: programs.sqlite of the run"))
    sp.add_argument("--run", required=True)
    sp.add_argument("--interval", type=float, default=5.0,
                    help=_("seconds between two reads of the files (default: 5)"))
    sp.add_argument("--once", action="store_true", help=_("read the files once and stop"))
    sp.add_argument("--metric", help=_("openevolve: metric to record (default: combined_score)"))
    sp.add_argument("--lower-is-better", action="store_true",
                    help=_("openevolve: a lower number is the better one (default: a higher one)"))
    key_options(sp)
    sp.set_defaults(fn=cmd_watch)
