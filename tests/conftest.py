import importlib.util
import itertools
import os
import sys

import pytest

if not os.environ.get("VRSI_TEST_INSTALLED"):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["VRSI_LANG"] = "en"  # tests read English output whatever the machine's locale is

from vrsi.security import crypto  # noqa: E402


def _has(mod):
    try:
        __import__(mod)
        return True
    except ImportError:
        return False


HAS_CRYPTO = crypto.available()
HAS_PYARROW = _has("pyarrow")
needs_crypto = pytest.mark.skipif(not HAS_CRYPTO, reason="cryptography not installed")
needs_pyarrow = pytest.mark.skipif(not HAS_PYARROW, reason="pyarrow not installed")


class FakeClock:
    """Deterministic nanosecond clock: starts at 2026-01-01T00:00:00Z, +1.5 ms per call."""

    def __init__(self, start=1767225600_000_000_000, step=1_500_000):
        self.t = start
        self.step = step

    def __call__(self):
        self.t += self.step
        return self.t


def fixed_ids():
    from vrsi.core.ids import UUID7Generator
    clock = FakeClock()
    counter = itertools.count()
    return UUID7Generator(clock_ns=clock, randbits=lambda k: next(counter) % (1 << k))


@pytest.fixture
def store_path(tmp_path):
    return str(tmp_path / "store")


@pytest.fixture
def rec(store_path):
    from vrsi import Recorder
    r = Recorder(store_path, run="t1", mode="reuse",
                 reuse=["eval_cache", "parent_select", "contrast", "regression_guard",
                        "holdout_gate", "advise"],
                 holdout_budget=2, metrics=[{"name": "acc"}, {"name": "loss", "lower_is_better": True,
                                                              "score_type": "continuous"}])
    yield r
    try:
        r.close()
    except Exception:
        pass


def login_cookie(srv, user="admin"):
    """Cookie header of a fresh login to the dashboard server *srv*."""
    return "vrsi_session=" + srv.sessions.open(user)


def fetch(srv, url):
    """Open *url* of the dashboard server *srv* as a logged-in user."""
    import urllib.request
    return urllib.request.urlopen(urllib.request.Request(url, headers={"Cookie": login_cookie(srv)}))


TOOLS = os.path.join(os.path.dirname(__file__), "..", "tools")


def load_tool(folder, name):
    """Load a single-file tool from tools/ as a module (tools/ is not a package)."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(TOOLS, folder, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
