"""Read-only importer: a GEPA run directory (``gepa_state.bin``) -> a vRSI store.

Usage:
    python tools/replay/import_gepa_state.py STORE_DIR NAME=RUN_DIR [NAME=RUN_DIR ...]
           [--json OUT.json] [--strict] [--exact NAME]

RUN_DIR is the ``run_dir`` of a GEPA / ``optimize_anything`` / DSPy-GEPA run, or the
path of a ``gepa_state.bin`` file. Nothing in RUN_DIR is modified.

Safety: ``gepa_state.bin`` is a Python pickle. This importer never calls
``pickle.load``; it uses a restricted reader that builds only plain containers and
numbers. Classes named in the file (for example GEPA's evaluation cache) become inert
placeholders and none of their code runs. A file from an untrusted source is therefore
safe to read. ``--strict`` refuses any file that names a class at all.

Mapping (one vRSI run per GEPA run):
  * artifact  = one GEPA candidate: SHA-256 of its canonical JSON (component name ->
                text). Lineage from ``parent_program_for_candidate``.
  * A proposal that GEPA rejected on the minibatch is not kept in the state file, so
    its text is unknown. It is recorded as an artifact of kind ``other`` whose id is
    the hash of "<run>/iteration <i>/rejected proposal" and whose label says so.
  * item_index ``search``: the minibatch drawn in one iteration (ids ``train:<id>``).
  * item_index ``dev``:    the validation set (ids ``val:<id>``).
  * eval      = per-item scores: parent and proposal on the same minibatch; every
                accepted candidate on the validation set.
  * decision  = GEPA's own rule: accept when the proposal's minibatch score sum is
                greater than the parent's (gate ``minibatch-sum-gt``).
  * One more decision records GEPA's final choice, the candidate with the best
    validation mean, against the seed (gate ``best-of-run``). Its family holds every
    candidate that was scored on the validation set, so the evidence level uses the
    p-value adjusted for that selection.
  * ``--exact NAME`` declares the metric of run NAME as exact: the score is
    deterministic and the validation items are the complete target (for example a
    single optimisation instance). Only the person who knows the task can say this.

After the import the script re-reads the store and checks every number against the
state file (see ``check``).
"""
import argparse
import collections
import io
import json
import os
import pickle
import sys

import vrsi
from vrsi.core.store import Store
from vrsi.core.view import View, paired

METRIC = "score"
GATE = "minibatch-sum-gt"
SELECT = "best-of-run"
_BUILTINS = ("set", "frozenset", "dict", "list", "tuple", "int", "float", "str", "bytes",
             "bool", "complex")


class _Inert:
    """Stand-in for any class named in the pickle. Holds data, runs nothing."""

    def __init__(self, *args, **kwargs):
        self.args = args

    def __setstate__(self, state):
        self.state = state

    def __call__(self, *args, **kwargs):  # e.g. operator.getitem used as a reducer
        return _Inert(*args)


class _Reader(pickle.Unpickler):
    def __init__(self, f, strict=False):
        pickle.Unpickler.__init__(self, f)
        self.strict = strict
        self.named = set()

    def find_class(self, module, name):
        if module == "builtins" and name in _BUILTINS:
            return getattr(__import__("builtins"), name)
        if (module, name) == ("collections", "OrderedDict"):
            return collections.OrderedDict
        if self.strict:
            raise pickle.UnpicklingError("file names class %s.%s (refused by --strict)" % (module, name))
        self.named.add("%s.%s" % (module, name))
        return type("Inert", (_Inert,), {})

    def persistent_load(self, pid):
        raise pickle.UnpicklingError("persistent ids are not supported")


def read_state(path, strict=False):
    """Return (state dict, sorted names of classes that were replaced by placeholders)."""
    if os.path.isdir(path):
        path = os.path.join(path, "gepa_state.bin")
    with open(path, "rb") as f:
        rd = _Reader(io.BytesIO(f.read()), strict)
    st = rd.load()
    if not isinstance(st, dict) or "program_candidates" not in st:
        raise ValueError("%s is not a GEPA state file" % path)
    return st, sorted(rd.named)


def _kind(cand):
    keys = " ".join(cand).lower()
    if "skill" in keys:
        return "skill"
    if "code" in keys or "program" in keys:
        return "code"
    if "prompt" in keys or "instruction" in keys:
        return "prompt"
    return "other"


def _content(cand):
    return json.dumps(cand, sort_keys=True, ensure_ascii=False)


def _num(x):
    if isinstance(x, _Inert) or isinstance(x, (list, tuple, dict, str)) or x is None:
        raise ValueError("score is not a number: %r" % (x,))
    return float(x)


