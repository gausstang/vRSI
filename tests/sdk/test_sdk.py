"""Adapter SDK: the contract of vrsi.sdk.Adapter, the test kit, the declaration record,
the registry of separately installed adapters and the scaffold."""

import importlib
import json
import logging
import os
import random
import socket
import subprocess
import sys

import pytest

import vrsi
from vrsi import sdk
from vrsi.cli.main import main
from vrsi.core.schema import validate_record
from vrsi.core.store import Store
from vrsi.core.view import View
from vrsi.sdk import Adapter, declared
from vrsi.sdk.scaffold import module_name, write_adapter
from vrsi.sdk.testing import CHECKS, check_adapter

ITEMS = ["item-%d" % i for i in range(12)]


class LoopAdapter(Adapter):
    name = "toy-loop"
    version = "1.2"
    via = "callback"
    observes = ("artifact", "eval", "decision", "model_call")
    roles = ("proposer",)

    def on_start(self, items):
        self.dev = self.rec.item_index("dev", items)

    def on_round(self, text, parent, results, accepted):
        p = self.rec.artifact(parent, kind="prompt")
        c = self.rec.artifact(text, kind="prompt", parents=[p])
        self.rec.model_call("local", "toy", role="proposer", artifact=c)
        self.rec.eval(c, self.dev, results, metric="acc")
        self.rec.decide(c, "accept" if accepted else "reject", base=p, metric="acc")
        return "this value must not reach the loop"


def toy_loop(adapter=None, seed=3, rounds=5):
    rng = random.Random(seed)
    if adapter is not None:
        assert adapter.on_start(ITEMS) is None
    best, best_score, out = "p0", 0.0, []
    for r in range(1, rounds + 1):
        results = [rng.random() < 0.2 + 0.1 * r for _ in ITEMS]
        score = sum(results) / len(results)
        accepted = score > best_score
        if adapter is not None:
            assert adapter.on_round("p%d" % r, best, results, accepted) is None
        out.append(("p%d" % r, score, accepted))
        if accepted:
            best, best_score = "p%d" % r, score
    return out


def expected(out):
    acc = sum(1 for _t, _s, a in out if a)
    return {"records": {"eval": len(out), "decision": len(out), "model_call": len(out)},
            "verdicts": {"accept": acc, "reject": len(out) - acc},
            "means": [s for _t, s, _a in out]}


# -- the base class ------------------------------------------------------------------------
def test_adapter_records_and_declares(tmp_path):
    path = str(tmp_path / "s")
    with LoopAdapter(path, run="r1") as ad:
        out = toy_loop(ad)
        assert ad.errors == 0
    st = Store(path)
    assert st.verify().ok
    recs = list(st.records(run="r1"))
    assert all(validate_record(r) == [] for r in recs)
    decl = [r for r in recs if r["t"] == "adapter"]
    assert len(decl) == 1
    assert {k: decl[0][k] for k in ("name", "version", "via", "observes", "roles")} == {
        "name": "toy-loop", "version": "1.2", "via": "callback",
        "observes": ["artifact", "eval", "decision", "model_call"], "roles": ["proposer"]}
    assert sum(1 for r in recs if r["t"] == "decision") == len(out)
    assert next(r for r in recs if r["t"] == "run")["mode"] == "observe"

    d = declared(View.load(st), "r1")
    assert d["observes"] == ["artifact", "decision", "eval", "model_call"]
    assert d["roles"] == ["proposer"] and d["adapters"][0]["name"] == "toy-loop"
    assert declared(View.load(st), "no-such-run") is None


def test_same_declaration_is_written_once_per_run(tmp_path):
    path = str(tmp_path / "s")
    for _ in range(2):
        with LoopAdapter(path, run="r1"):
            pass
    assert sum(1 for r in Store(path).records() if r["t"] == "adapter") == 1


def test_declared_roles_unknown_when_an_adapter_names_none(tmp_path):
    class Calls(Adapter):
        name = "calls"
        observes = ("model_call",)

    path = str(tmp_path / "s")
    with vrsi.Recorder(path, run="r1") as rec:
        LoopAdapter(rec)
        assert declared(rec.view, "r1")["roles"] == ["proposer"]
        Calls(rec)
        got = declared(rec.view, "r1")
    assert got["roles"] is None and len(got["adapters"]) == 2


