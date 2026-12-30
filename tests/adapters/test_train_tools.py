"""Training records (full fine-tuning, LoRA, QLoRA) and tool-call records, with their adapters."""
import io
import json
import math
import os
import shutil
import subprocess
import sys
import types

import pytest

from conftest import needs_crypto
from vrsi import Recorder, Store
from vrsi.adapters import hf
from vrsi.adapters import peft as vpeft
from vrsi.cli.main import main
from vrsi.core.schema import validate_record
from vrsi.core.store import StoreError, StoreLocked
from vrsi.core.trace import LogIndex, provenance, trace
from vrsi.core.view import View
from vrsi.dashboard.summary import summarize
from vrsi.exporters.tabular import build_sqlite, sql_ddl
from vrsi.hooks import claude_code as cc

LORA = {"peft_type": "LORA", "r": 8, "lora_alpha": 16, "lora_dropout": 0.05, "bias": "none",
        "target_modules": ["v_proj", "q_proj"], "task_type": "CAUSAL_LM", "use_dora": False,
        "use_rslora": True, "modules_to_save": None, "revision": "main",
        "base_model_name_or_path": "/home/alice/models/Qwen3-14B"}


def _records(path, *types_):
    return [r for r in Store(path).records() if r["t"] in types_]


# ------------------------------------------------------------------ training: recorder

def test_training_is_recorded_and_linked(rec, store_path):
    base = rec.artifact("base weights", kind="weights")
    tr = rec.train(base=base, base_model="org/model", peft={"type": "LORA", "r": 4},
                   quant={"bits": 4, "type": "nf4"}, hp={"lr": 1e-4, "batch": 8}, data={"n": 100},
                   params={"total": 1000, "trainable": 10}, steps=50)
    rec.train_log(tr, 10, {"loss": 2.5, "learning_rate": 1e-4}, epoch=0.2)
    rec.train_log(tr, 20, {"loss": float("nan"), "grad_norm": float("inf"), "eval_loss": 2.0})
    rec.train_log(tr, 30, {"note": "text", "flag": True})  # no number left: nothing is written
    rec.train_end(tr, steps=50, epoch=1.0, secs=3.5)
    out = rec.artifact("adapter bytes", kind="adapter", parents=[base], op="train", train=tr)
    rec.close()
    st = Store(store_path)
    assert st.verify().ok
    train, = _records(store_path, "train")
    assert train["id"] == tr and train["peft"] == {"type": "LORA", "r": 4} and train["quant"]["bits"] == 4
    assert "label" not in train and "device" not in train  # what was not given is absent, not empty
    logs = _records(store_path, "train_log")
    assert [lg["step"] for lg in logs] == [10, 20]
    assert logs[1]["metrics"] == {"eval_loss": 2.0} and sorted(logs[1]["nonfinite"]) == ["grad_norm", "loss"]
    end, = _records(store_path, "train_end")
    assert end["train"] == tr and end["outcome"] == "ok" and end["secs"] == 3.5
    v = View.load(st)
    assert v.trains["t1"][0]["id"] == tr and len(v.train_logs[tr]) == 2
    assert v.train_ends[tr]["id"] == end["id"] and v.train_outputs[tr] == [out]


def test_training_schema_rules(rec, store_path):
    tr = rec.train(params={"total": 10, "trainable": 10})
    rec.train_log(tr, 1, {"loss": 1.0})
    rec.train_end(tr, outcome="error", error="RuntimeError")
    rec.close()
    train, log, end = _records(store_path, "train", "train_log", "train_end")

    def bad(base, **change):
        r = dict(base)
        for k, v in change.items():
            if v is None:
                r.pop(k)
            else:
                r[k] = v
        return validate_record(r)

    assert not validate_record(train) and not validate_record(log) and not validate_record(end)
    assert bad(train, params={"total": 1, "trainable": 2})
    assert bad(train, peft={"r": 4})  # a peft object must name its method
    assert bad(train, quant={"type": "nf4"})  # a quant object must give the bit width
    assert bad(train, unknown=1)
    assert bad(log, metrics=None)
    assert bad(log, nonfinite=["loss"])  # the same name in metrics and nonfinite
    assert bad(log, metrics={"bad key": 1.0})
    assert bad(end, outcome="ok")  # error name without outcome error
    assert bad(end, outcome="cancelled")
    with pytest.raises(Exception):
        Recorder(store_path, run="t1", mode="reuse",
                 reuse=["eval_cache", "parent_select", "contrast", "regression_guard", "holdout_gate",
                        "advise"]).train(params={"total": 1, "trainable": 2})


# ------------------------------------------------------------------ PEFT adapter directories

