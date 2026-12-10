"""Recompute the paper 1.0 gate from a vRSI store and compare with what the 1.0 loop logged.

Usage:
    python tools/replay/verify_paper1.py RUNS_DIR STORE_DIR [--json OUT.json]

Statistics come only from the vRSI store (vrsi.View, vrsi.core.stats). RUNS_DIR is read
(read-only) for the reference values that run_loop.py wrote to candidates.csv,
rounds.csv and block_eval.csv.
"""
import argparse
import csv
import json
import os
import sys
from collections import Counter, defaultdict

from vrsi.core.stats import bh
from vrsi.core.store import Store
from vrsi.core.view import View, paired

METRIC = "exec_acc"
Q = 0.10


def close(a, b, tol):
    return abs(float(a) - float(b)) <= tol


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs_dir")
    ap.add_argument("store")
    ap.add_argument("--json", default="")
    a = ap.parse_args(argv)
    view = View.load(Store(a.store))
    tally = Counter()
    mism = []
    per_cond = defaultdict(Counter)
    for run in sorted(view.runs):
        rdir = os.path.join(a.runs_dir, run)
        cond = view.runs[run]["labels"]["condition"]
        cands = list(csv.DictReader(open(os.path.join(rdir, "candidates.csv"), encoding="utf-8")))\
            if os.path.exists(os.path.join(rdir, "candidates.csv")) else []
        rounds = {int(r["round"]): r for r in csv.DictReader(open(os.path.join(rdir, "rounds.csv"), encoding="utf-8"))}\
            if os.path.exists(os.path.join(rdir, "rounds.csv")) else {}
        # decisions recorded in the store, keyed by (round, candidate id) via the reason text
        dec = {}
        for d in view.decisions.get(run, []):
            _, r_, cid = d["reason"].split()
            dec[(int(r_[1:]), cid)] = d
        by_round = defaultdict(list)
        for c in cands:
            by_round[int(c["round"])].append(c)
        pc = per_cond[cond]
        pc["runs"] += 1
        for r, rows in sorted(by_round.items()):
            pc["rounds"] += 1
            pc["accepted_logged"] += any(c["accepted"] == "1" for c in rows)
            stats = {}
            for c in rows:
                d = dec.get((r, c["candidate_id"]))
                if d is None:
                    continue
                base, art = d.get("base"), d["artifact"]
                if base is None:
                    continue
                pairs = [p for p in view.pair_evals(run, base, art, "dev", METRIC) if p[1].seed == r]
                if not pairs:
                    continue
                ps = paired(pairs[-1][0], pairs[-1][1])
                stats[c["candidate_id"]] = ps
                tally["candidates_compared"] += 1
                checks = [("n_pos", ps.n01, int(c["n_pos"]), 0), ("n_neg", ps.n10, int(c["n_neg"]), 0),
                          ("dev_gain", ps.mean, float(c["dev_gain"]), 5e-5),
                          ("p_value", ps.p_greater(), float(c["p_value"]), 5e-6)]  # CSV keeps 6 decimals
                for name, got, want, tol in checks:
                    if close(got, want, tol):
                        tally[name + "_ok"] += 1
                    else:
                        tally[name + "_bad"] += 1
                        mism.append((run, r, c["candidate_id"], name, got, want))
            if not stats:
                continue
            # BH family: one hypothesis per distinct proposal, invalid ones count as p = 1
            fam = [c for c in rows if not c["dup_of"]]
            listed = [c["candidate_id"] for c in fam if c["candidate_id"] in stats]
            pv = [stats[x].p_greater() for x in listed]
            fam_sizes = {dec[(r, x)].get("family_size") for x in listed}
            k_store = fam_sizes.pop() if len(fam_sizes) == 1 and None not in fam_sizes else len(listed)
            for label, k in (("store_family", k_store), ("with_invalid", len(fam))):
                rej = {listed[i] for i in bh(pv, Q, family_size=k)}
                passed = {c["candidate_id"] for c in rows
                          if (c["dup_of"] or c["candidate_id"]) in rej}
                logged = {c["candidate_id"] for c in rows if c["bh_pass"] == "1"}  # noqa: S105
                ok = passed == logged
                tally["bh_%s_%s" % (label, "ok" if ok else "bad")] += 1
                if not ok and label == "with_invalid":
                    mism.append((run, r, "*", "bh_pass", sorted(passed), sorted(logged)))
                if label == "with_invalid":
                    # 1.0 tie-break: largest gain, then smallest p, then lowest index
                    best = None
                    for c in rows:
                        if c["candidate_id"] not in passed:
                            continue
                        s = stats[c["dup_of"] or c["candidate_id"]]
                        key = (s.mean, -s.p_greater())
                        if best is None or key > best[0]:
                            best = (key, c["candidate_id"])
                    mine = best[1] if best else ""
                    if cond not in ("M-judge", "F-closed"):  # these accept by another rule
                        want = rounds[r]["accepted_id"]
                        tally["accept_%s" % ("ok" if mine == want else "bad")] += 1
                        if mine != want:
                            mism.append((run, r, "*", "accepted_id", mine, want))
                    pc["accepted_vrsi_gate"] += bool(mine)
            # vRSI's own evidence level (BH-adjusted within the round's family, alpha = q)
            for c in rows:
                d = dec.get((r, c["candidate_id"]))
                if not d:
                    continue
                if d["verdict"] == "accept":
                    pc["accepted_evidence_" + d.get("evidence", "none")] += 1
                strong = d.get("evidence") in ("E2", "E3", "E4")
                ok = strong == (c["bh_pass"] == "1")  # noqa: S105
                tally["evidence_vs_bh_%s" % ("ok" if ok else "bad")] += 1
                if not ok:
                    mism.append((run, r, c["candidate_id"], "evidence_vs_bh", d.get("evidence"), c["bh_pass"]))
        # V_pass1 per block from the store
        for b in csv.DictReader(open(os.path.join(rdir, "block_eval.csv"), encoding="utf-8")):
            blk = int(b["block"])
            arts = [h for (rr, h), rec in view.artifacts.items()
                    if rr == run and rec.get("label") == "V block %d" % blk]
            if not arts:
                continue
            ev = view.latest_eval(run, arts[0], "v", METRIC)
            got = round(ev.solved().count() / ev.n, 4)
            ok = close(got, b["V_pass1"], 5e-4)
            tally["v_pass1_%s" % ("ok" if ok else "bad")] += 1
            if not ok:
                mism.append((run, blk, "V", "V_pass1", got, b["V_pass1"]))
    print("== checks ==")
    for k in sorted(tally):
        print("%-28s %d" % (k, tally[k]))
    print("== per condition: rounds with an accepted change (logged / recomputed from vRSI) ==")
    for cond in sorted(per_cond):
        pc = per_cond[cond]
        ev = ", ".join("%s=%d" % (k[len("accepted_evidence_"):], v) for k, v in sorted(pc.items())
                       if k.startswith("accepted_evidence_"))
        print("%-9s runs=%2d rounds=%3d accepted logged=%3d vrsi-gate=%3d  evidence of accepted: %s"
              % (cond, pc["runs"], pc["rounds"], pc["accepted_logged"], pc["accepted_vrsi_gate"], ev))
    print("== mismatches: %d ==" % len(mism))
    for m in mism[:40]:
        print("  ", m)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"tally": tally, "per_condition": per_cond, "mismatches": mism}, f, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
