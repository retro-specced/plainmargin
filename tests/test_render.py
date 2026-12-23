from plainmargin.preview.render import export, render


def body(text, folder):
    return render(text, folder, []).body


def test_common_markdown(tmp_path):
    made = body("# A *b*\n\ntext **c** ~~d~~ `e`\n\n> q\n\n- [x] done\n- [ ] not\n\n1. one\n\nSee https://a.b/c.\n", tmp_path)
    for part in ("<em>b</em>", "<strong>c</strong>", "<s>d</s>", "<code>e</code>", "<blockquote", 'checked="checked"',
                 "<ol", 'href="https://a.b/c"'):
        assert part in made, part


def test_tables_footnotes_and_front_matter(tmp_path):
    made = body("---\ntitle: Hidden\n---\n\n| a | b |\n|---|--:|\n| 1 | 2 |\n\nNote[^n].\n\n[^n]: The note.\n", tmp_path)
    assert "Hidden" not in made and "<table" in made and "text-align:right" in made and "The note." in made


def test_lines_are_marked_for_scrolling(tmp_path):
    made = body("# One\n\ntwo\n\n- three\n", tmp_path)
    assert '<h1 data-line="0">' in made and '<p data-line="2">' in made and '<li data-line="4">' in made


def test_links_between_pages(tmp_path):
    (tmp_path / "other page.md").write_text("x")
    made = render("[go](other%20page.md#part)", tmp_path, [])
    assert made.pages == {"0": tmp_path / "other page.md"} and 'href="plainmargin-page:/0"' in made.body


def test_missing_pictures_say_so(tmp_path):
    assert "[Picture not found: a cat]" in body("![a cat](cat.png)", tmp_path)
    assert "[Picture on the web, not loaded: a cat]" in body("![a cat](https://a.b/cat.png)", tmp_path)


def test_export(tmp_path):
    made = export("# Hi & bye\n\n[x](other.md)", "Hi & bye", tmp_path, [])
    assert "<title>Hi &amp; bye</title>" in made and "data-line" not in made and 'href="other.md"' in made
    assert made.startswith("<!DOCTYPE html>") and "http:" not in made