def test_peft_facts_from_config():
    f = vpeft.peft_facts(LORA)
    assert f == {"type": "LORA", "r": 8, "alpha": 16, "dropout": 0.05, "bias": "none",
                 "targets": ["q_proj", "v_proj"], "task": "CAUSAL_LM", "dora": False, "rslora": True}
    assert vpeft.peft_facts({"r": 8}) is None and vpeft.peft_facts(None) is None
    assert vpeft.peft_facts({"peft_type": "LORA", "target_modules": ".*attn", "r": True,
                             "lora_dropout": 7, "lora_alpha": float("nan")}) == \
        {"type": "LORA", "targets": [".*attn"]}

    class Kind:  # a live PEFT config holds enum members and a set of modules
        value = "IA3"

    class Live:
        def to_dict(self):
            return {"peft_type": Kind(), "target_modules": {"b", "a"}}

    assert vpeft.peft_facts(Live()) == {"type": "IA3", "targets": ["a", "b"]}


def test_quant_facts():
    assert vpeft.quant_facts({"load_in_4bit": True, "bnb_4bit_quant_type": "nf4",
                              "bnb_4bit_use_double_quant": True, "bnb_4bit_compute_dtype": "torch.bfloat16",
                              "quant_method": "bitsandbytes"}) == \
        {"bits": 4, "type": "nf4", "double": True, "compute": "bfloat16", "lib": "bitsandbytes"}
    assert vpeft.quant_facts({"load_in_8bit": True, "load_in_4bit": False}) == {"bits": 8}
    assert vpeft.quant_facts({"bits": 4, "quant_method": "gptq"}) == {"bits": 4, "lib": "gptq"}
    assert vpeft.quant_facts({"load_in_4bit": False}) is None and vpeft.quant_facts(None) is None
    assert vpeft.quant_facts({"bits": True}) is None


def test_model_name_keeps_hub_ids_and_drops_directories():
    assert vpeft.model_name("Qwen/Qwen3-14B") == "Qwen/Qwen3-14B"
    assert vpeft.model_name("gpt2") == "gpt2"
    assert vpeft.model_name("/home/alice/models/Qwen3-14B") == "Qwen3-14B"
    assert vpeft.model_name("C:\\Users\\alice\\models\\Qwen3-14B\\") == "Qwen3-14B"
    assert vpeft.model_name("./a/b/c") == "c"
    assert vpeft.model_name("") is None and vpeft.model_name(None) is None and vpeft.model_name("/") is None


def _adapter_dir(tmp_path, state=True, weights=b"adapter-weights"):
    d = tmp_path / "adapter"
    d.mkdir()
    (d / "adapter_config.json").write_text(json.dumps(LORA), encoding="utf-8")
    if weights is not None:
        (d / "adapter_model.safetensors").write_bytes(weights)
    if state:
        (d / "trainer_state.json").write_text(json.dumps({
            "max_steps": 20, "train_batch_size": 4, "num_train_epochs": 2.0, "log_history": [
                {"step": 10, "epoch": 1.0, "loss": 2.0, "learning_rate": 1e-4},
                {"step": 20, "epoch": 2.0, "eval/loss": 1.5},
                {"epoch": 2.0, "train_runtime": 3.0},  # no step: not a point of the curve
                "junk"]}), encoding="utf-8")
    return str(d)


def test_read_adapter_dir(tmp_path):
    d = _adapter_dir(tmp_path)
    got = vpeft.read_adapter_dir(d)
    assert got["base_model"] == "Qwen3-14B" and got["base_rev"] == "main"
    assert got["peft"]["r"] == 8 and got["peft"]["config"].startswith("sha256:")
    assert got["kind"] == "adapter" and got["size"] == 15
    import hashlib
    assert got["hash"] == "sha256:" + hashlib.sha256(b"adapter-weights").hexdigest()
    assert got["state"]["steps"] == 20 and got["state"]["batch"] == 4
    assert got["state"]["log"] == [(10, 1.0, {"loss": 2.0, "learning_rate": 1e-4}),
                                   (20, 2.0, {"eval_loss": 1.5})]
    assert vpeft.read_adapter_dir(d, hash_limit=3)["hash"] is None  # too large to hash: no id
    with pytest.raises(FileNotFoundError):
        vpeft.read_adapter_dir(str(tmp_path))
    with open(os.path.join(d, "adapter_config.json"), "w") as fh:
        fh.write('{"r": 8}')
    with pytest.raises(ValueError):
        vpeft.read_adapter_dir(d)
    with open(os.path.join(d, "adapter_config.json"), "w") as fh:
        fh.write("[1]")
    with pytest.raises(ValueError):
        vpeft.read_adapter_dir(d)