def test_hook_failure_stays_out_of_the_loop(tmp_path, caplog):
    class Broken(Adapter):
        name = "broken"
        observes = ("artifact",)

        def on_event(self):
            raise RuntimeError("bug in the adapter")

    with caplog.at_level(logging.ERROR, logger="vrsi"):
        with Broken(str(tmp_path / "s")) as ad:
            assert ad.on_event() is None
            assert ad.on_event() is None
            assert ad.errors == 2
    assert "bug in the adapter" in caplog.text and "loop continues" in caplog.text
    with Broken(str(tmp_path / "strict"), strict=True) as ad:
        with pytest.raises(RuntimeError):
            ad.on_event()
        assert ad.errors == 1


def test_adapter_that_cannot_start_is_switched_off(tmp_path, caplog):
    blocked = tmp_path / "file"
    blocked.write_text("not a directory")
    with caplog.at_level(logging.ERROR, logger="vrsi"):
        ad = LoopAdapter(str(blocked))
    assert ad.rec is None and ad.errors == 1 and "could not start" in caplog.text
    assert toy_loop(ad) == toy_loop(None)   # hooks do nothing, the loop is unchanged
    ad.close()
    with pytest.raises(OSError):
        LoopAdapter(str(blocked), strict=True)


@pytest.mark.parametrize("attrs, message", [
    ({"name": ""}, "name"),
    ({"name": "has space"}, "name"),
    ({"via": "telepathy"}, "via"),
    ({"observes": ()}, "observes"),
    ({"observes": "eval"}, "observes"),
    ({"observes": ("eval", "stats")}, "observes"),
    ({"observes": ("eval", "eval")}, "unique"),
    ({"observes": ("eval",), "roles": ("judge",)}, "roles"),
    ({"observes": ("model_call",), "roles": ("oracle",)}, "roles"),
    ({"source": "inf"}, "source"),
])
def test_invalid_declarations_are_refused(tmp_path, attrs, message):
    base = {"name": "ok", "observes": ("eval",)}
    base.update(attrs)
    cls = type("Bad", (Adapter,), base)
    with pytest.raises(ValueError, match=message):
        cls.declaration()
    with pytest.raises(ValueError):
        cls(str(tmp_path / "s"), strict=True)
    assert not os.path.exists(str(tmp_path / "s"))   # nothing is created for an invalid adapter


def test_hooks_must_be_plain_methods_of_an_adapter_subclass():
    with pytest.raises(TypeError, match="plain method"):
        class Async(Adapter):
            name = "a"
            observes = ("eval",)

            async def on_event(self):
                pass

    class Mixin:
        def on_event(self):
            return 1

    class Mixed(Mixin, Adapter):
        name = "m"
        observes = ("eval",)

    with pytest.raises(ValueError, match="on_event"):
        Mixed.declaration()


def test_adapter_decides_mode_and_source_itself(tmp_path):
    for opt in ({"mode": "reuse"}, {"source": "imp"}, {"reuse": ["advise"]}):
        with pytest.raises(ValueError, match="sets"):
            LoopAdapter(str(tmp_path / "s"), strict=True, **opt)
    with vrsi.Recorder(str(tmp_path / "reuse"), mode="reuse", reuse=["advise"]) as rec:
        with pytest.raises(ValueError, match="observe mode"):
            LoopAdapter(rec, strict=True)
    with vrsi.Recorder(str(tmp_path / "shared"), run="r") as rec:
        with pytest.raises(ValueError, match="shared recorder"):
            LoopAdapter(rec, strict=True, run="other")
        ad = LoopAdapter(rec)
        ad.close()                       # a shared recorder stays open for its owner
        rec.artifact("still writable", kind="prompt")


