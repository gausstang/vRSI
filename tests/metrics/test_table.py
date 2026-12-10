"""The metrics table read back strictly: this is all a centre node accepts."""
import pytest

from vrsi.metrics import COLUMNS, METRICS, TableError, from_csv, to_csv
from vrsi.templates import format as template_format

STORE = "01a25545-8bc1-751a-970b-ed3106b7af55"


def _rows():
    base = {"store": STORE, "snapshot": 7, "run": "", "template": "", "stage": "", "field": ""}
    return [dict(base, metric="verified", value=1, of=None),
            dict(base, run="r", template="generic", stage="evaluate", metric="mean", field="mean", value=0.5, of=3),
            dict(base, run="r", template="generic", stage="propose", metric="latest", field="ms", value=None, of=0)]


def test_round_trip():
    text = to_csv(_rows())
    assert text.splitlines()[0] == ",".join(COLUMNS)
    assert from_csv(text) == _rows()
    assert from_csv("﻿" + text) == _rows()  # a file saved by the export


def test_metric_list_is_the_templates_plus_verified():
    assert METRICS == ("verified",) + tuple(template_format.METRICS)


@pytest.mark.parametrize("change", [
    lambda t: t.replace("store,", "id,", 1),
    lambda t: t.replace(STORE, "../../etc/passwd"),
    lambda t: t.replace(",mean,mean,", ",median,mean,"),
    lambda t: t.replace(",0.5,", ",nan,"),
    lambda t: t.replace(",0.5,", ",1e999,"),
    lambda t: t.replace(",0.5,3", ",0.5,-3"),
    lambda t: t.replace(",0.5,3", ",0.5,3.5"),
    lambda t: t.replace(",evaluate,", ",eva\x00luate,"),
    lambda t: t.replace(",evaluate,", ",%s," % ("e" * 129)),
    lambda t: t.replace(",evaluate,", ",evaluate,extra,"),
    lambda t: t.replace(STORE + ",7,r,generic,evaluate", STORE + ",8,r,generic,evaluate"),
    lambda t: t.replace(",evaluate,", ",%s," % ("e" * 200000)),  # beyond the csv module's cell limit
    lambda t: t.splitlines()[0] + "\n",
    lambda t: "",
])
def test_refused(change):
    with pytest.raises(TableError):
        from_csv(change(to_csv(_rows())))


def test_too_many_rows(monkeypatch):
    import vrsi.metrics as table
    monkeypatch.setattr(table, "MAX_ROWS", 2)
    with pytest.raises(TableError, match="more than"):
        from_csv(to_csv(_rows()))
