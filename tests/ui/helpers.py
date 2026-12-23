"""Shared by the interface tests, which run through run.sh on a hidden display."""

import sys
import time
import traceback
from pathlib import Path

import gi

for name, version in (("Gtk", "4.0"), ("Adw", "1"), ("GtkSource", "5")):
    gi.require_version(name, version)
from gi.repository import Gio, GLib, Gtk

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))
Gio.Resource.load(str(ROOT / "_install/share/plainmargin/io.github.retro_specced.Plainmargin.gresource"))._register()


def settle(seconds=0.1):
    end, context = time.monotonic() + seconds, GLib.MainContext.default()
    while time.monotonic() < end:
        if not context.iteration(False):
            time.sleep(0.001)


def wait(check, seconds=5):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "waited too long"
        settle(0.02)


def picture(widget, path):
    settle(0.1)
    paintable = Gtk.WidgetPaintable(widget=widget)
    snapshot = Gtk.Snapshot()
    width, height = widget.get_width(), widget.get_height()
    paintable.snapshot(snapshot, width, height)
    widget.get_native().get_renderer().render_texture(snapshot.to_node(), None).save_to_png(str(path))


def run(tests):
    failed = 0
    for name, test in tests.items():
        try:
            test()
            print("ok  ", name, flush=True)
        except Exception:
            failed += 1
            print("FAIL", name, flush=True)
            traceback.print_exc(limit=-3)
    print(f"{len(tests) - failed} passed, {failed} failed", flush=True)
    sys.stdout.flush()
    import os
    os._exit(bool(failed))
