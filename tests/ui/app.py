"""Runs the whole app and takes pictures. Run through run.sh after ./run --build-only.

app.py PICTURES_FOLDER
"""

import os
import sys
import tempfile
import time
from pathlib import Path

from helpers import ROOT, picture, run, settle, wait

os.environ["GSETTINGS_SCHEMA_DIR"] = str(ROOT / "_install/share/glib-2.0/schemas")
from gi.repository import Gdk, GLib, Gtk

from plainmargin.application import Application

SHOTS = Path(sys.argv[1])
SHOTS.mkdir(parents=True, exist_ok=True)
STORY = """# The Last Ferry

## Tuesday

The harbour office closes at six, but the lamp over the door stays on until the last boat is in. *Nobody* remembers who decided that. Ines walks down with the ledger under her arm and counts the moorings twice.

She writes the numbers slowly. Eleven boats, two of them borrowed, one that has not moved since **March**. The wind has gone round to the north and the ropes are complaining about it.

> Write down what you see, not what you expect.

- Check the east lamp
- Ring the island before seven

By the time the ferry shows its lights, the ink has dried and the page looks as if it was always there.
"""
FOLDER = Path(tempfile.mkdtemp())
FILE = FOLDER / "The Last Ferry.md"
FILE.write_text(STORY)
app = Application()
app.register(None)
app.activate()
window, page, settings = app.window, app.window.page, app.settings
settle(0.5)


def cursor(text):
    page.buffer.place_cursor(page.buffer.get_iter_at_offset(page.text.index(text) + len(text)))


def test_starts_with_an_empty_page():
    assert page.text == "" and window.session.is_draft and window.count.get_label() == "0 words"
    picture(window, SHOTS / "1-empty.png")


def test_writing():
    assert window.open_path(FILE) and window.heading.get_title() == "The Last Ferry"
    cursor("complaining about it.")
    settle(0.4)
    assert window.count.get_label() == "116 words", window.count.get_label()
    for theme in ("light", "dark"):
        settings.set_string("appearance", theme)
        settle(0.4)
        picture(window, SHOTS / f"2-page-{theme}.png")
        page.emit("typed")
        settings.set_string("focus-mode", "sentence")
        settings.set_boolean("typewriter", True)
        settle(0.5)
        picture(window, SHOTS / f"3-focus-{theme}.png")
        settings.set_string("focus-mode", "off")
        settings.set_boolean("typewriter", False)
        window._quieten(False)
    settings.set_string("appearance", "light")


def test_labels_off_and_narrow():
    settings.set_boolean("margin-labels", False)
    settle(0.3)
    picture(window, SHOTS / "4-no-labels.png")
    settings.set_boolean("margin-labels", True)


def test_find():
    window.find_bar.show(replace=True)
    window.find_bar.entry.set_text("the")
    settle(0.6)
    assert window.find_bar.found.get_label().endswith(f"of {STORY.lower().count('the')}"), window.find_bar.found.get_label()
    picture(window, SHOTS / "5-find.png")
    window.find_bar.hide()


def test_dialogs():
    window.activate_action("win.preferences")
    settle(0.6)
    picture(window, SHOTS / "6-preferences.png")
    window.get_visible_dialog().force_close()
    settle(0.3)
    app.activate_action("shortcuts")
    settle(0.6)
    picture(window, SHOTS / "7-shortcuts.png")
    window.get_visible_dialog().force_close()
    settle(0.3)


def test_actions():
    for name in ("focus", "focus", "larger", "smaller", "normal-size"):
        window.activate_action(f"win.{name}")
    assert settings.get_string("focus-mode") == "off" and settings.get_int("text-size") == 17
    cursor("Ring")
    window.activate_action("win.bold")
    assert "**Ring** the island" in page.text or "****" in page.text
    page.buffer.undo()
    assert page.text == STORY


def test_moving_between_documents():
    page.buffer.place_cursor(page.buffer.get_end_iter())
    page.buffer.insert_at_cursor("\nMore.\n")
    window.activate_action("win.new")
    assert FILE.read_text() == STORY + "\nMore.\n" and page.text == ""
    page.buffer.insert_at_cursor("A loose thought")
    assert window.open_path(FILE)
    assert not window.open_path(FOLDER / "missing.md") and window.session.path == FILE


def test_typing_in_a_very_long_document():
    long = FOLDER / "long.md"
    long.write_text("\n\n".join([STORY] * 440))
    start = time.perf_counter()
    window.open_path(long)
    opened = time.perf_counter() - start
    settings.set_string("focus-mode", "sentence")
    settle(1)
    painted = [0]
    window.get_frame_clock().connect("after-paint", lambda _: painted.__setitem__(0, painted[0] + 1))
    GLib.timeout_add(4, lambda: True)
    page.buffer.place_cursor(page.buffer.get_iter_at_offset(page.text.index("complaining", len(page.text) // 2)))
    page.scroll_to_mark(page.buffer.get_insert(), 0, True, 0, 0.5)
    work, shown = [], []
    for letter in "and then the wind dropped *again*, which nobody expected. So she waited. " * 3:
        start, before = time.perf_counter(), painted[0]
        page.buffer.insert_at_cursor(letter)
        work.append(1000 * (time.perf_counter() - start))
        while painted[0] == before:
            GLib.MainContext.default().iteration(True)
        shown.append(1000 * (time.perf_counter() - start))
    slow = [(n, round(ms)) for n, ms in enumerate(shown) if ms > 25]
    work.sort()
    middle = sorted(shown)[len(shown) // 2]
    print(f"     {window.count.get_tooltip_text()}; opened in {1000 * opened:.0f} ms; our work per key: median "
          f"{work[len(work) // 2]:.1f}, worst {work[-1]:.1f} ms; on screen: median {middle:.0f} ms; slow keys {slow}")
    settings.set_string("focus-mode", "off")
    assert middle < 25


def test_reopens_where_it_was():
    assert window.open_path(FILE)
    cursor("counts")
    where = page.buffer.props.cursor_position
    window.close()
    settle(0.3)
    assert settings.get_string("last-file") == str(FILE) and settings.get_int("last-position") == where


run({name: test for name, test in list(globals().items()) if name.startswith("test_")})