def test_import_adapter_dir_marks_everything_imported(tmp_path, store_path, capsys):
    d = _adapter_dir(tmp_path)
    assert main(["import-adapter", store_path, d, "--run", "imp", "--quant-bits", "4", "--label", "run-7"]) == 0
    out = capsys.readouterr().out
    assert "2 log records imported" in out and "sha256:" in out and "--quant-bits" not in out
    assert Store(store_path).verify().ok
    train, = _records(store_path, "train")
    assert train["src"] == "imp" and train["quant"] == {"bits": 4} and train["steps"] == 20
    assert train["hp"] == {"batch": 4, "epochs": 2.0} and train["base_model"] == "Qwen3-14B"
    logs = _records(store_path, "train_log")
    assert [lg["src"] for lg in logs] == ["imp", "imp"]
    art, = _records(store_path, "artifact")
    assert art["train"] == train["id"] and art["kind"] == "adapter" and art["src"] == "imp"
    assert not _records(store_path, "train_end")  # a directory does not say how training ended
    assert "alice" not in open(os.path.join(store_path, "log", "000001.jsonl"), encoding="utf-8").read()


def test_import_adapter_without_weights_or_quant(tmp_path, store_path, capsys):
    d = _adapter_dir(tmp_path, state=False, weights=None)
    assert main(["import-adapter", store_path, d, "--run", "imp"]) == 0
    out = capsys.readouterr().out
    assert "not recorded (no single weight file)" in out and "--quant-bits" in out
    train, = _records(store_path, "train")
    assert "quant" not in train and "hp" not in train and not _records(store_path, "artifact")


# ------------------------------------------------------------------ Hugging Face trainer callback

class _Tensor:
    def __init__(self, n, grad):
        self._n, self.requires_grad = n, grad

    def numel(self):
        return self._n


class _Model:
    device = "cpu"

    def __init__(self, peft=True, quant=None):
        self.config = types.SimpleNamespace(_name_or_path="org/tiny", quantization_config=quant)
        if peft:
            self.active_adapter = "default"
            self.peft_config = {"default": dict(LORA)}

    def parameters(self):
        return [_Tensor(900, False), _Tensor(100, True)]


class _Opt:
    value = "adamw_torch"


@pytest.fixture
def fake_transformers(monkeypatch):
    """A stand-in for the installed library, so the callback's logic is tested everywhere."""
    mod = types.ModuleType("transformers")
    mod.__version__ = "9.9.9"

    class TrainerCallback:
        def on_step_end(self, args, state, control, **kwargs):
            return None

    mod.TrainerCallback = TrainerCallback
    monkeypatch.setitem(sys.modules, "transformers", mod)
    return mod


def _args(tmp_path):
    return types.SimpleNamespace(output_dir=str(tmp_path / "out"), learning_rate=2e-4, num_train_epochs=3.0,
                                 max_steps=-1, per_device_train_batch_size=4, gradient_accumulation_steps=2,
                                 weight_decay=0.0, warmup_steps=0, max_grad_norm=1.0, optim=_Opt(),
                                 lr_scheduler_type="cosine", bf16=True, fp16=False, seed=7)


def test_trainer_callback_records_qlora_run(rec, store_path, tmp_path, fake_transformers):
    base = rec.artifact("base", kind="weights")
    cb = hf.trainer_callback(rec, base=base, label="exp")
    assert isinstance(cb, fake_transformers.TrainerCallback)
    args = _args(tmp_path)
    state = types.SimpleNamespace(max_steps=30, global_step=0, epoch=0.0, is_world_process_zero=True)
    model = _Model(quant={"load_in_4bit": True, "bnb_4bit_quant_type": "nf4"})
    loader = types.SimpleNamespace(dataset=[0] * 64)
    assert cb.on_train_begin(args, state, None, model=model, train_dataloader=loader) is None
    state.global_step, state.epoch = 10, 0.5
    cb.on_log(args, state, None, logs={"loss": 1.25, "learning_rate": 1e-4, "epoch": 0.5})
    ck = tmp_path / "out" / "checkpoint-10"
    ck.mkdir(parents=True)
    (ck / "adapter_model.safetensors").write_bytes(b"w10")
    cb.on_save(args, state, None)
    state.global_step, state.epoch = 30, 1.5
    cb.on_log(args, state, None, logs={"eval/loss": 1.0, "epoch": 1.5})
    cb.on_train_end(args, state, None)
    final = tmp_path / "final"
    final.mkdir()
    (final / "adapter_model.safetensors").write_bytes(b"w30")
    out = cb.record_output(str(final))
    assert rec.errors == 0
    rec.close()
    assert Store(store_path).verify().ok
    train, = _records(store_path, "train")
    assert train["peft"]["type"] == "LORA" and train["peft"]["r"] == 8
    assert train["quant"] == {"bits": 4, "type": "nf4"}  # LoRA plus quantised base: QLoRA
    assert train["base_model"] == "Qwen3-14B" and train["base"] == base and train["label"] == "exp"
    assert train["hp"] == {"lr": 2e-4, "epochs": 3.0, "batch": 4, "grad_accum": 2, "weight_decay": 0.0,
                           "warmup": 0, "max_grad_norm": 1.0, "optimizer": "adamw_torch",
                           "scheduler": "cosine", "precision": "bf16", "seed": 7}
    assert train["params"] == {"total": 1000, "trainable": 100} and train["data"] == {"n": 64}
    assert train["steps"] == 30 and train["device"] == "cpu"
    assert train["trainer"] == {"name": "transformers", "version": "9.9.9"}
    logs = _records(store_path, "train_log")
    assert [(lg["step"], lg["metrics"]) for lg in logs] == [(10, {"loss": 1.25, "learning_rate": 1e-4}),
                                                           (30, {"eval_loss": 1.0})]
    end, = _records(store_path, "train_end")
    assert end["steps"] == 30 and end["outcome"] == "ok" and end["secs"] >= 0
    arts = [a for a in _records(store_path, "artifact") if "train" in a]
    assert [a["label"] for a in arts] == ["checkpoint-10", "exp"] and arts[1]["hash"] == out
    assert all(a["kind"] == "adapter" and a["parents"] == [base] and a["train"] == train["id"] for a in arts)


