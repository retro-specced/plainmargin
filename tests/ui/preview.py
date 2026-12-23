"""Preview, export and their safety, with a real web view. Run through run.sh.

preview.py PICTURES_FOLDER
"""

import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from helpers import ROOT, picture, run, settle, wait

os.environ["GSETTINGS_SCHEMA_DIR"] = str(ROOT / "_install/share/glib-2.0/schemas")
from gi.repository import GLib, Gtk

from plainmargin.application import Application

SHOTS = Path(sys.argv[1])
SHOTS.mkdir(parents=True, exist_ok=True)
STORY = (ROOT / "tests/ui/app.py").read_text().split('STORY = """')[1].split('"""')[0]
HOME = Path(tempfile.mkdtemp())
hits = []


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append(self.path)
        self.send_response(200)
        self.end_headers()

    def log_message(self, *_):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
SITE = f"http://127.0.0.1:{server.server_port}"
app = Application()
app.register(None)
app.activate()
window, page, settings = app.window, app.window.page, app.settings
settings.set_string("appearance", "light")
opened = []


def open_page(name, text):
    path = HOME / name
    path.write_text(text)
    assert window.open_path(path)
    settle(0.2)


def ask(script):
    """Run something in the preview and get the answer, through its own world."""
    found = []

    def done(view, result):
        try:
            found.append(json.loads(view.call_async_javascript_function_finish(result).to_string()))
        except GLib.Error as error:
            found.append(error)
    window.preview._view.call_async_javascript_function(
        f"return JSON.stringify({script});", -1, None, "plainmargin", None, None, done)
    wait(lambda: found)
    return found[0]


def test_preview_is_not_loaded_until_it_is_needed():
    assert window.preview is None and "plainmargin.preview.view" not in sys.modules


def test_preview_shows_the_page():
    open_page("The Last Ferry.md", STORY)
    start = time.perf_counter()
    window.activate_action("win.preview")
    wait(lambda: window.preview._ready)
    wait(lambda: ask("document.querySelectorAll('li').length") == 2)
    print(f"     first preview after {1000 * (time.perf_counter() - start):.0f} ms")
    assert ask("document.querySelector('h1').textContent") == "The Last Ferry"
    window.preview.connect("open-link", lambda _, address: opened.append(address))
    for theme in ("light", "dark"):
        settings.set_string("appearance", theme)
        settle(0.8)
        picture(window, SHOTS / f"11-preview-{theme}.png")
    settings.set_string("appearance", "light")


def test_preview_follows_writing():
    page.buffer.insert(page.buffer.get_end_iter(), "\nA **new** ending.\n")
    wait(lambda: ask("document.querySelectorAll('strong').length") == 2)


def test_preview_follows_scrolling():
    open_page("long.md", "\n\n".join(f"## Part {n}\n\n{STORY}" for n in range(30)))
    wait(lambda: ask("document.querySelectorAll('h1').length") == 30)
    adjustment = window.scroller.get_vadjustment()
    for part in (12, 25, 3):
        line = next(n for n, text in enumerate(page.lines) if text == f"## Part {part}")
        top = page.get_line_yrange(page._at(line))[0] + page.get_top_margin()
        adjustment.set_value(top - adjustment.get_page_size() * 0.3)
        settle(0.4)
        place = ask(f"[...document.querySelectorAll('h2')].find(h => h.textContent == 'Part {part}')"
                    ".getBoundingClientRect().top / innerHeight")
        assert 0.2 < place < 0.4, (part, place)
    adjustment.set_value(adjustment.get_upper())
    settle(0.4)
    assert ask("Math.abs(scrollY + innerHeight - document.documentElement.scrollHeight) < 3")
    adjustment.set_value(0)
    settle(0.4)
    assert ask("scrollY") == 0


def test_hostile_page():
    open_page("bad.md", f"""# Bad
<script>fetch('{SITE}/script')</script>
<img src="{SITE}/raw.png" onerror="document.title='run'">

![one]({SITE}/picture.png) ![two](//127.0.0.1:{server.server_port}/two.png)

[link]({SITE}/link) [js](javascript:document.title='run') <{SITE}/auto>
""")
    wait(lambda: ask("document.querySelector('h1').textContent") == "Bad")
    # Even if the renderer let something through, the page itself must stop it.
    for body in (f"<img src='{SITE}/a.png' onerror=\"document.title='run'\"><iframe src='{SITE}/b'></iframe>"
                 f"<link rel='prefetch' href='{SITE}/c'><link rel='dns-prefetch preconnect' href='{SITE}'>"
                 f"<link rel='stylesheet' href='{SITE}/d'><style>body{{background:url({SITE}/e)}}</style>"
                 f"<video src='{SITE}/f'></video><object data='{SITE}/g'></object><script>document.title='run'</script>"
                 f"<svg onload=\"document.title='run'\"><image href='{SITE}/h'/></svg>"
                 f"<meta http-equiv='refresh' content='0;url={SITE}/i'><form action='{SITE}/j'><button>x</button></form>"
                 f"<a id='go' href='{SITE}/k' ping='{SITE}/l'>x</a><img src='file:///etc/hostname'>",):
        window.preview._run("document.body.innerHTML = body;", body=GLib.Variant("s", body))
        settle(0.5)
        ask("(document.querySelector('form').submit(), 1)")
        ask("(document.getElementById('go').click(), 1)")
        settle(0.5)
    assert hits == [], hits
    assert ask("document.title") == "Preview" and ask("location.href").startswith("about:blank")
    window._update_preview()
    settle(0.2)


