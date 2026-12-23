from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk, GtkSource

from . import APP_ID, RESOURCE
from .core import files, paths
from .window import Window

SCHEMES = {"system": Adw.ColorScheme.DEFAULT, "light": Adw.ColorScheme.FORCE_LIGHT,
           "dark": Adw.ColorScheme.FORCE_DARK}


class Application(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, resource_base_path=RESOURCE,
                         flags=Gio.ApplicationFlags.HANDLES_OPEN)
        GLib.set_application_name("Plainmargin")
        self.window: Window | None = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        GtkSource.init()
        self.settings = Gio.Settings(schema_id=APP_ID)
        self.settings.connect("changed::appearance", lambda *_: self._set_appearance())
        self._set_appearance()
        Gtk.Settings.get_default().set_property("gtk-cursor-aspect-ratio", 0.08)
        action = Gio.SimpleAction(name="quit")
        action.connect("activate", lambda *_: self.window.close() if self.window else self.quit())
        self.add_action(action)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        GLib.timeout_add_seconds(20, self._tidy)

    def _set_appearance(self):
        self.get_style_manager().set_color_scheme(SCHEMES[self.settings.get_string("appearance")])

    def _tidy(self):
        try:
            files.forget_old_versions(paths.versions())
        except OSError:
            pass  # tried again next time
        return GLib.SOURCE_REMOVE

    def do_activate(self):
        if self.window is None:
            self.window = Window(self)
            self.window.reopen()
        self.window.present()

    def do_open(self, opened, _count, _hint):
        if self.window is None:
            self.window = Window(self)
        path = opened[0].get_path()
        if not path or not self.window.open_path(Path(path)):
            if not self.window.has_document:
                self.window.reopen()
        self.window.present()