def test_trainer_callback_full_finetune_and_limits(rec, store_path, tmp_path, fake_transformers):
    cb = hf.trainer_callback(rec, hash_limit=2)
    assert cb.record_output(str(tmp_path)) is None  # nothing recorded before a training began
    args = _args(tmp_path)
    state = types.SimpleNamespace(max_steps=5, global_step=5, epoch=1.0, is_world_process_zero=True)
    cb.on_train_begin(args, state, None, model=_Model(peft=False))
    ck = tmp_path / "out" / "checkpoint-5"
    ck.mkdir(parents=True)
    (ck / "model.safetensors").write_bytes(b"too large for the limit")
    cb.on_save(args, state, None)  # above hash_limit: no artifact record
    cb.on_log(args, state, None, logs=None)
    rec.close()
    train, = _records(store_path, "train")
    assert "peft" not in train and "quant" not in train and train["base_model"] == "org/tiny"
    assert "data" not in train and not _records(store_path, "artifact", "train_log", "train_end")


def test_trainer_callback_never_disturbs_training(rec, tmp_path, fake_transformers, caplog):
    cb = hf.trainer_callback(rec)
    args = _args(tmp_path)
    state = types.SimpleNamespace(max_steps=5, global_step=1, epoch=0.1, is_world_process_zero=False)
    cb.on_train_begin(args, state, None, model=_Model())
    assert cb.train_id is None  # not the main process: nothing recorded, later events are no-ops
    cb.on_log(args, state, None, logs={"loss": 1.0})
    cb.on_train_end(args, state, None)
    state.is_world_process_zero = True
    cb.on_train_begin(args, state, None, model=_Model())
    rec.close()  # the store is gone under the callback's feet
    with caplog.at_level("CRITICAL", logger="vrsi"):
        assert cb.on_log(args, state, None, logs={"loss": 1.0}) is None
        assert cb.on_train_end(args, state, None) is None

        class Broken:
            def parameters(self):
                raise RuntimeError("model is broken")
        assert cb.on_train_begin(args, state, None, model=Broken()) is None
    assert rec.errors == 3


def test_trainer_callback_with_real_lora_training(store_path, tmp_path):
    """The real libraries, a two-layer model with random weights, 6 steps on CPU."""
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    peft = pytest.importorskip("peft")
    pytest.importorskip("accelerate")
    torch.manual_seed(0)
    model = transformers.GPT2LMHeadModel(transformers.GPT2Config(
        vocab_size=64, n_positions=32, n_embd=32, n_layer=2, n_head=2))
    model = peft.get_peft_model(model, peft.LoraConfig(r=4, lora_alpha=8, target_modules=["c_attn"],
                                                      task_type="CAUSAL_LM"))

    class Data(torch.utils.data.Dataset):
        def __len__(self):
            return 32

        def __getitem__(self, i):
            x = torch.tensor([(i + j) % 64 for j in range(16)])
            return {"input_ids": x, "labels": x}

    with Recorder(store_path, run="lora") as rec:
        cb = hf.trainer_callback(rec)
        args = transformers.TrainingArguments(
            output_dir=str(tmp_path / "ckpt"), max_steps=6, logging_steps=2, save_steps=3,
            per_device_train_batch_size=8, learning_rate=1e-3, report_to=[], use_cpu=True, seed=3)
        transformers.Trainer(model=model, args=args, train_dataset=Data(), callbacks=[cb]).train()
        assert rec.errors == 0
    assert Store(store_path).verify().ok
    train, = _records(store_path, "train")
    assert train["peft"]["type"] == "LORA" and train["peft"]["r"] == 4 and train["peft"]["targets"] == ["c_attn"]
    assert 0 < train["params"]["trainable"] < train["params"]["total"]
    assert train["data"]["n"] == 32 and train["steps"] == 6 and train["hp"]["lr"] == 1e-3
    losses = [lg["metrics"]["loss"] for lg in _records(store_path, "train_log") if "loss" in lg["metrics"]]
    assert len(losses) == 3 and all(math.isfinite(x) for x in losses)
    assert _records(store_path, "train_end")[0]["steps"] == 6
    arts = _records(store_path, "artifact")
    assert [a["label"] for a in arts] == ["checkpoint-3", "checkpoint-6"]
    assert all(a["kind"] == "adapter" and a["train"] == train["id"] for a in arts)


