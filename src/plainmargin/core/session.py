"""The open document: loading, autosave and changes made by other programs."""

import threading
import time
from pathlib import Path

from gi.repository import Gio, GLib, GObject

from . import files, paths

PAUSE = 800  # milliseconds after the last key before saving
LONGEST = 10  # seconds of steady typing before saving anyway
RETRY = 5  # seconds before trying a failed save again


class Session(GObject.Object):
    __gsignals__ = {
        "opened": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "status": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "conflict": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "message": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.path: Path = Path()
        self.is_draft = True
        self.locked = ""
        self.problem = ""
        self.conflict = False
        self._stamp: files.Stamp | None = None
        self._format = {"crlf": False, "bom": False}
        self._version_kept = True
        self._edits = self._saved_edits = 0
        self._last_save = 0.0
        self._timer = self._check_timer = 0
        self._job: dict | None = None
        self._loading = False
        self._monitor = None
        page.connect("edited", self._on_edited)

    @property
    def dirty(self) -> bool:
        return self._edits != self._saved_edits

    @property
    def name(self) -> str:
        return "Untitled" if self.is_draft else self.path.stem

    # Opening

    def new(self):
        name = time.strftime("%Y-%m-%d %H.%M.%S")
        path, number = paths.drafts() / f"{name}.md", 2
        while path.exists():
            path, number = paths.drafts() / f"{name} ({number}).md", number + 1
        self._show(path, files.Loaded("", None), draft=True)

    def open(self, path: Path):
        """Raises FileError, leaving the current document as it was."""
        path = Path(path).absolute()
        self._show(path, files.load(path), draft=path.parent == paths.drafts())

    def _show(self, path: Path, loaded: files.Loaded, *, draft: bool):
        self.path, self.is_draft, self.locked = path, draft, loaded.locked
        self._stamp = loaded.stamp
        self._format = {"crlf": loaded.crlf, "bom": loaded.bom}
        self._version_kept = draft
        self.problem, self.conflict = "", False
        self._loading = True
        self.page.open_text(loaded.text)
        self._loading = False
        self.page.set_editable(not loaded.locked)
        self._saved_edits = self._edits
        self._watch()
        self.emit("opened")

    def leave(self) -> bool:
        """Save before another document is shown. False if something was not saved."""
        if not self.flush():
            return False
        if self.is_draft and self._stamp and not self.page.text.strip():
            self.path.unlink(missing_ok=True)
            self._stamp = None
        return True

    # Saving

    def _on_edited(self, _page):
        if self._loading:
            return
        if not self.dirty:
            self._last_save = time.monotonic()
        self._edits += 1
        waited = time.monotonic() - self._last_save
        if self._timer and waited < LONGEST:
            GLib.source_remove(self._timer)
            self._timer = 0
        if not self._timer:
            self._timer = GLib.timeout_add(0 if waited >= LONGEST else PAUSE, self._on_timer)

    def _on_timer(self):
        self._timer = 0
        self._start()
        return GLib.SOURCE_REMOVE

    def _prepare(self) -> dict | None:
        if not self.dirty or self.locked or self.conflict:
            return None
        text = self.page.text
        if self.is_draft and self._stamp is None and not text.strip():
            return None  # nothing worth keeping yet
        return {"path": self.path, "data": files.encode(text, **self._format), "edits": self._edits,
                "stamp": self._stamp, "keep": not self._version_kept}

    def _start(self):
        """Save in the background, so a slow disk never holds up typing."""
        if self._job:
            return
        job = self._prepare()
        if job:
            self._job = job
            job["thread"] = threading.Thread(target=self._run, args=(job,))
            job["thread"].start()

    def _run(self, job):
        self._write(job)
        GLib.idle_add(self._finish, job)

    @staticmethod
    def _write(job):
        try:
            if job["keep"]:
                try:
                    before = job["path"].read_bytes()
                except OSError:
                    before = job["data"]
                if before != job["data"]:
                    files.keep_version(paths.versions(), job["path"], before)
            job["result"] = files.save(job["path"], job["data"], job["stamp"])
        except (files.FileError, OSError) as error:
            job["error"] = error if isinstance(error, files.FileError) else files.FileError(str(error))

    def _finish(self, job):
        if self._job is not job:
            return GLib.SOURCE_REMOVE  # flush() has dealt with it
        self._job = None
        error = job.get("error")
        self._last_save = time.monotonic()
        if error is None:
            self._stamp = job["result"]
            self._saved_edits = job["edits"]
            self._version_kept = True
            self.problem = ""
        elif isinstance(error, files.Changed):
            self._check()
        else:
            self.problem = str(error)
        if self.dirty and not self._timer and not self.conflict:
            self._timer = GLib.timeout_add(RETRY * 1000 if self.problem else PAUSE, self._on_timer)
        self.emit("status")
        return GLib.SOURCE_REMOVE

    def flush(self) -> bool:
        """Save now and wait for it. True when nothing is left unsaved."""
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if self._job:
            job = self._job
            job["thread"].join()
            self._finish(job)
        job = self._prepare()
        if job:
            self._job = job
            self._write(job)
            self._finish(job)
        empty = self.is_draft and self._stamp is None and not self.page.text.strip()
        return not self.dirty or bool(self.locked) or empty

    def save_as(self, path: Path):
        """Save under another name. Raises FileError."""
        self.flush()
        path = Path(path)
        if path.exists() and path.resolve() == self.path.resolve():
            return
        old, was_draft, had_file = self.path, self.is_draft, self._stamp
        existing = files.stamp(path)
        if existing:
            files.keep_version(paths.versions(), path, path.read_bytes())
        self._stamp = files.save(path, files.encode(self.page.text, **self._format), existing)
        self.path, self.is_draft, self.locked = path.absolute(), False, ""
        self.problem, self.conflict, self._version_kept = "", False, True
        self._saved_edits = self._edits
        self.page.set_editable(True)
        if was_draft and had_file:
            old.unlink(missing_ok=True)
        self._watch()
        self.emit("opened")

    # Changes by other programs

    def _watch(self):
        if self._monitor:
            self._monitor.cancel()
            self._monitor = None
        try:
            self._monitor = Gio.File.new_for_path(str(self.path.resolve())).monitor_file(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error:
            return  # the check when the window gets focus still works
        self._monitor.connect("changed", self._on_file_event)

    def _on_file_event(self, _monitor, file, other, event):
        if event == Gio.FileMonitorEvent.RENAMED and other and other.get_path() \
                and file.get_path() == str(self.path.resolve()) \
                and self._stamp and files.stamp(Path(other.get_path())) == self._stamp:
            self.moved(self.path, Path(other.get_path()))  # renamed by another program
        else:
            self.check_soon()

    def moved(self, old: Path, new: Path):
        """Follow the open file when it, or a folder it is in, gets another name."""
        if self.path == old or old in self.path.parents:
            self.path = new / self.path.relative_to(old)
            self._watch()
            self.emit("opened")

    def is_inside(self, path: Path) -> bool:
        return self.path == path or path in self.path.parents

    def check_soon(self):
        # A short wait, because some programs remove a file and write it again.
        if not self._check_timer:
            self._check_timer = GLib.timeout_add(400, self._on_check)

    def _on_check(self):
        self._check_timer = 0
        if self._job:
            self.check_soon()
        else:
            self._check()
        return GLib.SOURCE_REMOVE

    def _check(self):
        if self._stamp is None or self.conflict:
            return
        now = files.stamp(self.path)
        if now == self._stamp:
            return
        if now is None:
            self._became_draft()
            return
        try:
            loaded = files.load(self.path)
        except files.FileError as error:
            self.problem = str(error)
            self.emit("status")
            return
        if loaded.text == self.page.text and not loaded.locked:
            self._take(loaded)
        elif not self.dirty or self.locked:
            self._take(loaded, show=True)
            self.emit("message", "Updated with changes from another program")
        else:
            self.conflict = True
            self.emit("conflict")
        self.emit("status")

    def _take(self, loaded: files.Loaded, *, show: bool = False):
        self._stamp = loaded.stamp
        self._format = {"crlf": loaded.crlf, "bom": loaded.bom}
        if show:
            self._loading = True
            self.page.set_editable(True)
            self.page.replace_text(loaded.text)
            self._loading = False
            self._version_kept = self.is_draft
        self.locked = loaded.locked
        self.page.set_editable(not loaded.locked)
        self._saved_edits = self._edits

    def _became_draft(self):
        name = self.path.name
        self._stamp, self._version_kept, self.is_draft = None, True, True
        self.path = paths.drafts() / f"{time.strftime('%Y-%m-%d %H.%M.%S')} {name[:80]}"
        self.locked = ""
        self.page.set_editable(True)
        self._edits += 1
        self._watch()
        self._start()
        self.emit("opened")
        self.emit("message", f"“{name}” was moved or deleted. Your text is kept as a draft.")

    def settle_conflict(self, *, keep_mine: bool):
        """Go on with one version and put the other aside."""
        self.conflict = False
        try:
            theirs = files.load(self.path)
        except files.FileError:
            self._became_draft()
            return
        folder = paths.versions()
        if keep_mine and not theirs.locked:
            files.keep_version(folder, self.path, self.path.read_bytes())
            self._stamp, self._version_kept = theirs.stamp, True
            self._start()
        else:
            files.keep_version(folder, self.path, files.encode(self.page.text, **self._format))
            self._take(theirs, show=True)
        self.emit("status")