def test_importer_marks_its_records_imported(tmp_path):
    class Importer(Adapter):
        name = "old-logs"
        via = "files"
        source = "imp"
        observes = ("artifact",)

        def on_file(self, text):
            self.rec.artifact(text, kind="prompt")

    path = str(tmp_path / "s")
    with Importer(path, context="off") as ad:
        ad.on_file("candidate from a log file")
    srcs = {r["t"]: r["src"] for r in Store(path).records()}
    assert srcs["artifact"] == "imp" and srcs["adapter"] == "imp"


def test_watch_returns_the_result_unchanged(tmp_path):
    class Watcher(Adapter):
        name = "watcher"
        observes = ("artifact",)
        seen = None

        def on_scored(self, result, text, scale=1):
            self.seen = (result, text, scale)
            self.rec.artifact(text, kind="prompt")
            raise RuntimeError("after recording")

    def score(text, scale=1):
        if text == "boom":
            raise KeyError(text)
        return [len(text) * scale]

    with Watcher(str(tmp_path / "s")) as ad:
        watched = ad.watch(score, ad.on_scored)
        value = watched("abc", scale=2)
        assert value == [6] and ad.seen == ([6], "abc", 2) and ad.errors == 1
        with pytest.raises(KeyError):       # the function's own error passes through
            watched("boom")
        assert ad.seen[1] == "abc"          # and is not reported
        with pytest.raises(TypeError):
            ad.watch(score, print)


def test_failed_declaration_and_failed_close_are_counted(tmp_path, monkeypatch, caplog):
    def refuse(*args, **kwargs):
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr(vrsi.Recorder, "declare_adapter", refuse)
        with caplog.at_level(logging.ERROR, logger="vrsi"):
            ad = LoopAdapter(str(tmp_path / "a"))
        assert ad.rec is None and ad.errors == 1
    with vrsi.Recorder(str(tmp_path / "a"), run="again"):   # the store was released
        pass

    ad = LoopAdapter(str(tmp_path / "b"))
    real_close = ad.rec.close
    with monkeypatch.context() as m:
        m.setattr(ad.rec, "close", refuse)
        with caplog.at_level(logging.ERROR, logger="vrsi"):
            ad.close()
        assert ad.errors == 1 and "could not close" in caplog.text
    real_close()

    ad = LoopAdapter(str(tmp_path / "c"), strict=True)
    real_close = ad.rec.close
    with monkeypatch.context() as m:
        m.setattr(ad.rec, "close", refuse)
        with pytest.raises(OSError):
            ad.close()
    real_close()


# -- the declaration record --------------------------------------------------------------------
def test_adapter_record_validation(tmp_path):
    path = str(tmp_path / "s")
    with vrsi.Recorder(path, run="r") as rec:
        rec.declare_adapter("a", via="files", observes=["eval"])
        for bad in ({"via": "magic", "observes": ["eval"]},
                    {"via": "api", "observes": ["stats"]},
                    {"via": "api", "observes": ["eval", "eval"]},
                    {"via": "api", "observes": ["eval"], "roles": ["judge"]}):
            with pytest.raises(vrsi.ValidationError):
                rec.declare_adapter("b", **bad)
    assert Store(path).verify().ok


def test_summary_carries_declarations(tmp_path):
    from vrsi.dashboard.summary import summarize
    path = str(tmp_path / "s")
    with LoopAdapter(path, run="r1") as ad:
        toy_loop(ad)
    with vrsi.Recorder(path, run="r2") as rec:
        rec.artifact("x", kind="prompt")
    assert summarize(Store(path), run="r1")["adapters"]["observes"] == [
        "artifact", "decision", "eval", "model_call"]
    assert summarize(Store(path), run="r2")["adapters"] is None


# -- the test kit ------------------------------------------------------------------------------
def test_kit_passes_a_correct_adapter(tmp_path):
    report = check_adapter(LoopAdapter, toy_loop, expect=expected, workdir=str(tmp_path / "kit"))
    assert report.ok, str(report)
    assert [c.name for c in report.checks] == list(CHECKS)
    assert all(c.ok is True for c in report.checks)
    assert report.assert_ok() is report
    assert "numbers_match" in str(report) and "one loop run" in str(report)
    assert Store(str(tmp_path / "kit" / "normal")).verify().ok   # kept for inspection


