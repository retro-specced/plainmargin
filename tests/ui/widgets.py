"""Tests of the page and autosave. Run through run.sh after ./run --build-only."""

import tempfile
from pathlib import Path

from helpers import run, settle, wait
from gi.repository import Adw, Gdk, GLib, GObject, Graphene, Gtk

from plainmargin.core import paths
from plainmargin.core.session import Session
from plainmargin.editor import spelling
from plainmargin.editor.markdown import LABELS
from plainmargin.editor.page import Page

Adw.init()
WINDOW = Gtk.Window(default_width=1000, default_height=700)
WINDOW.present()


def page(text="", cursor=None, **settings):
    view = Page()
    WINDOW.set_child(Gtk.ScrolledWindow(child=view))
    for name, value in settings.items():
        view.set_property(name, value)
    view.open_text(text)
    if cursor is not None:
        view.buffer.place_cursor(view.buffer.get_iter_at_offset(cursor))
    settle(0.05)
    return view


def looks(view, text):
    """Names of the styles on the first place where some text appears."""
    place = view.buffer.get_iter_at_offset(view.text.index(text))
    names = {name for name, tag in view._tags.items() if place.has_tag(tag)}
    return names | ({"dim"} if place.has_tag(view._dim) else set())


def bright(view):
    """The text that is not faded."""
    place, out = view.buffer.get_start_iter(), ""
    while not place.is_end():
        if not place.has_tag(view._dim):
            out += place.get_char()
        place.forward_char()
    return out


def fresh_styles(view):
    """What the styles would be if the text had just been opened."""
    return tags(page(view.text))


def tags(view):
    out, place = [], view.buffer.get_start_iter()
    while not place.is_end():
        if place.get_char() != "\n":
            out.append(frozenset(n for n, t in view._tags.items() if place.has_tag(t)))
        place.forward_char()
    return out


def test_styles():
    view = page("# Title\n\nSome *soft* and **strong** `code`.\n\n- item\n")
    assert looks(view, "# ") == {"mark"} and looks(view, "Title") == {"heading"}
    assert looks(view, "soft") == {"em"} and looks(view, "strong") == {"strong"}
    assert looks(view, "- item") == {"bullet"} and looks(view, "item") == set()


def test_styles_follow_edits():
    view = page("one *two* three\n\nplain\n\n```\n# code\n```\n\n# end")
    for offset, remove, insert in ((4, 1, ""), (0, 0, "# "), (2, 0, "\n"), (8, 3, "**x**\n> q"), (0, 5, ""),
                                   (12, 0, "```\n"), (12, 4, ""), (3, 9, "\n\n\n")):
        at = view.buffer.get_iter_at_offset
        if remove:
            view.buffer.delete(at(offset), at(offset + remove))
        if insert:
            view.buffer.insert(at(offset), insert)
        assert tags(view) == fresh_styles(view), view.text
    while view.buffer.get_can_undo():
        view.buffer.undo()
        assert tags(view) == fresh_styles(view), view.text


def test_enter_and_tab_in_lists():
    view = page("- one", 5)
    assert view.press_enter() and view.text == "- one\n- "
    assert view.press_enter() and view.text == "- one\n"
    view.buffer.undo()
    view.buffer.undo()
    assert view.text == "- one"
    view = page("- one", 5)
    assert view._shift_item(back=False) and view.text == "    - one"
    assert view._shift_item(back=True) and view.text == "- one"
    assert not page("plain", 5).press_enter()


def test_formatting():
    view = page("make this bold", 6)
    view.toggle("**")
    assert view.text == "make **this** bold"
    view.toggle("**")
    assert view.text == "make this bold"
    view = page("- one\n\n- two")
    view.buffer.select_range(*view.buffer.get_bounds())
    view.toggle("*")
    assert view.text == "- *one*\n\n- *two*"
    view.buffer.undo()
    assert view.text == "- one\n\n- two"


def test_focus_on_a_sentence():
    text = "First one. Second one.\n\nAnother part.\n\n- item one\n- item two"
    view = page(text, 12, focus_mode="sentence")
    assert bright(view).strip() == "Second one."
    view.buffer.place_cursor(view.buffer.get_iter_at_offset(text.index("item two")))
    assert bright(view).strip() == "- item two"
    view.buffer.insert_at_cursor("new ")
    assert bright(view).strip() == "- new item two"
    view.focus_mode = "paragraph"
    view.buffer.place_cursor(view.buffer.get_start_iter())
    assert bright(view).strip() == "First one. Second one."
    view.focus_mode = "off"
    assert bright(view) == view.text


def test_focus_survives_pasting_and_undo():
    view = page("One. Two.\n\nThree.", 6, focus_mode="sentence")
    view.buffer.insert_at_cursor("A.\n\nB. C.\n\nD")
    assert bright(view).strip() == "Dwo."
    view.buffer.undo()
    assert len(bright(view).strip()) < len(view.text)


