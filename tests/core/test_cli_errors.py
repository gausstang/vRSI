"""Command-line cases that used to mislead: a shortened artifact id, and a reader that closes the pipe early."""
import json
import os
import subprocess
import sys

import pytest

from vrsi import Recorder
from vrsi.cli.common import EXIT_ERROR, EXIT_OK
from vrsi.cli.main import EXIT_PIPE, main

SRC = os.path.join(os.path.dirname(__file__), "..", "..", "src")


def _store(path):
    with Recorder(path, run="r", metrics=[{"name": "acc"}]) as rec:
        dev = rec.item_index("dev", ["a", "b", "c", "d"])
        base = rec.artifact("base", kind="prompt")
        cand = rec.artifact("cand", kind="prompt", parents=[base])
        rec.eval(base, dev, [True, False, False, False], metric="acc")
        rec.eval(cand, dev, [True, True, False, False], metric="acc")
    return base, cand


@pytest.mark.parametrize("command", ["compare", "evidence"])
def test_compare_refuses_an_id_that_is_not_an_artifact_of_the_run(command, tmp_path, capsys):
    s = str(tmp_path / "s")
    base, cand = _store(s)
    assert main([command, s, "--cand", cand, "--base", base, "--metric", "acc"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["splits"][0]["gained"] == 1
    short = cand[:15]  # as the dashboard shows it
    for args in (["--cand", short, "--base", base], ["--cand", cand, "--base", base[:15]]):
        assert main([command, s] + args + ["--metric", "acc"]) == EXIT_ERROR
        out, err = capsys.readouterr()
        assert out == "" and "is not an artifact of run r; give the full id" in err


@pytest.mark.skipif(sys.platform == "win32", reason="a closed pipe is not reported as BrokenPipeError on Windows")
def test_a_reader_that_closes_the_pipe_early_gets_no_traceback(tmp_path):
    s = str(tmp_path / "s")
    with Recorder(s, run="r") as rec:
        for i in range(3000):  # more output than a pipe buffers, so the write meets the closed pipe
            rec.artifact("c%d" % i, kind="prompt")
    env = dict(os.environ, PYTHONPATH=SRC)
    proc = subprocess.Popen([sys.executable, "-m", "vrsi", "cat", s], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env)
    assert proc.stdout is not None and proc.stderr is not None
    assert proc.stdout.readline().startswith(b"{")
    proc.stdout.close()
    err = proc.stderr.read()
    proc.stderr.close()
    assert proc.wait(timeout=60) == EXIT_PIPE and err == b""
