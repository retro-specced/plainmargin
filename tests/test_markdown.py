import time

import pytest

from plainmargin.editor.markdown import block, classify, prefix, spans, split


def kinds(text):
    return classify(split(text))


def styled(line, kind="p"):
    return {(line[a:b], style) for a, b, style in spans(line, kind) if style not in ("mark", "aside", "bullet")}


@pytest.mark.parametrize("line, kind", [
    ("# Title", "h1"), ("### Three", "h3"), ("#hashtag", "p"), ("#", "h1"), ("> quoted", "quote"),
    ("- item", "ul"), ("-not", "p"), ("3) third", "ol"), ("- [ ] open", "task"), ("- [x] done", "task"),
    ("---", "rule"), ("* * *", "rule"), ("", ""), ("   ", ""), ("text", "p"), ("```py", "fence")])
def test_line_kinds(line, kind):
    assert kinds(line)[0] == kind


def test_code_runs_until_its_fence_closes():
    assert kinds("```\n# no\n\n~~~\n```\n# yes") == ["fence", "code", "code", "code", "fence", "h1"]
    assert kinds("````\n```\n````") == ["fence", "code", "fence"]
    assert kinds("```\nnever closed") == ["fence", "code"]


def test_front_matter_only_at_the_top():
    assert kinds("---\ntitle: x\n---\ntext") == ["front", "front", "front", "p"]
    assert kinds("text\n\n---\na\n---")[2] == "rule"
    assert kinds("---\nno end")[0] == "rule"


def test_underlined_headings_and_tables():
    assert kinds("Title\n===\n\nPart\n---") == ["h1", "h1", "", "h2", "h2"]
    assert kinds("a | b\n--|--\n1 | 2\n\nx | y") == ["table", "table", "table", "", "p"]


def test_inline_styles():
    assert styled("a *b* **c d** ~~e~~ `f*g*`") == {("b", "em"), ("c d", "strong"), ("e", "strike"), ("f*g*", "code")}
    assert styled("_a_ snake_case_name __b__") == {("a", "em"), ("b", "strong")}
    assert styled("**bold *both* bold**") == {("bold *both* bold", "strong"), ("both", "em")}
    assert styled(r"2 * 3 * 4 and \*not\*") == set()


def test_links():
    assert styled("see [the *site*](https://a.b/c_d_e) now") == {("the *site*", "link"), ("site", "em")}
    assert styled("https://a.b/x_y_z") == {("https://a.b/x_y_z", "address")}


def test_spans_stay_inside_the_line():
    for line in ("**", "*", "[](", "[]()", "`", "> ", "- [x]", "# ", "~~~~", "é*😀*", "\0*a*"):
        for kind in {*kinds(line), "p", "quote", "task", "h1"}:
            assert all(0 <= a <= b <= len(line) for a, b, _ in spans(line, kind)), line


def test_prefix():
    assert prefix("## Two", "h2") == 3
    assert prefix("  - [ ] do", "task") == 8
    assert prefix("> > deep", "quote") == 4


def test_block():
    found = kinds("# T\none\ntwo\n\n- a\n- b\n> q")
    assert [block(found, n) for n in range(7)] == [(0, 0), (1, 2), (1, 2), (3, 3), (4, 5), (4, 5), (6, 6)]


@pytest.mark.parametrize("line", ["*a " * 6000, "`" * 19000, "[" * 19000, "**a" * 6000, "_ " * 9000,
                                  "[a](" * 4500, "https://" * 2400, "`a``b```c" * 2000, "> " * 9000,
                                  "| " * 9000, "- " * 9000, "|-" * 9000 + "x", "\\*" * 9000, "~~a" * 6000,
                                  "[a](b" + "(c" * 9000, "[a](" + " " * 18000, "- [ ]" + " " * 19000 + "x"],
                         ids=lambda line: line[:6])
def test_hostile_lines_are_quick(line):
    start = time.perf_counter()
    for kind in {*classify([line]), "p"}:
        spans(line, kind)
    assert time.perf_counter() - start < 0.25
