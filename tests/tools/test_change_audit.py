"""The change audit (tools/change_audit/change_audit.py) on a small project in a temporary directory."""
import io
import json
import types

import pytest

from conftest import load_tool

ca = load_tool("change_audit", "change_audit")


def _passing(argv, **_kw):
    return types.SimpleNamespace(returncode=0, stdout=b"noise\n3 passed\n")


def _failing(argv, **_kw):
    return types.SimpleNamespace(returncode=0 if "pytest" not in argv else 1, stdout=b"1 failed\n")


def _clock():
    n = [0]

    def now():
        n[0] += 1
        return "2026-12-08T00:00:%02dZ" % n[0]
    return now


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src" / "vrsi" / "security").mkdir(parents=True)
    (tmp_path / "src" / "vrsi" / "security" / "login.py").write_text("a = 1\n")
    (tmp_path / "README.md").write_text("hello\n")
    (tmp_path / "tools" / "audit").mkdir(parents=True)  # only the top-level audit/ is the audit's own data
    (tmp_path / "tools" / "audit" / "bench.py").write_text("")
    (tmp_path / "src" / "__pycache__").mkdir()
    (tmp_path / "src" / "__pycache__" / "x.pyc").write_bytes(b"\0")
    (tmp_path / ".git").write_text("gitdir: elsewhere\n")  # as in a git worktree
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "old.whl").write_bytes(b"\0")
    ca.make_baseline(str(tmp_path), "audited on day one", now=_clock())
    return tmp_path


NO_CARD = {"spec_card": "no product fact changes", "release_notes": "users see no difference"}


def _record(project, change_id, runner=_passing, now=None, author="Ada", unchanged=NO_CARD):
    return ca.make_record(str(project), change_id, "title", "why", author, unchanged=unchanged, runner=runner,
                          now=now or _clock())


def test_baseline_lists_sources_only_and_exists_once(project):
    base = ca.load_baseline(str(project))
    assert sorted(base["files"]) == ["README.md", "src/vrsi/security/login.py", "tools/audit/bench.py"]
    with pytest.raises(ca.AuditError, match="one baseline"):
        ca.make_baseline(str(project), "again")
    assert ca.check(str(project)) == []


def test_unrecorded_change_addition_and_removal_fail_the_check(project):
    (project / "README.md").write_text("changed\n")
    (project / "new.py").write_text("")
    (project / "src" / "vrsi" / "security" / "login.py").unlink()
    assert ca.check(str(project)) == [
        "README.md: changed without a change record",
        "new.py: added without a change record",
        "src/vrsi/security/login.py: removed without a change record",
    ]


def test_record_review_and_release_gate(project):
    (project / "src" / "vrsi" / "security" / "login.py").write_text("a = 2\n")
    (project / "README.md").unlink()
    rec = _record(project, "20261208-login-lock")
    assert rec["high_risk"] == ["src/vrsi/security/login.py"]
    assert rec["files"]["README.md"]["after"] is None
    assert [c["summary"] for c in rec["checks"]] == ["3 passed"] * 4
    assert rec["checks"][0]["command"].startswith("python -m pytest")
    assert ca.check(str(project)) == []
    assert ca.check(str(project), release=True) == ["20261208-login-lock: not approved by a reviewer other than its author"]
    with pytest.raises(ca.AuditError, match="cannot be its reviewer"):
        ca.make_review(str(project), "20261208-login-lock", " ada ")
    ca.make_review(str(project), "20261208-login-lock", "Grace", "read every line", now=_clock())
    assert ca.check(str(project), release=True) == []
    assert ca.summary(str(project))["problems"] == 0 and ca.summary(str(project))["records"] == 1
    with pytest.raises(ca.AuditError, match="is reviewed"):
        _record(project, "20261208-login-lock")
    with pytest.raises(ca.AuditError, match="no record"):
        ca.make_review(str(project), "20261208-missing", "Grace")