def _dedupe(ids, *score_lists):
    """GEPA may draw the same item twice in one minibatch; keep the first occurrence."""
    seen, keep = set(), []
    for pos, i in enumerate(ids):
        if i not in seen:
            seen.add(i)
            keep.append(pos)
    out = [[ids[p] for p in keep]]
    for s in score_lists:
        out.append(None if s is None else [s[p] for p in keep])
    return out, len(ids) - len(keep)


def import_run(store, name, path, strict=False, exact=False):
    st, named = read_state(path, strict)
    cands = st["program_candidates"]
    val = st["prog_candidate_val_subscores"]
    parents = st["parent_program_for_candidate"]
    trace = st.get("full_program_trace") or []
    all_scores = [_num(v) for d in val for v in d.values()]
    for t in trace:
        all_scores += [_num(v) for v in t.get("subsample_scores") or []]
        all_scores += [_num(v) for v in t.get("new_subsample_scores") or []]
    binary = all(v in (0.0, 1.0) for v in all_scores)

    def res(xs):
        return [bool(x) for x in xs] if binary else [float(x) for x in xs]

    born = {t["new_program_idx"]: t for t in trace if t.get("new_program_idx") is not None}
    val_ids = sorted({i for d in val for i in d}, key=lambda z: (str(type(z)), z))
    info = {"run": name, "placeholder_classes": named, "binary": binary, "dup_minibatch_items": 0,
            "iterations": len(trace), "no_proposal": 0, "exact": bool(exact)}
    with vrsi.Recorder(store, run=name, name=name,
                       framework={"name": "gepa", "version": "state-v%s" % st.get("validation_schema_version", "?")},
                       metrics=[{"name": METRIC, "exact": bool(exact),
                                 "score_type": "binary" if binary else "continuous"}],
                       labels={"source": "gepa_state.bin", "task": name},
                       pseudonymize_items=False, fsync="never",
                       source="imp",   # read from a finished run directory, not observed live
                       context="off",  # the machine doing the import is not where the run happened
                       interpret=True) as rec:  # check() reports vRSI's level of the accepted candidates
        vidx = rec.item_index("dev", ["val:%s" % i for i in val_ids], public=True)
        art = {}

        def candidate(j, gen):
            if j not in art:
                ps = [candidate(p, gen) for p in parents[j] if p is not None]
                art[j] = rec.artifact(_content(cands[j]), kind=_kind(cands[j]), parents=ps,
                                      op="merge" if len(ps) > 1 else ("reflect" if ps else None),
                                      gen=gen, label="candidate %d" % j)
                rec.eval(art[j], vidx, dict(("val:%s" % i, res([s])[0]) for i, s in val[j].items()),
                         metric=METRIC, evaluator="gepa-valset")
            return art[j]

        candidate(0, 0)
        for t in trace:
            i, sel = t["i"], t["selected_program_candidate"]
            if isinstance(sel, (list, tuple)):  # merge step: no single parent
                sel = sel[0]
            base = candidate(sel, i)
            (ids, old, new), dup = _dedupe(list(t.get("subsample_ids") or []),
                                           t.get("subsample_scores"), t.get("new_subsample_scores"))
            info["dup_minibatch_items"] += dup
            j = t.get("new_program_idx")
            if not ids or old is None or len(old) != len(ids):
                if j is not None:
                    candidate(j, i + 1)
                info["no_proposal"] += 1
                continue
            sidx = rec.item_index("search", ["train:%s" % x for x in ids], public=True)
            rec.eval(base, sidx, res(old), metric=METRIC, evaluator="gepa-minibatch", seed=i)
            if new is None or len(new) != len(ids):
                info["no_proposal"] += 1  # no proposal was evaluated in this iteration
                if j is not None:
                    candidate(j, i + 1)
                continue
            if j is not None:
                a = candidate(j, i + 1)
            else:
                a = rec.artifact("%s/iteration %d/rejected proposal" % (name, i), kind="other",
                                 parents=[base], op="reflect", gen=i + 1,
                                 label="iteration %d proposal (text not kept by GEPA)" % i)
            rec.eval(a, sidx, res(new), metric=METRIC, evaluator="gepa-minibatch", seed=i)
            rec.decide(a, "accept" if j is not None else "reject", base=base, metric=METRIC,
                       by="rsi", gate=GATE, reason="iteration %d" % i)
        for j in range(len(cands)):  # candidates that no trace entry introduced
            if j not in art:
                candidate(j, born[j]["i"] + 1 if j in born else 0)
        mean = [sum(_num(v) for v in d.values()) / len(d) if d else 0.0 for d in val]
        best = max(range(len(cands)), key=lambda j: mean[j])
        others = list(dict.fromkeys(art[j] for j in range(1, len(cands)) if art[j] != art[0]))
        if best != 0 and art[best] != art[0]:
            rec.decide(art[best], "accept", base=art[0], metric=METRIC, by="rsi", gate=SELECT,
                       reason="best validation mean of %d candidates" % len(cands),
                       family="%s/best-of-run" % name, members=others)
    info["candidates"] = len(cands)
    return st, info