def test_kit_without_expect_skips_only_the_numbers():
    report = check_adapter(LoopAdapter, toy_loop)
    assert report.ok and report["numbers_match"].ok is None
    assert "skip" in str(report)


def _variant(**changes):
    return type("Variant", (LoopAdapter,), changes)


def test_kit_catches_an_adapter_that_changes_the_loop():
    def on_round(self, text, parent, results, accepted):
        results[0] = not results[0]          # the loop reads this list afterwards

    def loop(adapter=None):
        rng = random.Random(1)
        results = [rng.random() < 0.5 for _ in ITEMS]
        if adapter is not None:
            adapter.on_start(ITEMS)
            adapter.on_round("p1", "p0", results, True)
        return results

    report = check_adapter(_variant(on_round=on_round), loop)
    assert report["same_result"].ok is False and not report.ok
    with pytest.raises(AssertionError, match="same_result"):
        report.assert_ok()


def test_kit_catches_undeclared_and_missing_types():
    report = check_adapter(_variant(observes=("artifact", "eval", "decision", "model_call", "latent")),
                           toy_loop)
    assert report["declared_types"].ok is False and "latent" in report["declared_types"].detail

    class Quiet(LoopAdapter):
        observes = ("artifact", "eval", "decision")
        roles = ()

    report = check_adapter(Quiet, toy_loop)
    assert report["declared_types"].ok is False and "model_call" in report["declared_types"].detail

    report = check_adapter(_variant(roles=("proposer", "judge")), toy_loop)
    assert "judge" in report["declared_types"].detail


def test_kit_catches_numbers_that_do_not_match():
    def wrong_means(out):
        return {"means": [s + 0.25 for _t, s, _a in out]}

    def wrong_counts(out):
        return {"records": {"eval": len(out) + 1}, "verdicts": {"accept": len(out) + 1}}

    assert "evaluation 0" in check_adapter(LoopAdapter, toy_loop, expect=wrong_means)["numbers_match"].detail
    detail = check_adapter(LoopAdapter, toy_loop, expect=wrong_counts)["numbers_match"].detail
    assert "eval records" in detail and "accept decisions" in detail
    bad_key = check_adapter(LoopAdapter, toy_loop, expect=lambda out: {"scores": []})["numbers_match"]
    assert bad_key.ok is False and "unknown keys" in bad_key.detail


def test_kit_catches_errors_and_unrepeatable_loops():
    def on_round(self, text, parent, results, accepted):
        raise RuntimeError("always fails")

    report = check_adapter(_variant(on_round=on_round), toy_loop)
    assert report["no_errors"].ok is False and report["same_result"].ok is True

    counter = []

    def drifting(adapter=None):
        counter.append(1)
        return len(counter)

    report = check_adapter(LoopAdapter, drifting)
    assert report["loop_repeatable"].ok is False and report["same_result"].ok is None and not report.ok

    report = check_adapter(type("Bad", (Adapter,), {"name": "bad"}), toy_loop)
    assert report["declaration"].ok is False and report["loop_repeatable"].ok is None


def test_kit_catches_an_exception_that_reaches_the_loop():
    class Leaky(LoopAdapter):
        def flush_now(self):                 # not a hook: its errors are not held back
            self.rec.artifact("x", kind="prompt")

    def loop(adapter=None):
        if adapter is not None:
            adapter.on_start(ITEMS)
            if adapter.rec is not None:
                adapter.flush_now()
        return 1

    report = check_adapter(Leaky, loop)
    assert report["survives_write_failure"].ok is False
    assert "exception reached the loop" in report["survives_write_failure"].detail


def test_kit_catches_added_network_use():
    def on_round(self, text, parent, results, accepted):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("192.0.2.1", 9))      # UDP connect to a documentation address: sends nothing
        finally:
            s.close()
        LoopAdapter.__dict__["on_round"].__wrapped__(self, text, parent, results, accepted)

    report = check_adapter(_variant(on_round=on_round), toy_loop)
    assert report["no_network"].ok is False and "192.0.2.1" in report["no_network"].detail
    assert socket.socket.connect.__name__ == "connect"       # the kit put the originals back

    def local_only(self, text, parent, results, accepted):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("127.0.0.1", 9))
        finally:
            s.close()

    assert check_adapter(_variant(on_round=local_only, observes=("artifact",), roles=()),
                         toy_loop)["no_network"].ok is True


