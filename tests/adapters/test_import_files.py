"""Importers for what training and evaluation tools leave on disk: full fine-tuning output
directories, scalar logs (JSONL, CSV) and lm-evaluation-harness samples files."""
import hashlib
import json
import os
import shutil

import pytest

from vrsi import Recorder, Store
from vrsi.adapters import lm_eval, scalars, train_dir
from vrsi.cli.main import main
from vrsi.core.view import View
from vrsi.sdk import declared

DATA = os.path.join(os.path.dirname(__file__), "data")
FULL_FT = os.path.join(DATA, "full_ft")
MC = os.path.join(DATA, "lm_eval", "samples_tiny_mc_2026-12-08T13-25-15.645287.jsonl")
GEN = os.path.join(DATA, "lm_eval", "samples_tiny_gen_2026-12-08T13-25-15.645287.jsonl")


def _records(path, *types_):
    return [r for r in Store(path).records() if r["t"] in types_]


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return str(path)


# ------------------------------------------------------------------ full fine-tuning directory

def test_read_real_trainer_output_directory():
    got = train_dir.read_train_dir(FULL_FT)
    with open(os.path.join(FULL_FT, "model.safetensors"), "rb") as fh:
        assert got["hash"] == "sha256:" + hashlib.sha256(fh.read()).hexdigest()
    assert (got["file"], got["kind"], got["size"]) == ("model.safetensors", "weights", 64840)
    # the Trainer left no state in the output directory itself: the highest checkpoint's is read
    assert got["state_file"] == os.path.join("checkpoint-20", "trainer_state.json")
    assert got["state"]["steps"] == 20 and got["state"]["batch"] == 8 and got["state"]["epochs"] == 3
    steps = [step for step, _epoch, _metrics in got["state"]["log"]]
    assert steps == [5, 10, 10, 15, 20, 20]
    assert got["state"]["log"][0][2]["loss"] == pytest.approx(3.90797)
    assert "eval_loss" in got["state"]["log"][-1][2]
    assert "loaded_from" not in got  # transformers 5 writes no model name into config.json
    assert train_dir.read_train_dir(FULL_FT, hash_limit=10)["hash"] is None


def test_read_train_dir_prefers_own_state_and_reads_older_config(tmp_path):
    d = tmp_path / "out"
    shutil.copytree(FULL_FT, d)
    shutil.copy(d / "checkpoint-10" / "trainer_state.json", d / "trainer_state.json")
    (d / "checkpoint-x").mkdir()  # not a checkpoint name: ignored
    (d / "config.json").write_text(json.dumps({"_name_or_path": "/home/alice/models/Qwen3-1.7B-Base"}))
    got = train_dir.read_train_dir(str(d))
    assert got["state_file"] == "trainer_state.json" and len(got["state"]["log"]) == 3
    assert got["loaded_from"] == "Qwen3-1.7B-Base"  # of a path only the last component


def test_read_train_dir_refuses_what_it_cannot_describe(tmp_path):
    with pytest.raises(FileNotFoundError, match="not a directory"):
        train_dir.read_train_dir(str(tmp_path / "absent"))
    with pytest.raises(ValueError, match="nothing to import"):
        train_dir.read_train_dir(str(tmp_path))
    (tmp_path / "adapter_config.json").write_text("{}")
    with pytest.raises(ValueError, match="import-adapter"):
        train_dir.read_train_dir(str(tmp_path))


def test_import_train_command(store_path, capsys):
    assert main(["import-train", store_path, FULL_FT, "--run", "ft", "--label", "round-3",
                 "--base-model", "/home/alice/models/tiny-gpt2"]) == 0
    out = capsys.readouterr().out
    assert "6 log records imported" in out and "checkpoint-20" in out and "weights artifact: sha256:" in out
    assert Store(store_path).verify().ok
    train, = _records(store_path, "train")
    assert train["src"] == "imp" and train["base_model"] == "tiny-gpt2" and "inferred" not in train
    assert train["steps"] == 20 and train["hp"] == {"batch": 8, "epochs": 3} and "peft" not in train
    assert [lg["step"] for lg in _records(store_path, "train_log")] == [5, 10, 10, 15, 20, 20]
    art, = _records(store_path, "artifact")
    assert art["kind"] == "weights" and art["train"] == train["id"] and art["label"] == "round-3"
    assert not _records(store_path, "train_end")  # the directory does not say how training ended
    got = declared(View.load(Store(store_path)), "ft")
    assert [a["name"] for a in got["adapters"]] == ["train-dir"]
    with open(os.path.join(store_path, "log", "000001.jsonl"), encoding="utf-8") as fh:
        assert "alice" not in fh.read()


