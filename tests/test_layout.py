"""The source layout: which package may import which. Function-level imports count too."""
import ast
import os
import re

import pytest

SRC = os.path.join(os.path.dirname(__file__), "..", "src", "vrsi")
# Modules every package may use: the version string and the message catalogue.
SHARED = {"_version", "i18n"}
ALLOWED = {
    "security": set(),
    "core": {"security", "interpret", "reuse"},
    "interpret": {"core"},
    "reuse": {"core", "interpret"},
    "exporters": {"core"},
    "sdk": {"core"},
    "adapters": {"core", "sdk"},
    "hooks": {"core", "sdk"},
    "icons": set(),
    "skill": set(),
    "templates": {"core", "sdk", "adapters", "hooks", "icons"},
    "metrics": {"core", "templates", "security"},
    "dashboard": {"core", "sdk", "templates", "icons", "security", "metrics", "interpret"},
}


# What a package may import only where it is needed (inside a function, or for type checking), never
# when the module is loaded: vRSI's interpretation and reuse mode are not part of recording.
ON_REQUEST = {"core": {"interpret", "reuse"}, "dashboard": {"interpret"}}


def _imports(path, package, at_load_only=False):
    """Top-level vrsi packages that the module at *path* imports (its own one left out).
    With *at_load_only*, only the imports that run when the module is loaded."""
    found = set()
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in (tree.body if at_load_only else ast.walk(tree)):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[:len(package) - (node.level - 1)]
                parts = base + (node.module.split(".") if node.module else [])
                names = [parts[1]] if len(parts) > 1 else [a.name for a in node.names]
            elif node.module and node.module.split(".")[0] == "vrsi":
                parts = node.module.split(".")
                names = [parts[1]] if len(parts) > 1 else [a.name for a in node.names]
            else:
                continue
            found.update(names)
        elif isinstance(node, ast.Import):
            for a in node.names:
                parts = a.name.split(".")
                if parts[0] == "vrsi" and len(parts) > 1:
                    found.add(parts[1])
    return found


@pytest.mark.parametrize("pkg", sorted(ALLOWED))
def test_package_imports_only_what_it_may(pkg):
    packages = {d for d in os.listdir(SRC) if os.path.isfile(os.path.join(SRC, d, "__init__.py"))}
    bad = []
    for d, _dirs, files in os.walk(os.path.join(SRC, pkg)):
        for f in files:
            if not f.endswith(".py"):
                continue
            path = os.path.join(d, f)
            package = ["vrsi"] + os.path.relpath(d, SRC).split(os.sep)
            used = (_imports(path, package) & packages) - {pkg}
            extra = used - ALLOWED[pkg]
            if extra:
                bad.append("%s imports %s" % (os.path.relpath(path, SRC), sorted(extra)))
            early = _imports(path, package, at_load_only=True) & ON_REQUEST.get(pkg, set())
            if early:
                bad.append("%s imports %s when it is loaded" % (os.path.relpath(path, SRC), sorted(early)))
    assert not bad, bad


def test_every_package_has_a_rule_or_is_the_command_line():
    packages = {d for d in os.listdir(SRC) if os.path.isfile(os.path.join(SRC, d, "__init__.py"))}
    assert packages - set(ALLOWED) == {"cli"}, "new package: add its rule to ALLOWED"
    assert SHARED <= {f[:-3] for f in os.listdir(SRC) if f.endswith(".py")}


# Modules of the standard library with which a program reaches another machine.
OUTBOUND = {"ssl", "http.client", "urllib.request", "ftplib", "smtplib", "poplib", "imaplib", "telnetlib", "xmlrpc.client"}
# The only uses of `socket` in the library: the host name of the run environment, the IPv6
# address family of the loopback dashboard, and the adapter test kit, which blocks connections.
SOCKET_USERS = {os.path.join("core", "context.py"), os.path.join("dashboard", "server.py"), os.path.join("sdk", "testing.py")}


def test_recording_does_not_load_interpretation_or_reuse(tmp_path):
    """A recorder in the default mode records evaluations and a decision without them."""
    import subprocess
    import sys
    code = ("import sys, vrsi\n"
            "with vrsi.Recorder(sys.argv[1], run='r', metrics=[{'name': 'acc'}]) as rec:\n"
            "    dev = rec.item_index('dev', ['a', 'b'])\n"
            "    base = rec.artifact('base', kind='prompt')\n"
            "    rec.eval(base, dev, [True, False], metric='acc')\n"
            "    cand = rec.artifact('cand', kind='prompt', parents=[base])\n"
            "    rec.eval(cand, dev, [True, True], metric='acc')\n"
            "    rec.facts(cand, base=base, metric='acc')\n"
            "    assert rec.decide(cand, 'accept', base=base, metric='acc', family='f') is None\n"
            "    assert rec.view.stats and 'p_adj' in rec.view.decisions['r'][-1]\n"
            "vrsi.Store(sys.argv[1]).verify()\n"
            "print(sorted(m for m in sys.modules if m.startswith(('vrsi.interpret', 'vrsi.reuse'))))\n")
    env = dict(os.environ, PYTHONPATH=os.path.dirname(os.path.dirname(vrsi_file())))
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path / "s")], stdout=subprocess.PIPE, env=env, check=True)
    assert done.stdout.strip() == b"[]"


def vrsi_file():
    import vrsi
    return vrsi.__file__


def test_library_has_no_code_that_reaches_another_machine():
    """Sending metrics and the centre node are the separate package vrsi-center (packages/vrsi-center)."""
    for d, _dirs, files in os.walk(SRC):
        for f in files:
            if not f.endswith(".py"):
                continue
            path = os.path.join(d, f)
            names = set()
            for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
                if isinstance(node, ast.Import):
                    names.update(a.name for a in node.names)
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    names.add(node.module or "")
            rel = os.path.relpath(path, SRC)
            assert not names & OUTBOUND, (rel, sorted(names & OUTBOUND))
            assert "socket" not in names or rel in SOCKET_USERS, rel
    assert not os.path.exists(os.path.join(SRC, "center"))


def test_sdist_holds_every_directory_the_tests_read():
    """An unpacked sdist must be able to run its own tests: every directory beside ``tests/`` that a
    test opens through ``..`` is named in the sdist's include list."""
    root = os.path.join(os.path.dirname(__file__), "..")
    text = open(os.path.join(root, "pyproject.toml"), encoding="utf-8").read()
    block = text.split("[tool.hatch.build.targets.sdist]")[1].split("\n[")[0]
    included = {entry.strip('"/') for entry in re.findall(r'"/[^"]+"', block)}
    wanted = {"src", "tests", "docs", "conformance", "schema", "tools", "scripts", "examples", "packages",
              "audit", "npm", ".github"}
    assert wanted <= included, sorted(wanted - included)
    assert all(os.path.isdir(os.path.join(root, name)) for name in wanted)


def test_npm_package_has_the_python_version_in_npm_spelling():
    """Released together: ``0.1.0a1`` here is ``0.1.0-alpha.1`` in ``npm/package.json`` (the Release
    workflow makes the same comparison)."""
    import json

    import vrsi
    path = os.path.join(os.path.dirname(__file__), "..", "npm", "package.json")
    with open(path, encoding="utf-8") as fh:
        npm = json.load(fh)["version"]
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(?:(a|b|rc)(\d+))?", vrsi.__version__)
    assert match, vrsi.__version__
    stage = {"a": "alpha", "b": "beta", "rc": "rc"}
    assert npm == match.group(1) + ("-%s.%s" % (stage[match.group(2)], match.group(3)) if match.group(2) else "")
