"""The output rule (docs/engineering.md): commands print their result, everything else logs
through ``logging.getLogger(__name__)`` in one format that the commands set up."""
import ast
import json
import logging
import os
import re

import pytest

from vrsi.cli.common import LOGGERS, start_logging

ROOT = os.path.join(os.path.dirname(__file__), "..")
SOURCES = [os.path.join(ROOT, "src", "vrsi"), os.path.join(ROOT, "packages", "vrsi-center", "src", "vrsi_center")]
# the two places that name a logger on purpose: the commands configure the two parents, and the
# adapter test kit quiets the parent while it makes an adapter fail on purpose
NAMED = {os.path.join("cli", "common.py"), os.path.join("sdk", "testing.py")}


@pytest.fixture
def restore_loggers():
    saved = {n: (logging.getLogger(n).level, list(logging.getLogger(n).handlers)) for n in LOGGERS}
    yield
    for n, (level, handlers) in saved.items():
        logger = logging.getLogger(n)
        logger.setLevel(level)
        logger.handlers[:] = handlers


def _getlogger_calls(path):
    for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "getLogger":
            yield node


def test_every_module_logs_under_its_own_name():
    bad = []
    for top in SOURCES:
        for d, _dirs, files in os.walk(top):
            for f in files:
                if not f.endswith(".py"):
                    continue
                path = os.path.join(d, f)
                if os.path.relpath(path, top) in NAMED:
                    continue
                for call in _getlogger_calls(path):
                    if not (len(call.args) == 1 and isinstance(call.args[0], ast.Name) and call.args[0].id == "__name__"):
                        bad.append("%s:%d" % (os.path.relpath(path, ROOT), call.lineno))
    assert not bad, "use logging.getLogger(__name__): %s" % bad


def test_text_format(monkeypatch, capsys, restore_loggers):
    monkeypatch.delenv("VRSI_LOG_FORMAT", raising=False)
    monkeypatch.delenv("VRSI_LOG_LEVEL", raising=False)
    monkeypatch.delenv("VRSI_DEBUG", raising=False)
    start_logging()
    logging.getLogger("vrsi.core.recorder").warning("could not write %d records", 3)
    logging.getLogger("vrsi_center.server").info("centre up")
    logging.getLogger("vrsi.core.recorder").debug("not shown at INFO")
    captured = capsys.readouterr()
    assert captured.out == ""  # the log never mixes with a command's result
    lines = captured.err.splitlines()
    assert len(lines) == 2
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ WARNING vrsi\.core\.recorder: could not write 3 records", lines[0])
    assert lines[1].endswith(" INFO vrsi_center.server: centre up")


def test_json_format_with_traceback(monkeypatch, capsys, restore_loggers):
    monkeypatch.setenv("VRSI_LOG_FORMAT", "json")
    monkeypatch.delenv("VRSI_LOG_LEVEL", raising=False)
    start_logging()
    try:
        raise OSError("disk full")
    except OSError:
        logging.getLogger("vrsi.sdk").exception("adapter %s failed", "demo")
    line = json.loads(capsys.readouterr().err)
    assert set(line) == {"ts", "level", "logger", "msg", "exc"}
    assert line["level"] == "ERROR" and line["logger"] == "vrsi.sdk" and line["msg"] == "adapter demo failed"
    assert "OSError: disk full" in line["exc"]


@pytest.mark.parametrize("env, shown, hidden", [
    ({}, "INFO", "DEBUG"),
    ({"VRSI_DEBUG": "1"}, "DEBUG", None),
    ({"VRSI_LOG_LEVEL": "warning"}, "WARNING", "INFO"),
    ({"VRSI_LOG_LEVEL": "warning", "VRSI_DEBUG": "1"}, "WARNING", "INFO"),  # the explicit level wins
    ({"VRSI_LOG_LEVEL": "loud"}, "INFO", "DEBUG"),  # not a level: the default
])
def test_level(monkeypatch, capsys, restore_loggers, env, shown, hidden):
    for k in ("VRSI_DEBUG", "VRSI_LOG_LEVEL", "VRSI_LOG_FORMAT"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    start_logging()
    log = logging.getLogger("vrsi.test")
    for level in ("DEBUG", "INFO", "WARNING"):
        log.log(getattr(logging, level), "at %s", level)
    err = capsys.readouterr().err
    assert " %s vrsi.test: at %s" % (shown, shown) in err
    if hidden:
        assert "at %s" % hidden not in err


def test_a_second_start_replaces_the_handler(monkeypatch, capsys, restore_loggers):
    monkeypatch.delenv("VRSI_LOG_LEVEL", raising=False)
    start_logging()
    start_logging()  # a test or a program that runs main() twice
    logging.getLogger("vrsi.test").warning("once")
    assert capsys.readouterr().err.count("once") == 1


def test_a_failed_request_is_logged_without_the_clients_address(caplog):
    from vrsi.security.http import Server
    srv = Server(("127.0.0.1", 0), None)
    try:
        try:
            raise RuntimeError("bug in a page")
        except RuntimeError:
            with caplog.at_level(logging.ERROR, logger="vrsi"):
                srv.handle_error(None, ("192.0.2.7", 40000))
    finally:
        srv.server_close()
    assert "a request could not be answered" in caplog.text and "RuntimeError: bug in a page" in caplog.text
    assert "192.0.2.7" not in caplog.text
