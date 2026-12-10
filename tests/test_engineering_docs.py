"""docs/engineering.md: the checks it names exist, and the seven languages state the same requirements.
docs/spec-card.md: both languages have the same shape and name the version of the code."""
import os
import re

import pytest

import vrsi

ROOT = os.path.join(os.path.dirname(__file__), "..")
LANG_DIRS = ["", "zh-CN", "ja", "ko", "es", "de", "fr"]


def _requirements(lang_dir):
    """Requirement id -> the paths in its "checked by" cell, from section 2 of the handbook."""
    with open(os.path.join(ROOT, "docs", lang_dir, "engineering.md"), encoding="utf-8") as f:
        rows = re.findall(r"^\| (R\d+) \|.*\| ([^|]+) \|$", f.read(), re.M)
    return {rid: re.findall(r"`([\w./-]+\.\w+)`", cell) for rid, cell in rows}


def test_every_requirement_names_checks_that_exist():
    reqs = _requirements("")
    assert list(reqs) == ["R%d" % i for i in range(1, len(reqs) + 1)] and len(reqs) >= 13
    for rid, paths in reqs.items():
        assert paths, rid
        for path in paths:
            assert os.path.exists(os.path.join(ROOT, path)), "%s names %s, which does not exist" % (rid, path)


@pytest.mark.parametrize("lang_dir", LANG_DIRS[1:])
def test_translations_state_the_same_requirements_and_checks(lang_dir):
    assert _requirements(lang_dir) == _requirements("")


@pytest.mark.parametrize("doc", ["engineering.md", "verify-package.md"])
def test_both_guides_exist_in_seven_languages_with_the_same_sections(doc):
    counts = set()
    for lang_dir in LANG_DIRS:
        with open(os.path.join(ROOT, "docs", lang_dir, doc), encoding="utf-8") as f:
            counts.add(len(re.findall(r"^## ", f.read(), re.M)))
    assert len(counts) == 1


def test_product_card_has_the_same_shape_in_both_languages_and_names_this_version():
    shapes = set()
    for lang_dir in ("", "zh-CN"):
        with open(os.path.join(ROOT, "docs", lang_dir, "spec-card.md"), encoding="utf-8") as f:
            text = f.read()
        assert "**vRSI %s**" % vrsi.__version__ in text, lang_dir  # a new version needs a new card
        shapes.add((len(re.findall(r"^## ", text, re.M)), len(re.findall(r"^\|", text, re.M)),
                    tuple(sorted(re.findall(r"\d+(?:[.,]\d+)*", text)))))  # same sections, table rows and numbers
    assert len(shapes) == 1