def test_a_change_updates_the_product_card_and_the_release_notes_or_says_why_not(project):
    (project / "README.md").write_text("changed\n")
    with pytest.raises(ca.AuditError, match=r"does not update docs/spec-card.md and docs/zh-CN/.*--spec-card-unchanged"):
        _record(project, "20261210-readme", unchanged=None)
    with pytest.raises(ca.AuditError, match="does not update CHANGELOG.md.*--release-notes-unchanged"):
        _record(project, "20261210-readme", unchanged={"spec_card": "wording only", "release_notes": "  "})
    assert ca.load_records(str(project)) == []
    (project / "CHANGELOG.md").write_text("- readme\n")
    (project / "docs" / "zh-CN").mkdir(parents=True)
    (project / "docs" / "spec-card.md").write_text("card\n")
    with pytest.raises(ca.AuditError, match="does not update docs/spec-card.md and docs/zh-CN/spec-card.md"):
        _record(project, "20261210-readme", unchanged=None)  # the card in one language only
    assert _record(project, "20261210-readme", unchanged={"spec_card": "wording only"})["companions"] == {
        "spec_card": "unchanged: wording only", "release_notes": "updated"}
    (project / "docs" / "zh-CN" / "spec-card.md").write_text("card\n")
    assert _record(project, "20261210-readme", unchanged=None)["companions"] == {
        "spec_card": "updated", "release_notes": "updated"}
    (project / "docs" / "spec-card.md").unlink()
    with pytest.raises(ca.AuditError, match="does not update docs/spec-card.md"):
        _record(project, "20261211-card-gone", unchanged={"release_notes": "x"})  # removing the card is not updating it


def test_failing_quality_check_means_no_record(project):
    (project / "README.md").write_text("changed\n")
    with pytest.raises(ca.AuditError, match="these checks fail: tests"):
        _record(project, "20261208-readme", runner=_failing)
    assert ca.load_records(str(project)) == []


def test_record_needs_a_difference_and_a_well_formed_id(project):
    with pytest.raises(ca.AuditError, match="nothing differs"):
        _record(project, "20261208-nothing")
    (project / "README.md").write_text("changed\n")
    for bad in ("readme", "2026-12-08-readme", "20261208-R", "20261208-../x"):
        with pytest.raises(ca.AuditError, match="id must look like"):
            _record(project, bad)


def test_unreviewed_record_can_be_updated_and_records_chain(project):
    now = _clock()
    (project / "README.md").write_text("one\n")
    _record(project, "20261208-first", now=now)
    (project / "README.md").write_text("two\n")
    first = _record(project, "20261208-first", now=now)
    assert len(ca.load_records(str(project))) == 1
    (project / "README.md").write_text("three\n")
    second = _record(project, "20261209-second", now=now)
    assert second["files"]["README.md"]["before"] == first["files"]["README.md"]["after"]
    assert ca.check(str(project)) == []


def test_edited_or_out_of_sequence_records_are_found(project):
    (project / "README.md").write_text("one\n")
    _record(project, "20261208-first")
    ca.make_review(str(project), "20261208-first", "Grace")
    path = project / "audit" / "changes" / "20261208-first.json"
    doc = json.loads(path.read_text())
    doc["reason"] = "a nicer story"
    path.write_text(json.dumps(doc))
    assert ca.check(str(project)) == ["20261208-first: edited after its review; review it again"]
    doc["files"]["README.md"]["before"] = "00"
    doc["review"] = None
    path.write_text(json.dumps(doc))
    assert ca.check(str(project)) == ["20261208-first: README.md was not in the state this record says it changed"]
    (project / "README.md").write_text("two\n")
    with pytest.raises(ca.AuditError, match="earlier records have problems"):
        _record(project, "20261209-second")


def test_damaged_audit_files_are_errors_with_a_path(project):
    folder = project / "audit" / "changes"
    folder.mkdir()
    (folder / "20261208-x.json").write_text("{")
    with pytest.raises(ca.AuditError, match="cannot read"):
        ca.load_records(str(project))
    (folder / "20261208-x.json").write_text('{"format": "other"}')
    with pytest.raises(ca.AuditError, match="is not a vrsi-change-audit/1 file"):
        ca.load_records(str(project))
    (folder / "20261208-x.json").write_text('{"format": "vrsi-change-audit/1", "id": "20261208-y"}')
    with pytest.raises(ca.AuditError, match="id inside is not the file name"):
        ca.load_records(str(project))


