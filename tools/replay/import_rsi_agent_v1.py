"""Read-only importer: paper 1.0 (gausstang/rsi-agent, code 0.5.x) run directories -> a vRSI store.

Usage:
    python tools/replay/import_rsi_agent_v1.py RUNS_DIR STORE_DIR [--runs F_M_s1,F_M_s2]

RUNS_DIR holds the run folders (F_<cond>_s<seed>/) as written by run_loop.py.
Nothing under RUNS_DIR is modified; files are opened read-only.

Mapping (one vRSI run per 1.0 run):
  * artifact  = the evaluated system = harness content + executor checkpoint:
                SHA-256 of "<harness JSON without name>@<executor ckpt>" (the start
                harness S0 is keyed "S0"). Duplicate proposals (dup_of) have the same
                content and collapse onto the same artifact, as in the 1.0 gate.
  * item_index "dev": the 200 (or m) D items drawn for one round, BIRD ids public.
  * item_index "v":   the 1000 V items evaluated at each block boundary.
  * eval      = per-item 0/1 execution correctness from items_detail.jsonl.gz.
  * decision  = the loop's own accept/reject per candidate, with gate name.
"""
import argparse
import csv
import gzip
import json
import os
import sys
from collections import OrderedDict, defaultdict

import vrsi

METRIC = "exec_acc"
Q = 0.10  # BH level of the 1.0 gate (run_manifest args.q)
# run_loop.py: GATES.get(condition, "exec"); only M-judge and F-closed differ from the sign test + BH gate
GATES = {"M-judge": "judge8b", "F-closed": "blind"}
# paper labels: two conditions share the loop condition "M"/"M+C-tool0" and differ in arguments
PAPER_LABEL = {"F_Mm50": "M-m50", "F_Mtool0": "M-tool0"}


def _ro(path, gz=False):
    return gzip.open(path, "rt", encoding="utf-8") if gz else open(path, encoding="utf-8", newline="")


def read_run(rdir):
    """Load one run directory into plain Python structures (read-only)."""
    man = json.load(_ro(os.path.join(rdir, "run_manifest.json")))
    detail = defaultdict(OrderedDict)  # (split, block, round, tag) -> {qid: 0/1}
    with _ro(os.path.join(rdir, "items_detail.jsonl.gz"), gz=True) as f:
        for line in f:
            r = json.loads(line)
            key = (r["split"], r["block"], r.get("round"), r["tag"])
            detail[key][r["qid"]] = 1 if r["correct"] else 0
    cands = list(csv.DictReader(_ro(os.path.join(rdir, "candidates.csv")))) \
        if os.path.exists(os.path.join(rdir, "candidates.csv")) else []
    rounds = list(csv.DictReader(_ro(os.path.join(rdir, "rounds.csv")))) \
        if os.path.exists(os.path.join(rdir, "rounds.csv")) else []
    blocks = list(csv.DictReader(_ro(os.path.join(rdir, "block_eval.csv"))))
    items_vec = defaultdict(dict)  # round -> tag -> list (items.jsonl, for a cross-check)
    with _ro(os.path.join(rdir, "items.jsonl")) as f:
        for line in f:
            r = json.loads(line)
            if "round" in r:
                items_vec[r["round"]][r["tag"]] = r["correct"]
    harness = {}  # (round, candidate_id) -> harness content without its "name" field
    pp = os.path.join(rdir, "proposals.jsonl")
    if os.path.exists(pp):
        with _ro(pp) as f:
            for line in f:
                r = json.loads(line)
                if r.get("harness"):
                    h = {k: v for k, v in r["harness"].items() if k != "name"}
                    harness[(r["round"], r["id"])] = json.dumps(h, sort_keys=True, ensure_ascii=False)
    return man, detail, cands, rounds, blocks, items_vec, harness


