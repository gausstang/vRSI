"""Local crash dumps: off by default, written only for unexpected errors, without host, user, paths or secrets."""
import importlib
import json
import os
import platform
import stat

import pytest

from vrsi.cli import crash
from vrsi.core.store import StoreError

cli = importlib.import_module("vrsi.cli.main")


@pytest.fixture
def dumps_dir(tmp_path, monkeypatch):
    d = tmp_path / "crash"
    monkeypatch.setenv("VRSI_CRASH_DIR", str(d))
    monkeypatch.delenv("VRSI_CRASH_DUMP", raising=False)
    monkeypatch.delenv("VRSI_DEBUG", raising=False)
    return d


def _crash_info(monkeypatch, exc):
    def boom(_args):
        raise exc
    monkeypatch.setattr(cli, "cmd_info", boom)


def _secret_bug(tmp_path):
    try:
        raise KeyError("inner")
    except KeyError as inner:
        err = TypeError("cannot read %s on %s" % (tmp_path / "private" / "notes.txt", platform.node()))
        err.__cause__ = inner
        return err


def test_off_by_default_writes_nothing(dumps_dir, tmp_path, monkeypatch, capsys):
    _crash_info(monkeypatch, Exception("bug"))  # not one of the errors that get a one-line message
    with pytest.raises(Exception, match="bug"):
        cli.main(["info", str(tmp_path / "s")])
    assert "VRSI_CRASH_DUMP=1" in capsys.readouterr().err
    assert not dumps_dir.exists()


