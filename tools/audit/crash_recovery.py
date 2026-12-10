"""Kill a writing process again and again and check that the store survives.

Each cycle starts a child that records in a loop, kills it after a random
delay, and on every second cycle appends half a line as a power loss would
leave it. Pass condition: after reopening, the store verifies, and every
repaired tail is recorded in a ``seg`` record.
"""

import argparse
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

from vrsi import Recorder
from vrsi.core.store import Store

CHILD = r"""
import sys
from vrsi import Recorder
rec = Recorder(sys.argv[1], run="r", context="off", fsync=sys.argv[2])
index = rec.item_index("dev", ["i%d" % i for i in range(200)], public=True)
print("ready", flush=True)
j = 0
while True:
    a = rec.artifact("c%s-%d" % (sys.argv[3], j), kind="prompt")
    rec.eval(a, index, [(i * j) % 3 == 0 for i in range(200)], metric="acc")
    j += 1
"""
HALF_LINE = b'{"artifact":"sha256:abc","t":"ev'


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cycles", type=int, default=25)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    path = tempfile.mkdtemp(prefix="vrsi-crash-")
    torn = 0
    problems = []
    for cycle in range(args.cycles):
        fsync = rng.choice(["segment", "always", "never"])
        proc = subprocess.Popen([sys.executable, "-c", CHILD, path, fsync, str(cycle)], stdout=subprocess.PIPE)
        proc.stdout.readline()
        time.sleep(rng.uniform(0.01, 0.15))
        proc.kill()
        proc.wait()
        proc.stdout.close()
        if os.name == "nt":
            time.sleep(1.0)  # Windows releases the dead writer's file lock a moment after it is gone
        st = Store(path)
        # Before the simulated power loss: the kill alone may leave nothing but an unfinished
        # last line (Linux ends a write to a file at a page boundary when the process is killed).
        errors = st.verify().errors
        head = "%06d:" % st.segments()[-1]
        cut = bool(errors)
        if cut and not (len(errors) <= 2 and errors[0].startswith(head + " torn tail")
                        and all(e.startswith(head) and "not valid JSON" in e for e in errors[1:])):
            problems.append("cycle %d (fsync=%s): %s" % (cycle, fsync, errors[0]))
        if cycle % 2 == 0:
            with open(st.segment_path(st.segments()[-1]), "ab") as fh:
                fh.write(HALF_LINE)
            cut = True
        torn += cut
    Recorder(path, run="r", context="off").close()  # repairs the last torn tail
    st = Store(path)
    rep = st.verify()
    recorded = sum(1 for s in st.records(types=("seg",)) if "torn" in s)
    print("cycles: %d  records: %d  segments: %d" % (args.cycles, rep.records, rep.segments))
    print("errors right after a kill: %d  %s" % (len(problems), problems[:3]))
    print("unfinished last lines: %d  recorded as repaired: %d" % (torn, recorded))
    print("final verification errors: %s" % rep.errors[:3])
    failed = bool(problems) or bool(rep.errors) or recorded != torn
    shutil.rmtree(path, ignore_errors=True)
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
