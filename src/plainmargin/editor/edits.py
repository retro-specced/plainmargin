"""Editing help, as plain functions on text.

Each returns the changes to make as (position, characters to remove, text to
insert), so the editor can apply them as one step that can be undone.
"""

import re
from typing import NamedTuple

_ITEM = re.compile(r"([ \t]*)(?:([-*+])|(\d{1,9})([.)]))([ \t]+)(\[[ xX]\][ \t]+)?")
_QUOTE = re.compile(r"[ \t]*(?:>[ \t]?)+")
_WORD = re.compile(r"[\w'’-]+")
_ADDRESS = re.compile(r"(?:https?://|mailto:)\S+$")


class Edit(NamedTuple):
    position: int
    remove: int
    insert: str


class Result(NamedTuple):
    edits: list[Edit]
    start: int  # where the selection should be afterwards
    end: int


def new_line(line: str, column: int) -> Result | None:
    """What Enter does inside a list or quote. None means an ordinary new line."""
    item = _ITEM.match(line)
    match = item or _QUOTE.match(line)
    if not match or column < match.end():
        return None
    if not line[match.end():].strip():
        return Result([Edit(0, len(line), "")], 0, 0)
    if item:
        indent, bullet, number, dot, space, box = item.groups()
        marker = indent + (bullet or f"{int(number) + 1}{dot}") + space + ("[ ] " if box else "")
    else:
        marker = match[0] if match[0].endswith((" ", "\t")) else match[0] + " "
    # Spaces that would end up at the start of the new line are dropped.
    gap = len(line[column:]) - len(line[column:].lstrip(" "))
    place = column + 1 + len(marker)
    return Result([Edit(column, gap, "\n" + marker)], place, place)


def toggle(line: str, start: int, end: int, mark: str) -> Result:
    """Add or remove a mark such as ** around the selection, or the word at the cursor."""
    size = len(mark)
    if start == end:
        for word in _WORD.finditer(line):
            if word.start() < start < word.end():
                inner = toggle(line, *word.span(), mark)
                moved = start - word.start() + inner.start
                return Result(inner.edits, moved, moved)
        if _marked(line, start, end, mark):  # an empty pair, just made
            return Result([Edit(start - size, 2 * size, "")], start - size, start - size)
        return Result([Edit(start, 0, mark * 2)], start + size, start + size)
    text = line[start:end]
    start += len(text) - len(text.lstrip())
    end -= len(text) - len(text.rstrip())
    if start >= end:
        return Result([], start, start)
    text = line[start:end]
    if len(text) > 2 * size and _marked(line, start + size, end - size, mark):
        return Result([Edit(start, size, ""), Edit(end - size, size, "")], start, end - 2 * size)
    if _marked(line, start, end, mark):
        return Result([Edit(start - size, size, ""), Edit(end, size, "")], start - size, end - size)
    return Result([Edit(start, 0, mark), Edit(end, 0, mark)], start + size, end + size)


def _marked(line: str, start: int, end: int, mark: str) -> bool:
    """Whether a range already has this mark, telling * apart from **."""
    left = len(line[:start]) - len(line[:start].rstrip(mark[0]))
    right = len(line[end:]) - len(line[end:].lstrip(mark[0]))
    both = min(left, right)
    if mark == "*":
        return both in (1, 3)
    return both >= len(mark)


def link(line: str, start: int, end: int) -> Result:
    text = line[start:end]
    if _ADDRESS.match(text):
        return Result([Edit(start, 0, "[]("), Edit(end, 0, ")")], start + 1, start + 1)
    place = start + 1 if start == end else end + 3
    return Result([Edit(start, 0, "["), Edit(end, 0, "]()")], place, place)