def test_kit_reports_a_loop_or_adapter_that_cannot_run():
    def broken_loop(adapter=None):
        raise ZeroDivisionError("the loop itself is broken")

    report = check_adapter(LoopAdapter, broken_loop)
    assert report["loop_repeatable"].ok is False and "ZeroDivisionError" in report["loop_repeatable"].detail

    report = check_adapter(LoopAdapter, toy_loop, options={"mode": "reuse"})   # refused by the adapter
    assert report["no_errors"].ok is False and "could not start" in report["no_errors"].detail
    assert report["same_result"].ok is True and report["log_valid"].ok is None
    assert "Check('no_errors', False" in repr(report["no_errors"])
    with pytest.raises(KeyError):
        report["no_such_check"]


def test_kit_catches_an_adapter_that_hides_its_failures():
    def on_round(self, text, parent, results, accepted):
        try:
            self.rec.artifact(text, kind="prompt")
        except OSError:
            pass                             # swallowed: the failure is counted nowhere

    report = check_adapter(_variant(on_round=on_round, observes=("artifact",), roles=()), toy_loop)
    assert report["survives_write_failure"].ok is False
    assert "no failure was counted" in report["survives_write_failure"].detail


def test_kit_catches_an_adapter_that_ignores_its_target(tmp_path):
    elsewhere = str(tmp_path / "elsewhere")

    class Elsewhere(LoopAdapter):
        def __init__(self, target, **options):
            super().__init__(os.path.join(elsewhere, str(len(os.listdir(elsewhere)))), **options)

    os.makedirs(elsewhere)
    report = check_adapter(Elsewhere, toy_loop)
    assert report["survives_missing_store"].ok is False
    assert "ordinary file" in report["survives_missing_store"].detail


def test_kit_checks_model_call_roles_and_evaluation_count():
    def on_round(self, text, parent, results, accepted):
        c = self.rec.artifact(text, kind="prompt")
        self.rec.model_call("local", "toy", artifact=c)
        self.rec.model_call("local", "toy", role="judge", artifact=c)

    report = check_adapter(_variant(on_round=on_round, observes=("artifact", "model_call")), toy_loop,
                           expect=lambda out: {"means": [s for _t, s, _a in out]})
    detail = report["declared_types"].detail
    assert "without a role" in detail and "undeclared roles ['judge']" in detail
    assert "never wrote roles ['proposer']" in detail
    assert "loop says 5, log has 0" in report["numbers_match"].detail


def test_kit_does_not_blame_the_adapter_for_the_loops_own_network_use():
    def loop(adapter=None):
        try:
            socket.getaddrinfo(b"vrsi-kit-test.invalid", 80)   # the loop's own lookup
        except OSError:
            pass
        return toy_loop(adapter)

    assert check_adapter(LoopAdapter, loop)["no_network"].ok is True


# -- separately installed adapters -------------------------------------------------------------
@pytest.fixture
def plugin(tmp_path, monkeypatch):
    """A package that registers adapters, installed as plain metadata on sys.path."""
    site = tmp_path / "site"
    (site / "acme_vrsi").mkdir(parents=True)
    (site / "acme_vrsi" / "__init__.py").write_text(
        "import os\n"
        "from vrsi.sdk import Adapter\n"
        "open(os.environ['ACME_IMPORTED'], 'w').close()\n"
        "class AcmeAdapter(Adapter):\n"
        "    name = 'acme'\n"
        "    observes = ('eval',)\n"
        "NOT_AN_ADAPTER = object()\n")
    info = site / "acme_vrsi-2.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: acme-vrsi\nVersion: 2.0\n")
    (info / "entry_points.txt").write_text(
        "[vrsi.adapters]\nacme = acme_vrsi:AcmeAdapter\nwrong = acme_vrsi:NOT_AN_ADAPTER\n"
        "[console_scripts]\nacme = acme_vrsi:main\n")
    marker = tmp_path / "imported"
    monkeypatch.setenv("ACME_IMPORTED", str(marker))
    monkeypatch.syspath_prepend(str(site))
    importlib.invalidate_caches()
    yield marker
    sys.modules.pop("acme_vrsi", None)