def test_flag_writes_redacted_dump(dumps_dir, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("VRSI_PASSPHRASE", "hunter2-very-secret")
    keyfile = str(tmp_path / "my.key")
    _crash_info(monkeypatch, _secret_bug(tmp_path))
    with pytest.raises(TypeError):  # the traceback still appears as before
        cli.main(["--crash-dump", "info", str(tmp_path / "store"), "--key-file", keyfile])
    assert "crash-report show" in capsys.readouterr().err
    (path,) = crash.dumps()
    text = open(path, encoding="utf-8").read()
    for secret in (str(tmp_path), "hunter2", "notes.txt", keyfile):
        assert secret not in text
    if len(platform.node()) >= 2:
        assert platform.node() not in text
    d = json.loads(text)
    assert d["format"] == "vrsi-crash/1" and d["command"] == ["info"]
    assert d["options"]["store"] == "<path>" and d["options"]["key_file"] == "<path>"
    assert d["environment"]["VRSI_PASSPHRASE"] == "set"
    assert [e["type"] for e in d["error"]] == ["builtins.TypeError", "builtins.KeyError"]
    assert "<path>" in d["error"][0]["message"]
    top = d["error"][0]["traceback"]
    assert top[0]["file"] == "vrsi/cli/main.py" and "code" in top[0]
    assert top[-1] == {"file": "<outside vrsi>", "function": "boom", "line": top[-1]["line"]}  # no code of others
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_env_var_turns_it_on_and_known_errors_write_nothing(dumps_dir, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("VRSI_CRASH_DUMP", "1")
    assert cli.main(["info", str(tmp_path / "missing")]) == 3  # an ordinary error, not a crash
    assert not dumps_dir.exists()
    _crash_info(monkeypatch, StoreError("store says no"))
    assert cli.main(["info", str(tmp_path / "s")]) == 3
    assert not dumps_dir.exists()
    _crash_info(monkeypatch, ZeroDivisionError("bug"))
    with pytest.raises(ZeroDivisionError):
        cli.main(["info", str(tmp_path / "s")])
    assert len(crash.dumps()) == 1


def test_unwritable_directory_keeps_the_original_error(tmp_path, monkeypatch, capsys):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("VRSI_CRASH_DIR", str(blocker / "crash"))
    _crash_info(monkeypatch, ZeroDivisionError("bug"))
    with pytest.raises(ZeroDivisionError):
        cli.main(["--crash-dump", "info", str(tmp_path / "s")])
    assert "could not be written" in capsys.readouterr().err


def test_only_the_newest_are_kept(dumps_dir):
    for i in range(crash.KEEP + 3):
        crash.write(ValueError(str(i)))
    kept = crash.dumps()
    assert len(kept) == crash.KEEP
    assert json.load(open(kept[0], encoding="utf-8"))["error"][0]["message"] == str(crash.KEEP + 2)


def test_crash_report_commands(dumps_dir, tmp_path, capsys):
    assert cli.main(["crash-report", "list"]) == 0
    assert ": 0" in capsys.readouterr().out
    assert cli.main(["crash-report", "show"]) == 3
    first = os.path.basename(crash.write(ValueError("one")))
    second = os.path.basename(crash.write(ValueError("two")))
    (dumps_dir / (crash.PREFIX + "0-broken.json")).write_text("{")
    capsys.readouterr()
    assert cli.main(["crash-report", "list"]) == 0
    assert second + "  " + crash.__version__ + "  -  builtins.ValueError" in capsys.readouterr().out
    assert cli.main(["crash-report", "list", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)["dumps"]
    assert [r["name"] for r in rows][:2] == [second, first] and rows[2]["error"] == "unreadable"
    assert cli.main(["crash-report", "show"]) == 0
    assert '"two"' in capsys.readouterr().out
    assert cli.main(["crash-report", "show", first]) == 0
    assert '"one"' in capsys.readouterr().out
    outside = tmp_path / (crash.PREFIX + "x.json")
    outside.write_text("{}")
    assert cli.main(["crash-report", "show", str(outside)]) == 3  # only files of the crash directory are read
    assert cli.main(["crash-report"]) == 2
    assert cli.main(["crash-report", "delete"]) == 2
    assert cli.main(["crash-report", "delete", first, "--all"]) == 2
    assert cli.main(["crash-report", "delete", "nope.json"]) == 3
    assert cli.main(["crash-report", "delete", first]) == 0
    assert cli.main(["crash-report", "delete", "--all"]) == 0
    assert "2 " in capsys.readouterr().out.splitlines()[-1]
    assert crash.dumps() == []


@pytest.mark.parametrize("text,want", [
    ("open /srv/data/run.jsonl failed", "open <path> failed"),
    ("file 'C:\\Users\\someone\\a.json'", "file '<path>'"),
    ("share \\\\server\\x\\y", "share <path>"),
    ("and/or 3/4 stays", "and/or 3/4 stays"),
])
def test_redact_paths(text, want):
    assert crash.redact(text) == want


def test_redact_known_places_and_names(monkeypatch, tmp_path):
    monkeypatch.setattr(platform, "node", lambda: "lab-pc-7")
    monkeypatch.setattr(crash, "_user", lambda: "alice")
    out = crash.redact("alice on LAB-PC-7 in %s/x, ~/y, malice stays; %s/cli/main.py" % (tmp_path, crash._PKG))
    assert out == "<user> on <host> in <path>, <path>, malice stays; <vrsi>/cli/main.py"


def test_default_directory_and_hint(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("VRSI_CRASH_DIR", raising=False)
    monkeypatch.delenv("VRSI_CRASH_DUMP", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert crash.crash_dir() == os.path.join(str(tmp_path), "vrsi", "crash")
    assert cli.main(["crash-report", "list"]) == 0
    assert "VRSI_CRASH_DUMP=1" in capsys.readouterr().out


def test_lists_and_unknown_user(monkeypatch):
    def no_user():
        raise KeyError("no passwd entry")
    monkeypatch.setattr(crash.getpass, "getuser", no_user)
    assert crash._user() == ""
    command, opts = crash._options(cli.build_parser().parse_args(
        ["cat", "/data/store", "--type", "eval", "--type", "/x/y"]))
    assert command == ["cat"] and opts["type"] == ["eval", "<path>"] and opts["store"] == "<path>"


def test_same_stamp_gets_a_new_name_sorted_newest_first(tmp_path, monkeypatch):
    """Windows moves the clock in steps of about 15 ms: two dumps in one step must not collide."""
    import datetime as _dt

    fixed = _dt.datetime(2026, 12, 14, 12, 0, 0, 123456, tzinfo=_dt.timezone.utc)

    class _Clock(_dt.datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return fixed

    monkeypatch.setattr(crash.datetime, "datetime", _Clock)
    first = crash.write(ValueError("one"), directory=str(tmp_path))
    second = crash.write(ValueError("two"), directory=str(tmp_path))
    assert first != second
    assert crash.dumps(str(tmp_path)) == [second, first]
