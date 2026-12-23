"""Spell checking, using the dictionaries installed on the computer."""

import gi
from gi.repository import GLib

try:
    gi.require_version("Spelling", "1")
    from gi.repository import Spelling
    Spelling.init()
except (ValueError, ImportError, GLib.Error):
    Spelling = None  # the app works without it


def languages() -> list[tuple[str, str]]:
    """Codes and names of the languages that can be checked."""
    if Spelling is None:
        return []
    found = Spelling.Provider.get_default().list_languages()
    names = [(found.get_item(n).get_code(), found.get_item(n).get_name()) for n in range(found.get_n_items())]
    return sorted(names, key=lambda item: item[1])


def language(settings) -> str:
    """The chosen language, or the closest to the computer's own."""
    codes = [code for code, _name in languages()]
    chosen = settings.get_string("spell-language")
    if chosen in codes:
        return chosen
    usual = Spelling.Provider.get_default().get_default_code() if codes else ""
    return usual if usual in codes else codes[0] if codes else ""


class SpellCheck:
    """Marks words in a page and offers corrections in its menu."""

    def __init__(self, page, settings):
        self._settings = settings
        code = language(settings)
        checker = Spelling.Checker.new(Spelling.Provider.get_default(), code or None)
        self.adapter = Spelling.TextBufferAdapter.new(page.buffer, checker)
        page.insert_action_group("spelling", self.adapter)
        page.set_extra_menu(self.adapter.get_menu_model())
        page.connect("menu-wanted", lambda _: self.adapter.update_corrections())
        settings.connect("changed::spell-check", lambda *_: self._follow_settings())
        settings.connect("changed::spell-language", lambda *_: self._follow_settings())
        self._follow_settings()
        # The same choices are in the menu of the page.
        self.adapter.connect("notify::enabled", lambda *_: self._save_choice())
        self.adapter.connect("notify::language", lambda *_: self._save_choice())

    def _follow_settings(self):
        code = language(self._settings)
        if code and code != self.adapter.get_language():
            self.adapter.set_language(code)
        enabled = bool(code) and self._settings.get_boolean("spell-check")
        if enabled != self.adapter.get_enabled():
            self.adapter.set_enabled(enabled)

    def _save_choice(self):
        code = self.adapter.get_language()
        if code and code != language(self._settings):
            self._settings.set_string("spell-language", code)
        if code and self.adapter.get_enabled() != self._settings.get_boolean("spell-check"):
            self._settings.set_boolean("spell-check", self.adapter.get_enabled())