# ------------------------------------------------------------------ tool calls: recorder

def test_tool_call_stores_no_content(rec, store_path):
    secret = {"command": "cat /home/alice/secret.txt"}
    rec.tool_call("Bash", harness="my-agent", session="s-1", call="c-1", args=secret,
                  result="the secret text", latency_ms=4.5)
    rec.tool_call("Bash", harness="my-agent", session="s-1", call="c-2", args=secret, outcome="error",
                  interrupt=True)
    rec.tool_call("mcp__x__y", harness="my-agent", server="x", agent="Explore", outcome="denied")
    rec.tool_call("odd", harness="my-agent", args={"f": float("nan")}, result=object())
    rec.close()
    assert Store(store_path).verify().ok
    a, b, c, d = _records(store_path, "tool_call")
    assert a["args"] == b["args"] and a["args"].startswith("hmac:") and a["call"] != b["call"]
    assert a["args_size"] == len(json.dumps(secret, separators=(",", ":"))) and a["result_size"] == 15
    assert a["pd"] == "pseudo" and a["latency_ms"] == 4.5 and b["interrupt"] is True
    assert c["pd"] == "none" and c["server"] == "x" and c["agent"] == "Explore" and "args" not in c
    assert "args" not in d and "result" not in d  # not serialisable: no hash and no size invented
    raw = open(os.path.join(store_path, "log", "000001.jsonl"), encoding="utf-8").read()
    assert "alice" not in raw and "secret" not in raw
    assert validate_record(dict(a, pd="none"))  # keyed hashes are pseudonymous data
    assert validate_record(dict(c, outcome="cancelled")) and validate_record(dict(c, tool=""))
    assert validate_record(dict(a, at="not a time")) and not validate_record(dict(a, at="1796706608772464376"))


def test_tool_decorator_is_lossless(rec, store_path):
    marker = object()

    @rec.tool(server="local")
    def lookup(key, default=None):
        if key == "boom":
            raise KeyError(key)
        return marker

    assert lookup("a", default=1) is marker and lookup.__name__ == "lookup"
    with pytest.raises(KeyError):
        lookup("boom")
    rec.close()
    ok, err = _records(store_path, "tool_call")
    assert ok["tool"] == "lookup" and ok["harness"] == "python" and ok["outcome"] == "ok"
    assert ok["server"] == "local" and ok["latency_ms"] >= 0 and "result" not in ok and "args" in ok
    assert err["outcome"] == "error" and "result" not in err

    @rec.tool("after-close")
    def still_works():
        return 5

    assert still_works() == 5 and rec.errors == 1  # recording failed, the tool did not


def test_programmatic_tool_calls_link_to_their_code_run(rec, store_path):
    # Programmatic tool calling: the model's script (one code run) calls tools; each call comes
    # back to the harness with the code run's id, which the record keeps as a keyed hash.
    rec.tool_call("code_execution", harness="claude-api", call="srvtoolu_1", args="print(1)", via="direct")
    for n in (1, 2):
        rec.tool_call("query_database", harness="claude-api", call="toolu_%d" % n, via="code",
                      parent="srvtoolu_1", result="rows")
    rec.tool_call("query_database", harness="claude-api", call="toolu_3", via="direct")
    rec.tool_call("query_database", harness="claude-api", call="toolu_4")
    rec.close()
    assert Store(store_path).verify().ok
    run, a, b, direct, unknown = _records(store_path, "tool_call")
    assert a["parent"] == b["parent"] == run["call"] and a["parent"].startswith("hmac:")
    assert (a["via"], direct["via"], run["via"]) == ("code", "direct", "direct") and "via" not in unknown
    assert a["pd"] == "pseudo" and "parent" not in direct and "srvtoolu" not in json.dumps(a)
    assert validate_record(dict(a, pd="none"))  # parent is a pseudonym
    assert validate_record(dict(direct, parent=a["parent"]))  # parent needs via "code"
    assert validate_record(dict(unknown, pd="pseudo", parent=a["parent"]))
    assert validate_record(dict(a, via="script")) and validate_record(dict(a, parent="srvtoolu_1"))
    tools = summarize(Store(store_path), "t1")["tools"]
    query, code_run = tools["by_tool"]
    assert tools["from_code"] == 2 and (query["tool"], query["calls"], query["code"]) == ("query_database", 4, 2)
    assert (code_run["tool"], code_run["code"]) == ("code_execution", 0)