def test_command_line(project, tmp_path_factory):
    def run(*argv):
        out = io.StringIO()
        return ca.main(["--root", str(project)] + list(argv), out), out.getvalue()

    assert run("check") == (0, "change audit: ok\n")
    (project / "README.md").write_text("changed\n")
    status, text = run("check")
    assert status == 1 and "README.md: changed without a change record" in text and "FAILED, 1 problems" in text
    status, text = run("status")
    assert status == 0 and "1 files differ" in text and "unrecorded: README.md" in text
    status, text = run("record", "--id", "20261208-readme", "--title", "t", "--reason", "r", "--author", "Ada")
    assert status == 2 and "--spec-card-unchanged" in text
    status, text = run("record", "--id", "20261208-readme", "--title", "t", "--reason", "r", "--author", "Ada",
                       "--spec-card-unchanged", "wording only", "--release-notes-unchanged", "wording only")
    assert status == 2 and "these checks fail" in text  # the reasons are accepted; the real checks find no project here
    _record(project, "20261208-readme")
    status, text = run("status")
    assert "1 wait for review, 0 files differ" in text and "waits for review: 20261208-readme" in text
    assert run("review", "20261208-readme", "--reviewer", "Grace") == (0, "approved 20261208-readme\n")
    assert run("check", "--release") == (0, "change audit: ok\n")
    assert run("baseline", "--description", "x")[0] == 2
    empty = tmp_path_factory.mktemp("empty")
    out = io.StringIO()
    assert ca.main(["--root", str(empty), "check"], out) == 2 and "run `baseline` once" in out.getvalue()
    assert ca.main(["--root", str(empty), "baseline", "--description", "start"], out) == 0


def test_run_checks_reports_exit_status_and_last_line(project):
    seen = []

    def runner(argv, **kw):
        seen.append((argv, kw["cwd"]))
        return types.SimpleNamespace(returncode=len(seen) - 1, stdout=b"" if len(seen) == 3 else b"a\nlast \n")

    results = ca.run_checks(str(project), runner)
    assert [r["name"] for r in results] == ["tests", "lint", "types", "security"]
    assert [r["exit"] for r in results] == [0, 1, 2, 3] and [r["summary"] for r in results] == ["last", "last", "", "last"]
    assert all(cwd == str(project) for _argv, cwd in seen) and "{py}" not in " ".join(seen[0][0])


def test_gates_runs_every_check_then_the_audit_and_names_what_failed(project):
    calls = []

    def runner(argv, **kw):
        calls.append(argv)
        return types.SimpleNamespace(returncode=1 if "mypy" in argv else 0)

    out = io.StringIO()
    assert ca.run_gates(str(project), out, runner) == 1
    text = out.getvalue()
    assert len(calls) == len(ca.CHECKS) and "--cov" in calls[0]
    assert "== tests: python -m pytest" in text and text.endswith("gates: FAILED: types\n")
    out = io.StringIO()
    assert ca.run_gates(str(project), out, lambda argv, **kw: types.SimpleNamespace(returncode=0)) == 0
    assert out.getvalue().endswith("gates: ok\n")
    (project / "README.md").write_text("changed outside a record\n")
    out = io.StringIO()
    assert ca.run_gates(str(project), out, lambda argv, **kw: types.SimpleNamespace(returncode=0)) == 1
    assert "README.md: changed without a change record" in out.getvalue()
    assert out.getvalue().endswith("gates: FAILED: change audit\n")


def test_command_line_gates_returns_the_result_of_run_gates(project, monkeypatch):
    monkeypatch.setattr(ca, "run_gates", lambda root, out: out.write("gates: ok\n") and 0)
    out = io.StringIO()
    assert ca.main(["--root", str(project), "gates"], out) == 0 and out.getvalue() == "gates: ok\n"
