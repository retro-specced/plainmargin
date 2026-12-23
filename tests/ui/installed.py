"""Tries the installed app. Run by installed.sh inside a container."""

import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
FILE = HOME / "first page.md"
FILE.write_text("# Hello\n\nA page with *some* words.\n")

# The command as the desktop starts it
app = subprocess.Popen(["plainmargin", str(FILE)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
time.sleep(6)
alive = app.poll() is None
app.terminate()
print("starts and stays open:", alive)
output = app.communicate(timeout=10)[0].strip()
print("it printed:", output or "nothing")

sys.path.insert(1, "/usr/share/plainmargin")
import gi

for name, version in (("Gtk", "4.0"), ("Adw", "1"), ("GtkSource", "5")):
    gi.require_version(name, version)
from gi.repository import Gio, GLib

Gio.Resource.load("/usr/share/plainmargin/io.github.retro_specced.Plainmargin.gresource")._register()
from plainmargin.application import Application


def wait(check, seconds=20):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "waited too long"
        if not GLib.MainContext.default().iteration(False):
            time.sleep(0.002)


app = Application()
app.register(None)
app.activate()
window = app.window
assert window.open_path(FILE)
window.page.buffer.insert(window.page.buffer.get_end_iter(), "\nAnd one more line.\n")
wait(lambda: "one more line" in FILE.read_text())
print("saves by itself: True")
wait(lambda: window.spelling)
window.page.buffer.insert(window.page.buffer.get_end_iter(), "\nThis is wrogn. The end.\n")
wait(lambda: window.page.buffer.get_iter_at_offset(window.page.text.index("wrogn") + 1).has_tag(
    window.spelling.adapter.get_tag()))
print("checks spelling: True, in", window.spelling.adapter.get_language())
window.show_preview(True)
wait(lambda: window.preview._ready)
done = []
window.export_to(HOME / "page.pdf", "pdf", lambda: done.append(1))
wait(lambda: done)
print("makes a PDF:", (HOME / "page.pdf").read_bytes()[:5] == b"%PDF-")
sys.stdout.flush()
os._exit(0 if alive else 1)