# ------------------------------------------------------------------ Claude Code hook

def _event(name="PostToolUse", call="toolu_1", **extra):
    ev = {"session_id": "sess-1", "transcript_path": "/home/alice/.claude/t.jsonl", "cwd": "/home/alice/proj",
          "hook_event_name": name, "tool_name": "Bash", "tool_use_id": call, "duration_ms": 12,
          "tool_input": {"command": "cat /home/alice/notes"}, "tool_response": {"stdout": "private text"}}
    ev.update(extra)
    return ev


def test_hook_event_mapping():
    ok = cc.tool_call_facts(_event(agent_type="Explore"))
    assert ok == {"tool": "Bash", "harness": "claude-code", "outcome": "ok", "session": "sess-1",
                  "call": "toolu_1", "agent": "Explore", "latency_ms": 12, "inferred": [],
                  "args": {"command": "cat /home/alice/notes"}, "result": {"stdout": "private text"}}
    err = cc.tool_call_facts(_event("PostToolUseFailure", error="Exit code 1", is_interrupt=False))
    assert err["outcome"] == "error" and err["result"] == "Exit code 1" and err["interrupt"] is False
    den = cc.tool_call_facts(_event("PermissionDenied", reason="[Policy]", duration_ms=None))
    assert den["outcome"] == "denied" and "result" not in den and "latency_ms" not in den
    mcp = cc.tool_call_facts(_event(tool_name="mcp__memory__create", mcp_server={"name": "memory", "source": "user"}))
    assert mcp["server"] == "memory" and mcp["inferred"] == []
    old = cc.tool_call_facts(_event(tool_name="mcp__memory__create"))
    assert old["server"] == "memory" and old["inferred"] == ["server"]  # read from the name, so marked
    for not_a_call in (_event("PreToolUse"), _event("Stop"), _event(tool_name=""), "text", None, {}):
        assert cc.tool_call_facts(not_a_call) is None


def test_hook_spools_then_flushes_into_one_segment(store_path, capsys):
    assert main(["hook", "claude-code", store_path, "--settings"]) == 0
    cfg = json.loads(capsys.readouterr().out)["hooks"]
    assert set(cfg) == {"PostToolUse", "PostToolUseFailure", "PermissionDenied", "Stop", "SessionEnd"}
    handler = cfg["PostToolUse"][0]["hooks"][0]
    assert handler["command"] == sys.executable and handler["async"] is True
    assert handler["args"] == ["-m", "vrsi", "hook", "claude-code", os.path.abspath(store_path)]
    assert Store(store_path).segments() == []  # setting up writes no log
    for i, name in enumerate(["PostToolUse", "PostToolUseFailure", "PermissionDenied", "PreToolUse"]):
        assert cc.main(store_path, stdin=io.BytesIO(json.dumps(_event(name, "toolu_%d" % i)).encode())) == 0
    assert Store(store_path).segments() == []  # tool calls wait in the spool
    assert cc.main(store_path, stdin=io.StringIO(json.dumps({"hook_event_name": "Stop"}))) == 0
    assert cc.main(store_path, stdin=io.StringIO(json.dumps({"hook_event_name": "SessionEnd"}))) == 0
    assert capsys.readouterr() == ("", "")  # a hook prints nothing
    st = Store(store_path)
    assert st.verify().ok and st.segments() == [1]  # one segment for the turn, none for the empty flush
    calls = _records(store_path, "tool_call")
    assert [c["outcome"] for c in calls] == ["ok", "error", "denied"]
    assert all(c["run"] == "claude-code" and c["harness"] == "claude-code" and c["pd"] == "pseudo" for c in calls)
    assert all(int(c["at"]) <= int(c["tns"]) for c in calls)
    assert len(_records(store_path, "env")) == 1 and _records(store_path, "run")[0]["framework"] == {"name": "claude-code"}
    for root, _, files in os.walk(store_path):
        for f in files:
            if not root.endswith("context"):  # the context file holds this test process's own paths
                assert b"alice" not in open(os.path.join(root, f), "rb").read(), f
    assert not os.path.exists(os.path.join(store_path, cc.ERROR_LOG))
    assert not os.listdir(os.path.join(store_path, cc.SPOOL_DIR)) or \
        os.listdir(os.path.join(store_path, cc.SPOOL_DIR)) == [".lock"]


