import time
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_ID, RESOURCE, VERSION
from .core import files, paths, stats
from .core.session import Session
from .editor.page import Page
from .library.sidebar import Sidebar
from .ui.find import FindBar
from .ui.preferences import Preferences

TEXT_SIZES = range(12, 33)
DEFAULT_SIZE = 17


@Gtk.Template(resource_path=f"{RESOURCE}/ui/window.ui")
class Window(Adw.ApplicationWindow):
    __gtype_name__ = "PlainmarginWindow"
    toasts = Gtk.Template.Child()
    split = Gtk.Template.Child()
    sidebar_place = Gtk.Template.Child()
    header = Gtk.Template.Child()
    heading = Gtk.Template.Child()
    banner = Gtk.Template.Child()
    desk = Gtk.Template.Child()
    scroller = Gtk.Template.Child()
    preview_place = Gtk.Template.Child()
    find_place = Gtk.Template.Child()
    footer = Gtk.Template.Child()
    status = Gtk.Template.Child()
    count = Gtk.Template.Child()

    def __init__(self, app):
        super().__init__(application=app)
        self.settings = settings = app.settings
        self.set_default_size(settings.get_int("window-width"), settings.get_int("window-height"))
        if settings.get_boolean("window-maximized"):
            self.maximize()
        self.has_document = False
        self.page = Page()
        self.scroller.set_child(self.page)
        self.find_bar = FindBar(self.page)
        self.find_place.append(self.find_bar)
        for key, name in (("text-size", "text-size"), ("line-width", "line-width"),
                          ("margin-labels", "margin-labels"), ("focus-mode", "focus-mode"),
                          ("typewriter", "typewriter")):
            settings.bind(key, self.page, name, Gio.SettingsBindFlags.GET)
        self.session = Session(self.page)
        self.session.connect("opened", self._on_opened)
        self.session.connect("status", lambda _: self._show_status())
        self.session.connect("conflict", lambda _: self._ask_about_conflict())
        self.session.connect("message", lambda _, text: self.toast(text))
        self.page.connect("edited", lambda _: self._on_edited())
        self.page.connect("typed", lambda _: self._quieten(True))
        self.sidebar = Sidebar(settings, self)
        self.sidebar_place.set_content(self.sidebar)
        self.sidebar.connect("open-file", self._on_library_open)
        self.sidebar.connect("done", lambda _: self._leave_library())
        self.split.set_show_sidebar(settings.get_boolean("show-library"))
        self._opened_to_search = False
        self.preview = None  # made on first use, as it takes a moment to start
        self._narrow = False
        self._previewing = self._following = 0
        self._preview_time = 0.0  # how long the last drawing took
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 680px"))
        narrow.connect("apply", lambda _: self._set_narrow(True))
        narrow.connect("unapply", lambda _: self._set_narrow(False))
        self.desk.add_breakpoint(narrow)
        self.scroller.get_vadjustment().connect("value-changed", lambda _: self._follow_soon())
        self._counting = 0
        self._pointer = None
        motion = Gtk.EventControllerMotion(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        motion.connect("motion", self._on_motion)
        self.add_controller(motion)
        self.connect("notify::is-active", self._on_active)
        self._add_actions(app)
        self.page.grab_focus()
        self.spelling = None
        GLib.idle_add(self._start_spelling, priority=GLib.PRIORITY_LOW)  # once the window is up

    def _start_spelling(self):
        from .editor import spelling
        if spelling.Spelling:
            self.spelling = spelling.SpellCheck(self.page, self.settings)
        return GLib.SOURCE_REMOVE

    def _add_actions(self, app):
        page = self.page
        for name, handler, keys in (
                ("new", self._new, ["<Control>n"]),
                ("open", self._open, ["<Control>o"]),
                ("save", self._save, ["<Control>s"]),
                ("save-as", self._save_as, ["<Control><Shift>s"]),
                ("bold", lambda: page.toggle("**"), ["<Control>b"]),
                ("italic", lambda: page.toggle("*"), ["<Control>i"]),
                ("link", page.insert_link, ["<Control>k"]),
                ("find", lambda: self.find_bar.show(), ["<Control>f"]),
                ("replace", lambda: self.find_bar.show(replace=True), ["<Control>h"]),
                ("find-next", self.find_bar.next, ["<Control>g", "F3"]),
                ("find-previous", self.find_bar.previous, ["<Control><Shift>g", "<Shift>F3"]),
                ("search", self._search, ["<Control><Shift>f"]),
                ("library", self._toggle_library, ["F9"]),
                ("add-folder", self.sidebar.add_folder, []),
                ("focus", self._toggle_focus, ["<Control>d"]),
                ("larger", lambda: self._resize(1), ["<Control>plus", "<Control>equal", "<Control>KP_Add"]),
                ("smaller", lambda: self._resize(-1), ["<Control>minus", "<Control>KP_Subtract"]),
                ("normal-size", lambda: self.settings.set_int("text-size", DEFAULT_SIZE),
                 ["<Control>0", "<Control>KP_0"]),
                ("export-pdf", lambda: self._export("pdf"), ["<Control><Shift>e"]),
                ("export-html", lambda: self._export("html"), []),
                ("full-screen", self._full_screen, ["F11"]),
                ("versions", self._show_versions, []),
                ("preferences", lambda: Preferences(self.settings).present(self), ["<Control>comma"]),
                ("about", self._about, [])):
            action = Gio.SimpleAction(name=name)
            action.connect("activate", lambda _a, _v, run=handler: run())
            self.add_action(action)
            app.set_accels_for_action(f"win.{name}", keys)
        self._preview_action = Gio.SimpleAction.new_stateful("preview", None, GLib.Variant("b", False))
        self._preview_action.connect("change-state", lambda _, value: self.show_preview(value.unpack()))
        self.add_action(self._preview_action)
        app.set_accels_for_action("win.preview", ["<Control>r"])
        for key, keys in (("focus-mode", []), ("typewriter", ["<Control>t"]), ("library-sort", []),
                          ("spell-check", ["F7"])):
            self.add_action(self.settings.create_action(key))
            app.set_accels_for_action(f"win.{key}", keys)

    # Documents

    def reopen(self):
        """Go back to the last document, or start with an empty page."""
        last = self.settings.get_string("last-file")
        if last and Path(last).is_file():
            try:
                self.session.open(Path(last))
                cursor = min(self.settings.get_int("last-position"), len(self.page.text))
                self.page.buffer.place_cursor(self.page.buffer.get_iter_at_offset(cursor))
                GLib.idle_add(lambda: self.page.scroll_to_mark(
                    self.page.buffer.get_insert(), 0, True, 0, 0.5) and False)
                return
            except files.FileError as error:
                self.toast(str(error))
        self.session.new()

    def _leave(self) -> bool:
        if self.session.leave():
            return True
        self._show_status()
        if self.session.conflict:
            self._ask_about_conflict()
        else:
            self.toast(self.session.problem or "This document could not be saved")
        return False

    def open_path(self, path: Path) -> bool:
        if self.has_document:
            if path.absolute() == self.session.path:
                return True
            if not self._leave():
                return False
        try:
            self.session.open(path)
        except files.FileError as error:
            self.toast(str(error))
            return False
        return True

    def _new(self):
        if self._leave():
            self.session.new()

    # Preview and export

    def show_preview(self, shown: bool):
        self._preview_action.set_state(GLib.Variant("b", shown))
        if shown and self.preview is None:
            from .preview.view import Preview
            self.preview = Preview()
            self.preview.connect("open-page", lambda _, path: self.open_path(Path(path)))
            self.preview.connect("open-link", lambda _, address: Gtk.UriLauncher(uri=address).launch(
                self, None, None))
            self.preview_place.set_child(self.preview)
        self.preview_place.set_visible(shown)
        self._arrange()
        if shown:
            self._update_preview()
            self._follow_soon()

    def _set_narrow(self, narrow: bool):
        self._narrow = narrow
        self._arrange()

    def _arrange(self):
        """Side by side when there is room, otherwise one at a time."""
        shown = self.preview_place.get_visible()
        self.scroller.set_visible(not (shown and self._narrow))
        if not shown:
            self.page.grab_focus()

    def _around(self) -> tuple[Path, list[Path]]:
        return self.session.path.parent, self.sidebar.folders

    def _update_preview(self):
        if self._previewing:
            GLib.source_remove(self._previewing)
            self._previewing = 0
        if self.preview_place.get_visible():
            start = time.monotonic()
            self.preview.show_text(self.page.text, *self._around())
            self._preview_time = time.monotonic() - start
        return GLib.SOURCE_REMOVE

    def _follow_soon(self):
        if not self._following and self.preview_place.get_visible():
            self._following = GLib.timeout_add(16, self._follow)

    def _follow(self):
        self._following = 0
        if self.preview_place.get_visible():
            adjustment = self.scroller.get_vadjustment()
            value, size = adjustment.get_value(), adjustment.get_page_size()
            edge = 0
            if not self.page.typewriter:  # which has empty space at both ends
                edge = -1 if value < 1 else 1 if value >= adjustment.get_upper() - size - 1 else 0
            # The place to line up moves down from the top as scrolling begins.
            share = min(0.3, value / max(1, size))
            self.preview.follow(self.page.line_at(share), share, edge)
        return GLib.SOURCE_REMOVE

    def _export(self, kind: str):
        def chosen(dialog, result):
            try:
                file = dialog.save_finish(result)
            except GLib.Error:
                return  # cancelled
            if file.get_path():
                self.export_to(Path(file.get_path()), kind)
            else:
                self.toast("Choose a folder on this computer")
        name = Path(files.suggest_name(self.page.text) if self.session.is_draft else self.session.path.name).stem
        dialog = Gtk.FileDialog(title=f"Export as {kind.upper()}", initial_name=f"{name}.{kind}")
        folder = next(iter(self.sidebar.folders), None) if self.session.is_draft else self.session.path.parent
        if folder and folder.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(folder)))
        dialog.save(self, None, chosen)

    def export_to(self, path: Path, kind: str, done=lambda: None):
        from .preview.render import export
        from .preview.view import make_pdf
        html = export(self.page.text, path.stem, *self._around())

        def write(data, error=""):
            try:
                if error:
                    raise files.FileError(f"Could not make the PDF: {error}")
                files.save(path, data, files.stamp(path))
                self.toast(f"Exported “{path.name}”")
            except files.FileError as problem:
                self.toast(str(problem))
            done()
        if kind == "pdf":
            make_pdf(html, write)
        else:
            write(html.encode())

    # The library

    def _toggle_library(self):
        self._opened_to_search = False
        self.split.set_show_sidebar(not self.split.get_show_sidebar())

    def _search(self):
        if not self.split.get_show_sidebar():
            self._opened_to_search = True
            self.split.set_show_sidebar(True)
        self.sidebar.start_search()

    def _leave_library(self):
        """Go back to the page, hiding the sidebar if it was only there for a moment."""
        if self._opened_to_search or self.split.get_collapsed():
            self._opened_to_search = False
            self.split.set_show_sidebar(False)
        self.page.grab_focus()

    def _on_library_open(self, _sidebar, path, start, end):
        if self.open_path(Path(path)):
            if start >= 0:
                self.page.reveal(start, end)
            self._leave_library()

    def new_page_in(self, folder: Path):
        if not self._leave():
            return
        number, path = 1, folder / "Untitled.md"
        while path.exists():
            number += 1
            path = folder / f"Untitled {number}.md"
        try:
            files.save(path, b"", None)
            self.session.open(path)
        except files.FileError as error:
            self.toast(str(error))
        self._leave_library()

    def rename(self, old: Path, new: Path):
        if self.session.is_inside(old) and not self.session.flush():
            self._leave()
            return
        try:  # refuses to replace anything
            Gio.File.new_for_path(str(old)).move(Gio.File.new_for_path(str(new)),
                                                 Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE, None, None, None)
        except GLib.Error as error:
            exists = error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.EXISTS)
            self.toast(f"There is already something called “{new.name}”" if exists
                       else f"Could not rename “{old.name}”: {error.message}")
            return
        self.session.moved(old, new)

    def trash(self, path: Path, name: str):
        inside = self.session.is_inside(path)
        if inside and not self.session.flush():
            self._leave()
            return
        try:
            Gio.File.new_for_path(str(path)).trash(None)
        except GLib.Error as error:
            self.toast(f"Could not move “{name}” to the trash: {error.message}")
            return
        if inside:
            self.session.new()
        self.toast(f"“{name}” is in the trash")

    def _filters(self):
        filters = Gio.ListStore(item_type=Gtk.FileFilter)
        for name, patterns in (("Markdown and text", ("md", "markdown", "txt")), ("All files", None)):
            item = Gtk.FileFilter(name=name)
            if patterns:
                for suffix in patterns:
                    item.add_suffix(suffix)
            else:
                item.add_pattern("*")
            filters.append(item)
        return filters

    def _open(self):
        def chosen(dialog, result):
            try:
                file = dialog.open_finish(result)
            except GLib.Error:
                return  # cancelled
            if file.get_path():
                self.open_path(Path(file.get_path()))
        Gtk.FileDialog(title="Open", filters=self._filters()).open(self, None, chosen)

    def _save(self):
        if self.session.is_draft:
            self._save_as()
        elif self.session.flush():
            self._show_status()
        else:
            self._leave()

    def _save_as(self):
        def chosen(dialog, result):
            try:
                file = dialog.save_finish(result)
            except GLib.Error:
                return
            if not file.get_path():
                self.toast("Choose a folder on this computer")
                return
            try:
                self.session.save_as(Path(file.get_path()))
            except (files.FileError, OSError) as error:
                self.toast(str(error))
        name = files.suggest_name(self.page.text) if self.session.is_draft else self.session.path.name
        dialog = Gtk.FileDialog(title="Save As", initial_name=name)
        folder = next(iter(self.sidebar.folders), None) if self.session.is_draft else self.session.path.parent
        if folder and folder.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(folder)))
        dialog.save(self, None, chosen)

    def _show_versions(self):
        Gtk.FileLauncher(file=Gio.File.new_for_path(str(paths.versions()))).launch(self, None, None)

    def _on_opened(self, session):
        self.has_document = True
        self.heading.set_title(session.name)
        self.set_title(f"{session.name} – Plainmargin")
        self.sidebar.show_current(session.path)
        self.banner.set_title(session.locked)
        self.banner.set_revealed(bool(session.locked))
        self._show_count()
        self._show_status()
        if self.preview_place.get_visible():
            self._update_preview()

    def _ask_about_conflict(self):
        dialog = Adw.AlertDialog(
            heading="Changed by Another Program",
            body=f"“{self.session.path.name}” was changed elsewhere while you were writing. "
                 "The version you don’t choose is kept in Earlier Versions.")
        dialog.add_response("theirs", "Use the Other Version")
        dialog.add_response("mine", "Keep Mine")
        dialog.set_default_response("mine")
        dialog.set_close_response("mine")

        def answered(_dialog, response):
            try:
                self.session.settle_conflict(keep_mine=response == "mine")
            except (files.FileError, OSError) as error:
                self.session.conflict = True
                self.toast(str(error))
        dialog.connect("response", answered)
        dialog.present(self)

    # What surrounds the page

    def _quieten(self, quiet: bool):
        for widget in (self.header, self.footer):
            (widget.add_css_class if quiet else widget.remove_css_class)("quiet")

    def _on_motion(self, _controller, x, y):
        # GTK also reports motion when the page scrolls under a still pointer.
        before, self._pointer = self._pointer, (x, y)
        if before and abs(before[0] - x) + abs(before[1] - y) > 2:
            self._quieten(False)

    def _on_active(self, *_):
        if self.has_document:
            if self.is_active():
                self.session.check_soon()
                self.sidebar.refresh()
            else:
                self.session.flush()

    def _on_edited(self):
        if self.preview_place.get_visible():
            # A long page takes a moment to draw, so that waits for a pause in the typing.
            if self._previewing and self._preview_time > 0.02:
                GLib.source_remove(self._previewing)
                self._previewing = 0
            if not self._previewing:
                self._previewing = GLib.timeout_add(500 if self._preview_time > 0.02 else 150, self._update_preview)
        self._count_soon()

    def _count_soon(self):
        if not self._counting:
            self._counting = GLib.timeout_add(250, self._show_count)

    def _show_count(self):
        if self._counting:
            GLib.source_remove(self._counting)
            self._counting = 0
        found = stats.count(self.page.text)
        self.count.set_label(stats.describe(found))
        self.count.set_tooltip_text(stats.describe(found, full=True))
        return GLib.SOURCE_REMOVE

    def _show_status(self):
        session = self.session
        self.status.set_label(
            session.problem or ("Read only" if session.locked else "Draft, not saved to a folder yet"
                                if session.is_draft else "Saved" if not session.dirty else ""))
        if session.problem:
            self.status.add_css_class("error")
            self._quieten(False)
        else:
            self.status.remove_css_class("error")

    def toast(self, message: str):
        self.toasts.add_toast(Adw.Toast(title=message, use_markup=False))

    def _toggle_focus(self):
        mode = self.settings.get_string("focus-mode")
        if mode == "off":
            self.settings.set_string("focus-mode", self.settings.get_string("last-focus-mode"))
        else:
            self.settings.set_string("last-focus-mode", mode)
            self.settings.set_string("focus-mode", "off")

    def _resize(self, step: int):
        size = self.settings.get_int("text-size") + step
        if size in TEXT_SIZES:
            self.settings.set_int("text-size", size)

    def _full_screen(self):
        self.unfullscreen() if self.is_fullscreen() else self.fullscreen()

    def do_close_request(self):
        if not self._leave():
            return Gdk.EVENT_STOP
        settings, session = self.settings, self.session
        settings.set_boolean("show-library", self.split.get_show_sidebar() and not self.split.get_collapsed()
                             and not self._opened_to_search)
        settings.set_boolean("window-maximized", self.is_maximized())
        if not self.is_maximized() and not self.is_fullscreen():
            width, height = self.get_default_size()
            settings.set_int("window-width", width)
            settings.set_int("window-height", height)
        settings.set_string("last-file", str(session.path) if session.path.exists() else "")
        settings.set_int("last-position", self.page.buffer.props.cursor_position)
        return Adw.ApplicationWindow.do_close_request(self)

    def _about(self):
        Adw.AboutDialog(application_name="Plainmargin", application_icon=APP_ID, version=VERSION,
                        comments="A quiet place to write in Markdown.",
                        license_type=Gtk.License.GPL_3_0,
                        website="https://github.com/retro-specced/plainmargin",
                        issue_url="https://github.com/retro-specced/plainmargin/issues").present(self)
