"""Smoke test: build an EPUB from two fixture articles. No network, no Calibre."""
import importlib.util
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_dry_build_makes_epub(tmp_path):
    shutil.copytree(ROOT / "fixtures" / "articles", tmp_path / "articles")
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "kobo-digest-build.py"), "--dry-build", str(tmp_path)],
        capture_output=True, text=True, cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "KOBO_PAPER_CONFIG": str(tmp_path / "none.json")},
    )
    assert r.returncode == 0, r.stdout + r.stderr
    epub = tmp_path / "read-later.epub"
    assert epub.exists()
    with zipfile.ZipFile(epub) as z:
        names = z.namelist()
        assert "mimetype" in names
        assert "EPUB/art_0.xhtml" in names and "EPUB/art_1.xhtml" in names
        assert "EPUB/frontpage.xhtml" in names
        body = z.read("EPUB/art_0.xhtml").decode()
    assert "Example Article" in body


def test_queue_extracts_kobo_lines():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("kq", ROOT / "scripts" / "kobo-queue.py")
    kq = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kq)
    assert kq.extract_urls("hi\nkobo: https://example.com/x\nkobo: <https://example.org/y>\nnope") == [
        "https://example.com/x", "https://example.org/y"]


def _dry_build(tmp_path, cfg: dict):
    import json
    shutil.copytree(ROOT / "fixtures" / "articles", tmp_path / "articles")
    (tmp_path / "cfg.json").write_text(json.dumps(cfg))
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "kobo-digest-build.py"), "--dry-build", str(tmp_path)],
        capture_output=True, text=True, cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "KOBO_PAPER_CONFIG": str(tmp_path / "cfg.json"),
             "KOBO_DATELINE_DATE": "2026-11-29"},
    )
    assert r.returncode == 0, r.stdout + r.stderr
    with zipfile.ZipFile(tmp_path / "read-later.epub") as z:
        return {n: z.read(n).decode(errors="replace") for n in z.namelist() if n.endswith((".xhtml", ".opf"))}


def test_german_edition(tmp_path):
    files = _dry_build(tmp_path, {"language": "de", "book_title": "Morgenzeitung", "title_with_date": True})
    opf = next(v for k, v in files.items() if k.endswith(".opf"))
    assert "<dc:language>de</dc:language>" in opf
    assert "Morgenzeitung 2026-11-29" in opf
    art = files["EPUB/art_0.xhtml"]
    assert "Min." in art and "Quelle" in art and "Weitere Artikel in dieser Ausgabe" in art
    assert 'lang="de"' in art


def test_english_edition_still_works(tmp_path):
    files = _dry_build(tmp_path, {"language": "en"})
    assert "More in this edition" in files["EPUB/art_0.xhtml"]


def test_long_date_german(monkeypatch, tmp_path):
    monkeypatch.setenv("KOBO_PAPER_CONFIG", str(tmp_path / "none.json"))
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("kdb", ROOT / "scripts" / "kobo-digest-build.py")
    kdb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kdb)
    from datetime import date
    assert kdb.long_date(date(2026, 11, 29)) == "SONNTAG, 29. NOVEMBER 2026"
    assert kdb.short_date(date(2026, 3, 5)) == "5. März 2026"
    assert kdb.short_date(date(2026, 12, 24)) == "24. Dez. 2026"


def _rss_module():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("rss", ROOT / "scripts" / "rss-curate.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RSS = b"""<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>
<item><title>Neu A</title><link>https://a.example/1</link><pubDate>Sun, 29 Nov 2026 05:00:00 +0100</pubDate></item>
<item><title>Liveblog zu B</title><link>https://a.example/2</link><pubDate>Sun, 29 Nov 2026 04:00:00 +0100</pubDate></item>
<item><title>Neu C</title><link>https://a.example/3</link><pubDate>Sun, 29 Nov 2026 03:00:00 +0100</pubDate></item>
<item><title>Alt</title><link>https://a.example/old</link><pubDate>Mon, 23 Nov 2026 03:00:00 +0100</pubDate></item>
</channel></rss>"""
ATOM = b"""<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Atom 1</title><link rel="alternate" href="https://b.example/1"/><updated>2026-11-29T06:00:00+01:00</updated></entry>
<entry><title>Atom 2</title><link href="https://b.example/2"/><published>2026-11-29T02:00:00Z</published></entry>
</feed>"""


def test_rss_pick_round_robin_and_filters():
    from datetime import datetime, timezone
    m = _rss_module()
    feeds = {"a": m.parse_feed(RSS), "b": m.parse_feed(ATOM)}
    assert [i["url"] for i in feeds["b"]] == ["https://b.example/1", "https://b.example/2"]
    now = datetime(2026, 11, 29, 6, 0, tzinfo=timezone.utc)
    got = m.pick(feeds, {"https://b.example/2"}, now, max_articles=10, per_feed=5,
                 max_age_hours=24, include=[], exclude=["liveblog"])
    assert got == ["https://a.example/1", "https://b.example/1", "https://a.example/3"]
    got = m.pick(feeds, set(), now, max_articles=2, per_feed=5, max_age_hours=24, include=[], exclude=[])
    assert got == ["https://a.example/1", "https://b.example/1"]
