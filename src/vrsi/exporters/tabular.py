"""Exports for customer systems: JSONL, CSV + SQL DDL, SQLite, Parquet, Grafana.

vRSI only writes files to a local directory. Moving them to MySQL, Hadoop,
Spark, Kafka or anywhere else is done by the customer's own tooling; vRSI has
no network code. Keys and the payload store are never exported.

Every export is incremental and idempotent: ``since``/``until`` are sequence
numbers, rows carry the globally unique UUIDv7 ``id`` for de-duplication, and
``_manifest.json`` records the snapshot that was exported.
"""

from __future__ import annotations

import csv
import json
import os
import sqlite3
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

from ..core.canonical import canonicalize
from ..core.schema import FORMAT_VERSION, RECORD_TYPES, AnyJSON, Arr, Bool, Int, Num, Obj, StrMap, T

__all__ = ["columns", "flatten", "export", "EXPORT_FORMATS", "sql_ddl"]

EXPORT_FORMATS = ("jsonl", "csv", "sqlite", "parquet", "grafana")
ENV_COLS = ["id", "seq", "run", "t", "ts", "tns", "pd", "src", "prev", "x"]


def _kind(typ: T) -> str:
    if isinstance(typ, Bool):
        return "bool"
    if isinstance(typ, Int):
        return "int"
    if isinstance(typ, Num):
        return "float"
    if isinstance(typ, (Arr, StrMap, AnyJSON, Obj)):
        return "json"
    return "str"


def columns(t: str) -> List[Tuple[str, str]]:
    """Flat ``(column, kind)`` list for record type *t*; kind in str/int/float/bool/json."""
    cols: List[Tuple[str, str]] = []
    for c in ENV_COLS:
        if c == "x":
            cols.append(("x", "json"))
        elif c == "seq":
            cols.append(("seq", "int"))
        else:
            cols.append((c, "str"))
    for name, (typ, _) in RECORD_TYPES[t].items():
        if isinstance(typ, Obj):
            for sub, (st, _) in typ.fields.items():
                cols.append(("%s_%s" % (name, sub), _kind(st)))
        else:
            cols.append((name, _kind(typ)))
    return cols


def flatten(rec: Dict[str, Any]) -> Dict[str, Any]:
    t = rec["t"]
    row: Dict[str, Any] = {}
    for c, kind in columns(t):
        row[c] = None
    for k, v in rec.items():
        if k == "v":
            continue
        spec = RECORD_TYPES[t].get(k)
        if spec is not None and isinstance(spec[0], Obj) and isinstance(v, dict):
            for sk, sv in v.items():
                row["%s_%s" % (k, sk)] = canonicalize(sv) if isinstance(sv, (dict, list)) else sv
        elif isinstance(v, (dict, list)):
            row[k] = canonicalize(v)
        else:
            row[k] = v
    return row


_SQL_TYPES = {
    "mysql": {"str": "TEXT", "int": "BIGINT", "float": "DOUBLE", "bool": "BOOLEAN", "json": "JSON"},
    "postgres": {"str": "TEXT", "int": "BIGINT", "float": "DOUBLE PRECISION", "bool": "BOOLEAN",
                 "json": "JSONB"},
    "sqlite": {"str": "TEXT", "int": "INTEGER", "float": "REAL", "bool": "INTEGER", "json": "TEXT"},
    "hive": {"str": "STRING", "int": "BIGINT", "float": "DOUBLE", "bool": "BOOLEAN", "json": "STRING"},
}


def sql_ddl(dialect: str, prefix: str = "vrsi_") -> str:
    """CREATE TABLE statements, one table per record type, keyed by ``id``."""
    if dialect not in _SQL_TYPES:
        raise ValueError("dialect must be one of %s" % sorted(_SQL_TYPES))
    types = _SQL_TYPES[dialect]
    out = ["-- vRSI %s tables (%s). Generated; do not edit." % (FORMAT_VERSION, dialect)]
    for t in RECORD_TYPES:
        cols = []
        for c, kind in columns(t):
            if dialect == "mysql" and c == "id":
                typ = "CHAR(36)"
            elif dialect == "mysql" and c in ("run", "t", "pd", "src"):
                typ = "VARCHAR(128)"
            else:
                typ = types[kind]
            q = "`%s`" % c if dialect in ("mysql", "hive") else '"%s"' % c
            cols.append("  %s %s%s" % (q, typ, " NOT NULL" if c in ("id", "seq") and dialect != "hive" else ""))
        name = prefix + t
        if dialect == "hive":
            out.append("CREATE EXTERNAL TABLE IF NOT EXISTS %s (\n%s\n) PARTITIONED BY (`date` STRING)\n"
                       "STORED AS PARQUET;" % (name, ",\n".join(c for c in cols if "`run`" not in c) +
                                                ",\n  `run_` STRING"))
            continue
        pk = ",\n  PRIMARY KEY (%s)" % ("`id`" if dialect == "mysql" else '"id"')
        out.append("CREATE TABLE IF NOT EXISTS %s (\n%s%s\n);" % (name, ",\n".join(cols), pk))
    return "\n\n".join(out) + "\n"