def test_import_train_marks_a_name_from_config_as_inferred_and_reports_missing_parts(tmp_path, store_path, capsys):
    d = tmp_path / "out"
    d.mkdir()
    shutil.copy(os.path.join(FULL_FT, "checkpoint-10", "trainer_state.json"), d)
    (d / "config.json").write_text(json.dumps({"_name_or_path": "org/base"}))
    assert main(["import-train", store_path, str(d), "--run", "ft"]) == 0
    assert "not recorded (no single weight file)" in capsys.readouterr().out
    train, = _records(store_path, "train")
    assert train["base_model"] == "org/base" and train["inferred"] == ["base_model"]
    assert not _records(store_path, "artifact")

    w = tmp_path / "weights-only"
    w.mkdir()
    shutil.copy(os.path.join(FULL_FT, "model.safetensors"), w)
    assert main(["import-train", store_path, str(w), "--run", "ft2"]) == 0
    assert "no loss curve imported" in capsys.readouterr().out
    assert main(["import-train", store_path, str(tmp_path / "absent"), "--run", "ft3"]) == 3
    assert "not a directory" in capsys.readouterr().err


# ------------------------------------------------------------------ scalar logs

JSONL = "\n".join([
    '{"step": 0, "loss": 2.5, "lr": 1e-4, "epoch": 0.0, "phase": "train", "ok": true}',
    '',
    '{"step": 10, "loss": NaN, "grad/norm": 0.5, "epoch": 0.5, "extra": {"a": 1}}',
    'not json',
    '[1, 2]',
    '{"loss": 1.0}',
    '{"step": -1, "loss": 1.0}',
    '{"step": 2.5, "loss": 1.0}',
    '{"step": 20.0, "phase": "eval"}',
]) + "\n"


def test_read_scalars_jsonl(tmp_path):
    got = scalars.read_scalars(_write(tmp_path / "log.jsonl", JSONL), epoch="epoch")
    assert got["format"] == "jsonl" and got["skipped"] == 5
    assert got["rows"][0] == (0, 0.0, {"loss": 2.5, "lr": 1e-4})  # text and booleans are not metrics
    step, epoch, metrics = got["rows"][1]
    assert (step, epoch) == (10, 0.5) and metrics["grad_norm"] == 0.5 and metrics["loss"] != metrics["loss"]
    assert got["rows"][2] == (20, None, {})  # a whole float is a step; the line has no number
    only = scalars.read_scalars(str(tmp_path / "log.jsonl"), columns=["loss"])
    assert only["rows"][0] == (0, None, {"loss": 2.5, }) and "grad_norm" not in only["rows"][1][2]


def test_read_scalars_csv_and_tsv(tmp_path):
    text = "iteration,lm loss,lr,note,epoch\n100,3.25,1e-4,warmup,1\n200,inf,,ok,2\n300,2.75\nx,1,1,1,1\n400,1_000,5e-5,,3\n"
    got = scalars.read_scalars(_write(tmp_path / "m.csv", "﻿" + text), step="iteration", epoch="epoch")
    assert got["skipped"] == 2  # the short row and the row without a step number
    assert got["rows"][0] == (100, 1, {"lm_loss": 3.25, "lr": 1e-4})
    assert got["rows"][1][2] == {"lm_loss": float("inf")}  # empty cell: no number
    assert got["rows"][2] == (400, 3, {"lr": 5e-5})  # "1_000" is text, not the number 1000
    tsv = scalars.read_scalars(_write(tmp_path / "m.tsv", text.replace(",", "\t")), step="iteration")
    assert [r[0] for r in tsv["rows"]] == [100, 200, 400]
    assert scalars.read_scalars(_write(tmp_path / "m.log", text), fmt="csv", step="iteration")["skipped"] == 2


