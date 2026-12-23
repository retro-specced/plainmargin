"""Works out how each line of Markdown should look, without changing it.

This is a quick reading of the text for the editor, where every keystroke
counts. The preview uses a full Markdown parser.
"""

import re

# Kinds that make one block when they follow each other.
GROUPS = {"h1": "h1", "h2": "h2", "h3": "h3", "h4": "h3", "h5": "h3", "h6": "h3",
          "ul": "list", "ol": "list", "task": "task", "quote": "quote", "code": "code",
          "fence": "code", "front": "front", "table": "table", "rule": "rule", "p": "p"}
LABELS = {"h1": "Title", "h2": "Section", "h3": "Heading", "list": "List", "task": "Tasks",
          "quote": "Quote", "code": "Code", "front": "Details", "table": "Table"}
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
# Longer lines are left plain, so a strange file cannot freeze the editor.
LONGEST_STYLED = 20_000
# Styles that are not spell checked. An "aside" looks like a mark. Ordinary marks
# are not in here, because a checker skips a word that touches one of these.
NOT_WORDS = frozenset(("code", "address", "aside"))

_BREAK = re.compile("\r\n|[\n\r\u2029]")
_HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+|$)")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)$")
_RULE = re.compile(r" {0,3}([-*_])[ \t]*(?:\1[ \t]*){2,}$")
_UNDERLINE = re.compile(r" {0,3}(=+|-+)[ \t]*$")
_ITEM = re.compile(r"[ \t]*(?:([-*+])|\d{1,9}[.)])[ \t]+(\[[ xX]\](?:[ \t]+|$))?")
_QUOTE = re.compile(r"[ \t]*(?:>[ \t]?)+")
_TABLE_LINE = re.compile(r"[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-*:?[ \t]*)+$")

_ESCAPE = re.compile(r"\\[!-/:-@\[-`{-~]")
_CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_LINK = re.compile(r"!?\[([^\[\]]*)\]\(([^()\s]*(?:\([^()\s]*\)[^()\s]*)*(?:[ \t][^()]*)?)\)")
_ADDRESS = re.compile(r"<?\bhttps?://[^\s<>]+>?")
_PAIRS = (
    (re.compile(r"(\*\*|__)(?=[^\s*_])(.+?)(?<=[^\s])\1"), "strong"),
    (re.compile(r"(?<![*\\])(\*)(?=[^\s*])([^*]*?[^\s*])\*(?!\*)"), "em"),
    (re.compile(r"(?<![\w_])(_)(?=[^\s_])([^_]*?[^\s_])_(?![\w_])"), "em"),
    (re.compile(r"(~~)(?=\S)(.+?)(?<=\S)~~"), "strike"),
)


def split(text: str) -> list[str]:
    """Split into lines the way a text buffer does."""
    return _BREAK.split(text) if "\r" in text or "\u2029" in text else text.split("\n")


def classify(lines: list[str]) -> list[str]:
    """Give every line a kind. Blank lines are "" unless they are inside code."""
    kinds: list[str] = []
    fence = ""
    front = bool(lines) and lines[0].rstrip() == "---" and any(
        line.rstrip() in ("---", "...") for line in lines[1:200])
    for number, line in enumerate(lines):
        if front:
            kinds.append("front")
            front = number == 0 or line.rstrip() not in ("---", "...")
            continue
        if fence:
            stripped = line.strip()
            if len(stripped) >= len(fence) and not stripped.strip(fence[0]):
                kinds.append("fence")
                fence = ""
            else:
                kinds.append("code")
            continue
        if not line:
            kinds.append("")
            continue
        if line[0].isalpha() and kinds and kinds[-1] != "table":  # most lines, so worth being quick
            kinds.append("p")
            continue
        kind, opened = _kind(line, kinds[-1] if kinds else "")
        if opened:
            fence = opened
        elif kind == "under":  # the line above was a heading all along
            kind = kinds[-1] = "h1" if "=" in line else "h2"
        elif _TABLE_LINE.match(line) and kinds and kinds[-1] == "p" and "|" in lines[number - 1]:
            kind = kinds[-1] = "table"
        kinds.append(kind)
    return kinds


