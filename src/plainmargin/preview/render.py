"""Turns Markdown into safe HTML.

A page may come from anywhere, so nothing in it is trusted: HTML is shown as
text, pictures come only from folders that belong to the page, and links are
handed to the app instead of being followed.
"""

import base64
import html
import os
import re
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.front_matter import front_matter_plugin
from mdit_py_plugins.gfm_autolink import gfm_autolink_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

PICTURES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
            ".webp": "image/webp", ".avif": "image/avif", ".svg": "image/svg+xml"}
BIGGEST_PICTURE = 30 * 1024 * 1024
PICTURE_SCHEME = "plainmargin-picture"
PAGE_SCHEME = "plainmargin-page"
WEB = ("http", "https", "mailto")


class Rendered(NamedTuple):
    body: str
    pictures: dict[str, Path]  # by the number used in the page
    pages: dict[str, Path]


def _parser() -> MarkdownIt:
    parser = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    parser.use(front_matter_plugin).use(footnote_plugin).use(tasklists_plugin).use(gfm_autolink_plugin)
    parser.add_render_rule("front_matter", lambda *_: "")
    return parser


_PARSER = _parser()


def local(address: str, folder: Path, allowed: list[Path]) -> Path | None:
    """The file an address in a page points at, if the page may use it."""
    try:
        parts = urlsplit(address)
        if parts.scheme or parts.netloc or not parts.path:
            return None
        path = Path(os.path.realpath(folder / unquote(parts.path)))
        if any(path.is_relative_to(os.path.realpath(place)) for place in allowed) and path.is_file():
            return path
    except (ValueError, OSError):
        pass
    return None


def picture(path: Path) -> tuple[bytes, str] | None:
    kind = PICTURES.get(path.suffix.lower())
    try:
        if kind and path.is_file() and path.stat().st_size <= BIGGEST_PICTURE:
            return path.read_bytes(), kind
    except OSError:
        pass
    return None


def render(text: str, folder: Path, allowed: list[Path], *, embed: bool = False) -> Rendered:
    """`embed` makes HTML that stands on its own, for exporting."""
    allowed = [folder, *allowed]
    pictures: dict[str, Path] = {}
    pages: dict[str, Path] = {}

    def fix(tokens):
        for token in tokens:
            if token.children:
                fix(token.children)
            if token.map and token.nesting >= 0 and token.type != "inline" and not embed:
                token.attrSet("data-line", str(token.map[0]))
            if token.type == "image":
                address = str(token.attrGet("src") or "")
                path = local(address, folder, allowed)
                if path and path.suffix.lower() not in PICTURES:
                    path = None
                if path and embed:
                    found = picture(path)
                    path = found and path
                    if found:
                        token.attrSet("src", f"data:{found[1]};base64,{base64.b64encode(found[0]).decode()}")
                elif path:
                    number = str(len(pictures))
                    pictures[number] = path
                    token.attrSet("src", f"{PICTURE_SCHEME}:/{number}")
                if not path:
                    _missing(token, address)
            elif token.type == "link_open":
                address = str(token.attrGet("href") or "")
                scheme = address.partition(":")[0].lower() if re.match(r"[a-zA-Z][\w+.-]*:", address) else ""
                if address.startswith("#") or scheme in WEB:
                    continue
                path = None if scheme else local(address, folder, allowed)
                if embed:
                    if scheme or address.startswith("//"):
                        token.attrs.pop("href", None)
                elif path:
                    number = str(len(pages))
                    pages[number] = path
                    token.attrSet("href", f"{PAGE_SCHEME}:/{number}")
                else:
                    token.attrs.pop("href", None)

    tokens = _PARSER.parse(text)
    fix(tokens)
    return Rendered(_PARSER.renderer.render(tokens, _PARSER.options, {}), pictures, pages)


def _missing(token, address: str):
    """Show a note where a picture cannot be shown."""
    remote = bool(re.match(r"[a-zA-Z][\w+.-]*:|//", address))
    words = _PARSER.renderer.renderInlineAsText(token.children or [], _PARSER.options, {})
    token.type, token.tag, token.attrs, token.children = "text", "", {}, None
    reason = "on the web, not loaded" if remote else "not found"
    token.content = f"[Picture {reason}: {words or address}]"


