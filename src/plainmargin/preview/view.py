"""The preview beside the page, and PDF files made from it."""

import sys
import tempfile
from pathlib import Path

import gi

gi.require_version("WebKit", "6.0")
from gi.repository import Gio, GLib, GObject, Gtk, WebKit

from . import render

_printing = set()  # Python would otherwise tidy a view away while it is at work
PATIENCE = 60  # seconds before giving up on a PDF
_WORLD = "plainmargin"  # the app's own scripts, apart from anything in the page
_FILL = "document.body.innerHTML = body;"
# Lines up a place in the text with the same place on the page.
_FOLLOW = """
const parts = [...document.querySelectorAll('[data-line]')];
const top = (part) => part.getBoundingClientRect().top + window.scrollY;
let before = null, after = null;
for (const part of parts) {
  if (Number(part.dataset.line) <= line) before = part; else { after = part; break; }
}
let place = 0;
if (before) {
  const from = Number(before.dataset.line), start = top(before);
  const to = after ? Number(after.dataset.line) : from + 1;
  const end = after ? top(after) : start + before.getBoundingClientRect().height;
  place = start + (end - start) * Math.min(1, (line - from) / Math.max(1, to - from));
}
window.scrollTo(0, edge < 0 ? 0 : edge > 0 ? document.body.scrollHeight : place - window.innerHeight * share);
"""


def _web_view(answer=None) -> WebKit.WebView:
    """A view that runs no scripts from the page and remembers nothing."""
    context = WebKit.WebContext()
    if answer:
        context.register_uri_scheme(render.PICTURE_SCHEME, answer)
    view = WebKit.WebView(web_context=context, network_session=WebKit.NetworkSession.new_ephemeral())
    settings = view.get_settings()
    settings.set_enable_javascript_markup(False)
    for name in ("enable-webgl", "enable-media", "enable-webaudio", "enable-html5-database",
                 "enable-html5-local-storage", "enable-back-forward-navigation-gestures"):
        settings.set_property(name, False)
    view.connect("context-menu", lambda *_: True)
    view.connect("permission-request", lambda _, request: request.deny() or True)
    return view


class Preview(Gtk.Overlay):
    __gtype_name__ = "PlainmarginPreview"
    __gsignals__ = {
        "open-page": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "open-link": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self):
        super().__init__(hexpand=True)
        self._shown = render.Rendered("", {}, {})
        self._ready = False
        self._place = (0.0, 0.0, -1)
        self._view = None
        self._make_view()

    def _make_view(self):
        self._ready = False
        view = self._view = _web_view(self._on_picture)
        view.connect("load-changed", self._on_loaded)
        view.connect("decide-policy", self._on_policy)
        view.connect("web-process-terminated", lambda *_: GLib.idle_add(self._make_view))
        self.set_child(view)
        view.load_html(render.shell(), "about:blank")

    def _on_loaded(self, _view, event):
        if event == WebKit.LoadEvent.FINISHED:
            self._ready = True
            self._fill()

    def show_text(self, text: str, folder: Path, allowed: list[Path]):
        self._shown = render.render(text, folder, allowed)
        self._fill()

    def follow(self, line: float, share: float, edge: int):
        """Put a line of the page `share` of the way down the window.

        `edge` is -1 for the very top, 1 for the very end and 0 in between.
        """
        self._place = (line, share, edge)
        if self._ready:
            self._run(_FOLLOW, line=GLib.Variant("d", line), share=GLib.Variant("d", share),
                      edge=GLib.Variant("d", edge))

    def _fill(self):
        if self._ready:
            self._run(_FILL, body=GLib.Variant("s", self._shown.body))
            self.follow(*self._place)

    def _run(self, script: str, **values):
        def done(view, result):
            try:
                view.call_async_javascript_function_finish(result)
            except GLib.Error as error:
                if view is self._view and self._ready:
                    print(f"Plainmargin: the preview could not be updated: {error.message}", file=sys.stderr)
        self._view.call_async_javascript_function(script, -1, GLib.Variant("a{sv}", values), _WORLD, None, None, done)

    def _on_picture(self, request):
        path = self._shown.pictures.get(request.get_path().strip("/"))
        found = render.picture(path) if path else None
        if found:
            data, kind = found
            request.finish(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data)), len(data), kind)
        else:
            request.finish_error(GLib.Error.new_literal(Gio.io_error_quark(), "No such picture",
                                                        Gio.IOErrorEnum.NOT_FOUND))

    def _on_policy(self, _view, decision, kind):
        if kind == WebKit.PolicyDecisionType.RESPONSE:
            return False
        action = decision.get_navigation_action()
        address = action.get_request().get_uri()
        if kind == WebKit.PolicyDecisionType.NAVIGATION_ACTION and (
                not self._ready and address == "about:blank" or address.startswith("about:blank#")):
            return False
        decision.ignore()
        if action.get_navigation_type() == WebKit.NavigationType.LINK_CLICKED:
            scheme, _, rest = address.partition(":")
            if scheme == render.PAGE_SCHEME:
                path = self._shown.pages.get(rest.strip("/"))
                if path:
                    self.emit("open-page", str(path))
            elif scheme in render.WEB:
                self.emit("open-link", address)
        return True


def make_pdf(html: str, done):
    """Print HTML to a PDF. Calls done(data, error) with one of them set."""
    view = _web_view()
    folder = tempfile.TemporaryDirectory(prefix="plainmargin-")
    target = Path(folder.name) / "page.pdf"
    state = {"finished": False}
    _printing.add(view)

    def finish(data=None, error=""):
        if not state["finished"]:
            state["finished"] = True
            GLib.source_remove(state["patience"])
            folder.cleanup()
            view.try_close()
            _printing.discard(view)
            done(data, error)

    def on_loaded(_view, event):
        if event != WebKit.LoadEvent.FINISHED or "printing" in state:
            return
        settings = Gtk.PrintSettings()
        settings.set_printer(GLib.dgettext("gtk40", "Print to File"))  # GTK translates its name
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, target.as_uri())
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
        paper = Gtk.PageSetup()
        paper.set_paper_size_and_default_margins(Gtk.PaperSize.new(Gtk.PaperSize.get_default()))
        for side in ("top", "bottom", "left", "right"):
            getattr(paper, f"set_{side}_margin")(22, Gtk.Unit.MM)
        printing = state["printing"] = WebKit.PrintOperation(web_view=view, print_settings=settings, page_setup=paper)
        printing.connect("failed", lambda _, error: finish(error=error.message))
        printing.connect("finished", on_printed)
        printing.print_()

    def on_printed(_operation):
        try:
            finish(target.read_bytes())
        except OSError as error:
            finish(error=error.strerror or str(error))

    view.connect("load-changed", on_loaded)
    view.connect("decide-policy", lambda _, decision, kind: (
        kind != WebKit.PolicyDecisionType.RESPONSE
        and decision.get_navigation_action().get_request().get_uri() != "about:blank"
        and (decision.ignore() or True)))
    view.connect("web-process-terminated", lambda *_: finish(error="the page could not be drawn"))

    def give_up():
        state["patience"] = GLib.idle_add(lambda: GLib.SOURCE_REMOVE)  # this one is ending by itself
        finish(error="it took too long")
        return GLib.SOURCE_REMOVE
    state["patience"] = GLib.timeout_add_seconds(PATIENCE, give_up)
    view.load_html(html, "about:blank")
