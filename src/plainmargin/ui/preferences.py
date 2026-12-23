from gi.repository import Adw, Gio, Gtk

from .. import RESOURCE

APPEARANCES = ("system", "light", "dark")


@Gtk.Template(resource_path=f"{RESOURCE}/ui/preferences.ui")
class Preferences(Adw.PreferencesDialog):
    __gtype_name__ = "PlainmarginPreferences"
    appearance = Gtk.Template.Child()
    text_size = Gtk.Template.Child()
    line_width = Gtk.Template.Child()
    margin_labels = Gtk.Template.Child()
    typewriter = Gtk.Template.Child()

    def __init__(self, settings):
        super().__init__()
        self.appearance.set_selected(APPEARANCES.index(settings.get_string("appearance")))
        self.appearance.connect("notify::selected", lambda row, _: settings.set_string(
            "appearance", APPEARANCES[row.get_selected()]))
        for key, row, name in (("text-size", self.text_size, "value"), ("line-width", self.line_width, "value"),
                               ("margin-labels", self.margin_labels, "active"),
                               ("typewriter", self.typewriter, "active")):
            settings.bind(key, row, name, Gio.SettingsBindFlags.DEFAULT)
