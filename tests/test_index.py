import os
import time

from plainmargin.library import index
from plainmargin.library.index import Index, plain, title, walk


def library(tmp_path, **pages):
    for name, text in pages.items():
        path = tmp_path / (name.replace("__", "/").replace("_", " ") + ".md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, newline="")
    return [tmp_path]


def names(results):
    return [(r.path.stem, r.title) for r in results]


def test_walk_skips_what_is_not_writing(tmp_path):
    library(tmp_path, a="", sub__b="")
    for name in (".secret.md", "photo.png", ".git/x.md", "node_modules/c.md"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("")
    (tmp_path / "note.txt").write_text("")
    (tmp_path / "loop").symlink_to(tmp_path)
    found = [str(p.relative_to(tmp_path)) for p in walk([tmp_path, tmp_path / "sub"])]
    assert sorted(found) == ["a.md", "note.txt", "sub/b.md"]


def test_names_come_before_headings_and_text(tmp_path):
    folders = library(tmp_path, other="the ferry is late", ferry_times="x", my_ferry="x", log="# About\n\n## Ferry repairs\n")
    found = names(Index().find("ferry", folders))
    assert found[:3] == [("ferry times", "ferry times"), ("my ferry", "my ferry"), ("log", "Ferry repairs")]
    assert found[3:] == [("other", "other")]  # the heading is not listed twice


def test_all_words_are_needed(tmp_path):
    folders = library(tmp_path, a="red boat and blue sail", b="red car")
    assert names(Index().find("blue red", folders)) == [("a", "a")]
    assert Index().find("  ", folders) == []


def test_result_points_at_the_match(tmp_path):
    text = "one\r\ntwo Straße *here* now\r\n\r\n# Köln Trip\r\nend"
    folders = library(tmp_path, a=text)
    shown = text.replace("\r\n", "\n")
    [result] = Index().find("HERE", folders)
    assert shown[result.start:result.end] == "here" and result.detail == "two Straße here now"
    results = Index().find("köln", folders)
    assert any(r.title == "Köln Trip" and shown[r.start:].startswith("# Köln") for r in results)


def test_mixed_line_ends_still_point_at_headings(tmp_path):
    text = "a\r\nb\n\n# Here\r\n"
    [heading] = [r for r in Index().find("here", library(tmp_path, a=text)) if r.title == "Here"]
    assert text[heading.start:].startswith("# Here")


def test_special_characters_are_ordinary(tmp_path):
    folders = library(tmp_path, a="what (is) this? a.b*", b="axb")
    assert names(Index().find("a.b*", folders)) == [("a", "a")]
    assert names(Index().find("(is)", folders)) == [("a", "a")]


def test_changes_are_noticed(tmp_path):
    folders, found = library(tmp_path, a="apple"), Index()
    assert found.find("apple", folders)
    (tmp_path / "a.md").write_text("pear tree")
    assert not found.find("apple", folders) and found.find("pear", folders)
    (tmp_path / "a.md").unlink()
    assert not found.find("pear", folders) and not found._pages and found._kept == 0


def test_drafts_are_named_after_their_text(tmp_path):
    drafts = tmp_path / "drafts"
    drafts.mkdir()
    (drafts / "2026-01-01 10.00.00.md").write_text("\n# A *loose* idea\n\nmore")
    [result] = Index().find("loose", [], drafts=drafts)
    assert (result.title, result.detail) == ("A loose idea", "Drafts")


def test_plain_and_title():
    assert plain("## A **b** [c](https://d) `e`") == "A b c e"
    assert plain("- [x](y) 2 - 3") == "x 2 - 3"
    assert title("---\n\n> Hello") == "Hello" and title("\n--\n") == "Empty page"


def test_stopping(tmp_path):
    assert Index().find("a", library(tmp_path, a="a"), stopped=lambda: True) == []


def test_large_library_is_quick(tmp_path):
    words = "the harbour office closes at six but the lamp over the door stays on " * 60
    for n in range(2000):
        (tmp_path / f"page {n}.md").write_text(f"# Page {n}\n\n{words}\n\nneedle{n}\n")
    found = Index()
    start = time.perf_counter()
    assert names(found.find("needle1999", [tmp_path])) == [("page 1999", "page 1999")]
    first = time.perf_counter()
    assert len(found.find("lamp", [tmp_path])) == index.MOST_RESULTS
    again = time.perf_counter()
    print(f"2,000 pages: first search {first - start:.2f} s, next {again - first:.2f} s")
    assert first - start < 5 and again - first < 1.5


def test_unreadable_files_do_not_stop_a_search(tmp_path):
    folders = library(tmp_path, a="word", b="word")
    (tmp_path / "a.md").chmod(0)
    os.mkfifo(tmp_path / "pipe.md")
    assert ("b", "b") in names(Index().find("word", folders))
