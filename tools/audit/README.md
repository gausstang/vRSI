# Audit tools

Scripts behind the robustness and performance audit of vRSI 0.1.0 (2026-12-08). The
regression tests in `tests/test_robustness.py` and `tests/test_audit_numerics.py` run a
small, fixed-seed version of the same checks on every CI run; these scripts run them at
full size. None of them needs a GPU, a model or network access.

```
python tools/audit/fuzz_store.py --mutations 1500      # random damage to a store
python tools/audit/crash_recovery.py --cycles 25       # kill -9 a writer again and again
python tools/audit/fuzz_dashboard.py --requests 1500   # hostile HTTP requests to the dashboard
python tools/audit/crosscheck.py                       # numbers against Node.js, SciPy, statsmodels
python tools/audit/bench.py write read big             # speed
python tools/audit/footprint.py                        # size, memory, processor and disk use: the product card
```

| Script | What it checks | Pass condition |
| --- | --- | --- |
| `fuzz_store.py` | Bit flips, deletions, insertions, truncation and line moves in the log, sidecars and manifest | Every change to a log file is reported by `verify`; no reader fails with anything but `StoreError` |
| `crash_recovery.py` | A writer process killed at a random moment, half of the time followed by a half-written line | After reopening, the store verifies and every repaired tail is recorded in a `seg` record |
| `fuzz_dashboard.py` | Wrong tokens and hosts, path traversal, write methods, garbage, a damaged store | No response other than 200/400/403/404/405/409/414/421; no traceback in a body |
| `crosscheck.py` | Canonical JSON against ECMAScript `JSON.stringify` and the npm package; statistics against SciPy and statsmodels | Zero differences in canonical text; relative error of statistics below 1e-7 |
| `bench.py` | Recording loop, verification, reading, dashboard summary, evaluations of up to a million items | Prints timings; compare with the table below |
| `footprint.py` | Installed size, and per run size the memory, processor time and disk space of recording, `verify` and the dashboard (Linux) | Prints the numbers of `docs/spec-card.md`; the card is corrected when they differ |

`crosscheck.py` needs `node` on the PATH and `pip install scipy statsmodels`; the other
scripts need only vRSI.

## Reference timings

One x86-64 cloud core, Python 3.13, local SSD. "Before" is commit `855ab3c`.

| Measurement | Before | After |
| --- | --- | --- |
| Recording loop, direct (artifact + eval + decision, 200 items) | 2.33 ms per candidate | 0.61 ms |
| Recording loop, `background=True` | 65.3 ms per candidate | 0.81 ms |
| Exact sign test, 5000 discordant pairs | 0.63 s | 0.004 s |
| Dashboard summary of a 16,000-candidate run (view and index loaded) | 18.3 s | 0.75 s |
| Verification, deep (64,406 records, 35 MB) | 7.2 s (8,900 records/s) | 4.3 s (15,100 records/s) |
| `snapshot()` on a 35 MB segment | 20 ms | 0.03 ms |
| Evaluation of 1,000,000 true/false items | 3.9 s | 0.22 s |
| Decision on 1,000,000 true/false items | 35.9 s | 0.49 s |
| Decision on 100,000 items, half of them evaluated | 1.25 s | 0.06 s |

In background mode a decision waits for the queue, because it needs the id of its `stats`
record; a loop that decides on every candidate therefore gains nothing from it. It helps
loops that mostly record evaluations and model calls, or that write to slow storage.

## What the audit does not cover

* Windows, macOS and ARM were exercised only through the CI matrix, not with these scripts.
* The manifest `vrsi.json` and whitespace in a sidecar are outside the hash chain: a change
  there that leaves the JSON equivalent is not reported by `verify`.
* On Windows the file lock of a killed writer is released by the system a moment after the
  process is gone; opening the store for writing in that moment fails with `StoreLocked`
  (seen once in CI). vRSI does not retry.
* A full disk was simulated by failing writes, not by filling a real file system.
* Memory: a view keeps every record of the store in memory (about 750 MB for the
  64,406-record store above, together with the trace index).
