"""``vrsi template``: the actions end to end."""
import json

import pytest

from vrsi import Store
from vrsi.cli.demo import run_demo
from vrsi.cli.main import main
from vrsi.core.view import View
from vrsi.templates import load, versions


@pytest.fixture
def lib(tmp_path, monkeypatch):
    path = str(tmp_path / "lib")
    monkeypatch.setenv("VRSI_TEMPLATES", path)
    return path


def test_list_and_show(lib, capsys):
    assert main(["template", "list"]) == 0
    out = capsys.readouterr().out
    assert "generic" in out and "Claude Code tool calls" in out and lib in out
    assert main(["template", "list", "--json"]) == 0
    assert [r["id"] for r in json.loads(capsys.readouterr().out)] == [
        "claude-code", "generic", "hf-lora", "kernel-opt", "selftrain", "sft-data"]
    assert main(["template", "show", "hf-lora"]) == 0
    out = capsys.readouterr().out
    assert "sha256:" + load("hf-lora").hash in out
    assert "vrsi import-adapter STORE DIR --run RUN" in out and "adapter('trainer')" in out
    assert main(["template", "show", "nope"]) == 3
    assert "no template named" in capsys.readouterr().err


def test_show_with_the_numbers_of_a_run(lib, tmp_path, capsys):
    store = str(tmp_path / "s")
    run = run_demo(store, generations=4, seed=3)
    assert main(["template", "show", "generic", "--store", store, "--run", run, "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    values = {v["stage"]: v for v in got["values"]}
    view = View.load(Store(store))
    assert values["candidate"]["records"] == len(view.order[run])
    assert values["decide"]["records"] == len(view.decisions[run])
    assert values["accepted"]["records"] == sum(d["verdict"] == "accept" for d in view.decisions[run])
    assert main(["template", "show", "generic", "--store", store, "--run", run]) == 0
    assert "%d records" % len(view.order[run]) in capsys.readouterr().out


def test_copy_export_edit_import(lib, tmp_path, capsys):
    assert main(["template", "new", "mine", "--from", "selftrain"]) == 0
    assert "version 1" in capsys.readouterr().out
    assert main(["template", "new", "mine"]) == 3
    assert "already have" in capsys.readouterr().err
    assert main(["template", "new", "Bad Id"]) == 1
    capsys.readouterr()
    path = str(tmp_path / "mine.csv")
    assert main(["template", "export", "mine", path]) == 0
    assert main(["template", "export", "mine", path]) == 3  # never overwrites
    capsys.readouterr()
    with open(path, encoding="utf-8-sig") as fh:
        text = fh.read()
    with open(path, "w", encoding="utf-8") as fh:  # as a spreadsheet in a decimal-comma locale saves it
        fh.write(text.replace(",", ";").replace("Self-training loop", "My loop"))
    assert main(["template", "validate", path]) == 0
    assert main(["template", "import", path]) == 0
    assert "version 2" in capsys.readouterr().out.splitlines()[-1]
    assert main(["template", "import", path]) == 0
    assert "unchanged" in capsys.readouterr().out
    assert len(versions("mine", lib)) == 2 and load("mine", lib).label("t_selftrain") == "My loop"
    assert main(["template", "list"]) == 0
    assert "My loop  (yours, 2 versions)" in capsys.readouterr().out


def test_invalid_file_is_reported_in_full_and_not_saved(lib, tmp_path, capsys):
    path = tmp_path / "bad.csv"
    path.write_text(load("generic").with_id("bad").text().replace("Generic loop", "=HYPERLINK(1)")
                    + "\n[oops]\n", encoding="utf-8")
    for action in ("validate", "import"):
        assert main(["template", action, str(path)]) == 1
        err = capsys.readouterr().err
        assert "[labels] row 11 en: starts with a character" in err and "[oops]: unknown section" in err
        assert "template not valid: 2 problems" in err
    assert versions("bad", lib) == []
    assert main(["template", "import", str(tmp_path / "absent.csv")]) == 3


def test_use_sets_a_run_up(lib, tmp_path, capsys):
    store = str(tmp_path / "s")
    assert main(["template", "use", "claude-code", store, "--run", "r1"]) == 0
    out = capsys.readouterr().out
    assert "vrsi hook claude-code %s --run r1 --settings" % store in out
    view = View.load(Store(store))
    assert view.templates["r1"][0]["hash"] == load("claude-code").hash and Store(store).verify().ok
    assert main(["template", "new", "mine"]) == 0
    with open(versions("mine", lib)[0]["path"], encoding="utf-8-sig") as fh:
        text = fh.read().replace("loop,record-api,api,yes,artifact eval decision,",
                                 "loop,record-api,api,yes,artifact eval decision,\nx,not-here,files,yes,tool_call,")
    edited = tmp_path / "e.csv"
    edited.write_text(text, encoding="utf-8")
    assert main(["template", "import", str(edited)]) == 0
    capsys.readouterr()
    assert main(["template", "use", "mine", store, "--run", "r2"]) == 0
    out = capsys.readouterr().out
    assert "vrsi adapter new not-here --via files" in out and "1 required sources have no adapter yet" in out


def test_show_names_every_adapter_state(lib, tmp_path, capsys, monkeypatch):
    from vrsi import sdk
    monkeypatch.setattr(sdk, "installed", lambda: [
        {"name": "acme", "target": "acme_vrsi:A", "package": "acme-vrsi", "package_version": "2.0"}])
    text = load("generic").with_id("mix").text().replace(
        "loop,record-api,api,yes,artifact eval decision,",
        "loop,record-api,api,yes,artifact eval decision,\na,acme,callback,no,eval,\n"
        "b,hf-trainer,files,no,train,\nc,not-here,files,no,tool_call,")
    path = tmp_path / "mix.csv"
    path.write_text(text, encoding="utf-8")
    assert main(["template", "import", str(path)]) == 0
    assert main(["template", "show", "mix"]) == 0
    out = capsys.readouterr().out
    assert "installed with acme-vrsi 2.0; loaded only when named in allow=" in out
    assert "built in, but it does not attach via files" in out
    assert "start one with: vrsi adapter new not-here --via files (optional source)" in out


def test_messages_follow_the_language(lib, monkeypatch, capsys):
    monkeypatch.setenv("VRSI_LANG", "zh")
    assert main(["template", "show", "selftrain"]) == 0
    out = capsys.readouterr().out
    assert "自训练循环" in out and "数据源：" in out and "内置" in out
