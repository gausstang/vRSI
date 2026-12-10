"""Dashboard accounts: scrypt hashes, default admin/admin, change, lock after wrong passwords."""
import json
import os
import stat

import pytest

from vrsi.security import accounts
from vrsi.security.accounts import Accounts


def test_new_file_starts_with_admin_admin_and_stores_no_password(tmp_path):
    path = str(tmp_path / "users.json")
    acc = Accounts(path)
    assert acc.check("admin", "admin") and acc.default_in_use()
    assert not acc.check("admin", "Admin") and not acc.check("root", "admin") and not acc.check("admin", "")
    with open(path, encoding="utf-8") as fh:
        raw = fh.read()
    entry = json.loads(raw)["users"]["admin"]
    assert set(entry) == {"n", "r", "p", "salt", "hash"} and entry["n"] >= 1 << 15
    assert len(entry["salt"]) == 32 and len(entry["hash"]) == 64 and "admin" not in raw.replace('"admin":', "")
    if os.name != "nt":
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    other = Accounts(str(tmp_path / "other.json"))
    with open(other.path, encoding="utf-8") as fh:
        assert json.load(fh)["users"]["admin"]["hash"] != entry["hash"]  # salted: same password, other hash


def test_change_name_and_password(tmp_path):
    path = str(tmp_path / "users.json")
    acc = Accounts(path)
    acc.change("admin", "admin", "operator", "a much better one")
    assert acc.check("operator", "a much better one") and not acc.check("admin", "admin")
    assert not acc.default_in_use()
    again = Accounts(path)  # an existing file is kept as it is
    assert again.check("operator", "a much better one") and not again.default_in_use()
    with open(path + ".new", "w") as fh:  # what an interrupted write leaves behind
        fh.write("half")
    acc.change("operator", "a much better one", "operator", "another good one")  # password only
    assert not os.path.exists(path + ".new")
    assert acc.check("operator", "another good one") and not acc.check("operator", "a much better one")


@pytest.mark.parametrize("new_user,new_password,error", [
    ("admin", "short", ValueError), ("two words", "long enough", ValueError), ("", "long enough", ValueError),
    ("-dash", "long enough", ValueError), ("admin", "x" * 1025, ValueError)])
def test_unacceptable_changes_change_nothing(tmp_path, new_user, new_password, error):
    acc = Accounts(str(tmp_path / "users.json"))
    with pytest.raises(error):
        acc.change("admin", "admin", new_user, new_password)
    assert acc.check("admin", "admin")


def test_change_needs_the_current_password(tmp_path):
    acc = Accounts(str(tmp_path / "users.json"))
    with pytest.raises(PermissionError):
        acc.change("admin", "wrong", "admin", "long enough")
    with pytest.raises(PermissionError):
        acc.change("nobody", "admin", "nobody", "long enough")
    assert acc.check("admin", "admin")


def test_name_is_refused_for_a_while_after_wrong_passwords(tmp_path, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(accounts.time, "monotonic", lambda: clock[0])
    acc = Accounts(str(tmp_path / "users.json"))
    for _ in range(accounts.MAX_FAILURES - 1):
        assert not acc.check("admin", "guess")
    assert acc.check("admin", "admin")  # a right password in between starts the count again
    for _ in range(accounts.MAX_FAILURES):
        assert not acc.check("admin", "guess")
    assert not acc.check("admin", "admin")  # refused, right or wrong
    clock[0] += accounts.LOCK_SECONDS + 1
    assert acc.check("admin", "admin")


def test_guessed_names_do_not_fill_the_memory(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "_hash", lambda password, salt, cost: b"\x01" * 32)  # no scrypt cost here
    acc = Accounts(str(tmp_path / "users.json"))
    for i in range(1500):
        acc.check("name%d" % i, "x")
    assert len(acc._failures) <= 1001


def test_tries_at_the_same_moment_do_not_pass_the_limit(tmp_path, monkeypatch):
    import threading
    import time
    acc = Accounts(str(tmp_path / "users.json"))
    hashed, running, most = [], [], []
    gate = threading.Lock()

    def slow_hash(password, salt, cost):  # stands for scrypt: slow enough for the tries to overlap
        with gate:
            hashed.append(password)
            running.append(1)
            most.append(len(running))
        time.sleep(0.05)
        with gate:
            running.pop()
        return b"\x01" * 32

    monkeypatch.setattr(accounts, "_hash", slow_hash)
    answers = []

    def guess():
        try:
            answers.append(acc.check("admin", "wrong", "198.51.100.9"))
        except accounts.Busy:
            answers.append("busy")

    threads = [threading.Thread(target=guess) for _ in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(hashed) <= accounts.MAX_FAILURES  # before: all 40 were hashed
    assert max(most) <= accounts.MAX_HASHING  # memory: at most this many scrypt runs at once
    assert True not in answers and len(answers) == 40


def test_a_strangers_wrong_passwords_do_not_lock_the_owner_out(tmp_path):
    acc = Accounts(str(tmp_path / "users.json"))
    for _ in range(accounts.MAX_FAILURES):
        assert not acc.check("admin", "wrong", "198.51.100.9")
    assert not acc.check("admin", "admin", "198.51.100.9")  # that address is refused for a while
    assert acc.check("admin", "admin", "192.0.2.1")  # the owner, from another address, is not


def test_old_wrong_passwords_are_forgotten(tmp_path, monkeypatch):
    acc = Accounts(str(tmp_path / "users.json"))
    now = [1000.0]
    monkeypatch.setattr(accounts.time, "monotonic", lambda: now[0])
    for _ in range(accounts.MAX_FAILURES - 1):
        acc.check("admin", "wrong")
    now[0] += accounts.LOCK_SECONDS + 1
    assert not acc.check("admin", "wrong")  # the first of a new count, not the fifth
    assert acc.check("admin", "admin")
    for _ in range(accounts.MAX_FAILURES):
        acc.check("admin", "wrong")
    assert not acc.check("admin", "admin")
    now[0] += accounts.LOCK_SECONDS + 1
    assert acc.check("admin", "admin") and not acc._locked_until and not acc._failures


@pytest.mark.parametrize("content", ["", "{", '{"users": []}', '{"users": {"admin": {"salt": "zz"}}}',
                                     '{"users": {"a": {"salt": "00", "hash": "00", "n": 1073741824, "r": 8, "p": 1}}}'])
def test_damaged_file_is_named_not_followed(tmp_path, content):
    path = str(tmp_path / "users.json")
    with open(path, "w") as fh:
        fh.write(content)
    with pytest.raises(accounts.AccountsError, match="users.json"):
        Accounts(path)
    good = Accounts(str(tmp_path / "good.json"))
    with open(good.path, "w") as fh:
        fh.write(content)  # damaged while the server runs
    with pytest.raises(accounts.AccountsError):
        good.check("admin", "admin")