_LOOK = """
:root { color-scheme: light; --paper: #ffffff; --ink: #1b1b1f; --quiet: #5c5c66; --accent: #c81e2d; --rule: #dcdce1; --tint: #f3f3f5; }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 42rem; padding: 36px 44px 80px; background: var(--paper); color: var(--ink);
  font: 16px/1.65 "IBM Plex Sans", "Noto Sans", system-ui, sans-serif; overflow-wrap: break-word; }
h1, h2, h3, h4, h5, h6 { line-height: 1.2; margin: 1.8em 0 0.6em; font-weight: 600; }
h1 { font-size: 2em; } h2 { font-size: 1.35em; color: var(--accent); } h3 { font-size: 1.12em; }
h4, h5, h6 { font-size: 1em; }
body > :first-child { margin-top: 0; }
p, ul, ol, table, pre, blockquote { margin: 0 0 1.1em; }
ul, ol { padding-left: 1.4em; } li > p { margin-bottom: 0.4em; } li > ul, li > ol { margin-bottom: 0; }
.contains-task-list { list-style: none; padding-left: 0.2em; } .contains-task-list .contains-task-list { padding-left: 1.4em; }
.task-list-item-checkbox { margin: 0 0.4em 0 0; }
a { color: inherit; text-decoration-color: var(--accent); text-underline-offset: 0.15em; }
blockquote { padding-left: 1em; border-left: 1px solid var(--accent); font-style: italic; }
code, pre { font-family: "IBM Plex Mono", "Noto Sans Mono", monospace; font-size: 0.9em; }
code { padding: 0.1em 0.3em; border-radius: 3px; background: var(--tint); }
pre { padding: 0.9em 1.1em; border-radius: 6px; background: var(--tint); white-space: pre-wrap; }
pre code { padding: 0; background: none; font-size: 1em; }
table { border-collapse: collapse; } th, td { padding: 0.4em 0.9em; border-bottom: 1px solid var(--rule); text-align: left; }
th { font-weight: 600; border-bottom-color: var(--quiet); }
img { max-width: 100%; height: auto; }
hr { border: 0; border-top: 1px solid var(--rule); margin: 2.2em 0; }
.footnotes { font-size: 0.88em; color: var(--quiet); } .footnote-ref a, .footnote-backref { text-decoration: none; color: var(--accent); }
"""
_PRINT = """
@media print {
  body { max-width: none; padding: 0; font-size: 11pt; }
  h1, h2, h3, h4, h5, h6 { break-after: avoid; } pre, blockquote, tr, img { break-inside: avoid; }
  p, li { orphans: 2; widows: 2; }
}
"""
# In the window the preview sits on the colour of the sidebar.
_SCREEN = """
:root { --paper: #f3f3f5; --tint: #e6e6ea; }
@media (prefers-color-scheme: dark) {
  :root { color-scheme: dark; --paper: #202024; --ink: #e8e6e3; --quiet: #a0a0aa; --accent: #ff6670; --rule: #3a3a42; --tint: #2b2b31; }
}
"""


def _page(title: str, policy: str, look: str, body: str) -> str:
    return (f'<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n'
            f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{html.escape(title)}</title>\n<style>{look}</style>\n</head>\n<body>\n{body}</body>\n</html>\n")


def shell() -> str:
    """The empty page that the preview fills in."""
    return _page("Preview", f"default-src 'none'; style-src 'unsafe-inline'; img-src {PICTURE_SCHEME}:",
                 _LOOK + _SCREEN, "")


def export(text: str, title: str, folder: Path, allowed: list[Path]) -> str:
    """A single HTML file with its pictures inside."""
    body = render(text, folder, allowed, embed=True).body
    return _page(title, "default-src 'none'; style-src 'unsafe-inline'; img-src data:", _LOOK + _PRINT, body)
