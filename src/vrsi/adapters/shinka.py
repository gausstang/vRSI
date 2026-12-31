"""Reader for the program database of a ShinkaEvolve run.

ShinkaEvolve keeps every program of a run in ``programs.sqlite`` in the results
directory: table ``programs`` with ``id``, ``code``, ``parent_id``, ``generation``,
``combined_score`` (the number it ranks by; higher is better) and ``correct``
(whether the program passed the task's validation), and table ``metadata_store``
with ``best_program_id``. A program stays in the table whether or not it was
correct.

:func:`read_shinka` returns the shape :func:`vrsi.adapters.programs.record_programs`
writes, with two metrics per program as stored: ``combined_score`` and ``correct``.
Where the table has both, ``archive_inspiration_ids`` and ``top_k_inspiration_ids``
name the programs that were put into the prompt next to the parent when the
program was made; they are returned as ``shown``.

A program whose evaluation failed is stored with ``combined_score`` 0.0 and
``correct`` false. Where its metadata marks it (``evaluation_failed``, written by
recent versions), these stand for "no result", and the program is returned with
``failed`` instead of numbers. Proposals that produced no program at all
(ShinkaEvolve's ``attempt_log``) have no candidate to record and are not read.

A copy that ShinkaEvolve makes of the first program for another island is marked
in its metadata; it is the same code and was not evaluated again, so it adds no
measurement.

Not read: public and private metrics (free maps the task defines), text feedback,
diffs, embeddings, islands and the archive, model names, costs and times.

The database is opened read-only. Nothing here imports or runs ShinkaEvolve. Run
against ShinkaEvolve 0.0.8 (PyPI ``shinka-evolve``).
"""

from __future__ import annotations

import json
import math
import sqlite3
from typing import Any, Dict, List
from urllib.parse import quote

__all__ = ["read_shinka", "ADAPTER_NAME", "FRAMEWORK", "METRICS"]

#: Name this importer declares in the ``adapter`` record.
ADAPTER_NAME = "shinkaevolve-db"
FRAMEWORK = "shinkaevolve"
METRICS = [{"name": "combined_score", "lower_is_better": False, "score_type": "continuous"},
           {"name": "correct", "lower_is_better": False, "score_type": "binary"}]
_COLUMNS = ("id", "code", "parent_id", "generation", "timestamp", "combined_score", "correct", "metadata")
#: Columns that list the programs shown to the model next to the parent (inspirations); read where present.
_SHOWN = ("archive_inspiration_ids", "top_k_inspiration_ids")


def _meta(metadata: Any) -> Dict[str, Any]:
    try:
        parsed = json.loads(metadata) if isinstance(metadata, str) else None
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _is_copy(metadata: Any) -> bool:
    return _meta(metadata).get("_is_island_copy") is True


def _ids(*cells: Any) -> List[str]:
    """The program ids in JSON list cells, in order, each once; a cell out of shape gives none."""
    out: List[str] = []
    for cell in cells:
        try:
            parsed = json.loads(cell) if isinstance(cell, str) else None
        except ValueError:
            parsed = None
        for v in parsed if isinstance(parsed, list) else ():
            if isinstance(v, str) and v and v not in out:
                out.append(v)
    return out


def read_shinka(path: str) -> Dict[str, Any]:
    """Read ``programs.sqlite``. Nothing is written, in the store or in the database.

    Besides the shape for :func:`~vrsi.adapters.programs.record_programs` the result
    holds ``skipped`` (rows that are not a usable program) and ``copies`` (island
    copies, which add no measurement).
    """
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % quote(path), uri=True)
    except sqlite3.Error as e:
        raise ValueError("%s cannot be opened: %s" % (path, e)) from None
    try:
        columns = [r[1] for r in conn.execute("PRAGMA table_info(programs)")]
        missing = [c for c in _COLUMNS if c not in columns]
        if missing:
            raise ValueError("%s has no programs table with the columns %s" % (path, ", ".join(missing)))
        if all(c in columns for c in _SHOWN):
            rows = conn.execute("SELECT id, code, parent_id, generation, timestamp, combined_score, correct, metadata, "
                                "archive_inspiration_ids, top_k_inspiration_ids "
                                "FROM programs ORDER BY generation, timestamp, id").fetchall()
        else:
            rows = conn.execute("SELECT id, code, parent_id, generation, timestamp, combined_score, correct, metadata "
                                "FROM programs ORDER BY generation, timestamp, id").fetchall()
        best = conn.execute("SELECT value FROM metadata_store WHERE key = 'best_program_id'").fetchone()
    except sqlite3.Error as e:
        raise ValueError("%s is not a ShinkaEvolve program database: %s" % (path, e)) from None
    finally:
        conn.close()
    programs: List[Dict[str, Any]] = []
    skipped = copies = 0
    for row in rows:
        id_, code, parent, generation, _timestamp, score, correct, metadata = row[:8]
        if not isinstance(id_, str) or not isinstance(code, str) or not isinstance(generation, int):
            skipped += 1
            continue
        values: Dict[str, Any] = {}
        failed = None
        if _is_copy(metadata):
            copies += 1
        elif _meta(metadata).get("evaluation_failed") is True:
            failed = {"outcome": "error"}  # the row's 0.0 and false stand for "no result", not for a result
        else:
            if isinstance(score, (int, float)) and math.isfinite(score):
                values["combined_score"] = float(score)
            values["correct"] = bool(correct)
        programs.append({"id": id_, "code": code, "parent": parent if isinstance(parent, str) and parent else None,
                         "gen": generation if generation >= 0 else None, "values": values, "failed": failed,
                         "shown": _ids(*row[8:])})
    if not programs:
        raise ValueError("%s holds no usable program" % path)
    return {"framework": FRAMEWORK, "adapter": ADAPTER_NAME, "programs": programs, "metrics": METRICS,
            "main": "combined_score", "best": best[0] if best and isinstance(best[0], str) else None,
            "skipped": skipped, "copies": copies}
