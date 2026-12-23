import pytest

from plainmargin.core.stats import count, describe
from plainmargin.editor.edits import link, new_line, toggle


def apply(line, result):
    for position, remove, insert in reversed(result.edits):
        line = line[:position] + insert + line[position + remove:]
    return line[:result.start] + "|" + line[result.start:result.end] + ("|" if result.end > result.start else "") + line[result.end:]


@pytest.mark.parametrize("before, after", [
    ("- one|", "- one\n- |"), ("  * one|", "  * one\n  * |"), ("9. nine|", "9. nine\n10. |"),
    ("- [x] done|", "- [x] done\n- [ ] |"), ("> quote|", "> quote\n> |"), (">tight|", ">tight\n> |"),
    ("- |", "|"), ("1. |", "|"), ("> |", "|"), ("- [ ] |", "|"), ("- on| two", "- on\n- |two")])
def test_new_line(before, after):
    column = before.index("|")
    line = before.replace("|", "")
    assert apply(line, new_line(line, column)) == after


@pytest.mark.parametrize("before", ["plain|", "|- one", "-| one", "# Title|", ""])
def test_ordinary_new_line(before):
    assert new_line(before.replace("|", ""), max(before.find("|"), 0)) is None


@pytest.mark.parametrize("before, mark, after", [
    ("a |b c| d", "**", "a **|b c|** d"), ("a **|b|** c", "**", "a |b| c"), ("a |**b**| c", "**", "a |b| c"),
    ("a **|b|** c", "*", "a ***|b|*** c"), ("a ***|b|*** c", "*", "a **|b|** c"), ("a ***|b|*** c", "**", "a *|b|* c"),
    ("a *|b|* c", "**", "a ***|b|*** c"), ("wo|rd", "*", "*wo|rd*"), ("*wo|rd*", "*", "wo|rd"),
    ("a | b", "**", "a **|** b"), ("a **|** b", "**", "a | b"), ("|b |c", "*", "*|b|* c")])
def test_toggle(before, mark, after):
    parts = before.split("|")
    start = len(parts[0])
    end = start + (len(parts[1]) if len(parts) == 3 else 0)
    line = "".join(parts)
    assert apply(line, toggle(line, start, end, mark)) == after


def test_link():
    assert apply("see here", link("see here", 4, 8)) == "see [here](|)"
    assert apply("ab", link("ab", 1, 1)) == "a[|]()b"
    assert apply("https://a.b", link("https://a.b", 0, 11)) == "[|](https://a.b)"


def test_stats():
    assert count("It’s a well-known *fact*.\n\n- 2 things").words == 6
    assert describe(count("word")) == "1 word"
    assert describe(count("a b"), full=True) == "2 words, 3 characters, about 1 minute"