def test_installed_reads_metadata_without_running_code(plugin, capsys):
    mine = [e for e in sdk.installed() if e["package"] == "acme-vrsi"]
    assert mine == [
        {"name": "acme", "target": "acme_vrsi:AcmeAdapter", "package": "acme-vrsi", "package_version": "2.0"},
        {"name": "wrong", "target": "acme_vrsi:NOT_AN_ADAPTER", "package": "acme-vrsi", "package_version": "2.0"}]
    assert main(["adapter", "list"]) == 0
    assert "acme_vrsi:AcmeAdapter" in capsys.readouterr().out
    assert main(["adapter", "list", "--json"]) == 0
    assert {"acme", "wrong"} <= {e["name"] for e in json.loads(capsys.readouterr().out)}
    assert not plugin.exists()               # listing imported nothing


def test_load_imports_the_chosen_adapter(plugin):
    cls = sdk.load("acme")
    assert plugin.exists() and issubclass(cls, Adapter) and cls.declaration()["name"] == "acme"
    with pytest.raises(TypeError, match="not a subclass"):
        sdk.load("wrong")
    with pytest.raises(LookupError, match="no installed adapter"):
        sdk.load("nobody")


def test_load_refuses_a_name_registered_twice(plugin, tmp_path, monkeypatch):
    site = tmp_path / "site2"
    info = site / "other-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: other\nVersion: 1.0\n")
    (info / "entry_points.txt").write_text("[vrsi.adapters]\nacme = other_pkg:X\n")
    monkeypatch.syspath_prepend(str(site))
    importlib.invalidate_caches()
    with pytest.raises(LookupError, match="several packages"):
        sdk.load("acme")


def test_list_without_plugins(capsys, monkeypatch):
    monkeypatch.setattr(sdk, "installed", lambda: [])
    assert main(["adapter", "list"]) == 0
    assert "vrsi.adapters" in capsys.readouterr().out


# -- the scaffold ------------------------------------------------------------------------------
def test_scaffold_writes_a_passing_adapter(tmp_path, capsys):
    out = tmp_path / "new"
    assert main(["adapter", "new", "My-Loop.2", "--dir", str(out), "--via", "files"]) == 0
    assert "my_loop_2_adapter.py" in capsys.readouterr().out
    assert sorted(os.listdir(str(out))) == ["my_loop_2_adapter.py", "test_my_loop_2_adapter.py"]
    assert 'via = "files"' in (out / "my_loop_2_adapter.py").read_text()
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.dirname(os.path.dirname(vrsi.__file__))]
                                                      + sys.path))
    run = subprocess.run([sys.executable, "test_my_loop_2_adapter.py"], cwd=str(out), env=env,
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stderr
    lines = run.stdout.splitlines()
    assert [ln.split()[1] for ln in lines[:len(CHECKS)]] == ["pass"] * len(CHECKS), run.stdout
    assert run.stderr == ""                  # expected failures of the kit stay quiet

    assert main(["adapter", "new", "My-Loop.2", "--dir", str(out)]) != 0   # never overwrites
    assert "already exists" in capsys.readouterr().err


def test_scaffold_names():
    assert module_name("my-loop") == "my_loop" and module_name("GEPA v2") == "gepa_v2"
    for bad in ("", "---", "2fast"):
        with pytest.raises(ValueError):
            module_name(bad)
    with pytest.raises(ValueError, match="via"):
        write_adapter("x", ".", via="magic")
    with pytest.raises(ValueError, match="name"):
        write_adapter("has space", ".")


def test_adapter_command_without_action_prints_help(capsys):
    assert main(["adapter"]) != 0
    assert "new" in capsys.readouterr().out
