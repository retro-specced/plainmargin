"""Pages are treated as hostile. These must keep passing."""

import os
import re

import pytest

from plainmargin.preview.render import export, local, render, shell

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 20


def body(text, folder, *allowed, **options):
    return render(text, folder, list(allowed), **options).body


@pytest.mark.parametrize("text", [
    "<script>alert(1)</script>", "a <img src=x onerror=alert(1)> b", "<iframe src='https://a.b'></iframe>",
    "<style>*{}</style>", "<!-- --><svg onload=alert(1)>", "```\n</code><script>x</script>\n```",
    "`</code><b>`", '![a"onerror="x](a.png "t\\" onload=\\"y")', '[a](https://b.c "\\"><script>")',
    "| <b>a</b> |\n|---|\n| <i>b</i> |", "[^1]\n\n[^1]: <script>x</script>", "```\"><script>\nx\n```",
    "---\ntitle: <script>x</script>\n---\n"])
@pytest.mark.parametrize("embed", [False, True])
def test_html_in_a_page_is_only_text(tmp_path, text, embed):
    made = body(text, tmp_path, embed=embed)
    tags = re.findall(r"<\s*/?\s*([a-zA-Z]+)([^>]*)>", made)
    assert not {name.lower() for name, _ in tags} & {"script", "iframe", "style", "svg", "b", "i", "img"}, made
    assert not any(re.search(r"\son\w+\s*=", re.sub(r'"[^"]*"', '""', rest)) for _, rest in tags), made


@pytest.mark.parametrize("address", [
    "javascript:alert(1)", "JaVaScRiPt:alert(1)", "java&#10;script:alert(1)", "data:text/html,x", "vbscript:x",
    "file:///etc/passwd", "ftp://a.b/c", "smb://a/b", "//a.b/c", "plainmargin-page:/0", "about:config",
    "ssh://a", "/etc/passwd", "../../etc/passwd", "%2e%2e/%2e%2e/etc/passwd"])
def test_links_that_go_nowhere(tmp_path, address):
    made = render(f"[x]({address}) [y](<{address}>)", tmp_path, [])
    assert "href" not in made.body and not made.pages, made.body


@pytest.mark.parametrize("address", ["https://a.b/c", "http://a.b", "mailto:a@b.c", "#part"])
def test_ordinary_links_stay(tmp_path, address):
    assert f'href="{address}"' in body(f"[x]({address})", tmp_path)


@pytest.mark.parametrize("address", [
    "https://a.b/c.png", "http://a.b/c.png", "//a.b/c.png", "file:///etc/x.png", "data:image/png;base64,AAAA",
    "plainmargin-picture:/0", "../secret.png", "%2e%2e/secret.png", "link.png", "folder/../../secret.png",
    "note.md", "missing.png", "a\\..\\secret.png", "x%00.png"])
@pytest.mark.parametrize("embed", [False, True])
def test_pictures_that_are_not_shown(tmp_path, address, embed):
    home = tmp_path / "home"
    (home / "folder").mkdir(parents=True)
    (tmp_path / "secret.png").write_bytes(PNG)
    (home / "link.png").symlink_to(tmp_path / "secret.png")
    (home / "note.md").write_text("x")
    made = render(f"![words]({address})", home, [], embed=embed)
    assert "<img" not in made.body and not made.pictures, made.body


def test_pictures_that_are_shown(tmp_path):
    home, library = tmp_path / "home", tmp_path / "library"
    (home / "my pictures").mkdir(parents=True)
    library.mkdir()
    (home / "my pictures" / "a b.png").write_bytes(PNG)
    (library / "c.jpg").write_bytes(PNG)
    made = render(f"![one](my%20pictures/a%20b.png) ![two]({library}/c.jpg)", home, [library])
    assert list(made.pictures.values()) == [home / "my pictures" / "a b.png", library / "c.jpg"]
    assert made.body.count("<img") == 2 and str(tmp_path) not in made.body
    assert 'src="data:image/png;base64,iVBOR' in body("![x](my%20pictures/a%20b.png)", home, embed=True)
    assert not render(f"![two]({library}/c.jpg)", home, []).pictures


def test_special_files_are_not_opened(tmp_path):
    os.mkfifo(tmp_path / "pipe.png")
    assert local("pipe.png", tmp_path, [tmp_path]) is None


def test_every_page_has_a_strict_policy(tmp_path):
    for made in (shell(), export("x", "</title><script>", tmp_path, [])):
        assert "default-src 'none'" in made and "script-src" not in made and "<script" not in made


def test_pages_that_try_to_be_slow(tmp_path):
    import time
    for text in ("[" * 20000, "*a " * 20000, "> " * 3000, "`" * 20000, "![](" * 5000, "- " * 3000, "|a" * 5000 + "\n" + "|-" * 5000):
        start = time.perf_counter()
        body(text, tmp_path)
        assert time.perf_counter() - start < 3, text[:6]
