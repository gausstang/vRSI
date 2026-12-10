"""Built-in icons and the user's own image files."""
import base64
import os

import pytest

from vrsi import icons

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def test_builtin_icons_are_plain_drawings():
    assert icons.DEFAULT in icons.names() and len(icons.names()) >= 18
    for name in icons.names():
        uri = icons.builtin(name)
        assert uri.startswith("data:image/svg+xml;base64,")
        text = base64.b64decode(uri.split(",", 1)[1]).decode("ascii")
        assert text.startswith("<svg ") and text.count("<svg") == 1
        # nothing that runs or loads: no script, no handler, no reference to another file
        for needle in ("<script", "href", "url(", " on", "<image", "<foreignObject", "<style", "<use"):
            assert needle not in text, (name, needle)
    with pytest.raises(KeyError):
        icons.builtin("../../etc/passwd")


def test_user_image_is_read_by_content_not_by_name(tmp_path):
    for raw, mime in ((PNG, "image/png"), (JPEG, "image/jpeg")):
        path = tmp_path / "picture.txt"
        path.write_bytes(raw)
        assert icons.image(str(path)) == "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode())


@pytest.mark.parametrize("raw,why", [
    (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "neither PNG nor JPEG"),
    (b"GIF89a" + b"\x00" * 20, "neither PNG nor JPEG"), (b"", "neither PNG nor JPEG"),
    (PNG + b"\x00" * icons.MAX_IMAGE_BYTES, "larger than 256 KiB")],
    # named: pytest puts the test's name in an environment variable, and Windows refuses one over 32,767 characters
    ids=["svg", "gif", "empty", "too large"])
def test_user_image_refusals(tmp_path, raw, why):
    path = tmp_path / "icon.png"
    path.write_bytes(raw)
    with pytest.raises(ValueError, match=why):
        icons.image(str(path))


def test_user_image_must_be_a_file(tmp_path):
    for path in (tmp_path, tmp_path / "absent.png"):
        with pytest.raises(ValueError, match="not a file"):
            icons.image(str(path))
    assert os.listdir(str(tmp_path)) == []