def middle(view):
    place = view.get_iter_location(view._cursor())
    return view.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, 0, place.y)[1] + place.height / 2


def test_typewriter_keeps_the_line_in_the_middle():
    view = page("\n\n".join(f"Paragraph {n} with some words in it." for n in range(200)), 0, typewriter=True)
    settle(0.3)
    centre = view.get_height() / 2
    assert abs(middle(view) - centre) <= 2, "at the start"
    for offset in (2500, len(view.text)):
        view.buffer.place_cursor(view.buffer.get_iter_at_offset(offset))
        settle(0.4)
        assert abs(middle(view) - centre) <= 2, "after moving"
        for _ in range(30):
            view.buffer.insert_at_cursor("more words ")
        settle(0.4)
        assert abs(middle(view) - centre) <= 2, "after typing past the end of a line"


def test_layout_and_labels():
    view = page("# Title\n\ntext")
    assert view._show_labels and view.get_left_margin() > 96
    wide = view.get_left_margin()
    view.margin_labels = False
    settle()
    assert not view._show_labels and view.get_left_margin() < wide


def test_labels_are_repainted_in_full():
    """Pixels outside the area GTK knows about stay behind when a label goes away."""
    view = page("one")
    for size in (12, 15, 17, 18, 22, 27, 32):
        view.text_size = size
        settle(0.02)
        for label in ("Now", *LABELS.values()):
            for colour in ("accent", "mark", "dim"):
                snapshot = Gtk.Snapshot()
                snapshot.translate(Graphene.Point().init(0, 60))
                view._draw_label(snapshot, label, 0, colour)
                node = snapshot.to_node()
                known = node.get_bounds()
                top, bottom = known.get_y(), known.get_y() + known.get_height()
                texture = WINDOW.get_renderer().render_texture(node, Graphene.Rect().init(0, 0, 1000, 200))
                data, stride = Gdk.TextureDownloader.new(texture).download_bytes()
                rows = [n for n in range(200) if any(data.get_data()[n * stride:(n + 1) * stride])]
                assert top - 1 < rows[0] and rows[-1] + 1 < bottom + 1, (label, size, colour)
                # and there is room to spare around the letters themselves
                assert len(rows) >= view._labels[label].get_pixel_size()[1] + 4


def test_find_and_replace():
    view = page("cat dog cat dog cat", 0)
    view.find("cat")
    wait(lambda: view.search.get_occurrences_count() == 3)
    settle(0.2)
    assert any(t.props.background_set for t in view.buffer.get_iter_at_offset(17).get_tags()), "matches show"
    view.find_next()
    assert view.buffer.get_selection_bounds()[0].get_offset() == 8
    view.replace("cow")
    assert view.text == "cat dog cow dog cat"
    assert view.replace_all("x") == 2 and view.text == "x dog cow dog x"
    view.buffer.undo()
    assert view.text == "cat dog cow dog cat"


def marked(view, check):
    """The words shown as misspelled."""
    tag, place, found = check.adapter.get_tag(), view.buffer.get_start_iter(), []
    while place.has_tag(tag) or place.forward_to_tag_toggle(tag):
        start = place.copy()
        place.forward_to_tag_toggle(tag)
        found.append(view.buffer.get_text(start, place, True))
    return found


class Settings(GObject.Object):
    """Stands in for the saved settings."""
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST | GObject.SignalFlags.DETAILED, None, (str,))}

    def __init__(self, **values):
        super().__init__()
        self.values = {"spell-check": True, "spell-language": "en_GB", **values}

    def get(self, key):
        return self.values[key]

    get_string = get_boolean = get

    def set(self, key, value):
        if self.values[key] != value:
            self.values[key] = value
            self.emit(f"changed::{key}", key)

    set_string = set_boolean = set


def test_spelling():
    if not spelling.Spelling:
        print("     skipped, libspelling is not installed")
        return
    text = ("---\ntitel: x\n---\n\n# A hedding\n\nThe colour is wrogn, `wrogn` and https://wrogn.example/xyzzq.\n\n"
            "[a linkk](https://exmaple.org/qwrt) **bolld** _slannt_ wrd`x`\n\n```\nzzqx wrogn\n```\n\nend")
    settings, view = Settings(), page(text)
    view.buffer.place_cursor(view.buffer.get_end_iter())
    check = spelling.SpellCheck(view, settings)
    wait(lambda: marked(view, check))
    settle(0.3)
    assert marked(view, check) == ["hedding", "wrogn", "linkk", "bolld", "slannt", "wrd"], marked(view, check)
    settings.set("spell-language", "en_US")
    wait(lambda: "colour" in marked(view, check))
    check.adapter.set_language("en_GB")
    assert settings.values["spell-language"] == "en_GB"
    settings.set("spell-check", False)
    settle(0.2)
    assert marked(view, check) == []
    settings.set("spell-check", True)
    wait(lambda: "wrogn" in marked(view, check))
    # code that stops being code is checked, and the other way round
    fence = view.text.index("```\nzzqx")
    at = view.buffer.get_iter_at_offset
    view.buffer.delete(at(fence), at(fence + 4))
    wait(lambda: "zzqx" in marked(view, check))
    view.buffer.insert(at(fence), "```\n")
    wait(lambda: "zzqx" not in marked(view, check))


