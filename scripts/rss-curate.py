#!/usr/bin/env python3
"""Curation without an LLM: pick the newest articles from RSS/Atom feeds into queue.txt.

Reads `rss_feeds` from config.json, takes items no older than `rss_max_age_hours`,
mixes the feeds round-robin (newest first, at most `rss_per_feed` per feed) and appends
up to `rss_max_articles` URLs to <data_dir>/queue.txt. URLs it has picked before
(rss_seen.txt) or that are already queued or stored are skipped, so a story never
shows up twice.

Optional filters: `rss_include_keywords` (keep only items whose title/summary contains
one of them) and `rss_exclude_keywords` (drop items that contain one). Case-insensitive.

Usage:
  rss-curate.py             append to queue.txt
  rss-curate.py --dry-run   print what would be picked, change nothing
"""
import hashlib
import sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from kobo_config import CFG, DATA_DIR

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)
ATOM = "{http://www.w3.org/2005/Atom}"
SEEN_KEEP = 3000   # lines kept in rss_seen.txt


def _text(el) -> str:
    return "".join(el.itertext()).strip() if el is not None else ""


def _parse_date(s: str) -> "datetime | None":
    s = (s or "").strip()
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)          # RSS 2.0: RFC 822
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))   # Atom / dc:date
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def parse_feed(xml: bytes) -> list[dict]:
    """Items of an RSS 2.0 or Atom feed as {url, title, summary, date}."""
    from lxml import etree
    root = etree.fromstring(xml, etree.XMLParser(recover=True, resolve_entities=False,
                                                 no_network=True))
    if root is None:
        return []
    items = []
    for it in root.iter("item"):                                   # RSS 2.0
        url = _text(it.find("link")) or _text(it.find("guid"))
        date = (it.findtext("pubDate")
                or it.findtext("{http://purl.org/dc/elements/1.1/}date"))
        items.append({"url": url, "title": _text(it.find("title")),
                      "summary": _text(it.find("description")), "date": _parse_date(date)})
    for it in root.iter(f"{ATOM}entry"):                           # Atom
        url = ""
        for ln in it.findall(f"{ATOM}link"):
            if ln.get("rel", "alternate") == "alternate" and ln.get("href"):
                url = ln.get("href")
                break
        date = it.findtext(f"{ATOM}published") or it.findtext(f"{ATOM}updated")
        items.append({"url": url, "title": _text(it.find(f"{ATOM}title")),
                      "summary": _text(it.find(f"{ATOM}summary")), "date": _parse_date(date)})
    return [i for i in items if i["url"].startswith(("http://", "https://"))]


def _matches(item: dict, words: list[str]) -> bool:
    hay = f"{item['title']} {item['summary']}".lower()
    return any(w.lower() in hay for w in words)


def pick(feeds: dict[str, list[dict]], skip: set[str], now: datetime, *, max_articles: int,
         per_feed: int, max_age_hours: float, include: list[str], exclude: list[str]) -> list[str]:
    """Round-robin over the feeds (in config order), newest item first in each."""
    cutoff = now - timedelta(hours=max_age_hours)
    queues = []
    for items in feeds.values():
        ok = []
        for it in items:
            if it["url"] in skip or (it["date"] and it["date"] < cutoff):
                continue
            if include and not _matches(it, include):
                continue
            if exclude and _matches(it, exclude):
                continue
            ok.append(it)
        ok.sort(key=lambda i: i["date"] or now, reverse=True)
        queues.append(ok[:per_feed])
    out, seen = [], set(skip)
    while len(out) < max_articles and any(queues):
        for q in queues:
            while q:
                url = q.pop(0)["url"]
                if url not in seen:
                    seen.add(url)
                    out.append(url)
                    break
            if len(out) >= max_articles:
                break
    return out


def _already_known(queue: Path, seen_file: Path) -> set[str]:
    known = set()
    for f in (queue, seen_file):
        if f.exists():
            known |= {ln.strip() for ln in f.read_text().splitlines()
                      if ln.strip() and not ln.startswith("#")}
    return known


def fetch(url: str) -> bytes:
    import requests
    r = requests.get(url, timeout=30, headers={"User-Agent": USER_AGENT,
                                               "Accept-Language": "de-DE,de;q=0.9,en;q=0.8"})
    r.raise_for_status()
    return r.content


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    dry = "--dry-run" in argv
    feeds_cfg = CFG["rss_feeds"]
    if not feeds_cfg:
        print("rss_feeds is empty in config.json; nothing to do", file=sys.stderr)
        return 1
    queue, seen_file = DATA_DIR / "queue.txt", DATA_DIR / "rss_seen.txt"
    articles = DATA_DIR / "articles"
    skip = _already_known(queue, seen_file)
    feeds = {}
    for url in feeds_cfg:
        try:
            feeds[url] = parse_feed(fetch(url))
            print(f"feed ok: {len(feeds[url])} items  {url}", file=sys.stderr)
        except Exception as e:   # one broken feed must not stop the others
            print(f"feed failed: {type(e).__name__}: {str(e)[:120]}  {url}", file=sys.stderr)
    # also skip URLs whose article is already stored by the build script
    for items in feeds.values():
        for it in items:
            if (articles / f"{hashlib.sha1(it['url'].encode()).hexdigest()[:16]}.json").exists():
                skip.add(it["url"])
    picked = pick(feeds, skip, datetime.now(timezone.utc),
                  max_articles=int(CFG["rss_max_articles"]), per_feed=int(CFG["rss_per_feed"]),
                  max_age_hours=float(CFG["rss_max_age_hours"]),
                  include=CFG["rss_include_keywords"], exclude=CFG["rss_exclude_keywords"])
    if dry:
        print("\n".join(picked))
        return 0
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if picked:
        with queue.open("a") as f:
            f.write(f"# rss-curate {datetime.now():%Y-%m-%d %H:%M}\n" + "\n".join(picked) + "\n")
        lines = (seen_file.read_text().splitlines() if seen_file.exists() else []) + picked
        seen_file.write_text("\n".join(lines[-SEEN_KEEP:]) + "\n")
    print(f"queued {len(picked)} article(s) from {len(feeds)}/{len(feeds_cfg)} feed(s)",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