def import_run(rec_path, rdir, notes):
    man, detail, cands, rounds, blocks, items_vec, harness = read_run(rdir)
    run_id, cond = man["run_id"], man["condition"]
    gate = GATES.get(cond, "sign+bh")
    paper = PAPER_LABEL.get(run_id.rsplit("_s", 1)[0], cond)
    with vrsi.Recorder(rec_path, run=run_id, name=run_id, seed=man["seed"],
                       framework={"name": "rsi-agent", "version": man.get("code_version", "?")},
                       metrics=[{"name": METRIC}],
                       labels={"condition": paper, "loop_condition": cond, "paper": "1.0"}, pseudonymize_items=False,
                       fsync="never",
                       source="imp",   # read from finished logs, not observed live
                       context="off",  # the machine doing the import is not where the run happened
                       interpret=True) as rec:  # verify_paper1.py checks vRSI's level against the 1.0 BH gate
        by_round = defaultdict(list)
        for c in cands:
            by_round[int(c["round"])].append(c)
        parent_key = "S0"
        art_of = {}  # (round, candidate_id) -> artifact
        for r in sorted(by_round):
            rows = by_round[r]
            block = int(rows[0]["block"])
            ex = rows[0]["executor_ckpt"]
            parent_art = rec.artifact("%s@%s" % (parent_key, ex), kind="config",
                                      label=rows[0]["parent_id"], gen=r)
            pvec = detail.get(("D", block, r, "parent"))
            idx = None
            if pvec:
                idx = rec.item_index("dev", list(pvec.keys()), public=True)
                rec.eval(parent_art, idx, [bool(v) for v in pvec.values()], metric=METRIC,
                         evaluator="bird-exec", seed=r)
                iv = items_vec.get(r, {}).get("parent")
                if iv is not None and iv != list(pvec.values()):
                    notes.append("%s r%d: items.jsonl parent vector differs from items_detail" % (run_id, r))
            keys = {}
            for c in rows:
                if c["valid"] != "1":
                    continue
                src = c["dup_of"] or c["candidate_id"]
                # identity = harness content (as run_loop.py's dedup key: all fields but "name");
                # diff_hash in candidates.csv includes the name, so it is not a content id
                k = harness.get((r, c["candidate_id"])) or "%s+%s" % (parent_key, c["diff_hash"])
                keys[c["candidate_id"]] = k
                a = rec.artifact("%s@%s" % (k, ex), kind="config", parents=[parent_art],
                                 op=c["slot"], gen=r, label=c["candidate_id"])
                art_of[(r, c["candidate_id"])] = a
                if c["dup_of"]:
                    if art_of.get((r, c["dup_of"])) != a:
                        notes.append("%s r%d: dup %s has a diff_hash different from %s"
                                     % (run_id, r, c["candidate_id"], c["dup_of"]))
                    continue
                cv = detail.get(("D", block, r, src))
                if cv and idx is not None:
                    if list(cv.keys()) != list(pvec.keys()):
                        notes.append("%s r%d: %s item order differs from parent" % (run_id, r, src))
                        cv = OrderedDict((q, cv[q]) for q in pvec)
                    rec.eval(a, idx, [bool(v) for v in cv.values()], metric=METRIC,
                             evaluator="bird-exec", seed=r)
            # BH family of the round: one hypothesis per distinct proposal, including
            # proposals that failed to parse (no artifact, p = 1 in the 1.0 gate)
            members = [art_of[(r, c["candidate_id"])] for c in rows
                       if not c["dup_of"] and (r, c["candidate_id"]) in art_of]
            fam_size = sum(1 for c in rows if not c["dup_of"])
            for c in rows:
                a = art_of.get((r, c["candidate_id"]))
                if a is None:
                    continue  # invalid proposal: no artifact was produced
                verdict = "accept" if c["accepted"] == "1" else "reject"
                kw = {}
                if pvec:
                    kw = {"base": parent_art, "metric": METRIC, "alpha": Q,
                          "family": "%s-r%d" % (run_id, r), "members": members,
                          "family_size": fam_size}
                rec.decide(a, verdict, by="rsi", gate=gate,
                           reason="%s r%d %s" % (run_id, r, c["candidate_id"]), **kw)
            acc = [c for c in rows if c["accepted"] == "1"]
            if acc:
                parent_key = keys[acc[0]["candidate_id"]]
        # V evaluations at each block boundary (block b = state after block b)
        for b in blocks:
            blk = int(b["block"])
            vv = detail.get(("V", blk, None, "V"))
            if not vv:
                continue
            vidx = rec.item_index("v", list(vv.keys()), public=True)
            a = rec.artifact("V-state@%s/block%d" % (run_id, blk), kind="other", label="V block %d" % blk)
            rec.eval(a, vidx, [bool(x) for x in vv.values()], metric=METRIC, evaluator="bird-exec", seed=blk)
    return run_id


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs_dir")
    ap.add_argument("store")
    ap.add_argument("--runs", default="", help="comma-separated run folder names (default: all F_*)")
    a = ap.parse_args(argv)
    names = a.runs.split(",") if a.runs else sorted(
        d for d in os.listdir(a.runs_dir) if d.startswith("F_") and
        os.path.exists(os.path.join(a.runs_dir, d, "run_manifest.json")))
    notes = []
    for n in names:
        import_run(a.store, os.path.join(a.runs_dir, n), notes)
        print("imported", n, flush=True)
    for x in notes:
        print("NOTE", x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