def _iter(store: Any, since: int, until: Optional[int], run: Optional[str],
          types: Optional[Iterable[str]]) -> Iterator[Dict[str, Any]]:
    tt = tuple(types) if types else None
    for rec in store.records(since=since, until=until, run=run, types=tt):
        yield rec


def _manifest(out_dir: str, store: Any, fmt: str, since: int, until: int, counts: Dict[str, int]) -> None:
    m = {"format": FORMAT_VERSION, "export": fmt, "store": store.store_id, "since": since,
         "until": until, "counts": counts,
         "note": "Pseudonymised data is still personal data (EDPB 01/2025). Keys and payloads are "
                 "not exported. Re-import is idempotent by the id column."}
    with open(os.path.join(out_dir, "_manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(m, fh, indent=2, sort_keys=True)
        fh.write("\n")


def last_until(out_dir: str) -> int:
    p = os.path.join(out_dir, "_manifest.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return int(json.load(fh).get("until", 0))
    return 0


def export(store: Any, fmt: str, out_dir: str, *, since: int = 0, until: Optional[int] = None,
           run: Optional[str] = None, types: Optional[Iterable[str]] = None,
           incremental: bool = False, allow_plaintext: bool = False) -> Dict[str, int]:
    if fmt not in EXPORT_FORMATS:
        raise ValueError("format must be one of %s" % (EXPORT_FORMATS,))
    if store.encrypted and fmt != "grafana" and not allow_plaintext:
        raise PermissionError("this store is encrypted; exporting writes decrypted data. "
                              "Re-run with --allow-plaintext if that is intended.")
    os.makedirs(out_dir, exist_ok=True)
    if incremental:
        since = max(since, last_until(out_dir))
    snap = store.snapshot() if until is None else until
    if fmt == "grafana":
        return _grafana(out_dir)
    counts: Dict[str, int] = {}
    if fmt == "jsonl":
        name = "records-%012d-%012d.jsonl" % (since, snap)
        with open(os.path.join(out_dir, name), "w", encoding="utf-8", newline="\n") as fh:
            for rec in _iter(store, since, snap, run, types):
                fh.write(canonicalize(rec) + "\n")
                counts[rec["t"]] = counts.get(rec["t"], 0) + 1
    elif fmt == "csv":
        writers: Dict[str, Any] = {}
        files: List[Any] = []
        try:
            for rec in _iter(store, since, snap, run, types):
                t = rec["t"]
                if t not in writers:
                    path = os.path.join(out_dir, "%s-%012d-%012d.csv" % (t, since, snap))
                    fh = open(path, "w", encoding="utf-8", newline="")
                    files.append(fh)
                    w = csv.DictWriter(fh, fieldnames=[c for c, _ in columns(t)],
                                       lineterminator="\n")
                    w.writeheader()
                    writers[t] = w
                row = flatten(rec)
                for k, v in row.items():
                    if isinstance(v, bool):
                        row[k] = 1 if v else 0
                writers[t].writerow(row)
                counts[t] = counts.get(t, 0) + 1
        finally:
            for fh in files:
                fh.close()
        for d in ("mysql", "postgres", "sqlite", "hive"):
            with open(os.path.join(out_dir, "schema.%s.sql" % d), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(sql_ddl(d))
    elif fmt == "sqlite":
        counts = build_sqlite(store, os.path.join(out_dir, "vrsi.sqlite"), since=since, until=snap,
                              run=run)
    elif fmt == "parquet":
        counts = _parquet(store, out_dir, since, snap, run, types)
    _manifest(out_dir, store, fmt, since, snap, counts)
    return counts


def build_sqlite(store: Any, path: str, *, since: int = 0, until: Optional[int] = None,
                 run: Optional[str] = None) -> Dict[str, int]:
    """Create or incrementally update a SQLite database with one table per type."""
    con = sqlite3.connect(path)
    try:
        con.executescript(sql_ddl("sqlite"))
        con.execute("CREATE TABLE IF NOT EXISTS vrsi_meta (k TEXT PRIMARY KEY, v TEXT)")
        row = con.execute("SELECT v FROM vrsi_meta WHERE k='until'").fetchone()
        if row and since == 0:
            since = int(row[0])
        snap = store.snapshot() if until is None else until
        counts: Dict[str, int] = {}
        for rec in store.records(since=since, until=snap, run=run):
            t = rec["t"]
            r = flatten(rec)
            cols = list(r)
            # table and column names come from the fixed schema, values are bound parameters
            con.execute("INSERT OR IGNORE INTO vrsi_%s (%s) VALUES (%s)"  # noqa: S608
                        % (t, ",".join('"%s"' % c for c in cols), ",".join("?" * len(cols))),
                        [int(v) if isinstance(v, bool) else v for v in r.values()])
            counts[t] = counts.get(t, 0) + 1
        con.execute("INSERT OR REPLACE INTO vrsi_meta VALUES ('until', ?)", (str(snap),))
        con.execute("INSERT OR REPLACE INTO vrsi_meta VALUES ('store', ?)", (store.store_id,))
        con.commit()
        return counts
    finally:
        con.close()


def _parquet(store: Any, out_dir: str, since: int, until: int, run: Optional[str],
             types: Optional[Iterable[str]]) -> Dict[str, int]:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        raise RuntimeError('Parquet export needs: pip install "vrsi[parquet]"') from None
    buckets: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
    for rec in _iter(store, since, until, run, types):
        key = (rec["t"], rec.get("run") or "_store", rec["ts"][:10])
        buckets.setdefault(key, []).append(flatten(rec))
    pa_types = {"str": pa.string(), "int": pa.int64(), "float": pa.float64(),
                "bool": pa.bool_(), "json": pa.string()}
    counts: Dict[str, int] = {}
    for (t, r, date), rows in sorted(buckets.items()):
        schema = pa.schema([(c, pa_types[k]) for c, k in columns(t)])
        table = pa.Table.from_pylist(rows, schema=schema)
        d = os.path.join(out_dir, t, "run=%s" % _safe(r), "date=%s" % date)
        os.makedirs(d, exist_ok=True)
        pq.write_table(table, os.path.join(d, "part-%012d-%012d.parquet" % (since, until)))
        counts[t] = counts.get(t, 0) + len(rows)
    return counts


def _safe(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in s)


def _grafana(out_dir: str) -> Dict[str, int]:
    """Dashboard JSON for Grafana's SQLite data source, reading ``vrsi.sqlite``.

    vRSI does not run, configure or contact Grafana. Import the JSON yourself.
    """
    def panel(pid: int, title: str, sql: str, kind: str, x: int, y: int, w: int = 12) -> Dict[str, Any]:
        return {"id": pid, "title": title, "type": kind,
                "gridPos": {"h": 8, "w": w, "x": x, "y": y},
                "datasource": {"type": "frser-sqlite-datasource", "uid": "${DS}"},
                "targets": [{"refId": "A", "rawQueryText": sql, "queryText": sql,
                             "rawQuery": True, "format": "table"}]}
    dash = {
        "title": "vRSI", "uid": "vrsi-overview", "schemaVersion": 39, "editable": True,
        "templating": {"list": [{"name": "DS", "type": "datasource",
                                 "query": "frser-sqlite-datasource"}]},
        "panels": [
            panel(1, "Mean score by evaluation (dev)",
                  "SELECT tns/1000000 AS time, mean, metric FROM vrsi_eval WHERE split='dev' ORDER BY seq",
                  "timeseries", 0, 0),
            panel(2, "Decisions",
                  "SELECT ts, verdict, artifact, base, p_adj, family_size FROM vrsi_decision ORDER BY seq DESC",
                  "table", 12, 0),
            panel(3, "Token usage",
                  "SELECT tns/1000000 AS time, tok_in, tok_out FROM vrsi_model_call ORDER BY seq",
                  "timeseries", 0, 8),
            panel(4, "Reuse queries", "SELECT query, outcome, COUNT(*) AS n FROM vrsi_read GROUP BY 1,2",
                  "table", 12, 8),
        ],
    }
    with open(os.path.join(out_dir, "grafana-dashboard.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(dash, fh, indent=2)
        fh.write("\n")
    with open(os.path.join(out_dir, "README.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("1. vrsi export <store> --format sqlite --out <dir>\n"
                 "2. In Grafana, add the SQLite data source (frser-sqlite-datasource) pointing at "
                 "<dir>/vrsi.sqlite\n3. Import grafana-dashboard.json\n"
                 "vRSI never contacts Grafana; review Grafana's own telemetry and network defaults.\n")
    return {"dashboard": 1}
