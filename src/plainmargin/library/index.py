"""Searches file names, headings and text across the library."""

import os
import re
from pathlib import Path
from typing import Callable, NamedTuple

from ..core import files
from ..editor import markdown

SUFFIXES = (".md", ".markdown", ".mdown", ".txt")
MOST_FILES = 20_000
BIGGEST = 2 * 1024 * 1024  # larger files are found by name only
MOST_KEPT = 100 * 1024 * 1024  # text remembered between searches
MOST_RESULTS = 100
HEADINGS_EACH = 5
_SKIPPED = frozenset(("node_modules", "__pycache__"))
_MARKS = re.compile(r"[*_`~]+|!?\[([^\]]*)\]\([^)]*\)|^\s*(?:[#>]+|[-*+]|\d+[.)])\s+")


class Result(NamedTuple):
    path: Path
    title: str
    detail: str
    start: int  # what to select in the text; equal when only the name matched
    end: int


class _Page(NamedTuple):
    stamp: tuple
    text: str
    headings: list[tuple[int, str]]


def is_text(name: str) -> bool:
    return name.lower().endswith(SUFFIXES) and not name.startswith(".")


def walk(folders: list[Path], stopped: Callable[[], bool] = lambda: False):
    """Every text file in some folders, without following links or repeating any."""
    seen, count = set(), 0
    for folder in folders:
        for place, inner, names in os.walk(folder):
            if stopped():
                return
            inner[:] = sorted(n for n in inner if not n.startswith(".") and n not in _SKIPPED)
            for name in sorted(filter(is_text, names)):
                path = Path(place, name)
                if path not in seen:
                    seen.add(path)
                    count += 1
                    yield path
                    if count >= MOST_FILES:
                        return


def plain(text: str) -> str:
    """A line without its Markdown."""
    return " ".join(_MARKS.sub(lambda m: m[1] or "", text).split())


def title(text: str) -> str:
    """What to call a page that has no name yet."""
    for line in text.splitlines()[:50]:
        if re.search(r"\w", found := plain(line)):
            return found[:80]
    return "Empty page"


def _headings(text: str) -> list[tuple[int, str]]:
    found, place = [], 0
    if "#" not in text and "\n=" not in text and "\n-" not in text:
        return found
    lines = markdown.split(text)
    for line, kind in zip(lines, markdown.classify(lines)):
        if kind in markdown.HEADINGS and (words := plain(line).rstrip("# ")) and words.strip("=-"):
            found.append((place, words))
        place += len(line) + (2 if text.startswith("\r\n", place + len(line)) else 1)
    return found


def _snippet(text: str, start: int, end: int) -> str:
    left = max(text.rfind("\n", 0, start) + 1, start - 40)
    right = text.find("\n", end)
    right = min(len(text) if right < 0 else right, end + 80)
    if left > 0 and text[left - 1] not in "\r\n":  # begin at a whole word
        space = text.find(" ", left, start)
        left = space + 1 if space >= 0 else left
        return "…" + plain(text[left:right])
    return plain(text[left:right])


class Index:
    """Remembers what it has read, so only changed files are read again."""

    def __init__(self):
        self._pages: dict[Path, _Page] = {}
        self._kept = 0

    def _page(self, path: Path) -> _Page | None:
        mark = files.stamp(path)
        if mark is None or mark.size > BIGGEST:
            return None
        known = self._pages.get(path)
        if known and known.stamp == mark:
            return known
        try:
            loaded = files.load(path)
        except files.FileError:
            return None
        page = _Page(loaded.stamp, loaded.text, _headings(loaded.text))
        if known:
            self._kept -= len(known.text)
            del self._pages[path]
        if self._kept + len(page.text) <= MOST_KEPT:
            self._pages[path] = page
            self._kept += len(page.text)
        return page

    def _forget(self, present: set[Path]):
        for path in self._pages.keys() - present:
            self._kept -= len(self._pages.pop(path).text)

    def find(self, query: str, folders: list[Path], *, drafts: Path | None = None,
             stopped: Callable[[], bool] = lambda: False) -> list[Result]:
        words = query.split()
        if not words:
            return []
        patterns = [re.compile(re.escape(word), re.IGNORECASE) for word in words]
        phrase = re.compile(r"\s+".join(map(re.escape, words)), re.IGNORECASE)
        beginning = re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, words)), re.IGNORECASE)

        def all_in(text):
            return all(pattern.search(text) for pattern in patterns)

        found, present = [], set()
        for path in walk(folders + ([drafts] if drafts else []), stopped):
            if stopped():
                return []
            present.add(path)
            page = self._page(path)
            changed = -page.stamp.modified if page else 0
            is_draft = drafts is not None and path.parent == drafts
            name = title(page.text) if is_draft and page else path.stem
            where = "Drafts" if is_draft else path.parent.name
            match = phrase.search(page.text) if page else None
            if not match and page and all_in(page.text):
                match = patterns[0].search(page.text)
            headings = [(place, words_in_it) for place, words_in_it in (page.headings if page else ())
                        if words_in_it != name and all_in(words_in_it)][:HEADINGS_EACH]
            for place, words_in_it in headings:
                found.append((3, changed, Result(path, words_in_it, name, place, place)))
            if match and page.text.rfind("\n", 0, match.start()) + 1 in (place for place, _ in headings):
                match = None  # already listed as a heading
            if all_in(name):
                rank = 0 if beginning.match(name) else 1 if beginning.search(name) else 2
                found.append((rank, changed, Result(path, name, where, 0, 0)))
            elif match:
                found.append((4, changed, Result(
                    path, name, _snippet(page.text, *match.span()), *match.span())))
        self._forget(present)
        found.sort(key=lambda item: item[:2])
        return [result for _rank, _changed, result in found[:MOST_RESULTS]]
