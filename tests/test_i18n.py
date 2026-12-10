import ast
import json
import os
import re

import pytest

from vrsi import Recorder, Store, i18n
from vrsi.cli.main import main
from vrsi.dashboard.summary import summarize

SRC = os.path.join(os.path.dirname(__file__), "..", "src", "vrsi")
FILES = sorted(os.path.relpath(os.path.join(d, f), SRC) for d, _dirs, fs in os.walk(SRC) for f in fs if f.endswith(".py"))
PLACEHOLDER = re.compile(r"%(?:\.\d+)?(?:0\d)?[sdrg]")


def _msgids():
    ids = set()
    for name in FILES:
        tree = ast.parse(open(os.path.join(SRC, name), encoding="utf-8").read())
        consts = {t.targets[0].id: t.value.value for t in tree.body
                  if isinstance(t, ast.Assign) and isinstance(t.targets[0], ast.Name)
                  and isinstance(t.value, ast.Constant) and isinstance(t.value.value, str)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_" and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    ids.add(arg.value)
                elif isinstance(arg, ast.Name) and arg.id in consts:
                    ids.add(consts[arg.id])
                else:
                    raise AssertionError("%s:%d: _() needs a literal" % (name, node.lineno))
    return ids


@pytest.fixture(autouse=True)
def _english_again():
    yield
    i18n.activate("en")


@pytest.mark.parametrize("lang", [code for code in i18n.LANGUAGES if code != "en"])
def test_catalog_complete(lang):
    ids = _msgids()
    assert len(ids) > 100
    with open(os.path.join(SRC, "locale", lang + ".json"), encoding="utf-8") as fh:
        cat = json.load(fh)
    assert set(cat) == ids, (sorted(ids - set(cat)), sorted(set(cat) - ids))
    for msgid, text in cat.items():
        assert text.strip(), msgid
        assert PLACEHOLDER.findall(text) == PLACEHOLDER.findall(msgid), msgid  # same order: arguments are positional


def test_library_stays_english_until_activated(monkeypatch):
    monkeypatch.setenv("VRSI_LANG", "de")
    assert i18n.active() == "en" and i18n.tr("check this environment") == "check this environment"
    with i18n.using("de"):
        assert i18n.tr("check this environment") == "diese Umgebung prüfen"
        assert i18n.tr("not in any catalog") == "not in any catalog"
    assert i18n.active() == "en"


def test_from_env(monkeypatch):
    for var in ("VRSI_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)
    assert i18n.from_env() == "en"
    monkeypatch.setenv("LANG", "ja_JP.UTF-8")
    assert i18n.from_env() == "ja"
    monkeypatch.setenv("LANG", "C.UTF-8")
    assert i18n.from_env() == "en"
    monkeypatch.setenv("LC_ALL", "pt_BR.UTF-8")  # not shipped: English, no error
    assert i18n.from_env() == "en"
    monkeypatch.setenv("VRSI_LANG", "zh")
    assert i18n.from_env() == "zh-CN"


def test_cli_output_and_help_follow_language(tmp_path, capsys, monkeypatch):
    s = str(tmp_path / "s")
    monkeypatch.setenv("VRSI_LANG", "fr")
    assert main(["demo", s, "--generations", "2"]) == 0
    assert "exécution simulée" in capsys.readouterr().out
    assert main(["verify", s]) == 0
    assert "enregistrements dans" in capsys.readouterr().out
    assert main(["verify", s, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True  # machine output keeps its keys
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert out.startswith("utilisation : vrsi") and "vérifie cet environnement" in out
    monkeypatch.setenv("VRSI_LANG", "ko")
    assert main(["verify", str(tmp_path / "missing")]) == 3
    assert capsys.readouterr().err.startswith("오류: ")
    monkeypatch.setenv("VRSI_LANG", "en")
    assert main(["verify", s]) == 0
    assert capsys.readouterr().out.startswith("OK: ")


def test_evidence_explanations_translated_on_request(store_path):
    with Recorder(store_path, run="r", metrics=[{"name": "acc"}]) as rec:
        dev = rec.item_index("dev", ["a", "b", "c", "d"])
        base = rec.artifact("base", kind="prompt")
        cand = rec.artifact("cand", kind="prompt", parents=[base])
        rec.eval(base, dev, [True, False, False, False], metric="acc")
        rec.eval(cand, dev, [True, True, False, False], metric="acc")
        assert rec.decide(cand, "accept", base=base, metric="acc") is None  # facts only, unless asked
        ev = rec.evidence(cand, base=base, metric="acc")
        assert ev.reasons[0].startswith("E2: dev gain not significant")
    st = Store(store_path)
    assert "why_not_next" not in summarize(st)["decisions"][0]  # interpretation is opt-in
    assert summarize(st, interpret=True)["decisions"][0]["why_not_next"][0].startswith("E2: dev gain not significant")
    with i18n.using("es"):
        why = summarize(st, interpret=True)["decisions"][0]["why_not_next"][0]
    assert why.startswith("E2: la mejora en dev no es significativa") and "n=4" in why
