"""The vRSI skills for coding assistants: what they say is true of the library, and they land where each tool reads them."""
import argparse
import json
import os
import re

import pytest

import vrsi
from vrsi import skill
from vrsi.cli.main import build_parser, main
from vrsi.core import schema
from vrsi.sdk import Adapter

DOCS = skill.skill_files()  # "vrsi/SKILL.md", "vrsi/references/recording.md", "vrsi-adapter/SKILL.md", ...
CHECKED = DOCS + [skill.NAVIGATOR]  # every text an assistant reads: the skills and navigator.md
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NOT_RUN = "<!-- not run by the test"


def _text(rel):
    with open(os.path.join(skill.SOURCE, *rel.split("/")), encoding="utf-8") as fh:
        return fh.read()


def _blocks(rel, lang):
    """Fenced code blocks of one language; a block under a NOT_RUN comment is left out."""
    found = re.findall(r"(^<!--[^\n]*-->\n)?^```%s\n(.*?)^```$" % lang, _text(rel), re.M | re.S)
    return [body for comment, body in found if not comment.startswith(NOT_RUN)]


def _commands():
    sub = next(a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    return sub.choices


def test_the_skills_are_the_directories_beside_the_installer():
    assert skill.SKILLS[0] == skill.SKILL_NAME == "vrsi" and len(set(skill.SKILLS)) == len(skill.SKILLS)
    beside = {d for d in os.listdir(skill.SOURCE) if os.path.exists(os.path.join(skill.SOURCE, d, "SKILL.md"))}
    assert beside == set(skill.SKILLS)


@pytest.mark.parametrize("name", skill.SKILLS)
def test_frontmatter_meets_the_strictest_tool(name):
    """name: lowercase with hyphens, at most 64, equal to the directory; description at most 1024 (VS Code)."""
    head = re.match(r"---\n(.*?)\n---\n", _text(name + "/SKILL.md"), re.S).group(1)
    fields = dict(line.split(": ", 1) for line in head.splitlines())
    assert set(fields) == {"name", "description", "license"}
    assert fields["name"] == name
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", fields["name"]) and len(fields["name"]) <= 64
    assert 100 < len(fields["description"]) <= 1024 and not re.search(r"[<>]", fields["description"])
    assert len(_text(name + "/SKILL.md").splitlines()) < 200  # the part every session may load stays short


@pytest.mark.parametrize("name", skill.SKILLS)
def test_skill_names_every_reference_file_and_no_other(name):
    named = set(re.findall(r"`(references/[\w.-]+)`", _text(name + "/SKILL.md")))
    assert {name + "/" + ref for ref in named} == {f for f in DOCS if f.startswith(name + "/") and "/references/" in f}


def test_each_skill_names_the_other_only_by_its_real_name():
    for rel in DOCS:
        for other in re.findall(r"skill `([a-z-]+)`", _text(rel)):
            assert other in skill.SKILLS and not rel.startswith(other + "/"), rel
    assert "skill `vrsi-adapter`" in _text("vrsi/references/recording.md")
    assert "skill `vrsi`" in _text("vrsi-adapter/SKILL.md")


@pytest.mark.parametrize("rel", CHECKED)
def test_python_examples_run_and_their_stores_verify(rel, tmp_path, monkeypatch):
    blocks = _blocks(rel, "python")
    if not blocks:
        assert rel == "vrsi/references/commands.md"
        return
    monkeypatch.chdir(tmp_path)
    scope = {}
    for body in blocks:
        exec(compile(body, rel, "exec"), scope)
    stores = [d for d in os.listdir(tmp_path) if os.path.exists(os.path.join(str(tmp_path), d, "vrsi.json"))]
    assert stores
    for d in stores:
        report = vrsi.Store(d).verify()
        assert not report.errors and report.records > 3


def test_only_the_example_that_needs_a_model_is_not_run():
    assert sum(_text(rel).count(NOT_RUN) for rel in CHECKED) == 1


@pytest.mark.parametrize("rel", CHECKED)
def test_every_command_and_option_named_exists(rel):
    commands = _commands()
    text = _text(rel)
    for name in set(re.findall(r"\bvrsi ([a-z][a-z-]+)", text)):
        assert name in commands, "%s names `vrsi %s`" % (rel, name)
    for line in "\n".join(_blocks(rel, "bash")).splitlines() + re.findall(r"`(vrsi [^`]+)`", text):
        m = re.match(r"vrsi ([a-z][a-z-]+)(.*)", line.split("#")[0].strip())
        if not m:
            continue
        parser = commands[m.group(1)]
        nested = next((a for a in parser._actions if isinstance(a, argparse._SubParsersAction)), None)
        word = m.group(2).split()[0] if m.group(2).split() else ""
        if nested is not None and word in nested.choices:
            parser = nested.choices[word]
        known = {opt for a in parser._actions for opt in a.option_strings}
        for opt in re.findall(r"(--[a-z][a-z-]+)", m.group(2)):
            assert opt in known, "%s: `%s` has no option %s" % (rel, line.strip(), opt)


@pytest.mark.parametrize("rel", ["vrsi/SKILL.md", skill.NAVIGATOR])
def test_enumerations_in_the_skill_are_the_format_s(rel, tmp_path):
    text = _text(rel)
    kinds = re.search(r"`kind` is one of (.*?)\. Any other", text, re.S).group(1)
    assert re.findall(r"`(\w+)`", kinds) == schema.ARTIFACT_KINDS
    assert re.findall(r"`(\w+)`", re.search(r"Verdicts: (.*)\.", text).group(1)) == ["accept", "reject", "hold"]
    with vrsi.Recorder(str(tmp_path / "s"), run="r") as rec:
        cand = rec.artifact("c", kind="prompt")
        with pytest.raises(schema.ValidationError):  # the three verdicts are all there are
            rec.decide(cand, "maybe")


def test_what_the_skill_says_about_misfits_is_what_the_library_does(tmp_path, monkeypatch):
    """The refusal it quotes is the real one, and its whole-loop example yields steps and skips only the repeat."""
    from vrsi.dashboard.summary import overview
    refusal = "/cand: must differ from base"
    assert all(refusal in _text(rel) for rel in ("vrsi/SKILL.md", "vrsi/references/recording.md", skill.NAVIGATOR))
    with vrsi.Recorder(str(tmp_path / "s"), run="r", metrics=[{"name": "acc"}]) as rec:
        dev = rec.item_index("dev", ["a", "b"])
        same = rec.artifact("c", kind="config")
        rec.eval(same, dev, [True, False], metric="acc")
        with pytest.raises(schema.ValidationError, match=refusal):
            rec.decide(same, "reject", base=same, metric="acc")
    monkeypatch.chdir(tmp_path)
    loop = next(b for b in _blocks("vrsi/references/recording.md", "python") if "vrsi-loop-store" in b)
    exec(compile(loop, "recording.md", "exec"), {})
    store = vrsi.Store("vrsi-loop-store")
    evals = sum(1 for _r in store.records(types=("eval",)))
    row = overview(store)["runs"][0]
    assert evals == 7                                    # the start and six rounds
    assert row["decisions"] == 5                         # the round that proposed the current best has no decision
    assert row["steps"] == row["decisions"]              # one family per decided round


def test_enumerations_in_the_adapter_skill_are_the_sdk_s():
    text = _text("vrsi-adapter/SKILL.md")
    observes = re.search(r"record types they give: (.*?)\. With", text, re.S).group(1)
    assert sorted(re.findall(r"`(\w+)`", observes)) == sorted(schema.OBSERVABLE_TYPES)
    assert re.findall(r"`(\w+)`\s+\(", re.search(r"and set `via`: (.*?)\n2\.", text, re.S).group(1)) == list(schema.ADAPTER_VIA)
    assert re.findall(r"`(\w+)`", re.search(r"reports \((.*?)\)\.", text).group(1)) == list(schema.MODEL_ROLES)
    with pytest.raises(TypeError):  # rule 5 of the skill: a hook is a plain method
        class _Async(Adapter):
            name, via, observes = "a", "callback", ("eval",)

            async def on_x(self):
                """Never called: defining it is what is refused."""


@pytest.mark.parametrize("tool", sorted(skill.TOOLS))
@pytest.mark.parametrize("scope", ["project", "user"])
def test_install_puts_identical_files_where_the_tool_reads(tool, scope, tmp_path):
    entry = skill.TOOLS[tool]
    dest = skill.target(tool, scope, str(tmp_path))
    assert dest == os.path.join(str(tmp_path), *(entry.project if scope == "project" else entry.user).split("/"))
    assert {rel.split("/")[0] for rel in skill.skill_files()} == set(skill.SKILLS)
    assert skill.install(dest) == "installed"
    for rel in skill.skill_files():
        with open(os.path.join(dest, *rel.split("/")), encoding="utf-8") as fh:
            assert fh.read() == _text(rel)
    assert skill.install(dest) == "unchanged"


def test_install_never_replaces_an_edited_file_unasked_and_keeps_other_files(tmp_path):
    dest = str(tmp_path / "skills")
    skill.install(dest)
    with open(os.path.join(dest, "vrsi-adapter", "SKILL.md"), "a", encoding="utf-8") as fh:
        fh.write("my note\n")
    with open(os.path.join(dest, "vrsi", "mine.md"), "w", encoding="utf-8") as fh:
        fh.write("kept\n")
    os.remove(os.path.join(dest, "vrsi", "SKILL.md"))
    with pytest.raises(FileExistsError, match="--force"):
        skill.install(dest)
    assert not os.path.exists(os.path.join(dest, "vrsi", "SKILL.md"))  # refused before anything was written
    assert skill.install(dest, force=True) == "updated"
    for rel in ("vrsi/SKILL.md", "vrsi-adapter/SKILL.md"):
        with open(os.path.join(dest, *rel.split("/")), encoding="utf-8") as fh:
            assert fh.read() == _text(rel)
    assert os.path.exists(os.path.join(dest, "vrsi", "mine.md"))


def test_target_refuses_unknown_tool_and_scope(tmp_path):
    with pytest.raises(ValueError, match="unknown tool"):
        skill.target("emacs")
    with pytest.raises(ValueError, match="scope"):
        skill.target("codex", "team")
    assert skill.target("codex").startswith(os.getcwd())
    assert skill.target("codex", "user").startswith(os.path.expanduser("~"))


def _json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


@pytest.mark.parametrize("tool,folder", [("claude-code", ".claude-plugin"), ("workbuddy", ".codebuddy-plugin")])
def test_plugin_with_marketplace_for_claude_code_and_workbuddy(tool, folder, tmp_path):
    out = str(tmp_path)
    written = skill.write_plugin(tool, out)
    market = _json(os.path.join(out, folder, "marketplace.json"))
    assert market["name"] == "vrsi-local" and market["owner"]["name"]
    (entry,) = market["plugins"]
    root = os.path.join(out, *entry["source"][2:].split("/"))
    manifest = _json(os.path.join(root, folder, "plugin.json"))
    assert entry["source"].startswith("./") and entry["name"] == manifest["name"] == "vrsi"
    assert manifest["version"] == vrsi.__version__ and manifest["license"] == "Apache-2.0"
    assert sorted(os.listdir(os.path.join(root, "skills"))) == sorted(skill.SKILLS)
    assert os.path.exists(os.path.join(root, "skills", "vrsi", "SKILL.md"))
    assert sorted(written) == sorted([os.path.join(out, folder, "marketplace.json"),
                                      os.path.join(root, folder, "plugin.json")])
    assert skill.plugin_commands(tool, out)[1].endswith("plugin install vrsi@vrsi-local")


def test_plugin_for_codex(tmp_path):
    out = str(tmp_path)
    skill.write_plugin("codex", out)
    (entry,) = _json(os.path.join(out, ".agents", "plugins", "marketplace.json"))["plugins"]
    assert entry["source"] == {"source": "local", "path": "./plugins/vrsi"}
    root = os.path.join(out, "plugins", "vrsi")
    manifest = _json(os.path.join(root, ".codex-plugin", "plugin.json"))
    assert manifest["name"] == "vrsi" and manifest["skills"] == "./skills/"
    assert os.path.exists(os.path.join(root, "skills", "vrsi", "references", "recording.md"))
    assert os.path.exists(os.path.join(root, "skills", "vrsi-adapter", "SKILL.md"))
    assert skill.plugin_commands("codex", out) == ["codex plugin marketplace add " + out,
                                                   "codex plugin add vrsi@vrsi-local"]


def test_extension_for_gemini_cli(tmp_path):
    out = str(tmp_path)
    assert skill.write_plugin("gemini", out) == [os.path.join(out, "gemini-extension.json")]
    assert _json(os.path.join(out, "gemini-extension.json"))["name"] == "vrsi"
    assert sorted(os.listdir(os.path.join(out, "skills"))) == sorted(skill.SKILLS)
    assert skill.plugin_commands("gemini", out) == ["gemini extensions install " + out]


def test_plugin_is_refused_for_a_tool_without_one_and_over_a_foreign_manifest(tmp_path):
    for tool in ("vscode", "emacs"):
        with pytest.raises(ValueError, match="no plugin form"):
            skill.write_plugin(tool, str(tmp_path))
    with open(str(tmp_path / "gemini-extension.json"), "w", encoding="utf-8") as fh:
        fh.write("{}\n")
    with pytest.raises(FileExistsError):
        skill.write_plugin("gemini", str(tmp_path))
    assert not os.path.exists(str(tmp_path / "skills"))  # refused before anything was written
    skill.write_plugin("gemini", str(tmp_path), force=True)
    assert _json(str(tmp_path / "gemini-extension.json"))["version"] == vrsi.__version__
    skill.write_plugin("gemini", str(tmp_path))  # the same content again is not a conflict


def test_command_line(tmp_path, capsys):
    assert main(["skill", "list", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [r["tool"] for r in rows] == list(skill.TOOLS) and rows[0]["project"] == ".agents/skills"
    assert main(["skill", "list"]) == 0
    assert "~/.config/opencode/skills" in capsys.readouterr().out

    assert main(["skill", "install"]) == 2
    assert main(["skill", "install", "trae", "--to", str(tmp_path)]) == 2
    capsys.readouterr()
    assert main(["skill", "install", "trae", "--root", str(tmp_path)]) == 0
    listed = capsys.readouterr().out
    assert all(os.path.join(".trae", "skills", name) + "\n" in listed for name in skill.SKILLS)
    assert main(["skill", "install", "vscode", "--user", "--root", str(tmp_path)]) == 0
    assert os.path.exists(str(tmp_path / ".copilot" / "skills" / "vrsi" / "SKILL.md"))
    assert os.path.exists(str(tmp_path / ".copilot" / "skills" / "vrsi-adapter" / "SKILL.md"))
    assert main(["skill", "install", "--to", str(tmp_path / "any")]) == 0
    with open(str(tmp_path / "any" / "vrsi" / "SKILL.md"), "w", encoding="utf-8") as fh:
        fh.write("changed\n")
    capsys.readouterr()
    assert main(["skill", "install", "--to", str(tmp_path / "any")]) == 3
    assert "--force" in capsys.readouterr().err
    assert main(["skill", "install", "--to", str(tmp_path / "any"), "--force"]) == 0

    capsys.readouterr()
    assert main(["skill", "plugin", "claude-code", str(tmp_path / "cc")]) == 0
    out = capsys.readouterr().out
    assert "claude plugin marketplace add " + str(tmp_path / "cc") in out and "claude plugin install vrsi@vrsi-local" in out
    with open(str(tmp_path / "cc" / ".claude-plugin" / "marketplace.json"), "w", encoding="utf-8") as fh:
        fh.write("{}\n")
    assert main(["skill", "plugin", "claude-code", str(tmp_path / "cc")]) == 3
    assert main(["skill", "plugin", "claude-code", str(tmp_path / "cc"), "--force"]) == 0


# ---------------------------------------------------------------- navigator.md

def test_navigator_names_this_version_and_its_source():
    text = _text(skill.NAVIGATOR)
    assert re.findall(r"Written for vRSI (\S+)\.", text) == [vrsi.__version__]
    assert set(re.findall(r"/tree/v(\S+)\.", text)) == {vrsi.__version__}
    assert len(text.splitlines()) <= 200  # project owner's budget (2026-12-27): an assistant reads all of it, not parts


def test_navigator_names_only_files_that_exist_in_the_source():
    text = _text(skill.NAVIGATOR)
    guides = re.findall(r"`([\w-]+\.md)`", re.search(r"Guides in the source.*?\n\n", text, re.S).group(0))
    assert len(guides) > 5
    for page in guides:
        for lang in ("", "zh-CN"):
            assert os.path.exists(os.path.join(REPO, "docs", lang, page)), (lang, page)
    for rel in ("docs/verify-package.md", "tools/verify/vrsi_verify.py", "SECURITY.md"):
        assert "`%s`" % rel in text and os.path.exists(os.path.join(REPO, *rel.split("/")))
    for line in open(os.path.join(REPO, "pyproject.toml"), encoding="utf-8"):
        if line.startswith(("Homepage", "Issues")):
            assert line.split('"')[1] in text


def test_what_the_navigator_says_about_logs_is_what_vrsi_does(tmp_path, monkeypatch):
    from vrsi.cli import crash
    text = _text(skill.NAVIGATOR)
    for env in re.findall(r"`(VRSI_[A-Z_]+)", text):
        assert env in ("VRSI_DEBUG", "VRSI_CRASH_DUMP", "VRSI_CRASH_DIR", "VRSI_LOG_LEVEL", "VRSI_LOG_FORMAT")
    from vrsi.cli import common
    levels = re.search(r"`VRSI_LOG_LEVEL` = (.*?);", text, re.S).group(1)
    assert re.findall(r"`(\w+)`", levels) == list(common.LOG_LEVELS)
    formats = re.search(r"`VRSI_LOG_FORMAT` = (.*?)\(one object", text, re.S).group(1)
    assert re.findall(r"`(\w+)`", formats) == list(common.LOG_FORMATS)
    monkeypatch.delenv("VRSI_CRASH_DIR", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    if os.name != "nt":
        assert crash.crash_dir() == os.path.join(os.path.expanduser("~"), ".local", "state", "vrsi", "crash")
    assert "`~/.local/state/vrsi/crash/`" in text and "`%LOCALAPPDATA%\\vrsi\\crash\\`" in text
    with vrsi.Recorder(str(tmp_path / "s"), run="r", strict=False) as rec:
        assert rec.errors == 0 and rec.dropped == 0


def test_write_navigator_copies_the_file_and_never_replaces_an_edit_unasked(tmp_path):
    dest = str(tmp_path / "project" / "navigator.md")
    assert skill.write_navigator(dest) == "installed"
    assert skill.write_navigator(dest) == "unchanged"
    with open(dest, encoding="utf-8") as fh:
        assert fh.read() == _text(skill.NAVIGATOR)
    with open(dest, "a", encoding="utf-8") as fh:
        fh.write("my note\n")
    with pytest.raises(FileExistsError, match="--force"):
        skill.write_navigator(dest)
    assert skill.write_navigator(dest, force=True) == "updated"


def test_navigator_command(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["skill", "navigator"]) == 0
    assert os.path.exists(str(tmp_path / "navigator.md")) and "AGENTS.md" in capsys.readouterr().out
    other = str(tmp_path / "docs" / "nav.md")
    assert main(["skill", "navigator", "--to", other]) == 0
    with open(other, "w", encoding="utf-8") as fh:
        fh.write("changed\n")
    capsys.readouterr()
    assert main(["skill", "navigator", "--to", other]) == 3
    assert "--force" in capsys.readouterr().err
    assert main(["skill", "navigator", "--to", other, "--force"]) == 0
