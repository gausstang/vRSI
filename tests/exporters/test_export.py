import contextlib
import csv
import glob
import json
import os
import sqlite3

import pytest

from conftest import needs_pyarrow
from vrsi import Store
from vrsi.cli.demo import run_demo
from vrsi.core.schema import RECORD_TYPES
from vrsi.exporters.tabular import columns, export, flatten, sql_ddl


@pytest.fixture(scope="module")
def demo_store(tmp_path_factory):
    p = str(tmp_path_factory.mktemp("demo") / "s")
    run_demo(p, generations=8, seed=3)
    return Store(p)


def test_columns_cover_every_field():
    for t in RECORD_TYPES:
        cols = [c for c, _ in columns(t)]
        assert len(cols) == len(set(cols))
        assert {"id", "seq", "run", "t", "ts"} <= set(cols)


def test_jsonl(demo_store, tmp_path):
    out = str(tmp_path / "j")
    counts = export(demo_store, "jsonl", out)
    files = glob.glob(os.path.join(out, "records-*.jsonl"))
    assert len(files) == 1
    lines = open(files[0], encoding="utf-8").read().splitlines()
    assert len(lines) == sum(counts.values()) == demo_store.snapshot()
    m = json.load(open(os.path.join(out, "_manifest.json")))
    assert m["until"] == demo_store.snapshot()


def test_csv_and_ddl(demo_store, tmp_path):
    out = str(tmp_path / "c")
    counts = export(demo_store, "csv", out)
    with open(glob.glob(os.path.join(out, "eval-*.csv"))[0], encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == counts["eval"]
    assert rows[0]["metric"] == "acc"
    for d in ("mysql", "postgres", "sqlite", "hive"):
        assert os.path.exists(os.path.join(out, "schema.%s.sql" % d))
    # the sqlite DDL must load and accept the CSV rows
    with contextlib.closing(sqlite3.connect(":memory:")) as con:
        con.executescript(sql_ddl("sqlite"))
        cols = list(rows[0])
        con.executemany("INSERT INTO vrsi_eval (%s) VALUES (%s)" % (",".join('"%s"' % c for c in cols),
                        ",".join("?" * len(cols))), [[r[c] or None for c in cols] for r in rows])
        assert con.execute("SELECT COUNT(*) FROM vrsi_eval").fetchone()[0] == len(rows)
    assert "CREATE TABLE IF NOT EXISTS vrsi_eval" in sql_ddl("mysql")


def test_sqlite_incremental_and_idempotent(tmp_path):
    p = str(tmp_path / "s")
    run_demo(p, generations=3, seed=1)
    st = Store(p)
    out = str(tmp_path / "q")
    c1 = export(st, "sqlite", out)
    c2 = export(st, "sqlite", out, incremental=True)
    assert sum(c2.values()) == 0
    with contextlib.closing(sqlite3.connect(os.path.join(out, "vrsi.sqlite"))) as con:
        n = con.execute("SELECT COUNT(*) FROM vrsi_artifact").fetchone()[0]
        assert n == c1["artifact"]
        row = con.execute("SELECT tok_in, provider FROM vrsi_model_call LIMIT 1").fetchone()
        assert row[0] > 0 and row[1] == "local"


def test_flatten_nested():
    rec = {"v": "vrsi/0.1", "t": "model_call", "id": "x", "seq": 1, "provider": "p", "model": "m",
           "tok": {"in": 1, "out": 2}, "params": {"temperature": 0.5}}
    row = flatten(rec)
    assert row["tok_in"] == 1 and row["params_temperature"] == 0.5 and "v" not in row


def test_grafana(demo_store, tmp_path):
    out = str(tmp_path / "g")
    export(demo_store, "grafana", out)
    d = json.load(open(os.path.join(out, "grafana-dashboard.json")))
    assert d["panels"]


@needs_pyarrow
def test_parquet(demo_store, tmp_path):
    import pyarrow.parquet as pq
    out = str(tmp_path / "p")
    counts = export(demo_store, "parquet", out)
    files = glob.glob(os.path.join(out, "eval", "run=*", "date=*", "*.parquet"))
    assert files
    assert sum(pq.read_table(f).num_rows for f in files) == counts["eval"]


def test_encrypted_export_needs_flag(tmp_path):
    from vrsi.security import crypto
    if not crypto.available():
        pytest.skip("cryptography not usable")
    p = str(tmp_path / "e")
    run_demo(p, generations=2, encrypt=True, passphrase="pw")
    st = Store(p, b"pw")
    with pytest.raises(PermissionError):
        export(st, "jsonl", str(tmp_path / "o"))
    counts = export(st, "jsonl", str(tmp_path / "o"), allow_plaintext=True)
    assert counts["artifact"] >= 2