def test_the_test_server_would_notice():
    import urllib.request
    urllib.request.urlopen(f"{SITE}/control").read()
    assert hits == ["/control"]
    hits.clear()


def test_pictures_and_links():
    shutil.copy(SHOTS / "11-preview-light.png", HOME / "a picture.png")
    (HOME / "next.md").write_text("# Next page")
    open_page("links.md", "![shot](a%20picture.png)\n\n[next](next.md)\n\n[a note][n]\n\n[n]: https://example.org/\n")
    wait(lambda: ask("document.querySelector('img') && document.querySelector('img').naturalWidth") == 1000)
    ask("(document.querySelectorAll('a')[1].click(), 1)")
    settle(0.3)
    policy = window.preview._shown
    assert list(policy.pages.values()) == [HOME / "next.md"] and "example.org" in policy.body


def test_narrow_window_shows_one_at_a_time():
    window.set_default_size(560, 700)
    settle(0.6)
    assert not window.scroller.get_visible() and window.preview_place.get_visible()
    window.activate_action("win.preview")
    settle(0.3)
    assert window.scroller.get_visible() and not window.preview_place.get_visible()
    window.set_default_size(1000, 740)
    settle(0.6)
    assert window.scroller.get_visible()


def test_pdf_survives_tidying_up():
    """Python must not throw the hidden view away before the PDF is ready."""
    import gc

    from plainmargin.preview import view
    made = []
    for _ in range(3):
        view.make_pdf("<p>words</p>", lambda data, error: made.append((data or b"")[:5] or error))
    wait(lambda: gc.collect() and False or len(made) == 3, 20)
    assert made == [b"%PDF-"] * 3 and not view._printing, made


def test_pdf_in_other_languages():
    made = subprocess.run([sys.executable, "-c", f'''
import sys
sys.path.insert(0, {str(ROOT / "src")!r})
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk
Gtk.init()
from plainmargin.preview.view import make_pdf
made = []
make_pdf("<p>words</p>", lambda data, error: made.append((data or b"")[:5] or error))
while not made:
    GLib.MainContext.default().iteration(True)
print(made[0], flush=True)
'''], env=dict(os.environ, LC_ALL="de_DE.UTF-8", LANGUAGE="de"), capture_output=True, text=True, timeout=30)
    assert "%PDF-" in made.stdout, made.stdout + made.stderr


def test_typing_in_a_very_long_document():
    open_page("very long.md", "\n\n".join([STORY] * 440))
    if not window.preview_place.get_visible():
        window.activate_action("win.preview")
    settle(2)
    painted = [0]
    window.get_frame_clock().connect("after-paint", lambda _: painted.__setitem__(0, painted[0] + 1))
    GLib.timeout_add(4, lambda: True)
    shown = []
    for letter in "She waited, and the lamp stayed on. " * 4:
        start, before = time.perf_counter(), painted[0]
        page.buffer.insert_at_cursor(letter)
        while painted[0] == before:
            GLib.MainContext.default().iteration(True)
        shown.append(1000 * (time.perf_counter() - start))
        settle(0.03)
    slow = [round(ms) for ms in shown if ms > 40]
    print(f"     typing with the preview open: {len(slow)} slow keys of {len(shown)} {slow[:8]}")
    wait(lambda: ask("document.body.firstElementChild.textContent.trim()").startswith("She waited"), 8)
    window.activate_action("win.preview")
    assert len(slow) <= 2


def test_export():
    open_page("The Last Ferry.md", STORY + "\n![shot](a%20picture.png)\n\n" + STORY * 3)
    before = len(Gtk.Window.list_toplevels())
    pdf, web, done = HOME / "out.pdf", HOME / "out.html", []
    start = time.perf_counter()
    window.export_to(pdf, "pdf", lambda: done.append(1))
    wait(lambda: done, 15)
    print(f"     PDF after {1000 * (time.perf_counter() - start):.0f} ms, {pdf.stat().st_size // 1024} KB")
    assert pdf.read_bytes().startswith(b"%PDF") and len(Gtk.Window.list_toplevels()) == before
    window.export_to(web, "html")
    text = web.read_text()
    assert "data:image/png;base64" in text and "116 words" not in text and "The Last Ferry</title>" not in text
    window.export_to(HOME / "missing" / "x.pdf", "pdf", lambda: done.append(2))
    wait(lambda: 2 in done, 15)
    if shutil.which("pdftotext"):
        words = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
        assert "complaining about it" in " ".join(words.split())
        subprocess.run(["pdftoppm", "-r", "60", "-png", str(pdf), str(SHOTS / "12-pdf")])


run({name: test for name, test in list(globals().items()) if name.startswith("test_")})