def test_hook_flush_is_exactly_once_and_skips_bad_lines(store_path, capsys):
    cc.setup(store_path)
    for i in range(3):
        assert cc.spool_event(_event(call="toolu_%d" % i), store_path, run="exp")
    spool = cc._spool_path(store_path, "exp")
    keep = spool + ".copy"
    shutil.copy(spool, keep)
    assert cc.flush(store_path, "exp") == {"written": 3, "duplicate": 0, "skipped": 0}
    # a flush that died after writing the log but before removing the spool leaves the spool behind
    shutil.copy(keep, spool)
    cc.spool_event(_event(call="toolu_new"), store_path, run="exp")
    with open(spool, "ab") as fh:
        fh.write(b'{"body": {"harness": "claude-code", "tool": "", "outcome": "ok"}, "inferred": []}\n')
        fh.write(b'{"body": 5, "inferred": []}\n{"cut li')
    assert main(["hook", "claude-code", store_path, "--flush", "--run", "exp"]) == 0
    assert "1 tool calls written to the log, 3 already there, 3 unusable entries skipped" in capsys.readouterr().out
    assert len(_records(store_path, "tool_call")) == 4 and len(_records(store_path, "env")) == 1
    assert Store(store_path).verify().ok and not os.path.exists(spool)
    assert cc.flush(store_path, "exp") == {"written": 0, "duplicate": 0, "skipped": 0}


def test_hook_failures_are_noted_and_never_raised(store_path, tmp_path, capsys):
    missing = str(tmp_path / "nowhere")
    assert cc.main(missing, stdin=io.BytesIO(json.dumps(_event()).encode())) == 0
    line = open(missing + "." + cc.ERROR_LOG, encoding="utf-8").read()
    assert line.endswith("\tPostToolUse\tStoreError\n") and not os.path.exists(missing)
    cc.setup(store_path)
    assert cc.main(store_path, stdin=io.BytesIO(b"not json")) == 0
    assert cc.main(store_path, stdin=io.BytesIO(b'"a string"')) == 0  # not an event: nothing to do
    cc.spool_event(_event(), store_path)
    with Recorder(store_path, run="other", context="off"):  # another writer holds the store
        with pytest.raises(StoreLocked):
            cc.flush(store_path, wait=0.05)
    assert os.path.exists(cc._spool_path(store_path, "claude-code"))  # nothing lost: flushed next time
    lock = cc._spool_lock(store_path, 1.0)
    try:
        with pytest.raises(StoreLocked):
            cc.spool_event(_event(call="x"), store_path, wait=0.05)
    finally:
        lock.release()
    assert cc.flush(store_path)["written"] == 1
    log = open(os.path.join(store_path, cc.ERROR_LOG), encoding="utf-8").read().splitlines()
    assert [ln.split("\t")[1:] for ln in log] == [["_", "JSONDecodeError"]]
    assert capsys.readouterr() == ("", "")


@needs_crypto
def test_hook_refuses_encrypted_store(store_path):
    Store.create(store_path, encrypt=True, secret=b"pw")
    with pytest.raises(StoreError):
        cc.spool_event(_event(), store_path)
    assert not os.path.exists(os.path.join(store_path, cc.SPOOL_DIR))


def test_hook_processes_in_parallel_lose_nothing(store_path):
    cc.setup(store_path)
    env = dict(os.environ)
    if not env.get("VRSI_TEST_INSTALLED"):
        src = os.path.join(os.path.dirname(__file__), "..", "..", "src")
        env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "vrsi", "hook", "claude-code", store_path]
    procs = [subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
             for _ in range(8)]
    outs = [p.communicate(json.dumps(_event(call="toolu_%d" % i)).encode()) for i, p in enumerate(procs)]
    assert [p.returncode for p in procs] == [0] * 8 and outs == [(b"", b"")] * 8
    done = subprocess.run(cmd, input=json.dumps({"hook_event_name": "Stop"}).encode(), env=env,
                          capture_output=True)
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
    calls = _records(store_path, "tool_call")
    assert len({c["call"] for c in calls}) == len(calls) == 8 and Store(store_path).verify().ok


# ------------------------------------------------------------------ views on the new records

