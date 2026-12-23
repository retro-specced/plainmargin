import pytest

from plainmargin.editor.sentences import around, sentences


@pytest.mark.parametrize("text, expected", [
    ("One. Two! Three? Four", ["One.", "Two!", "Three?", "Four"]),
    ("Dr. Smith met Ines. She left.", ["Dr. Smith met Ines.", "She left."]),
    ("He said “Stop!” and ran. Then quiet.", ["He said “Stop!” and ran.", "Then quiet."]),
    ("“Stop!” He ran.", ["“Stop!”", "He ran."]),
    ("See **this.** Then that.", ["See **this.**", "Then that."]),
    ("Version 2.5 is out. Try it.", ["Version 2.5 is out.", "Try it."]),
    ("J. R. Hartley wrote it. So did I. Really.", ["J. R. Hartley wrote it.", "So did I.", "Really."]),
    ("She said no. Then left. See no. 4 below.", ["She said no.", "Then left.", "See no. 4 below."]),
    ("Pens, ink, etc. are here. Good.", ["Pens, ink, etc. are here.", "Good."]),
    ("Wait... what? Yes.", ["Wait... what?", "Yes."]),
    ("1. First item. More.", ["1. First item.", "More."]),
    ("Visit example.com today. Bye.", ["Visit example.com today.", "Bye."]),
    ("One line\nwrapped here. Two.", ["One line\nwrapped here.", "Two."]),
    ("これは文です。次の文。", ["これは文です。", "次の文。"]),
    ("  spaced.  ", ["spaced."]), ("", []), ("...", ["..."])])
def test_sentences(text, expected):
    assert [text[a:b] for a, b in sentences(text)] == expected


def test_around():
    text = "One two. Three four."
    assert [around(text, n) for n in (0, 8, 9, 20)] == [(0, 8), (0, 8), (9, 20), (9, 20)]
    assert around("Done. ", 6) == (0, 6)
    assert around("", 0) == (0, 0)
