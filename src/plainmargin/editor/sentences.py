"""Finds the sentence around the cursor, for Focus Mode."""

import re

_CLOSERS = "\"'”’»)\\]*_~`"
_END = re.compile(rf"[.!?…]+[{_CLOSERS}]*(?=\s|$)|[。！？]+[”’』」）]*")
_BEFORE = re.compile(r"[\w.]+$")
_NEXT = re.compile(r"[\s\"'“‘«(\[*_~`]*")
# These are followed by a capital letter without ending a sentence.
_TITLES = frozenset("dr mr mrs ms mx prof st rev sr jr hon gen col maj capt cmdr lt sgt messrs "
                    "vs e.g i.e cf fig figs vol ch sec ed eds approx".split())
# These only shorten a word when a number comes next: "no. 4", "pp. 12".
_NUMBERED = frozenset("no nos pp p art".split())


def _ends(text: str, match: re.Match) -> bool:
    after = _NEXT.match(text, match.end()).end()
    following = text[after:after + 1]
    if following.islower():
        return False  # “Stop!” she said.
    if match[0][0] != "." or match[0].startswith(".."):
        return True
    word = _BEFORE.search(text, max(0, match.start() - 24), match.start())
    if not word:
        return True
    word = word[0]
    if word.isdigit() and not text[:match.start() - len(word)].strip():
        return False  # the number of a list item
    if len(word) == 1 and word.isupper() and word != "I":
        return False  # an initial
    if word.lower() in _NUMBERED:
        return not following.isdigit()
    return word.lower() not in _TITLES


def sentences(text: str) -> list[tuple[int, int]]:
    """Ranges of the sentences in a paragraph, without the spaces between them."""
    found, start = [], len(text) - len(text.lstrip())
    for match in _END.finditer(text):
        if match.end() > start and _ends(text, match):
            found.append((start, match.end()))
            rest = text[match.end():]
            start = len(text) - len(rest.lstrip())
    if start < len(text.rstrip()):
        found.append((start, len(text.rstrip())))
    return found


def around(text: str, position: int) -> tuple[int, int]:
    """The sentence at a position. A space after a sentence still belongs to it."""
    current = (0, len(text))
    for index, (start, end) in enumerate(sentences(text)):
        if index and start > position:
            break
        current = (start, end)
    return min(current[0], position), max(current[1], position)
