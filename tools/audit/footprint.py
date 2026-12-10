"""What vRSI costs the machine it runs on: the numbers of the product card (docs/spec-card.md).

    python tools/audit/footprint.py [--candidates 1000 10000] [--items 200]

Prints the installed size, the time and memory of ``import vrsi``, and per run size the
time, processor time, peak memory and disk space of the recording loop (one candidate =
artifact + evaluation of ``--items`` true/false results + decision), of ``vrsi verify``
and of the dashboard with its summary loaded and then left idle.

Every measurement runs in a process of its own, so that "peak memory" is that step's own.
Memory is read from ``/proc``: Linux only.
"""

import argparse
import http.cookiejar
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from typing import Dict, List

import vrsi

# ru_maxrss of a child still holds the peak of the process that started it, so the peak is read from /proc.
PEAK = "int(next(x for x in open('/proc/self/status') if x.startswith('VmHWM')).split()[1]) / 1024"
RECORD = """
import sys, time
sys.path.insert(0, {audit!r})
from bench import record_run
wall, cpu = time.perf_counter(), time.process_time()
loop = record_run({store!r}, {candidates}, {items})
print(loop, time.process_time() - cpu, {peak})
"""
IMPORT = """
import time
start = time.perf_counter()
{statement}
print(time.perf_counter() - start, 0, {peak})
"""
VERIFY = """
import time
from vrsi.core.store import Store
start, cpu = time.perf_counter(), time.process_time()
Store({store!r}).verify()
print(time.perf_counter() - start, time.process_time() - cpu, {peak})
"""


def child(code: str) -> List[float]:
    """Run *code* in a new interpreter; it prints seconds, processor seconds and peak MiB."""
    done = subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE, check=True)
    return [float(x) for x in done.stdout.split()]


def tree_size(path: str) -> Dict[str, int]:
    """Files and bytes under *path*, without the interpreter's own ``__pycache__``."""
    files = size = 0
    for d, dirs, names in os.walk(path):
        dirs[:] = [x for x in dirs if x != "__pycache__"]
        files += len(names)
        size += sum(os.path.getsize(os.path.join(d, n)) for n in names)
    return {"files": files, "bytes": size}


def proc_status(pid: int) -> Dict[str, float]:
    """Resident memory now and at its peak (MiB) and the processor seconds used so far."""
    with open("/proc/%d/status" % pid) as f:
        fields = dict(line.split(":", 1) for line in f)
    with open("/proc/%d/stat" % pid) as f:
        stat = f.read().rsplit(")", 1)[1].split()
    ticks = os.sysconf("SC_CLK_TCK")
    return {"rss": int(fields["VmRSS"].split()[0]) / 1024, "peak": int(fields["VmHWM"].split()[0]) / 1024,
            "cpu": (int(stat[11]) + int(stat[12])) / ticks}


def dashboard(store: str, port: int, idle: float) -> None:
    """Start ``vrsi serve``, log in, load the summary once, then leave the server alone for *idle* seconds."""
    proc = subprocess.Popen([sys.executable, "-m", "vrsi", "serve", store, "--port", str(port)],  # noqa: S603
                            stdout=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    try:
        for _ in range(100):  # the server needs a moment before it listens
            try:
                opener.open(base + "/", timeout=5).read()
                break
            except OSError:
                time.sleep(0.1)
        started = proc_status(proc.pid)
        form = urllib.parse.urlencode({"user": "admin", "password": "admin"}).encode()
        opener.open(urllib.request.Request(base + "/login", data=form, headers={"Origin": base}), timeout=30).read()
        start = time.perf_counter()
        opener.open(base + "/api/v1/summary", timeout=600).read()
        seconds = time.perf_counter() - start
        loaded = proc_status(proc.pid)
        time.sleep(idle)
        rested = proc_status(proc.pid)
        print("  dashboard: started %.0f MiB; first summary %.2f s; then %.0f MiB (peak %.0f MiB); "
              "idle %.0f s used %.2f s of processor" % (started["rss"], seconds, rested["rss"], rested["peak"], idle,
                                                        rested["cpu"] - loaded["cpu"]))
    finally:
        proc.terminate()
        proc.wait()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--candidates", type=int, nargs="+", default=[1000, 10000])
    parser.add_argument("--items", type=int, default=200)
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--idle", type=float, default=30.0, help="seconds the dashboard is left alone")
    args = parser.parse_args()
    audit = os.path.dirname(os.path.abspath(__file__))
    package = tree_size(os.path.dirname(vrsi.__file__))
    print("vrsi %s on Python %s, %s" % (vrsi.__version__, sys.version.split()[0], " ".join(os.uname()[::2])))
    print("installed package: %d files, %.2f MB" % (package["files"], package["bytes"] / 1e6))
    bare = child(IMPORT.format(statement="pass", peak=PEAK))
    for statement in ("import vrsi", "import vrsi.cli.main", "import vrsi.dashboard.server"):
        seconds, _, peak = child(IMPORT.format(statement=statement, peak=PEAK))
        print("%-30s %5.0f ms, %5.1f MiB (the interpreter alone: %.1f MiB)" % (statement, seconds * 1e3, peak, bare[2]))
    work = tempfile.mkdtemp(prefix="vrsi-footprint-")
    try:
        for candidates in args.candidates:
            store = os.path.join(work, "run%d" % candidates)
            loop, cpu, peak = child(RECORD.format(audit=audit, store=store, candidates=candidates, items=args.items, peak=PEAK))
            disk = tree_size(store)
            print("%d candidates x %d items:" % (candidates, args.items))
            print("  recording: %.2f ms per candidate, %.2f s of processor in all, peak %.0f MiB"
                  % (loop / candidates * 1e3, cpu, peak))
            print("  disk: %.2f MB in %d files = %.0f bytes per candidate" % (disk["bytes"] / 1e6, disk["files"],
                                                                             disk["bytes"] / candidates))
            seconds, cpu, peak = child(VERIFY.format(store=store, peak=PEAK))
            print("  verify: %.2f s, peak %.0f MiB" % (seconds, peak))
            dashboard(store, args.port, args.idle)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