def test_read_scalars_refuses_ambiguous_input(tmp_path):
    with pytest.raises(ValueError, match="cannot tell the format"):
        scalars.read_scalars(_write(tmp_path / "m.log", "step,loss\n1,2\n"))
    with pytest.raises(ValueError, match="become the metric name"):
        scalars.read_scalars(_write(tmp_path / "a.jsonl", '{"step": 1, "a/b": 1, "a b": 2}\n'))
    wide = {"step": 1}
    wide.update({"m%d" % i: i for i in range(scalars.MAX_METRICS + 1)})
    path = _write(tmp_path / "w.jsonl", json.dumps(wide) + "\n")
    with pytest.raises(ValueError, match="choose the columns"):
        scalars.read_scalars(path)
    assert len(scalars.read_scalars(path, columns=["m1", "m2"])["rows"][0][2]) == 2


def test_import_scalars_command_writes_and_extends_a_training(tmp_path, store_path, capsys):
    path = _write(tmp_path / "log.jsonl", JSONL)
    assert main(["import-scalars", store_path, path, "--run", "sft", "--epoch", "epoch", "--trainer", "megatron-lm",
                 "--base-model", "Qwen/Qwen3-1.7B-Base", "--label", "round-1"]) == 0
    out = capsys.readouterr().out
    assert "2 log records imported" in out and "5 lines skipped" in out and "--train" in out
    train, = _records(store_path, "train")
    assert train["src"] == "imp" and train["trainer"] == {"name": "megatron-lm"}
    assert train["base_model"] == "Qwen/Qwen3-1.7B-Base" and train["label"] == "round-1"
    logs = _records(store_path, "train_log")
    assert logs[0]["metrics"] == {"loss": 2.5, "lr": 1e-4} and logs[0]["epoch"] == 0.0
    assert logs[1]["nonfinite"] == ["loss"] and logs[1]["metrics"] == {"grad_norm": 0.5}

    more = _write(tmp_path / "eval.csv", "step,eval_loss\n10,2.0\n20,1.5\n")
    assert main(["import-scalars", store_path, more, "--run", "sft", "--train", train["id"]]) == 0
    out = capsys.readouterr().out
    assert "2 log records imported" in out and "--train" not in out and "skipped" not in out
    assert len(_records(store_path, "train")) == 1 and len(_records(store_path, "train_log")) == 4
    assert all(lg["train"] == train["id"] and lg["src"] == "imp" for lg in _records(store_path, "train_log"))
    assert Store(store_path).verify().ok

    assert main(["import-scalars", store_path, more, "--run", "other", "--train", train["id"]]) == 3
    assert "has no train record" in capsys.readouterr().err
    assert main(["import-scalars", store_path, more, "--run", "sft", "--columns", "eval_loss,loss"]) == 0
    assert len(_records(store_path, "train")) == 2


# ------------------------------------------------------------------ lm-eval samples

def test_read_real_lm_eval_samples():
    assert lm_eval.task_of(MC) == "tiny_mc" and lm_eval.task_of("/x/results.jsonl") is None
    mc = lm_eval.read_samples(MC)
    assert mc["docs"] == [str(i) for i in range(12)] and mc["skipped"] == 0 and mc["left_out"] == []
    acc = mc["filters"]["none"]["acc"]
    assert len(acc) == 12 and sum(acc.values()) == 3.0  # lm-eval printed acc 0.25
    gen = lm_eval.read_samples(GEN)
    assert gen["docs"] == [str(i) for i in range(12)]  # 24 lines: every document under both filters
    assert sorted(gen["filters"]) == ["flexible", "strict"]
    assert list(gen["filters"]["strict"]) == ["exact_match"]  # bleu holds a pair of texts per document
    assert sorted(gen["left_out"]) == [("flexible", "bleu"), ("strict", "bleu")]


