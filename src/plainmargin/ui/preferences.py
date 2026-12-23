from gi.repository import Adw, Gio, Gtk

from .. import RESOURCE
from ..editor import spelling

APPEARANCES = ("system", "light", "dark")


@Gtk.Template(resource_path=f"{RESOURCE}/ui/preferences.ui")
class Preferences(Adw.PreferencesDialog):
    __gtype_name__ = "PlainmarginPreferences"
    appearance = Gtk.Template.Child()
    text_size = Gtk.Template.Child()
    line_width = Gtk.Template.Child()
    margin_labels = Gtk.Template.Child()
    typewriter = Gtk.Template.Child()
    spelling_group = Gtk.Template.Child()
    spell_check = Gtk.Template.Child()
    spell_language = Gtk.Template.Child()

    def __init__(self, settings):
        super().__init__()
        self.appearance.set_selected(APPEARANCES.index(settings.get_string("appearance")))
        self.appearance.connect("notify::selected", lambda row, _: settings.set_string(
            "appearance", APPEARANCES[row.get_selected()]))
        for key, row, name in (("text-size", self.text_size, "value"), ("line-width", self.line_width, "value"),
                               ("margin-labels", self.margin_labels, "active"),
                               ("typewriter", self.typewriter, "active"), ("spell-check", self.spell_check, "active")):
            settings.bind(key, row, name, Gio.SettingsBindFlags.DEFAULT)
        languages = spelling.languages()
        self.spelling_group.set_visible(bool(languages))
        if languages:
            codes = [code for code, _name in languages]
            self.spell_language.set_model(Gtk.StringList.new([name for _code, name in languages]))
            self.spell_language.set_selected(codes.index(spelling.language(settings)))
            self.spell_language.connect("notify::selected", lambda row, _: settings.set_string(
                "spell-language", codes[row.get_selected()]))
