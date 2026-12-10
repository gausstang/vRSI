"""The user's template library: versions are never overwritten, built-ins are read-only."""
import os

import pytest

from vrsi.templates import builtin_ids, default_library, listing, load, read_file, save, versions, write_file


def test_save_makes_versions_and_never_overwrites(tmp_path):
    lib = str(tmp_path / "lib")
    mine = load("generic").with_id("mine")
    p1 = save(mine, lib)
    assert os.path.basename(p1) == "0001-%s.csv" % mine.hash[:12]
    assert save(mine, lib) == p1 and len(versions("mine", lib)) == 1  # same content: not saved again
    text = mine.text().replace("Generic loop", "My loop")
    changed = read_file(_write(tmp_path / "edit.csv", text))
    p2 = save(changed, lib)
    assert os.path.basename(p2).startswith("0002-") and os.path.exists(p1)
    assert load("mine", lib).hash == changed.hash  # the highest number is the current one
    assert read_file(p1).hash == mine.hash
    assert [v["number"] for v in versions("mine", lib)] == ["0001", "0002"]
    assert {"id": "mine", "origin": "user", "versions": "2"} in listing(lib)
    assert listing(lib)[0]["origin"] == "builtin"


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_builtin_ids_are_reserved_and_unknown_ids_fail(tmp_path):
    lib = str(tmp_path / "lib")
    with pytest.raises(ValueError, match="built-in"):
        save(load("generic"), lib)
    assert not os.path.exists(lib)
    with pytest.raises(LookupError, match="vrsi template list"):
        load("nope", lib)
    assert versions("nope", lib) == [] and [r["origin"] for r in listing(lib)] == ["builtin"] * len(builtin_ids())


def test_exported_file_has_a_byte_order_mark_and_reads_back(tmp_path):
    t = load("claude-code")
    path = str(tmp_path / "out.csv")
    write_file(t, path)
    with open(path, "rb") as fh:
        assert fh.read(3) == b"\xef\xbb\xbf"
    assert read_file(path).hash == t.hash
    with pytest.raises(FileExistsError):
        write_file(t, path)


def test_other_files_in_the_library_are_ignored(tmp_path):
    lib = tmp_path / "lib"
    (lib / "mine").mkdir(parents=True)
    (lib / "mine" / "notes.txt").write_text("x")
    (lib / "mine" / "1-abc.csv").write_text("x")
    (lib / "README").write_text("x")
    assert versions("mine", str(lib)) == [] and len(listing(str(lib))) == len(builtin_ids())


def test_default_library_location(monkeypatch, tmp_path):
    monkeypatch.setenv("VRSI_TEMPLATES", str(tmp_path / "t"))
    assert default_library() == str(tmp_path / "t")
    monkeypatch.delenv("VRSI_TEMPLATES")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    assert default_library() == os.path.join(str(tmp_path / "cfg"), "vrsi", "templates")
