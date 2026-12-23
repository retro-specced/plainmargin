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


def test_spelling_is_ready():
    from plainmargin.editor import spelling
    assert bool(window.spelling) == bool(spelling.Spelling)
    if window.spelling:
        page.buffer.insert(page.buffer.get_end_iter(), "\nThe tide was unusualy quiet, and she definately heard it.\n")
        settle(0.6)
        picture(window, SHOTS / "13-spelling.png")
        page.buffer.undo()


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


def shown():
    model = window.sidebar._model
    return [model.get_item(n).get_item().label for n in range(model.get_n_items())]


def row(label):
    model = window.sidebar._model
    return next(model.get_item(n) for n in range(model.get_n_items()) if model.get_item(n).get_item().label == label)


def selected():
    item = window.sidebar._selection.get_selected_item()
    return item and item.get_item().label


HOME = Path(tempfile.mkdtemp()) / "Harbour stories"


def test_library_lists_folders_and_drafts():
    (HOME / "Older").mkdir(parents=True)
    for name, text in (("The Last Ferry", STORY), ("Moorings", "# Moorings\n\nEleven, and one more.\n"),
                       ("A Lamp for Ines", "# A Lamp for Ines\n\n## The east lamp\n\nIt went out twice.\n"),
                       ("Older/Page 10", "ten"), ("Older/Page 9", "nine")):
        (HOME / f"{name}.md").write_text(text)
    (HOME / "photo.png").write_text("")
    window.activate_action("win.library")
    settle(0.3)
    window.sidebar.include(HOME)
    wait(lambda: "Moorings" in shown())
    assert shown() == ["Drafts", "A loose thought", "Harbour stories", "Older", "A Lamp for Ines", "Moorings",
                       "The Last Ferry"], shown()
    row("Older").set_expanded(True)
    wait(lambda: "Page 10" in shown())
    assert shown()[4:6] == ["Page 9", "Page 10"]
    row("Older").set_expanded(False)
    window.sidebar.emit("open-file", str(HOME / "The Last Ferry.md"), -1, -1)
    wait(lambda: selected() == "The Last Ferry")
    for theme in ("light", "dark"):
        settings.set_string("appearance", theme)
        settle(0.4)
        window.toasts.dismiss_all()
        settle(0.5)
        picture(window, SHOTS / f"8-library-{theme}.png")
    settings.set_string("appearance", "light")


def test_library_follows_changes_on_disk():
    for _ in range(20):  # each save makes a file that is gone at once
        page.buffer.insert_at_cursor("x")
        assert window.session.flush()
    for _ in range(20):
        page.buffer.undo()
    window.session.flush()
    settle(0.4)
    (HOME / "New arrival.md").write_text("hello")
    wait(lambda: "New arrival" in shown())
    (HOME / "New arrival.md").unlink()
    wait(lambda: "New arrival" not in shown())
    settings.set_string("library-sort", "changed")
    os.utime(HOME / "Moorings.md", (time.time() + 60,) * 2)
    settle(0.5)
    settings.set_string("library-sort", "name")
    settings.set_string("library-sort", "changed")
    wait(lambda: "Moorings" in shown())
    assert shown().index("Moorings") < shown().index("A Lamp for Ines")
    settings.set_string("library-sort", "name")
    wait(lambda: "Moorings" in shown())


def test_search_opens_the_right_place():
    window.activate_action("win.search")
    window.sidebar.search.set_text("east lamp")
    wait(lambda: window.sidebar.stack.get_visible_child_name() == "results")
    found = [window.sidebar._found.get_item(n).result for n in range(window.sidebar._found.get_n_items())]
    assert [f.title for f in found[:1]] == ["The east lamp"] and any(f.title == "The Last Ferry" for f in found), found
    picture(window, SHOTS / "9-search.png")
    window.sidebar._open_result(next(n for n, f in enumerate(found) if f.title == "The Last Ferry"))
    settle(0.3)
    assert page.buffer.get_text(*page.buffer.get_selection_bounds(), True) == "east lamp"
    window.sidebar.search.set_text("zzzz")
    wait(lambda: window.sidebar.stack.get_visible_child_name() == "nothing")
    window.sidebar.finish()
    settle(0.2)
    assert window.sidebar.stack.get_visible_child_name() == "tree" and window.split.get_show_sidebar()


def test_search_hides_the_sidebar_again():
    window.activate_action("win.library")
    window.activate_action("win.search")
    assert window.split.get_show_sidebar()
    window.sidebar.finish()
    assert not window.split.get_show_sidebar()
    window.activate_action("win.library")


def test_renaming():
    page.buffer.place_cursor(page.buffer.get_end_iter())
    page.buffer.insert_at_cursor("Unsaved words.\n")
    window.rename(HOME / "The Last Ferry.md", HOME / "First Boat.md")
    assert (HOME / "First Boat.md").read_text().endswith("Unsaved words.\n")
    assert window.heading.get_title() == "First Boat" and not (HOME / "The Last Ferry.md").exists()
    window.rename(HOME / "First Boat.md", HOME / "Moorings.md")
    assert "Eleven" in (HOME / "Moorings.md").read_text() and window.session.path == HOME / "First Boat.md"
    window.rename(HOME, HOME.with_name("Tales"))
    assert window.session.path == HOME.with_name("Tales") / "First Boat.md"
    page.buffer.insert_at_cursor("More.")
    assert window.session.flush()
    window.rename(HOME.with_name("Tales"), HOME)
    settle(0.6)
    assert window.session.path == HOME / "First Boat.md" and not window.session.is_draft
    os.rename(HOME / "First Boat.md", HOME / "Second Boat.md")  # by another program
    wait(lambda: window.session.path == HOME / "Second Boat.md")
    page.buffer.insert_at_cursor(" Again.")
    assert window.session.flush() and (HOME / "Second Boat.md").read_text().endswith("More. Again.")


def test_new_page_in_a_folder():
    window.new_page_in(HOME)
    assert window.session.path == HOME / "Untitled.md" and not window.session.is_draft
    window.new_page_in(HOME)
    assert window.session.path == HOME / "Untitled 2.md"


def test_trash():
    window.trash(HOME / "Untitled 2.md", "Untitled 2")
    assert not (HOME / "Untitled 2.md").exists() and window.session.is_draft
    window.trash(HOME / "missing.md", "missing")
    assert window.open_path(HOME / "Second Boat.md")
    settle(0.6)
    assert window.session.path == HOME / "Second Boat.md"


def test_narrow_window():
    window.set_default_size(400, 640)
    settle(0.6)
    assert window.split.get_collapsed() and window.get_width() == 400, window.get_width()
    window.split.set_show_sidebar(False)
    settle(0.5)
    picture(window, SHOTS / "10-narrow.png")
    window.set_default_size(1000, 740)
    settle(0.5)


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