def test_summary_trace_gaps_and_export(rec, store_path, tmp_path):
    base = rec.artifact("base", kind="weights")
    tr = rec.train(base=base, peft={"type": "LORA", "r": 4}, steps=300)
    for step in range(1, 301):
        rec.train_log(tr, step, {"loss": 3.0 - step / 200})
    rec.train_log(tr, 300, {"loss": float("nan")})
    rec.train_end(tr, steps=300)
    rec.artifact("adapter", kind="adapter", parents=[base], train=tr)
    crashed = rec.train(label="crashed")
    rec.tool_call("Bash", harness="h", session="s", call="1", args="a", result="bb", latency_ms=1000)
    rec.tool_call("Bash", harness="h", session="s", call="2", args="a", outcome="error")
    rec.tool_call("read", harness="h", server="files", session="s2", outcome="denied")
    rec.close()
    st = Store(store_path)
    s = summarize(st, "t1")
    done, other = s["training"]
    assert done["id"] == tr and done["peft"] == {"type": "LORA", "r": 4} and done["logs"] == 301
    assert done["loss_first"]["value"] == 3.0 - 1 / 200 and done["loss_last"]["value"] == 1.5
    assert len(done["loss"]) <= 201 and done["loss"][0][0] == 1 and done["loss"][-1] == [300, 1.5]
    assert done["nonfinite"] == 1 and done["end"]["outcome"] == "ok" and len(done["outputs"]) == 1
    assert other["id"] == crashed and other["end"] is None and other["loss_first"] is None and other["loss"] == []
    tools = s["tools"]
    assert tools["calls"] == 3 and tools["sessions"] == 2
    bash, read = tools["by_tool"]
    assert (bash["tool"], bash["calls"], bash["ok"], bash["error"], bash["timed"]) == ("Bash", 2, 1, 1, 1)
    assert bash["latency_ms"] == 1000 and bash["args_bytes"] == 2 and bash["result_bytes"] == 2
    assert (read["server"], read["denied"], read["timed"]) == ("files", 1, 0)
    view, idx = View.load(st), LogIndex(st)
    gaps = {g["key"]: (g["n"], g["of"]) for g in provenance(view, idx, "t1", "acc")["not_recorded"]}
    assert gaps["train_no_end"] == (1, 2) and gaps["train_no_output"] == (1, 2)
    assert gaps["train_no_log"] == (1, 2) and gaps["tool_no_latency"] == (2, 3)
    got = trace(view, idx, [done["loss_last"]["id"]])
    node = got["nodes"][got["roots"][0]]
    assert [(i["role"], i["id"]) for i in node["inputs"]] == [("train", tr)]
    assert ("base", idx.artifact_rec[("t1", base)]) in [(i["role"], i["id"]) for i in got["nodes"][tr]["inputs"]]
    out_rec = idx.artifact_rec[("t1", done["outputs"][0]["hash"])]
    out_inputs = trace(view, idx, [out_rec])["nodes"][out_rec]["inputs"]
    assert ("train", tr) in [(i["role"], i["id"]) for i in out_inputs]
    for dialect in ("mysql", "postgres", "sqlite"):
        ddl = sql_ddl(dialect)
        assert all("vrsi_" + t in ddl for t in ("train", "train_log", "train_end", "tool_call"))
    import sqlite3
    db = str(tmp_path / "x.sqlite")
    build_sqlite(st, db)
    con = sqlite3.connect(db)
    assert con.execute("SELECT count(*) FROM vrsi_train_log").fetchone()[0] == 301
    assert con.execute("SELECT count(*), sum(latency_ms) FROM vrsi_tool_call").fetchone() == (3, 1000)
    con.close()


# -- what the shipped adapters declare (vrsi.sdk) ------------------------------------------------
def test_shipped_adapters_declare_what_they_observe(rec, store_path, tmp_path, fake_transformers, capsys):
    from vrsi.sdk import declared
    hf.trainer_callback(rec)
    hf.trainer_callback(rec)                       # a second callback of the run adds nothing
    vpeft.record_adapter_dir(rec, _adapter_dir(tmp_path))
    got = declared(rec.view, "t1")
    assert [(a["name"], a["via"], a["observes"]) for a in got["adapters"]] == [
        ("hf-trainer", "callback", ["train", "train_log", "train_end", "artifact"]),
        ("peft-dir", "files", ["train", "train_log", "artifact"])]
    assert got["observes"] == ["artifact", "train", "train_end", "train_log"]
    rec.close()

    hook_store = str(tmp_path / "hook-store")
    assert main(["hook", "claude-code", hook_store, "--settings"]) == 0
    capsys.readouterr()
    for call in ("toolu_1", "toolu_2"):
        assert cc.main(hook_store, stdin=io.BytesIO(json.dumps(_event(call=call)).encode())) == 0
        assert cc.main(hook_store, stdin=io.StringIO(json.dumps({"hook_event_name": "Stop"}))) == 0
    st = Store(hook_store)
    assert st.verify().ok
    got = declared(View.load(st), cc.DEFAULT_RUN)
    assert [(a["name"], a["observes"]) for a in got["adapters"]] == [("claude-code", ["tool_call"])]