def test_read_samples_skips_and_refuses(tmp_path):
    lines = ['{"doc_id": 0, "filter": "none", "metrics": ["acc", "f1"], "acc": 1.0, "f1": NaN}',
             '{"doc_id": "b", "metrics": ["acc"], "acc": 0.5}',
             '{"doc_id": true, "metrics": ["acc"], "acc": 1.0}', '{"doc_id": 3, "acc": 1.0}', 'x', '']
    got = lm_eval.read_samples(_write(tmp_path / "s.jsonl", "\n".join(lines)))
    assert got["docs"] == ["0", "b"] and got["skipped"] == 3
    assert got["filters"] == {"none": {"acc": {"0": 1.0, "b": 0.5}}} and got["left_out"] == [("none", "f1")]
    with pytest.raises(ValueError, match="appears twice"):
        lm_eval.read_samples(_write(tmp_path / "d.jsonl", (lines[0] + "\n") * 2))
    with pytest.raises(ValueError, match="no lm-eval sample"):
        lm_eval.read_samples(_write(tmp_path / "e.jsonl", "{}\n"))


def test_import_lm_eval_command(store_path, capsys):
    with Recorder(store_path, run="ft") as rec:
        weights = rec.artifact("w", kind="weights")
    assert main(["import-lm-eval", store_path, MC, "--run", "ft", "--artifact", weights, "--split", "dev"]) == 0
    out = capsys.readouterr().out
    assert "task tiny_mc: 12 documents" in out and "metric acc, 12 documents, passed or failed per document" in out
    ev, = _records(store_path, "eval")
    assert ev["src"] == "imp" and ev["metric"] == "acc" and ev["evaluator"] == "lm-eval/tiny_mc"
    assert ev["n"] == 12 and ev["mean"] == 0.25 and "bits" in ev and ev["split"] == "dev"
    index, = _records(store_path, "item_index")
    assert index["n"] == 12 and all(i.startswith("hmac:") for i in index["items"])  # ids pseudonymised by default
    with open(os.path.join(store_path, "log", "000001.jsonl"), encoding="utf-8") as fh:
        log = fh.read()
    assert "0 + 1 =" not in log and "arg_0" not in log  # no document, prompt or answer enters the log

    assert main(["import-lm-eval", store_path, GEN, "--run", "ft", "--artifact", weights, "--split", "holdout",
                 "--filter", "strict", "--scores"]) == 0
    out = capsys.readouterr().out
    assert "metric exact_match@strict, 12 documents, a score per document" in out
    assert "metric bleu (filter strict) left out" in out and "@flexible" not in out
    assert [e["metric"] for e in _records(store_path, "eval")] == ["acc", "exact_match@strict"]
    assert _records(store_path, "eval")[1]["scores"] == [0.0] * 12
    assert Store(store_path).verify().ok
    assert View.load(Store(store_path)).evals[("ft", weights)][1].rec["split"] == "holdout"


def test_import_lm_eval_refuses_unknown_artifact_filter_and_task(tmp_path, store_path, capsys):
    with Recorder(store_path, run="ft") as rec:
        weights = rec.artifact("w", kind="weights")
    base = ["--run", "ft", "--split", "dev"]
    assert main(["import-lm-eval", store_path, MC, "--artifact", "sha256:" + "0" * 64] + base) == 3
    assert "has no artifact" in capsys.readouterr().err
    assert main(["import-lm-eval", store_path, GEN, "--artifact", weights, "--filter", "none"] + base) == 3
    assert "no filter none in the file (it has: flexible, strict)" in capsys.readouterr().err
    other = tmp_path / "copy.jsonl"
    shutil.copy(MC, other)
    assert main(["import-lm-eval", store_path, str(other), "--artifact", weights] + base) == 3
    assert "does not say the task" in capsys.readouterr().err
    assert main(["import-lm-eval", store_path, str(other), "--artifact", weights, "--task", "mc"] + base) == 0
    assert not [r for r in _records(store_path, "eval") if r["metric"] != "acc"]
    assert _records(store_path, "eval")[0]["evaluator"] == "lm-eval/mc"
