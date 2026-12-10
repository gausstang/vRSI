"""The package itself: its version, what it may import, and its texts in seven languages."""
import ast
import json
import os
import re

import pytest

import vrsi
import vrsi_center
from vrsi import i18n
from vrsi_center import server
from vrsi_center.cli import main

ROOT = os.path.join(os.path.dirname(__file__), "..")
SRC = os.path.join(ROOT, "src", "vrsi_center")
FILES = sorted(f for f in os.listdir(SRC) if f.endswith(".py"))


def _modules(name):
    """The modules that the file *name* of the package imports, relative ones as ``.name``."""
    tree = ast.parse(open(os.path.join(SRC, name), encoding="utf-8").read())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            found.add("." * node.level + (node.module or ""))
        elif isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
    return found


def test_released_together_with_vrsi():
    assert vrsi_center.__version__ == vrsi.__version__
    if os.path.exists(os.path.join(ROOT, "pyproject.toml")):  # absent when the installed package is tested
        text = open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8").read()
        assert re.findall(r'"vrsi==([^"]+)"', text) == [vrsi.__version__]


def test_centre_node_has_no_code_that_reads_a_store():
    """What serves the page and receives tables uses, of vRSI, only the metrics table, the login
    and the message catalogue. The table module itself imports nothing of vRSI."""
    table = ast.parse(open(os.path.join(os.path.dirname(vrsi.__file__), "metrics", "__init__.py"), encoding="utf-8").read())
    assert not [n for n in ast.walk(table) if isinstance(n, ast.ImportFrom) and (n.level or (n.module or "").startswith("vrsi"))]
    allowed = {"vrsi", "vrsi.i18n", "vrsi.metrics", "vrsi.security.accounts", "vrsi.security.http", "vrsi.security.login",
               "vrsi.security", "vrsi.security.zerotrust"}  # link.py: `from vrsi.security import crypto`
    for name in ("__init__.py", "server.py", "tables.py", "link.py", "texts.py"):
        used = {m for m in _modules(name) if m.split(".")[0] == "vrsi"}
        assert used <= allowed, (name, sorted(used - allowed))
    assert ".uplink" not in _modules("server.py") | _modules("tables.py") | _modules("__init__.py")


def _msgids():
    ids = set()
    for name in FILES:
        for node in ast.walk(ast.parse(open(os.path.join(SRC, name), encoding="utf-8").read())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_" and node.args:
                assert isinstance(node.args[0], ast.Constant), "%s:%d: _() needs a literal" % (name, node.lineno)
                ids.add(node.args[0].value)
    return ids


@pytest.mark.parametrize("lang", [code for code in i18n.LANGUAGES if code != "en"])
def test_catalog_complete(lang):
    ids = _msgids()
    with open(os.path.join(SRC, "locale", lang + ".json"), encoding="utf-8") as fh:
        cat = json.load(fh)
    assert set(cat) == ids, (sorted(ids - set(cat)), sorted(set(cat) - ids))
    for msgid, text in cat.items():
        assert text.strip(), msgid
        assert re.findall(r"%[sd]", text) == re.findall(r"%[sd]", msgid), msgid  # arguments are positional


def test_page_texts_complete():
    def table(folder, name, variable):
        src = open(os.path.join(folder, name), encoding="utf-8").read()
        return json.loads(src[src.index(variable + " = ") + len(variable + " = "):].rstrip().rstrip(";"))
    own = table(server.STATIC, "center-i18n.js", "window.VRSI_CENTER_I18N")
    shared = table(server.SHARED, "i18n.js", "window.VRSI_I18N")["strings"]
    assert sorted(own) == sorted(i18n.LANGUAGES)
    for lang, texts in own.items():
        assert set(texts) == set(own["en"]) and not set(texts) & set(shared[lang]), lang
        for key, text in texts.items():
            assert text.strip() and re.findall(r"\{\d\}", text) == re.findall(r"\{\d\}", own["en"][key]), (lang, key)
    pages = "\n".join(open(os.path.join(server.STATIC, f), encoding="utf-8").read() for f in ("center.js", "index.html"))
    used = set(re.findall(r'\bT\("([a-z_0-9]+)"', pages)) | set(re.findall(r'data-i18n="([a-z_0-9]+)"', pages))
    used.discard("acct_")  # the prefix of a computed key of the shared account texts
    assert used <= set(own["en"]) | set(shared["en"]), used - set(own["en"]) - set(shared["en"])
    assert set(own["en"]) <= used, set(own["en"]) - used  # no text that the page does not show


def test_command_speaks_the_language_of_the_environment(monkeypatch, capsys):
    monkeypatch.setenv("VRSI_LANG", "de")
    try:
        with pytest.raises(SystemExit):
            main(["--help"])
        assert "Zentralknoten" in capsys.readouterr().out
        assert main([]) == 2
    finally:
        i18n.activate("en")
