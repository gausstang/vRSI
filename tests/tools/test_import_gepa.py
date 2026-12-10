"""The GEPA state importer (tools/replay/import_gepa_state.py) on a small synthetic run."""
import importlib.util
import os
import pickle

import pytest

_p = os.path.join(os.path.dirname(__file__), "..", "..", "tools", "replay", "import_gepa_state.py")
_spec = importlib.util.spec_from_file_location("import_gepa_state", _p)
gepa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gepa)


def _state():
    return {
        "program_candidates": [{"prompt": "a"}, {"prompt": "b"}],
        "prog_candidate_val_subscores": [{0: 0.0, 1: 1.0, 2: 0.0, 3: 0.0}, {0: 1.0, 1: 1.0, 2: 1.0, 3: 0.0}],
        "parent_program_for_candidate": [[None], [0]],
        "validation_schema_version": 4,
        "full_program_trace": [
            {"i": 0, "selected_program_candidate": 0, "subsample_ids": [5, 6, 6],
             "subsample_scores": [1.0, 0.0, 0.0], "new_subsample_scores": [1.0, 0.0, 0.0]},
            {"i": 1, "selected_program_candidate": 0, "subsample_ids": [7, 8, 9],
             "subsample_scores": [0.0, 0.0, 1.0], "new_subsample_scores": [1.0, 0.0, 1.0],
             "new_program_idx": 1, "evaluated_val_indices": [0, 1, 2, 3]},
            {"i": 2, "selected_program_candidate": 1, "subsample_ids": [5, 7, 9],
             "subsample_scores": [1.0, 1.0, 1.0]},
        ],
    }


class _Evil:
    def __reduce__(self):
        return (os.mkdir, (os.environ["VRSI_EVIL_DIR"],))


def test_import_and_check(tmp_path):
    f = tmp_path / "gepa_state.bin"
    f.write_bytes(pickle.dumps(_state()))
    store = str(tmp_path / "store")
    st, info = gepa.import_run(store, "toy", str(tmp_path))
    r = gepa.check(store, "toy", st, info)
    assert r["mismatches"] == [] and r["rule_violations"] == 0
    assert (r["accept"], r["reject"], r["no_proposal"], r["dup_minibatch_items"]) == (1, 1, 1, 1)
    assert r["seed_val"] == 0.25 and r["best_val"] == 0.75
    assert r["accepted"][0]["minibatch_n"] == 3 and r["accepted"][0]["val_n"] == 4
    assert r["best_vs_seed"]["gain"] == 0.5 and r["best_vs_seed"]["family_size"] == 1
    assert r["accepted_levels"] == {"E1": 1}  # 2 discordant items of 4: positive, not significant


def test_pickle_code_is_not_run(tmp_path, monkeypatch):
    target = tmp_path / "pwned"
    monkeypatch.setenv("VRSI_EVIL_DIR", str(target))
    st = _state()
    st["evaluation_cache"] = _Evil()
    f = tmp_path / "gepa_state.bin"
    f.write_bytes(pickle.dumps(st))
    got, named = gepa.read_state(str(f))
    assert not target.exists()
    assert got["program_candidates"] == st["program_candidates"] and named
    with pytest.raises(pickle.UnpicklingError):
        gepa.read_state(str(f), strict=True)
