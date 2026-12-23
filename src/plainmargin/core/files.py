"""Reading and saving text files without ever damaging them."""

import hashlib
import os
import re
import shutil
import stat
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

BIGGEST = 20 * 1024 * 1024
KEEP_DAYS = 30
_BOM = b"\xef\xbb\xbf"


class Stamp(NamedTuple):
    """Enough about a file to tell whether something else has changed it."""
    modified: int
    size: int
    inode: int


class Loaded(NamedTuple):
    text: str
    stamp: Stamp
    crlf: bool = False
    bom: bool = False
    locked: str = ""  # why the file may only be read


class FileError(Exception):
    """Has a message that can be shown to the user."""


class Changed(FileError):
    """Something else changed or removed the file since it was read."""


def stamp(path: Path) -> Stamp | None:
    try:
        info = os.stat(path)
    except OSError:
        return None
    return Stamp(info.st_mtime_ns, info.st_size, info.st_ino)


def _reason(error: OSError) -> str:
    return error.strerror or str(error)


def load(path: Path) -> Loaded:
    try:
        with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NONBLOCK)) as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise FileError(f"“{path.name}” is not a file")
            if info.st_size > BIGGEST:
                raise FileError(f"“{path.name}” is larger than {BIGGEST // 1024 ** 2} MB")
            data = file.read()
    except OSError as error:
        raise FileError(f"Could not open “{path.name}”: {_reason(error)}") from error
    mark = Stamp(info.st_mtime_ns, info.st_size, info.st_ino)
    bom = data.startswith(_BOM)
    body = data[len(_BOM):] if bom else data
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return Loaded(body.decode("utf-8", "replace").replace("\0", "\ufffd"), mark,
                      locked="This file isn’t UTF-8 text, so it can only be read.")
    if "\0" in text:  # a text buffer would stop at the first one
        return Loaded(text.replace("\0", "\ufffd"), mark,
                      locked="This doesn’t look like a text file, so it can only be read.")
    # Converted only when every line ends the same way. Mixed files are left as
    # they are, because converting them would change lines nobody touched.
    crlf = "\r\n" in text and not re.search(r"(?<!\r)\n|\r(?!\n)", text)
    if crlf:
        text = text.replace("\r\n", "\n")
    locked = "" if os.access(path, os.W_OK) else "You don’t have permission to change this file."
    return Loaded(text, mark, crlf, bom, locked)


def encode(text: str, *, crlf: bool = False, bom: bool = False) -> bytes:
    if crlf:
        text = re.sub(r"\r\n|\r|\n", "\r\n", text)
    return (_BOM if bom else b"") + text.encode("utf-8")


def save(path: Path, data: bytes, expected: Stamp | None) -> Stamp:
    """Replace a file in one step, so it is never left half written.

    `expected` is the stamp from when the file was last read or saved. None
    means there should be no file there yet.
    """
    target = Path(os.path.realpath(path))  # keep a symbolic link as a link
    temporary = None
    try:
        handle, temporary = tempfile.mkstemp(prefix=f".{target.name[:80]}.", suffix=".tmp",
                                             dir=target.parent)
        with open(handle, "wb") as file:
            file.write(data)
            file.flush()
            if expected:
                _copy_attributes(target, file.fileno(), temporary)
            else:
                mask = os.umask(0)
                os.umask(mask)
                os.fchmod(file.fileno(), 0o666 & ~mask)
            os.fsync(file.fileno())
            info = os.fstat(file.fileno())
        if expected is None:
            os.link(temporary, target)  # fails if a file has appeared there
            os.unlink(temporary)
        else:
            if stamp(target) != expected:
                raise Changed(f"“{path.name}” was changed by another program")
            os.replace(temporary, target)
        temporary = None
    except FileExistsError as error:
        raise Changed(f"There is already a file called “{path.name}”") from error
    except OSError as error:
        raise FileError(f"Could not save “{path.name}”: {_reason(error)}") from error
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass
    _sync_folder(target.parent)
    return Stamp(info.st_mtime_ns, info.st_size, info.st_ino)


def _copy_attributes(source: Path, descriptor: int, copy: str):
    try:
        info = os.stat(source)
    except FileNotFoundError:
        return  # save() reports this as a change
    os.fchmod(descriptor, stat.S_IMODE(info.st_mode))
    try:
        if info.st_gid != os.fstat(descriptor).st_gid:
            os.fchown(descriptor, -1, info.st_gid)
        shutil._copyxattr(source, copy)
    except OSError:
        pass  # labels and groups are kept where the system allows it


def _sync_folder(folder: Path):
    try:
        descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def keep_version(folder: Path, path: Path, data: bytes, now: float | None = None) -> Path:
    """Put a copy of a file aside before it is overwritten."""
    now = time.time() if now is None else now
    digest = hashlib.sha256(os.fsencode(os.path.realpath(path))).hexdigest()[:8]
    place = folder / f"{path.stem[:60]} {digest}"
    place.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y-%m-%d %H.%M.%S", time.localtime(now))
    copy, number = place / f"{name}{path.suffix}", 2
    while copy.exists():
        copy, number = place / f"{name} ({number}){path.suffix}", number + 1
    save(copy, data, None)
    return copy


def forget_old_versions(folder: Path, now: float | None = None):
    limit = (time.time() if now is None else now) - KEEP_DAYS * 86400
    for place in folder.iterdir():
        if place.is_symlink() or not place.is_dir():
            continue
        for copy in place.iterdir():
            if copy.is_file() and not copy.is_symlink() and copy.stat().st_mtime < limit:
                copy.unlink()
        if not any(place.iterdir()):
            place.rmdir()


def suggest_name(text: str) -> str:
    """A file name from the first line with words in it."""
    for line in text.splitlines()[:50]:
        words = re.sub(r"[*_`~#>\[\]]|^\s*[-+]\s", "", line)
        words = re.sub(r'[/\\:?"<>|\x00-\x1f]', " ", words)
        words = " ".join(words.split()).strip(". ")
        if re.search(r"\w", words):
            return words[:60].rstrip(". ") + ".md"
    return "Untitled.md"
