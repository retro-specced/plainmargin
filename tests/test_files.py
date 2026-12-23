import errno
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from plainmargin.core import files, paths


def write(path, data):
    path.write_bytes(data)
    return files.load(path)


@pytest.mark.parametrize("data", [
    b"", b"plain\n", b"no newline", b"a\r\nb\r\n", b"mixed\r\nends\n", b"old\rmac\r", b"\xef\xbb\xbfbom\r\n",
    "é 😀 \u2028 \u2029 \x0b\x0c end".encode(), b"trailing  \n\n\n", b"\r\n", b"\n\r"])
def test_unchanged_text_is_saved_unchanged(tmp_path, data):
    path = tmp_path / "a.md"
    loaded = write(path, data)
    assert not loaded.locked
    files.save(path, files.encode(loaded.text, crlf=loaded.crlf, bom=loaded.bom), loaded.stamp)
    assert path.read_bytes() == data


def test_new_lines_match_the_file(tmp_path):
    loaded = write(tmp_path / "a.md", b"a\r\nb")
    assert loaded.text == "a\nb"
    assert files.encode(loaded.text + "\nc", crlf=loaded.crlf) == b"a\r\nb\r\nc"


@pytest.mark.parametrize("data", [b"caf\xe9", b"a\0b", b"\xff\xfeh\0i\0"])
def test_other_files_can_only_be_read(tmp_path, data):
    loaded = write(tmp_path / "a.md", data)
    assert loaded.locked and "\0" not in loaded.text


def test_what_cannot_be_opened(tmp_path):
    os.mkfifo(tmp_path / "pipe")
    big = tmp_path / "big.md"
    with open(big, "wb") as file:
        file.truncate(files.BIGGEST + 1)
    for path in (tmp_path / "missing", tmp_path, tmp_path / "pipe", big):
        with pytest.raises(files.FileError):
            files.load(path)


def test_changes_by_others_are_noticed(tmp_path):
    path = tmp_path / "a.md"
    loaded = write(path, b"one")
    path.write_bytes(b"two!")
    with pytest.raises(files.Changed):
        files.save(path, b"mine", loaded.stamp)
    assert path.read_bytes() == b"two!"
    path.unlink()
    with pytest.raises(files.Changed):
        files.save(path, b"mine", loaded.stamp)
    assert os.listdir(tmp_path) == []


def test_new_files_do_not_replace_others(tmp_path):
    path = tmp_path / "a.md"
    path.write_bytes(b"there first")
    with pytest.raises(files.Changed):
        files.save(path, b"mine", None)
    assert path.read_bytes() == b"there first" and os.listdir(tmp_path) == ["a.md"]


def test_saving_twice(tmp_path):
    path = tmp_path / "a.md"
    mark = files.save(path, b"one", None)
    assert mark == files.stamp(path)
    assert files.save(path, b"two", mark) == files.stamp(path)


def test_links_and_permissions_survive(tmp_path):
    real = tmp_path / "real" / "a.md"
    real.parent.mkdir()
    real.write_bytes(b"one")
    real.chmod(0o640)
    link = tmp_path / "link.md"
    link.symlink_to(real)
    files.save(link, b"two", files.load(link).stamp)
    assert link.is_symlink() and real.read_bytes() == b"two" and real.stat().st_mode & 0o777 == 0o640


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores permissions")
def test_without_permission(tmp_path):
    path = tmp_path / "a.md"
    mark = write(path, b"one").stamp
    path.chmod(0o444)
    assert files.load(path).locked
    tmp_path.chmod(0o555)
    try:
        with pytest.raises(files.FileError):
            files.save(path, b"two", mark)
    finally:
        tmp_path.chmod(0o755)
    assert path.read_bytes() == b"one"


def test_full_disk(tmp_path, monkeypatch):
    path = tmp_path / "a.md"
    mark = write(path, b"one").stamp

    def full(_descriptor):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(files.os, "fsync", full)
    with pytest.raises(files.FileError, match="No space left"):
        files.save(path, b"two", mark)
    assert path.read_bytes() == b"one" and os.listdir(tmp_path) == ["a.md"]


def test_being_killed_while_saving(tmp_path):
    path = tmp_path / "a.md"
    old, new = b"a" * 3_000_000, b"b" * 3_000_000
    code = (f"import sys; sys.path.insert(0, {str(Path(files.__file__).parents[2])!r})\n"
            "from pathlib import Path; from plainmargin.core import files\n"
            f"p = Path({str(path)!r}); m = files.stamp(p); print('go', flush=True)\n"
            "while True:\n    m = files.save(p, b'b' * 3_000_000, m); m = files.save(p, b'a' * 3_000_000, m)")
    for delay in (0.001, 0.004, 0.009, 0.015, 0.03, 0.05):
        path.write_bytes(old)
        process = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
        process.stdout.readline()
        time.sleep(delay)
        process.send_signal(signal.SIGKILL)
        process.wait()
        process.stdout.close()
        assert path.read_bytes() in (old, new)


def test_versions(tmp_path):
    folder, path = tmp_path / "versions", tmp_path / "a.md"
    folder.mkdir()
    now = time.time()
    first = files.keep_version(folder, path, b"one", now)
    second = files.keep_version(folder, path, b"two", now)
    assert first != second and first.read_bytes() == b"one"
    os.utime(first, (now - 31 * 86400,) * 2)
    files.forget_old_versions(folder, now)
    assert not first.exists() and second.exists()
    files.forget_old_versions(folder, now + 40 * 86400)
    assert list(folder.iterdir()) == []


def test_private_folders(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert paths.drafts().is_dir() and (tmp_path / "plainmargin").stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("text, name", [
    ("# The Last *Ferry*\n\ntext", "The Last Ferry.md"), ("\n\n---\n- a/b: c?", "a b c.md"),
    ("", "Untitled.md"), ("../../etc", "etc.md"), ("x" * 200, "x" * 60 + ".md")])
def test_suggested_names(text, name):
    assert files.suggest_name(text) == name
