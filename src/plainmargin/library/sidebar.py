"""The sidebar: folders, drafts and search."""

import os
import threading
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Graphene, Gtk, Pango

from .. import RESOURCE
from ..core import paths
from .index import Index, Result, is_text, title

PAUSE = 120  # milliseconds after the last key before searching


class Place(GObject.Object):
    """A file or folder in the list."""
    __gtype_name__ = "PlainmarginPlace"

    def __init__(self, path: Path, *, folder: bool, root: bool = False, drafts: bool = False,
                 modified: float = 0):
        super().__init__()
        self.path, self.folder, self.root, self.drafts = path, folder, root, drafts
        self.modified = modified
        self.key = GLib.utf8_collate_key_for_filename(path.name, -1)

    @property
    def label(self) -> str:
        if self.root:
            return "Drafts" if self.drafts else self.path.name or str(self.path)
        if self.drafts:
            try:
                with open(self.path, encoding="utf-8", errors="replace") as file:
                    return title(file.read(4096))
            except OSError:
                return "Draft"
        return self.path.name if self.folder else self.path.stem


class Contents:
    """What is in one folder, kept up to date.

    Gtk.DirectoryList would do this, but it stops updating for good when a file
    is gone before it could look at it. Every safe save makes such a file.
    """

    def __init__(self, place: Place, changed=None):
        self._place, self._changed, self._timer = place, changed, 0
        self.places = Gio.ListStore(item_type=Place)
        self._monitor = None
        try:
            self._monitor = Gio.File.new_for_path(str(place.path)).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
            self._monitor.connect("changed", lambda *_: self._refresh_soon())
        except GLib.Error:
            pass  # refresh() is also called when the window gets focus
        self.refresh()

    def close(self):
        if self._monitor:
            self._monitor.cancel()
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _refresh_soon(self):
        if not self._timer:
            self._timer = GLib.timeout_add(150, self.refresh)

    def refresh(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        now = {}
        try:
            with os.scandir(self._place.path) as entries:
                for entry in entries:
                    try:
                        folder = entry.is_dir()
                        if not entry.name.startswith(".") and (folder or is_text(entry.name)):
                            now[entry.name, folder] = 0 if folder else entry.stat().st_mtime
                    except OSError:
                        continue  # it has just gone, or is a broken link
        except OSError:
            pass
        for number in range(self.places.get_n_items() - 1, -1, -1):
            place = self.places.get_item(number)
            if now.get((place.path.name, place.folder)) == place.modified:
                del now[place.path.name, place.folder]
            else:
                self.places.remove(number)
        self.places.splice(self.places.get_n_items(), 0, [
            Place(self._place.path / name, folder=folder, drafts=self._place.drafts, modified=modified)
            for (name, folder), modified in now.items()])
        if self._changed:
            self._changed()
        return GLib.SOURCE_REMOVE


class Found(GObject.Object):
    __gtype_name__ = "PlainmarginFound"

    def __init__(self, result: Result):
        super().__init__()
        self.result = result


@Gtk.Template(resource_path=f"{RESOURCE}/ui/sidebar.ui")
class Sidebar(Adw.Bin):
    __gtype_name__ = "PlainmarginSidebar"
    __gsignals__ = {
        # path, and what to select in it (-1 to go back to where it was)
        "open-file": (GObject.SignalFlags.RUN_FIRST, None, (str, int, int)),
        "done": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }
    search = Gtk.Template.Child()
    stack = Gtk.Template.Child()
    tree = Gtk.Template.Child()
    results = Gtk.Template.Child()
    nothing = Gtk.Template.Child()

    def __init__(self, settings, desk):
        super().__init__()
        self._settings, self._desk = settings, desk
        self._contents: dict[Path, Contents] = {}
        self._target: Place | None = None
        self._current: Path | None = None
        self._index, self._turn, self._asked = Index(), threading.Lock(), 0
        self._timer = self._marking = 0

        self._roots = Gio.ListStore(item_type=Place)
        self._model = Gtk.TreeListModel.new(self._roots, False, False, self._children)
        self._selection = Gtk.SingleSelection(model=self._model, autoselect=False, can_unselect=True)
        self.tree.set_model(self._selection)
        self.tree.set_factory(self._factory(self._make_row, self._fill_row, self._empty_row))
        self.tree.connect("activate", self._on_tree_activate)
        self._model.connect("items-changed", lambda *_: self._mark_soon())

        self._found = Gio.ListStore(item_type=Found)
        self._chosen = Gtk.SingleSelection(model=self._found)
        self.results.set_model(self._chosen)
        self.results.set_factory(self._factory(self._make_result, self._fill_result))
        self.results.connect("activate", lambda _, n: self._open_result(n))

        self.search.connect("search-changed", self._on_search)
        self.search.connect("activate", lambda _: self._open_result(self._chosen.get_selected()))
        self.search.connect("stop-search", lambda _: self.finish())
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_search_key)
        self.search.add_controller(keys)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_tree_key)
        self.tree.add_controller(keys)
        self._menu = Gtk.PopoverMenu(has_arrow=False, halign=Gtk.Align.START)
        self._menu.set_parent(self)
        self._add_actions()

        self._drafts = Contents(Place(paths.drafts(), folder=True, root=True, drafts=True), self._show_drafts)
        settings.connect("changed::library-folders", lambda *_: self._load())
        settings.connect("changed::library-sort", lambda *_: self._sort_again())
        self._load()

    # Folders

    @property
    def folders(self) -> list[Path]:
        return [Path(p) for p in self._settings.get_strv("library-folders")]

    def _load(self):
        """Match the top level to the chosen folders, leaving open ones as they are."""
        wanted = self.folders
        for number in range(self._roots.get_n_items() - 1, -1, -1):
            place = self._roots.get_item(number)
            if not place.drafts and place.path not in wanted:
                self._roots.remove(number)
        shown = [self._roots.get_item(n).path for n in range(self._roots.get_n_items())]
        for path in wanted:
            if path not in shown:
                self._add_root(Place(path, folder=True, root=True))
        self._show_drafts()

    def _add_root(self, place: Place, at: int | None = None):
        if at is None:
            self._roots.append(place)
            at = self._roots.get_n_items() - 1
        else:
            self._roots.insert(at, place)
        self._model.get_child_row(at).set_expanded(True)

    def _show_drafts(self):
        if not hasattr(self, "_drafts"):
            return  # still being made
        some = self._drafts.places.get_n_items() > 0
        first = self._roots.get_item(0)
        shown = bool(first and first.drafts)
        if some and not shown:
            self._add_root(Place(paths.drafts(), folder=True, root=True, drafts=True), 0)
        elif shown and not some:
            self._roots.remove(0)
        self._choose_page()

    def _choose_page(self):
        if not self.search.get_text().strip():
            self.stack.set_visible_child_name("tree" if self._roots.get_n_items() else "empty")

    def _children(self, place: Place):
        if not place.folder:
            return None
        if place.path in self._contents:
            self._contents[place.path].close()
        contents = self._contents[place.path] = Contents(place)
        return Gtk.SortListModel(model=contents.places, sorter=Gtk.CustomSorter.new(self._compare))

    def refresh(self):
        for contents in (self._drafts, *self._contents.values()):
            contents.refresh()

    def _compare(self, a: Place, b: Place, *_) -> int:
        if a.folder != b.folder:
            return -1 if a.folder else 1
        if not a.folder and (a.drafts or self._settings.get_string("library-sort") == "changed") \
                and a.modified != b.modified:
            return -1 if a.modified > b.modified else 1
        return (a.key > b.key) - (a.key < b.key)

    def _sort_again(self):
        self._roots.remove_all()
        self._load()

    # Rows

    @staticmethod
    def _factory(make, fill, empty=None):
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", lambda _, item: make(item))
        factory.connect("bind", lambda _, item: fill(item))
        if empty:
            factory.connect("unbind", lambda _, item: empty(item))
        return factory

    def _make_row(self, item):
        expander = Gtk.TreeExpander()
        expander.set_child(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, hexpand=True))
        click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        click.connect("pressed", lambda gesture, _n, x, y: self._show_menu(expander, x, y))
        expander.add_controller(click)
        item.set_child(expander)

    def _fill_row(self, item):
        row, expander = item.get_item(), item.get_child()
        place = row.get_item()
        expander.set_list_row(row)
        label = expander.get_child()
        label.set_label(place.label)
        label.set_tooltip_text(None if place.drafts else str(place.path))
        (label.add_css_class if place.root else label.remove_css_class)("root")
        item.set_accessible_label(place.label)

    def _empty_row(self, item):
        item.get_child().set_list_row(None)

    def _make_result(self, item):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.append(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        box.append(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "detail"]))
        item.set_child(box)

    def _fill_result(self, item):
        result, name = item.get_item().result, item.get_child().get_first_child()
        name.set_label(result.title)
        name.get_next_sibling().set_label(result.detail)
        item.get_child().set_tooltip_text(result.detail)

    # The open file

    def show_current(self, path: Path):
        self._current = path
        self._mark_soon()

    def _mark_soon(self):
        if not self._marking:
            self._marking = GLib.idle_add(self._mark)

    def _mark(self):
        self._marking = 0
        for number in range(self._model.get_n_items()):
            row = self._model.get_item(number)
            if row and row.get_item().path == self._current and not row.get_item().folder:
                self._selection.set_selected(number)
                return GLib.SOURCE_REMOVE
        self._selection.set_selected(Gtk.INVALID_LIST_POSITION)
        return GLib.SOURCE_REMOVE

    def _on_tree_activate(self, _view, number):
        row = self._model.get_item(number)
        if row.get_item().folder:
            row.set_expanded(not row.get_expanded())
            self._mark_soon()
        else:
            self.emit("open-file", str(row.get_item().path), -1, -1)

    # Searching

    def start_search(self):
        self.search.grab_focus()
        self.search.select_region(0, -1)

    def finish(self):
        """Clear the search and go back to writing."""
        self.search.set_text("")
        self.emit("done")

    def _on_search(self, entry):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self._asked += 1  # anything still running is out of date
        if entry.get_text().strip():
            self._timer = GLib.timeout_add(PAUSE, self._search)
        else:
            self._choose_page()

    def _search(self):
        self._timer = 0
        asked, query = self._asked, self.search.get_text()
        folders, drafts = self.folders, paths.drafts()

        def look():
            with self._turn:
                found = self._index.find(query, folders, drafts=drafts, stopped=lambda: asked != self._asked)
            GLib.idle_add(show, found)

        def show(found):
            if asked == self._asked:
                self._found.splice(0, self._found.get_n_items(), [Found(r) for r in found])
                self.nothing.set_title(f"Nothing matches “{query.strip()}”")
                self.stack.set_visible_child_name("results" if found else "nothing")
                if found:
                    self.results.scroll_to(0, Gtk.ListScrollFlags.SELECT, None)
            return GLib.SOURCE_REMOVE
        threading.Thread(target=look, daemon=True).start()
        return GLib.SOURCE_REMOVE

    def _on_search_key(self, _controller, key, *_):
        if key not in (Gdk.KEY_Down, Gdk.KEY_Up):
            return Gdk.EVENT_PROPAGATE
        if self.stack.get_visible_child_name() == "results":
            number = self._chosen.get_selected() + (1 if key == Gdk.KEY_Down else -1)
            if 0 <= number < self._found.get_n_items():
                self.results.scroll_to(number, Gtk.ListScrollFlags.SELECT, None)
        elif key == Gdk.KEY_Down:
            self.tree.grab_focus()
        return Gdk.EVENT_STOP

    def _open_result(self, number: int):
        found = self._found.get_item(number)
        if found and self.stack.get_visible_child_name() == "results":
            result = found.result
            at = (result.start, result.end) if result.end else (-1, -1)
            self.emit("open-file", str(result.path), *at)

    # Things to do with a file or folder

    def _add_actions(self):
        group = Gio.SimpleActionGroup()
        for name, handler in (("new-page", self._new_page), ("new-folder", self._new_folder),
                              ("rename", self._rename), ("trash", self._trash),
                              ("reveal", self._reveal), ("remove", self._remove)):
            action = Gio.SimpleAction(name=name)
            action.connect("activate", lambda _a, _v, run=handler: self._target and run(self._target))
            group.add_action(action)
        self.insert_action_group("place", group)

    def _on_tree_key(self, _controller, key, _code, state):
        row = self._selection.get_selected_item()
        focused = self.tree.get_focus_child()
        expander = focused.get_first_child() if focused else None
        if isinstance(expander, Gtk.TreeExpander) and expander.get_list_row():
            row = expander.get_list_row()
        if key == Gdk.KEY_Escape:
            self.finish()
        elif not row:
            return Gdk.EVENT_PROPAGATE
        elif key == Gdk.KEY_F2 and not row.get_item().root and not row.get_item().drafts:
            self._rename(row.get_item())
        elif key == Gdk.KEY_Delete and not row.get_item().root:
            self._trash(row.get_item())
        elif key == Gdk.KEY_Menu or (key == Gdk.KEY_F10 and state & Gdk.ModifierType.SHIFT_MASK):
            if isinstance(expander, Gtk.TreeExpander):
                self._show_menu(expander, 12, expander.get_height())
        else:
            return Gdk.EVENT_PROPAGATE
        return Gdk.EVENT_STOP

    def _show_menu(self, expander, x, y):
        row = expander.get_list_row()
        if not row:
            return
        place = self._target = row.get_item()
        menu = Gio.Menu()
        if place.folder and not place.drafts:
            section = Gio.Menu()
            section.append("New Page Here", "place.new-page")
            section.append("New Folder…", "place.new-folder")
            menu.append_section(None, section)
        section = Gio.Menu()
        if not place.root and not place.drafts:
            section.append("Rename…", "place.rename")
        section.append("Show in File Manager", "place.reveal")
        menu.append_section(None, section)
        if place.root and not place.drafts:
            section = Gio.Menu()
            section.append("Remove from Library", "place.remove")
            menu.append_section(None, section)
        elif not place.root:
            section = Gio.Menu()
            section.append("Move to Wastebasket", "place.trash")
            menu.append_section(None, section)
        self._menu.set_menu_model(menu)
        _ok, point = expander.compute_point(self, Graphene.Point().init(x, y))
        area = Gdk.Rectangle()
        area.x, area.y = int(point.x), int(point.y)
        self._menu.set_pointing_to(area)
        self._menu.popup()

    def add_folder(self):
        def chosen(dialog, result):
            try:
                file = dialog.select_folder_finish(result)
            except GLib.Error:
                return  # cancelled
            if not file.get_path():
                self._desk.toast("Choose a folder on this computer")
            else:
                self.include(Path(file.get_path()))
        Gtk.FileDialog(title="Add Folder to Library").select_folder(self.get_root(), None, chosen)

    def include(self, folder: Path):
        folders = self.folders
        if folder in folders:
            self._desk.toast("That folder is already in the library")
        else:
            self._settings.set_strv("library-folders", [str(p) for p in (*folders, folder)])

    def _remove(self, place: Place):
        self._settings.set_strv("library-folders", [str(p) for p in self.folders if p != place.path])
        self._desk.toast(f"“{place.label}” is no longer in the library. Its files are untouched.")

    def _reveal(self, place: Place):
        launcher = Gtk.FileLauncher(file=Gio.File.new_for_path(str(place.path)))
        (launcher.launch if place.root else launcher.open_containing_folder)(self.get_root(), None, None)

    def _new_page(self, place: Place):
        self._desk.new_page_in(place.path)

    def _ask_name(self, heading: str, button: str, name: str, act):
        entry = Gtk.Entry(text=name, activates_default=True)
        dialog = Adw.AlertDialog(heading=heading, extra_child=entry)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", button)
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("ok")
        dialog.set_close_response("cancel")

        def check(*_):
            dialog.set_response_enabled("ok", good_name(entry.get_text()))
        entry.connect("changed", check)
        check()
        dialog.connect("response", lambda _, response: response == "ok" and act(entry.get_text().strip()))
        dialog.set_focus(entry)
        dialog.present(self.get_root())

    def _new_folder(self, place: Place):
        def make(name):
            try:
                (place.path / name).mkdir()
            except OSError as error:
                self._desk.toast(f"Could not make “{name}”: {error.strerror}")
        self._ask_name("New Folder", "Create", "", make)

    def _rename(self, place: Place):
        suffix = "" if place.folder else place.path.suffix

        def rename(name):
            new = place.path.with_name(name + suffix)
            if new != place.path:
                self._desk.rename(place.path, new)
        self._ask_name("Rename", "Rename", place.path.name if place.folder else place.path.stem, rename)

    def _trash(self, place: Place):
        if not place.folder:
            self._desk.trash(place.path, place.label)
            return
        dialog = Adw.AlertDialog(heading=f"Move “{place.label}” to the Wastebasket?",
                                 body="Everything inside the folder goes with it.")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", "Move to Wastebasket")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _, response: response == "ok" and self._desk.trash(
            place.path, place.label))
        dialog.present(self.get_root())


def good_name(name: str) -> bool:
    name = name.strip()
    return bool(name) and "/" not in name and "\0" not in name and not name.startswith(".") \
        and len(name.encode()) <= 240
