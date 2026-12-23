"""Importer for the per-sample validation files of a verl training (``<step>.jsonl``)."""
import json
import os

import pytest

from vrsi import Recorder, Store
from vrsi.adapters import verl
from vrsi.cli.main import main
from vrsi.core.ids import content_hash
from vrsi.core.view import View
from vrsi.sdk import declared
from vrsi.templates.resolve import BUILTIN

DATA = os.path.join(os.path.dirname(__file__), "data", "verl", "validation")
REAL = os.path.join(os.path.dirname(__file__), "data", "verl", "real_531dd74")


def _records(path, *types_):
    return [r for r in Store(path).records() if r["t"] in types_]


def _item(question):
    return content_hash(("<|im_start|>user\n%s<|im_end|>\n<|im_start|>assistant\n" % question).encode())


def _line(text, score=1.0, **more):
    return json.dumps(dict({"input": text, "output": "o", "gts": "g", "score": score, "step": 1}, **more))


def _dir(tmp_path, files):
    root = tmp_path / "val"
    root.mkdir()
    for name, lines in files.items():
        (root / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(root)


def _import(store_path, directory, run="r", **options):
    got = verl.read_verl(directory, **options)
    with Recorder(store_path, run=run, source="imp", metrics=got["metrics"]) as rec:
        return got, verl.record_verl(rec, got)


def test_read_a_validation_directory():
    got = verl.read_verl(DATA)
    assert ([s["step"] for s in got["steps"]], got["samples"], got["skipped"]) == ([0, 100, 200], 5, 0)
    assert got["metrics"] == [{"name": "score", "lower_is_better": False, "score_type": "continuous"}]
    first, = got["steps"][0]["replicates"]
    assert first == {_item("What is 12 + 30?"): 0.0, _item("What is 7 * 6?"): 1.0, _item("What is 100 - 58?"): 0.0,
                     _item("What is 9 * 9?"): 0.0, _item("What is 144 / 12?"): 0.0}


def test_each_sample_over_the_steps(tmp_path):
    store = str(tmp_path / "s")
    got, out = _import(store, DATA)
    assert out == {"steps": 3, "artifacts": 3, "evals": 3, "scores": 15}
    assert Store(store).verify().ok
    steps = [content_hash(("verl/r/step %d" % n).encode()) for n in (0, 100, 200)]
    arts = _records(store, "artifact")
    assert [(a["hash"], a["kind"], a["parents"], a.get("inferred"), a["src"]) for a in arts] == [
        (steps[0], "weights", [], None, "imp"), (steps[1], "weights", [steps[0]], ["parents"], "imp"),
        (steps[2], "weights", [steps[1]], ["parents"], "imp")]
    assert arts[1]["label"] == "step 100 (hash of this name; the validation files hold no weights)"
    # the three files list the samples in three different orders: one index all the same
    index, = _records(store, "item_index")
    assert (index["n"], index["pd"], index["split"]) == (5, "pseudo", "dev")
    assert not any("What is" in json.dumps(r) for r in Store(store).records())  # no prompt text in the log
    view = View.load(Store(store))
    order = sorted(_item(q) for q in ("What is 12 + 30?", "What is 7 * 6?", "What is 100 - 58?", "What is 9 * 9?",
                                      "What is 144 / 12?"))
    path = {item: [] for item in order}
    for step in steps:
        ev, = view.evals_for("r", step, "dev", "score")
        assert (ev.rec["evaluator"], ev.rec["seed"]) == ("verl-validation", 1)
        for item, value in zip(order, ev.rec["scores"]):
            path[item].append(value)
    assert path[_item("What is 12 + 30?")] == [0.0, 1.0, 1.0]     # wrong, then right from step 100 on
    assert path[_item("What is 100 - 58?")] == [0.0, 0.0, 1.0]
    assert path[_item("What is 144 / 12?")] == [0.0, 1.0, 0.0]    # right at step 100, wrong again at 200
    assert path[_item("What is 7 * 6?")] == [1.0, 1.0, 1.0]
    assert not _records(store, "decision", "stats", "train_log")
    told = declared(view, "r")
    assert (told["observes"], [a["name"] for a in told["adapters"]]) == (["artifact", "eval"], ["verl-validation"])


def test_cli(tmp_path, capsys):
    store = str(tmp_path / "s")
    assert main(["import-verl", store, DATA, "--run", "demo"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "3 steps: 3 artifacts, 3 measurements holding 15 sample scores of 5 distinct samples"]
    assert main(["import-verl", store, DATA, "--run", "other", "--metric", "acc", "--lower-is-better"]) == 0
    view = View.load(Store(store))
    assert view.lower_is_better("other", "acc") and not view.lower_is_better("demo", "score")
    # the artifact of a step is named with the run: step 0 of two runs is two artifacts
    assert len({a["hash"] for a in _records(store, "artifact")}) == 6
    assert main(["verify", store]) == 0
    assert BUILTIN["verl-validation"] == {"via": "files", "command": "vrsi import-verl {store} DIR --run {run}"}


def test_a_prompt_that_occurs_several_times_in_a_step(tmp_path):
    directory = _dir(tmp_path, {"5.jsonl": [_line("a", 1.0), _line("a", 0.0), _line("b", 0.5), _line("a", 0.25)]})
    store = str(tmp_path / "s")
    got, out = _import(store, directory)
    assert out == {"steps": 1, "artifacts": 1, "evals": 3, "scores": 4}
    a, b = content_hash(b"a"), content_hash(b"b")
    assert got["steps"][0]["replicates"] == [{a: 1.0, b: 0.5}, {a: 0.0}, {a: 0.25}]
    evals = _records(store, "eval")
    assert [e["seed"] for e in evals] == [1, 2, 3]
    assert "mask" not in evals[0] and "mask" in evals[1]
    assert [e["mean"] for e in evals] == [0.75, 0.0, 0.25]


def test_lines_and_files_out_of_shape(tmp_path, capsys):
    directory = _dir(tmp_path, {
        "10.jsonl": [_line("a", 0.0), "not json", "[1]", "", _line(7), _line("b", True), _line("c", None),
                     _line("d", float("inf")), json.dumps({"input": "e"})],
        "2.jsonl": [_line("a", 1)],
        "3.jsonl": ["not json"],            # no usable line: the step is left out
        "final.jsonl": [_line("z")], "4.json": [_line("z")], "notes.txt": ["x"]})
    got = verl.read_verl(directory)
    assert ([s["step"] for s in got["steps"]], got["skipped"], got["samples"]) == ([2, 10], 8, 1)
    assert main(["import-verl", str(tmp_path / "s"), directory, "--run", "r"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "8 lines skipped: no text input or no number in the field"


def test_steps_with_different_samples_get_their_own_index(tmp_path):
    directory = _dir(tmp_path, {"1.jsonl": [_line("a"), _line("b")], "2.jsonl": [_line("b"), _line("c")]})
    store = str(tmp_path / "s")
    got, _ = _import(store, directory)
    assert got["samples"] == 3 and len(_records(store, "item_index")) == 2


def test_inputs_that_cannot_be_used_write_nothing(tmp_path):
    with pytest.raises(ValueError, match="cannot be a metric name"):
        verl.read_verl(DATA, metric="two words")
    with pytest.raises(ValueError, match="is not a directory"):
        verl.read_verl(os.path.join(DATA, "0.jsonl"))
    with pytest.raises(ValueError, match="holds no <step>.jsonl file with a text input and a number in the field 'speed'"):
        verl.read_verl(DATA, metric="speed")
    store = str(tmp_path / "s")
    assert main(["import-verl", store, str(tmp_path), "--run", "r"]) != 0
    assert not os.path.exists(store) or not list(Store(store).records())


def _raw(directory):
    """The files read again without the importer: {step: [(prompt hash, score), ...]} in file order."""
    out = {}
    for name in os.listdir(directory):
        with open(os.path.join(directory, name), encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle]
        out[int(name[:-len(".jsonl")])] = [(content_hash(line["input"].encode()), line["score"]) for line in lines]
    return out


@pytest.mark.parametrize("directory, ones", [(REAL, 0), (REAL + "_flexible", 11)])
def test_files_a_verl_training_wrote(tmp_path, directory, ones):
    # six samples of the four files verl 0.11.0.dev (commit 531dd74a) wrote, and the same scored again
    raw = _raw(directory)
    assert sorted(raw) == [0, 2, 4, 6] and sum(score for rows in raw.values() for _, score in rows) == ones
    store = str(tmp_path / "s")
    got, out = _import(store, directory)
    assert (got["skipped"], got["samples"], out) == (0, 6, {"steps": 4, "artifacts": 4, "evals": 4, "scores": 24})
    assert Store(store).verify().ok
    index, = _records(store, "item_index")      # one index: verl's uid changes at every step, the prompt does not
    order = sorted({item for rows in raw.values() for item, _ in rows})
    view = View.load(Store(store))
    for step, rows in raw.items():
        ev, = view.evals_for("r", content_hash(("verl/r/step %d" % step).encode()), "dev", "score")
        assert dict(zip(order, ev.rec["scores"])) == dict(rows)
    text = json.dumps(list(Store(store).records()))
    assert "Qwen" not in text and "####" not in text    # neither prompt nor output in the log


def test_the_rescored_real_files_tell_a_wrong_pairing():
    # the check above means something only where scores differ between samples: here they do
    raw = _raw(REAL + "_flexible")
    paths = {}
    for step in sorted(raw):
        for item, score in raw[step]:
            paths.setdefault(item, []).append(score)
    assert sorted(paths.values()) == [[0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 1.0, 0.0, 1.0],
                                      [1.0, 0.0, 0.0, 0.0], [1.0, 1.0, 0.0, 1.0], [1.0, 1.0, 1.0, 1.0]]
    uids = set()
    for name in os.listdir(REAL):
        with open(os.path.join(REAL, name), encoding="utf-8") as handle:
            uids.update(json.loads(line)["uid"] for line in handle)
    assert len(uids) == 24      # six samples at four steps: verl gave every line its own uid
