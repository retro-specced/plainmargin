"""The page: a text view that styles Markdown in place and draws the margin."""

from gi.repository import Adw, Gdk, GLib, GObject, Graphene, Gtk, GtkSource, Pango

from .. import RESOURCE
from . import edits, markdown, sentences

LIGHT = {"paper": "#ffffff", "ink": "#1b1b1f", "mark": "#66666f", "dim": "#a0a0a8", "accent": "#c81e2d", "rule": "#e2e2e6"}
DARK = {"paper": "#17171a", "ink": "#e8e6e3", "mark": "#a0a0aa", "dim": "#5d5d67", "accent": "#ff6670", "rule": "#33333a"}
GAP = 18  # between the margin line and the text
LABELS = 96  # room for a label beside the line
NARROWEST = 44  # characters to a line before the labels give up their room
EDGE = 24
INDENT = 4


def _rgba(colour: str) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    rgba.parse(colour)
    return rgba


class Page(GtkSource.View):
    __gtype_name__ = "PlainmarginPage"
    __gsignals__ = {
        "edited": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "typed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "menu-wanted": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }
    line_width = GObject.Property(type=int, default=64)
    text_size = GObject.Property(type=int, default=17)
    margin_labels = GObject.Property(type=bool, default=True)
    focus_mode = GObject.Property(type=str, default="off")  # off, sentence or paragraph
    typewriter = GObject.Property(type=bool, default=False)

    def __init__(self):
        buffer = GtkSource.Buffer(highlight_syntax=False, highlight_matching_brackets=False)
        buffer.set_style_scheme(None)
        super().__init__(buffer=buffer, wrap_mode=Gtk.WrapMode.WORD_CHAR, auto_indent=False,
                         indent_width=INDENT, tab_width=INDENT, insert_spaces_instead_of_tabs=True,
                         top_margin=54, bottom_margin=120, hexpand=True, vexpand=True)
        self.add_css_class("page")
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Document"])
        self.buffer = buffer
        self.lines: list[str] = [""]
        self.kinds: list[str] = [""]
        self._active: tuple | None = None  # marks around the text in focus
        self._active_line = 0
        self._following = True  # off after a click, until the next key
        self._composing = False
        self._settling = 0
        self._labels: dict = {}

        make = buffer.create_tag
        self._tags = {
            "heading": make(None, weight=Pango.Weight.SEMIBOLD), "strong": make(None, weight=Pango.Weight.SEMIBOLD),
            "em": make(None, style=Pango.Style.ITALIC), "strike": make(None, strikethrough=True),
            "code": make(None), "link": make(None, underline=Pango.Underline.SINGLE),
            "address": make(None, underline=Pango.Underline.SINGLE),
            "done": make(None, strikethrough=True), "mark": make(None), "aside": make(None),
            "bullet": make(None)}
        # Spell checkers look for this name.
        self._unchecked = make("gtksourceview:context-classes:no-spell-check")
        self._dim = make(None)  # made last, so it wins over the others
        self._font = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(self.get_display(), self._font,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self._style = Adw.StyleManager.get_default()
        self._style.connect("notify::dark", lambda *_: self._set_colours())
        self._glide = Adw.TimedAnimation(widget=self, value_from=0, value_to=0, duration=140,
                                         easing=Adw.Easing.EASE_OUT_CUBIC,
                                         target=Adw.CallbackAnimationTarget.new(self._scroll_to))
        self.search = GtkSource.SearchContext(
            buffer=buffer, settings=GtkSource.SearchSettings(wrap_around=True), highlight=False)
        self._schemes = GtkSource.StyleSchemeManager(search_path=[f"resource://{RESOURCE}/schemes/"])
        self._set_colours()  # gives the search a style before it may highlight
        self.search.set_highlight(True)
        self._set_font()

        buffer.connect("changed", self._on_changed)
        buffer.connect("notify::cursor-position", lambda *_: self._on_moved())
        self.connect("preedit-changed", lambda _, text: setattr(self, "_composing", bool(text)))
        self.connect("notify::text-size", lambda *_: self._set_font())
        for name in ("line-width", "margin-labels", "typewriter"):
            self.connect(f"notify::{name}", lambda *_: self._refit())
        self.connect("notify::focus-mode", lambda *_: self._refocus())
        self.connect("notify::vadjustment", lambda *_: self._watch_height())
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        click = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self._on_click)
        self.add_controller(click)

    def _on_click(self, gesture, _times, x, y):
        self._following = False
        if gesture.get_current_button() == Gdk.BUTTON_SECONDARY:
            # The menu is about the word under the pointer, so the cursor goes there,
            # unless the click is on a selection.
            place = self.get_iter_at_location(*self.window_to_buffer_coords(
                Gtk.TextWindowType.WIDGET, int(x), int(y)))[1]
            selected = self.buffer.get_selection_bounds()
            if not selected or not place.in_range(*selected):
                self.buffer.place_cursor(place)
            self.emit("menu-wanted")

    # Text

    @property
    def text(self) -> str:
        return self.buffer.get_text(*self.buffer.get_bounds(), True)

    def open_text(self, text: str, cursor: int = 0):
        """Show another document. This cannot be undone."""
        self.buffer.begin_irreversible_action()
        self.buffer.set_text(text)
        self.buffer.end_irreversible_action()
        self._following = True
        self.buffer.place_cursor(self.buffer.get_iter_at_offset(cursor))
        self._settle()

    def line_at(self, share: float) -> float:
        """Which line is some way down the window, with a fraction for the place in it."""
        view = self.get_visible_rect()
        place = view.y + view.height * share
        start = self.get_line_at_y(int(place))[0]
        top, height = self.get_line_yrange(start)
        return start.get_line() + max(0.0, min(1.0, (place - top) / max(1, height)))

    def reveal(self, start: int, end: int):
        """Select a place in the text and bring it into view."""
        at = self.buffer.get_iter_at_offset
        self._following = True
        self.buffer.select_range(at(end), at(start))
        if not self.typewriter:
            # Waits for the layout, which decides where the place is.
            GLib.idle_add(lambda: self.scroll_to_mark(self.buffer.get_insert(), 0, True, 0, 0.3) and False)

    def replace_text(self, text: str):
        """Take in a newer version of the same document, keeping the cursor near its place."""
        cursor = self.buffer.props.cursor_position
        self.buffer.begin_user_action()
        self.buffer.delete(*self.buffer.get_bounds())
        self.buffer.insert(self.buffer.get_start_iter(), text)
        self.buffer.end_user_action()
        self.buffer.place_cursor(self.buffer.get_iter_at_offset(min(cursor, len(text))))

    def _at(self, line: int, column: int = 0) -> Gtk.TextIter:
        return self.buffer.get_iter_at_line_offset(line, column)[1]

    def _cursor(self) -> Gtk.TextIter:
        return self.buffer.get_iter_at_mark(self.buffer.get_insert())

    # Styling

    def _on_changed(self, _buffer):
        lines = markdown.split(self.text)
        kinds = markdown.classify(lines)
        old_lines, old_kinds = self.lines, self.kinds
        self.lines, self.kinds = lines, kinds
        shorter = min(len(old_lines), len(lines))
        first = same = 0
        while first < shorter and old_lines[first] == lines[first] and old_kinds[first] == kinds[first]:
            first += 1
        while (same < shorter - first and old_lines[-1 - same] == lines[-1 - same]
               and old_kinds[-1 - same] == kinds[-1 - same]):
            same += 1
        last = min(len(lines) - 1, len(lines) - same)
        # Text that moved to another line is restyled too, as an edit can carry
        # the look of its neighbours over a line break.
        for line in range(max(0, first - 1), last + 1):
            self._restyle(line)
        if self.focus_mode != "off":
            self.buffer.apply_tag(self._dim, self._at(max(0, first - 1)),
                                  self._line_end(last))
            self._focus()
        self.queue_draw()
        self.emit("edited")

    def _line_end(self, line: int) -> Gtk.TextIter:
        end = self._at(line)
        if not end.ends_line():
            end.forward_to_line_end()
        return end

    def _restyle(self, line: int):
        start, end = self._at(line), self._line_end(line)
        end.forward_char()
        for tag in (*self._tags.values(), self._unchecked):
            self.buffer.remove_tag(tag, start, end)
        for begin, finish, style in markdown.spans(self.lines[line], self.kinds[line]):
            if finish > begin:
                begin, finish = self._at(line, begin), self._at(line, finish)
                self.buffer.apply_tag(self._tags[style], begin, finish)
                if style in markdown.NOT_WORDS:
                    self.buffer.apply_tag(self._unchecked, begin, finish)

    def _set_colours(self):
        self.colours = DARK if self._style.get_dark() else LIGHT
        for name, colour in (("mark", "mark"), ("aside", "mark"), ("bullet", "accent"), ("done", "mark"), ("code", "ink"),
                             ("link", "ink"), ("address", "ink")):
            self._tags[name].props.foreground_rgba = _rgba(self.colours[colour])
        for name in ("link", "address"):
            self._tags[name].props.underline_rgba = _rgba(self.colours["dim"])
        self._dim.props.foreground_rgba = _rgba(self.colours["dim"])
        # The library only takes this colour from a scheme of its own.
        scheme = self._schemes.get_scheme(f"plainmargin-match-{'dark' if self._style.get_dark() else 'light'}")
        self.search.set_match_style(scheme.get_style("search-match"))
        self._labels.clear()
        self.queue_draw()

    def _set_font(self):
        self._font.load_from_string(
            f"textview.page {{ font-size: {self.text_size}px; }}")
        self._refit()

    # Layout

    def _refit(self):
        self._labels.clear()
        self.queue_allocate()
        self._settle()

    def do_size_allocate(self, width, height, baseline):
        layout = self.create_pango_layout("0" * 20)
        letter = layout.get_size()[0] / 20 / Pango.SCALE
        room = width - LABELS - GAP - 2 * EDGE
        self._show_labels = self.margin_labels and room >= min(self.line_width, NARROWEST) * letter
        beside = GAP + (LABELS if self._show_labels else 0)
        column = min(round(self.line_width * letter), max(1, width - beside - 2 * EDGE))
        left = max(EDGE, (width - column - beside) // 2) + beside
        right = max(EDGE, width - left - column)
        top, bottom = (height // 2, height // 2) if self.typewriter else (54, 120)
        for name, value in (("left_margin", left), ("right_margin", right),
                            ("top_margin", top), ("bottom_margin", bottom)):
            if self.get_property(name) != value:
                self.set_property(name, value)
        GtkSource.View.do_size_allocate(self, width, height, baseline)

    def do_snapshot_layer(self, layer, snapshot):
        if layer == Gtk.TextViewLayer.BELOW_TEXT:
            self._draw_margin(snapshot)
        GtkSource.View.do_snapshot_layer(self, layer, snapshot)

    def _draw_margin(self, snapshot):
        view = self.get_visible_rect()
        line = self.get_line_at_y(view.y)[0].get_line()
        focused = self.focus_mode != "off"
        edge = self.get_left_margin() - GAP
        while line < len(self.kinds):
            first, last = markdown.block(self.kinds, line)
            top, _height = self.get_line_yrange(self._at(first))
            if top > view.y + view.height:
                break
            if self.kinds[line]:
                low, height = self.get_line_yrange(self._at(last))
                now = focused and first <= self._active_line <= last
                colour = _rgba(self.colours["accent" if now else "rule"])
                # Kept short, as shapes far outside the window are lost.
                start = max(top, view.y - 10)
                end = min(low + height, view.y + view.height + 10)
                snapshot.append_color(colour, Graphene.Rect().init(edge, start, 1, end - start))
                if self._show_labels:
                    label = "Now" if now else markdown.LABELS.get(markdown.GROUPS[self.kinds[first]])
                    if label:
                        self._draw_label(snapshot, label, first, "accent" if now else "dim" if focused else "mark")
            line = last + 1

    def _draw_label(self, snapshot, text: str, line: int, colour: str):
        layout = self._labels.get(text)
        if layout is None:
            layout = self._labels[text] = self.create_pango_layout(text)
            font = Pango.FontDescription("IBM Plex Sans")
            font.set_absolute_size(max(12, round(self.text_size * 0.76)) * Pango.SCALE)
            layout.set_font_description(font)
        width, height = layout.get_pixel_size()
        place = self.get_iter_location(self._at(line))
        body = self.get_pango_context().get_metrics(None)
        baseline = place.y + (place.height - (body.get_ascent() + body.get_descent()) / Pango.SCALE) / 2 \
            + body.get_ascent() / Pango.SCALE
        snapshot.save()
        snapshot.translate(Graphene.Point().init(self.get_left_margin() - GAP - 18 - width,
                                                 round(baseline - layout.get_baseline() / Pango.SCALE)))
        # GTK repaints only the area it thinks has changed, and letters can reach
        # a pixel beyond the area it works out for them. Paper behind the label
        # makes that area large enough. Its size depends on the colour, so that a
        # label which only changes colour is repainted in full as well.
        spare = 2 + ("accent", "mark", "dim").index(colour)
        snapshot.append_color(_rgba(self.colours["paper"]), Graphene.Rect().init(
            -spare, -spare, width + 2 * spare, height + 2 * spare))
        snapshot.append_layout(layout, _rgba(self.colours[colour]))
        snapshot.restore()

    # Focus

    def _unit(self) -> tuple[Gtk.TextIter, Gtk.TextIter]:
        """What stays bright: the sentence or paragraph at the cursor."""
        cursor = self._cursor()
        line = cursor.get_line()
        kind = markdown.GROUPS.get(self.kinds[line])
        first, last = (line, line) if kind in ("list", "task") else markdown.block(self.kinds, line)
        start, end = self._at(first), self._line_end(last)
        if self.focus_mode == "sentence" and kind in ("p", "quote", "list", "task"):
            begin, finish = sentences.around(self.buffer.get_text(start, end, True),
                                             cursor.get_offset() - start.get_offset())
            end = self.buffer.get_iter_at_offset(start.get_offset() + finish)
            start.forward_chars(begin)
        return start, end

    def _focus(self):
        start, end = self._unit()
        if self._active:
            self.buffer.apply_tag(self._dim, *(self.buffer.get_iter_at_mark(m) for m in self._active))
            for mark, place in zip(self._active, (start, end)):
                self.buffer.move_mark(mark, place)
        else:
            self.buffer.apply_tag(self._dim, *self.buffer.get_bounds())
            self._active = (self.buffer.create_mark(None, start, True), self.buffer.create_mark(None, end, False))
        self.buffer.remove_tag(self._dim, start, end)
        self._active_line = self._cursor().get_line()

    def _refocus(self):
        if self._active:
            for mark in self._active:
                self.buffer.delete_mark(mark)
            self._active = None
        self.buffer.remove_tag(self._dim, *self.buffer.get_bounds())
        if self.focus_mode != "off":
            self._focus()
        self.queue_draw()

    def _on_moved(self):
        # While text is changing the lines are out of date; _on_changed follows.
        if self.buffer.get_line_count() != len(self.lines):
            return
        if self.focus_mode != "off":
            self._focus()
            self.queue_draw()
        self._centre()

    # Typewriter scrolling

    def _watch_height(self):
        adjustment = self.get_vadjustment()
        if adjustment:
            adjustment.connect("changed", lambda *_: self._settle())

    def _settle(self):
        """Centre again once the text has been laid out."""
        if not self._settling:
            self._settling = GLib.idle_add(self._settled, priority=GLib.PRIORITY_HIGH_IDLE + 15)

    def _settled(self):
        self._settling = 0
        self._centre(glide=False)
        return GLib.SOURCE_REMOVE

    def _centre(self, *, glide: bool = True):
        adjustment = self.get_vadjustment()
        if not self.typewriter or not self._following or not adjustment or not self.get_height():
            return
        place = self.get_iter_location(self._cursor())
        target = place.y + place.height / 2 + self.get_top_margin() - self.get_height() / 2
        target = max(0, min(target, adjustment.get_upper() - adjustment.get_page_size()))
        playing = self._glide.get_state() == Adw.AnimationState.PLAYING
        if playing and abs(self._glide.get_value_to() - target) < 1:
            return
        distance = abs(target - adjustment.get_value())
        if glide and 1 < distance < self.get_height():
            self._glide.set_value_from(adjustment.get_value())
            self._glide.set_value_to(target)
            self._glide.play()
        elif distance >= 1:
            self._glide.pause()
            adjustment.set_value(target)

    def _scroll_to(self, value: float):
        self.get_vadjustment().set_value(value)

    # Keys and formatting

    def _on_key(self, _controller, key, _code, state):
        self._following = True
        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        if not modifiers & ~Gdk.ModifierType.SHIFT_MASK and (
                Gdk.keyval_to_unicode(key) or key in (Gdk.KEY_BackSpace, Gdk.KEY_Delete)):
            self.emit("typed")
        if self._composing or not self.get_editable() or self.buffer.get_has_selection():
            return Gdk.EVENT_PROPAGATE
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not modifiers:
            return self.press_enter()
        if key in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            return self._shift_item(back=key == Gdk.KEY_ISO_Left_Tab or bool(modifiers))
        return Gdk.EVENT_PROPAGATE

    def press_enter(self) -> bool:
        cursor = self._cursor()
        line = cursor.get_line()
        if self.kinds[line] not in ("ul", "ol", "task", "quote"):
            return False
        result = edits.new_line(self.lines[line], cursor.get_line_offset())
        if result is None:
            return False
        self._apply(line, result)
        self.scroll_mark_onscreen(self.buffer.get_insert())
        return True

    def _shift_item(self, back: bool) -> bool:
        line = self._cursor().get_line()
        if self.kinds[line] not in ("ul", "ol", "task"):
            return False
        text = self.lines[line]
        spaces = min(INDENT, len(text) - len(text.lstrip(" ")))
        self.buffer.begin_user_action()
        if not back:
            self.buffer.insert(self._at(line), " " * INDENT)
        elif spaces:
            self.buffer.delete(self._at(line), self._at(line, spaces))
        self.buffer.end_user_action()
        return True

    def _apply(self, line: int, result: edits.Result, *, select: bool = True):
        base = self._at(line).get_offset()
        at = self.buffer.get_iter_at_offset
        self.buffer.begin_user_action()
        for position, remove, insert in reversed(result.edits):
            if remove:
                self.buffer.delete(at(base + position), at(base + position + remove))
            if insert:
                self.buffer.insert(at(base + position), insert)
        self.buffer.end_user_action()
        if select:
            self.buffer.select_range(at(base + result.end), at(base + result.start))

    def toggle(self, mark: str):
        self._format(lambda line, start, end: edits.toggle(line, start, end, mark))

    def insert_link(self):
        if self._selection()[0].get_line() == self._selection()[1].get_line():
            self._format(edits.link)

    def _selection(self):
        found = self.buffer.get_selection_bounds()
        return found if found else (self._cursor(), self._cursor())

    def _format(self, change):
        if not self.get_editable():
            return
        start, end = self._selection()
        first, last = start.get_line(), end.get_line()
        begin, finish = start.get_line_offset(), end.get_line_offset()
        if first == last:
            if self.kinds[first] not in ("code", "fence", "front"):
                begin = max(begin, markdown.prefix(self.lines[first], self.kinds[first]))
                self._apply(first, change(self.lines[first], begin, max(begin, finish)))
            return
        self.buffer.begin_user_action()
        for line in range(last, first - 1, -1):
            text, kind = self.lines[line], self.kinds[line]
            left = max(begin if line == first else 0, markdown.prefix(text, kind))
            right = finish if line == last else len(text)
            if text[left:right].strip() and kind not in ("code", "fence", "front"):
                self._apply(line, change(text, left, right), select=False)
        self.buffer.end_user_action()

    # Finding

    def find(self, text: str) -> None:
        self.search.get_settings().set_search_text(text or None)
        if text:
            self.find_next(stay=True)

    def find_next(self, *, back: bool = False, stay: bool = False) -> bool:
        start, end = self._selection()
        if back:
            found, a, b, _ = self.search.backward(start)
        else:
            found, a, b, _ = self.search.forward(start if stay else end)
        if found:
            self._following = True
            self.buffer.select_range(b, a)
            if not self.typewriter:
                self.scroll_to_mark(self.buffer.get_insert(), 0.15, False, 0, 0)
        return found

    def replace(self, text: str) -> bool:
        """Replace the match that is selected and go to the next one."""
        start, end = self._selection()
        if self.get_editable() and self.search.get_occurrence_position(start, end) > 0:
            self.search.replace(start, end, text, -1)
        return self.find_next()

    def replace_all(self, text: str) -> int:
        return self.search.replace_all(text, -1) if self.get_editable() else 0