def _kind(line: str, before: str) -> tuple[str, str]:
    first = line.lstrip(" \t")[:1]
    if not first:
        return "", ""
    if first == "#" and (match := _HEADING.match(line)):
        return f"h{len(match[1])}", ""
    if first in "`~" and (match := _FENCE.match(line)) and not ("`" in match[2] and first == "`"):
        return "fence", match[1]
    if first in "=-" and before == "p" and _UNDERLINE.match(line):
        return "under", ""
    if first in "-*_" and _RULE.match(line):
        return "rule", ""
    if first == ">":
        return "quote", ""
    if match := _ITEM.match(line):
        return ("task" if match[2] else "ul" if match[1] else "ol"), ""
    if before == "table" and "|" in line:
        return "table", ""
    return "p", ""


def prefix(line: str, kind: str) -> int:
    """How many characters at the start of a line are Markdown, not writing."""
    pattern = {"quote": _QUOTE, "ul": _ITEM, "ol": _ITEM, "task": _ITEM}.get(
        kind, _HEADING if kind in HEADINGS else None)
    match = pattern.match(line) if pattern else None
    return match.end() if match else 0


def spans(line: str, kind: str) -> list[tuple[int, int, str]]:
    """Styled ranges in a line, as (start, end, style)."""
    if not line or kind == "":
        return []
    whole = len(line)
    if kind in ("code", "fence", "front", "rule"):
        return [(0, whole, "code" if kind == "code" else "aside")]
    start = prefix(line, kind)
    found = [(0, start, "bullet" if kind in ("ul", "ol", "task") else "mark")] if start else []
    if kind in HEADINGS:
        found.append((0, whole, "mark") if _UNDERLINE.match(line) else (start, whole, "heading"))
    if kind == "quote":
        found.append((start, whole, "em"))
    if kind == "task" and "x" in line[:start].lower():
        found.append((start, whole, "done"))
    if whole <= LONGEST_STYLED:
        _inline(line, start, found)
    return found


def _inline(line: str, start: int, found: list):
    # Anything already understood is blanked out, so that an asterisk in code
    # or in an address is not taken for emphasis.
    text = "\0" * start + line[start:]

    def hide(begin, end):
        nonlocal text
        text = text[:begin] + "\0" * (end - begin) + text[end:]

    if "\\" in text:
        text = _ESCAPE.sub("\0\0", text)
    if "`" in text:
        for match in list(_CODE.finditer(text)):
            ticks = len(match[1])
            found += [(match.start(), match.start() + ticks, "mark"),
                      (match.start() + ticks, match.end() - ticks, "code"),
                      (match.end() - ticks, match.end(), "mark")]
            hide(*match.span())
    if "](" in text:
        for match in list(_LINK.finditer(text)):
            found += [(match.start(), match.start(1), "mark"), (*match.span(1), "link"),
                      (match.end(1), match.end(1) + 2, "mark"), (match.end(1) + 2, match.end(), "aside")]
            hide(match.start(), match.start(1))
            hide(match.end(1), match.end())
    if "://" in text:
        for match in list(_ADDRESS.finditer(text)):
            found.append((*match.span(), "address"))
            hide(*match.span())
    for pattern, style in _PAIRS:
        for match in list(pattern.finditer(text)):
            width = len(match[1])
            found += [(match.start(), match.start() + width, "mark"),
                      (match.start() + width, match.end() - width, style),
                      (match.end() - width, match.end(), "mark")]
            hide(match.start(), match.start() + width)
            hide(match.end() - width, match.end())


def block(kinds: list[str], line: int) -> tuple[int, int]:
    """First and last line of the block around a line."""
    group = GROUPS.get(kinds[line])
    first = last = line
    if group is None or group in ("h1", "h2", "h3"):
        return first, last
    while first > 0 and GROUPS.get(kinds[first - 1]) == group:
        first -= 1
    while last + 1 < len(kinds) and GROUPS.get(kinds[last + 1]) == group:
        last += 1
    return first, last