def check(store, name, st, info):
    """Recompute from the store alone and compare with the GEPA state file."""
    view = View.load(Store(store), run=name)
    cands, val = st["program_candidates"], st["prog_candidate_val_subscores"]
    h = [vrsi.core.ids.content_hash(_content(c).encode("utf-8")) for c in cands]
    mism = []
    means = []
    for j, a in enumerate(h):
        e = view.latest_eval(name, a, "dev", METRIC)
        want = sum(_num(v) for v in val[j].values()) / len(val[j]) if val[j] else 0.0
        means.append(want)
        if e is None or abs(e.rec["mean"] - want) > 1e-12:
            mism.append("candidate %d val mean: store %r, GEPA %r" % (j, e and e.rec["mean"], want))
    levels = collections.Counter()
    acc = rej = rule_bad = 0
    accepted = []
    final = None
    for d in view.decisions.get(name, []):
        if d.get("gate") == SELECT:
            final = {"evidence": d.get("evidence", "none"), "p_adj": d.get("p_adj"),
                     "family_size": d.get("family_size")}
            continue
        s = view.stats.get(d.get("stats", ""), {})
        lv = d.get("evidence", "none")
        if d["verdict"] == "accept":
            acc += 1
            levels[lv] += 1
            pairs = view.pair_evals(name, d["base"], d["artifact"], "search", METRIC)
            ps = paired(pairs[-1][0], pairs[-1][1])
            if not ps.mean > 0:
                rule_bad += 1
            dv = view.pair_evals(name, d["base"], d["artifact"], "dev", METRIC)
            pv = paired(dv[-1][0], dv[-1][1]) if dv else None
            accepted.append({"candidate": h.index(d["artifact"]), "evidence": lv,
                             "minibatch_n": ps.n, "minibatch_gain": ps.mean,
                             "val_n": pv.n if pv else 0, "val_gain": pv.mean if pv else None,
                             "val_p": pv.p_greater() if pv else None, "split_of_stats": s.get("split")})
        else:
            rej += 1
            pairs = view.pair_evals(name, d["base"], d["artifact"], "search", METRIC)
            if paired(pairs[-1][0], pairs[-1][1]).mean > 0:
                rule_bad += 1
    if acc != len(cands) - 1 - sum(1 for j in range(1, len(cands)) if h[j] in h[:j]):
        mism.append("accepted decisions %d vs %d new candidates" % (acc, len(cands) - 1))
    best = max(range(len(cands)), key=lambda j: means[j])
    out = dict(info)
    out.update({"mismatches": mism, "accept": acc, "reject": rej, "rule_violations": rule_bad,
                "accepted_levels": dict(levels), "accepted": accepted,
                "seed_val": means[0], "best_val": means[best], "best_candidate": best,
                "val_items": len(val[0]), "records": dict(view.counts)})
    if best != 0:
        b = view.latest_eval(name, h[0], "dev", METRIC)
        c = view.latest_eval(name, h[best], "dev", METRIC)
        ps = paired(b, c)
        lo, hi = ps.ci(0.05)
        out["best_vs_seed"] = {"n": ps.n, "gain": ps.mean, "p": ps.p_greater(),
                               "ci95": [lo, hi] if ps.n >= 2 else None}
        out["best_vs_seed"].update(final or {})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("store")
    ap.add_argument("runs", nargs="+", metavar="NAME=RUN_DIR")
    ap.add_argument("--json", default="")
    ap.add_argument("--strict", action="store_true", help="refuse files that name any class")
    ap.add_argument("--exact", action="append", default=[], metavar="NAME",
                    help="declare the metric of run NAME exact (deterministic, complete target)")
    a = ap.parse_args(argv)
    results = []
    for spec in a.runs:
        name, _, path = spec.partition("=")
        if not path:
            ap.error("expected NAME=RUN_DIR, got %r" % spec)
        st, info = import_run(a.store, name, path, a.strict, name in a.exact)
        r = check(a.store, name, st, info)
        results.append(r)
        print("%-16s iterations=%d candidates=%d accept=%d reject=%d no_proposal=%d "
              "val %.4f -> %.4f mismatches=%d levels=%s final=%s"
              % (name, r["iterations"], r["candidates"], r["accept"], r["reject"], r["no_proposal"],
                 r["seed_val"], r["best_val"], len(r["mismatches"]), r["accepted_levels"],
                 (r.get("best_vs_seed") or {}).get("evidence")), flush=True)
        for m in r["mismatches"]:
            print("  MISMATCH", m)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(results, f, indent=1, sort_keys=True)
    return 1 if any(r["mismatches"] for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
