from gi.repository import Gdk, Gtk

from .. import RESOURCE


@Gtk.Template(resource_path=f"{RESOURCE}/ui/find.ui")
class FindBar(Gtk.Revealer):
    __gtype_name__ = "PlainmarginFindBar"
    entry = Gtk.Template.Child()
    found = Gtk.Template.Child()
    replacement = Gtk.Template.Child()
    replace_row = Gtk.Template.Child()

    def __init__(self, page):
        super().__init__()
        self._page = page
        self.entry.connect("search-changed", lambda e: self._page.find(e.get_text()))
        self.entry.connect("activate", lambda _: self.next())
        self.entry.connect("stop-search", lambda _: self.hide())
        self.replacement.connect("activate", lambda e: self._page.replace(e.get_text()))
        page.search.connect("notify::occurrences-count", lambda *_: self._show_count())
        page.buffer.connect("notify::cursor-position", lambda *_: self._show_count())
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)

    def _on_key(self, _controller, key, *_):
        if key == Gdk.KEY_Escape:
            self.hide()
            return Gdk.EVENT_STOP
        return Gdk.EVENT_PROPAGATE

    def show(self, *, replace: bool = False):
        selected = self._page.buffer.get_selection_bounds()
        if selected and selected[0].get_line() == selected[1].get_line():
            self.entry.set_text(self._page.buffer.get_text(*selected, True))
        self.replace_row.set_visible(replace and self._page.get_editable())
        self.set_reveal_child(True)
        self._page.find(self.entry.get_text())
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def hide(self):
        self.set_reveal_child(False)
        self._page.find("")
        self._page.grab_focus()

    def next(self):
        self._page.find_next()

    def previous(self):
        self._page.find_next(back=True)

    def _show_count(self):
        if not self.get_reveal_child() or not self.entry.get_text():
            self.found.set_label("")
            return
        total = self._page.search.get_occurrences_count()
        if total < 0:
            return  # still looking
        bounds = self._page.buffer.get_selection_bounds()
        current = self._page.search.get_occurrence_position(*bounds) if bounds else 0
        self.found.set_label("Not found" if not total else f"{current} of {total}" if current > 0 else f"{total}")

    @Gtk.Template.Callback()
    def on_next(self, _button):
        self.next()

    @Gtk.Template.Callback()
    def on_previous(self, _button):
        self.previous()

    @Gtk.Template.Callback()
    def on_close(self, _button):
        self.hide()

    @Gtk.Template.Callback()
    def on_replace(self, _button):
        self._page.replace(self.replacement.get_text())

    @Gtk.Template.Callback()
    def on_replace_all(self, _button):
        self._page.replace_all(self.replacement.get_text())
