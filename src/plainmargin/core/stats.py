import re
from typing import NamedTuple

_WORD = re.compile(r"\w[\w'’\-]*")
WORDS_PER_MINUTE = 230


class Stats(NamedTuple):
    words: int
    characters: int

    @property
    def minutes(self) -> int:
        return max(1, round(self.words / WORDS_PER_MINUTE))


def count(text: str) -> Stats:
    return Stats(sum(1 for _ in _WORD.finditer(text)), len(text))


def describe(stats: Stats, *, full: bool = False) -> str:
    words = f"{stats.words:,} word{'' if stats.words == 1 else 's'}"
    if not full:
        return words
    return (f"{words}, {stats.characters:,} characters, "
            f"about {stats.minutes} minute{'' if stats.minutes == 1 else 's'}")