def test_spelling_suggestions():
    if not spelling.Spelling:
        return
    view = page("We recieve it. ")
    check = spelling.SpellCheck(view, Settings())
    view.buffer.place_cursor(view.buffer.get_iter_at_offset(5))
    settle(0.3)
    view.emit("menu-wanted")
    settle(0.2)
    offered = []

    def walk(menu):
        for n in range(menu.get_n_items()):
            target = menu.get_item_attribute_value(n, "target", None)
            action = menu.get_item_attribute_value(n, "action", None)
            if action and action.unpack() == "spelling.correct":
                offered.append(target.unpack())
            for kind in ("section", "submenu"):
                if inner := menu.get_item_link(n, kind):
                    walk(inner)
    walk(view.get_extra_menu())
    assert "receive" in offered, offered
    view.activate_action("spelling.correct", GLib.Variant("s", "receive"))
    assert view.text == "We receive it. "
    view.buffer.undo()
    assert view.text == "We recieve it. "


def session(data=None):
    folder = Path(tempfile.mkdtemp())
    path = folder / "note.md"
    view = page()
    found = Session(view)
    if data is not None:
        path.write_bytes(data)
        found.open(path)
    return view, found, path


def kept(data):
    return sum(p.read_bytes() == data for p in paths.versions().rglob("*.md"))


def test_autosave():
    before = kept(b"one\r\n")
    view, doc, path = session(b"one\r\n")
    view.buffer.insert_at_cursor("new ")
    assert path.read_bytes() == b"one\r\n"
    wait(lambda: not doc.dirty)
    assert path.read_bytes() == b"new one\r\n"
    assert kept(b"one\r\n") == before + 1
    view.buffer.insert_at_cursor("x")
    assert doc.flush() and path.read_bytes() == b"new xone\r\n"


def test_opening_changes_nothing():
    view, doc, path = session(b"* a\r\n*   b  \n")
    before = path.stat().st_mtime_ns
    assert not doc.dirty and doc.leave() and path.stat().st_mtime_ns == before


def test_reload_when_nothing_is_unsaved():
    view, doc, path = session(b"one two")
    view.buffer.place_cursor(view.buffer.get_iter_at_offset(4))
    path.write_bytes(b"one two three")
    wait(lambda: view.text == "one two three")
    assert not doc.dirty and view.buffer.props.cursor_position == 4


def test_conflict_keeps_both():
    for mine, now, other in ((True, b"my old", b"theirs"), (False, b"theirs", b"my old")):
        view, doc, path = session(b"old")
        before = kept(other)
        asked = []
        doc.connect("conflict", lambda _: asked.append(1))
        view.buffer.insert_at_cursor("my ")
        path.write_bytes(b"theirs")
        wait(lambda: asked)
        assert path.read_bytes() == b"theirs" and not doc.flush()
        doc.settle_conflict(keep_mine=mine)
        assert doc.flush() and path.read_bytes() == now and view.text.encode() == now
        assert kept(other) == before + 1


def test_deleted_file_becomes_a_draft():
    view, doc, path = session(b"precious")
    path.unlink()
    wait(lambda: doc.is_draft and not doc.dirty)
    assert not path.exists() and doc.path.read_bytes() == b"precious"


def test_drafts():
    view, doc, path = session()
    doc.new()
    assert doc.leave() and not doc.path.exists()
    view.buffer.insert_at_cursor("idea")
    assert doc.flush() and doc.path.read_bytes() == b"idea"
    draft = doc.path
    doc.save_as(path)
    assert path.read_bytes() == b"idea" and not draft.exists() and not doc.is_draft
    doc.new()
    view.buffer.insert_at_cursor("gone")
    doc.flush()
    view.buffer.set_text("")
    assert doc.leave() and not doc.path.exists()


def test_read_only_file():
    view, doc, path = session(b"caf\xe9")
    assert doc.locked and not view.get_editable()
    view.toggle("**")
    assert doc.leave() and path.read_bytes() == b"caf\xe9"


def test_failed_save_is_reported_and_tried_again():
    view, doc, path = session(b"one")
    path.parent.chmod(0o555)
    try:
        view.buffer.insert_at_cursor("two ")
        assert not doc.flush() and doc.problem and not doc.leave()
    finally:
        path.parent.chmod(0o755)
    assert doc.flush() and not doc.problem and path.read_bytes() == b"two one"


run({name: test for name, test in list(globals().items()) if name.startswith("test_")})
