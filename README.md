# kobo-morning-paper: a morning newspaper for your Kobo

Every morning a fresh EPUB of about 10 articles appears on your Kobo. You tap sync. No cable, no app.

![System design](preview.png)

This repo is the code behind that pipeline. You run it on your own server. Nothing here calls a hosted service except the sites you read and, optionally, your own LLM.

## Tolino und deutsche Nachrichten

Ein Tolino kann kein Kobo Sync. Dafür gibt es einen eigenen Weg ganz ohne Calibre: Das Build-Skript legt jede Ausgabe in einen Ordner, den ein Webserver im Heimnetz ausliefert. Auf dem Tolino öffnest du die Seite im Browser und tippst auf die neueste Ausgabe. `config.example.json` ist schon dafür eingerichtet.

Die wichtigsten Einstellungen:
- `language`: `"de"` (Standard) oder `"en"`. Setzt die Sprache der EPUB (wichtig für die Silbentrennung auf dem Reader), das Datum und alle Beschriftungen.
- `calibre_enabled: false`: kein Calibre, kein Docker nötig.
- `publish_dir`: Ordner für `Morgenzeitung-JJJJ-MM-TT.epub` und eine `index.html`. Ausgaben, die älter als `publish_keep_days` sind, werden gelöscht.
- `title_with_date: true`: Jede Ausgabe ist ein eigenes Buch in der Tolino-Bibliothek („Morgenzeitung 2026-11-29“).
- `max_age_days: 1`: nur Artikel von heute und gestern, damit die Zeitung nicht von Tag zu Tag weiterwächst.
- `rss_feeds` und die anderen `rss_*`-Einstellungen: Artikelauswahl ohne KI (siehe unten).

### Einrichtung

```
git clone https://github.com/dennhemm/kobo-morning-paper.git
cd kobo-morning-paper
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp config.example.json config.json        # publish_dir, rss_feeds usw. anpassen
cp curate.example.sh curate.sh && chmod +x curate.sh
```

`curate.sh` ruft standardmäßig `scripts/rss-curate.py` auf. Das Skript nimmt die neuesten Artikel der letzten `rss_max_age_hours` Stunden aus den Feeds, abwechselnd aus jedem Feed (höchstens `rss_per_feed` pro Feed, insgesamt `rss_max_articles`), und hängt sie an `queue.txt` an. Schon gewählte Artikel merkt es sich in `rss_seen.txt`. Mit `rss_include_keywords` und `rss_exclude_keywords` filterst du nach Stichworten in Titel und Teaser.

Erster Test von Hand:

```
.venv/bin/python scripts/rss-curate.py --dry-run   # zeigt nur, was gewählt würde
./curate.sh                                        # schreibt in queue.txt
.venv/bin/python scripts/kobo-digest-build.py      # baut die EPUB und legt sie in publish_dir
```

Danach die Zeilen aus `crontab.example` übernehmen. Die Zeile für `kobo-interests.py` kannst du weglassen, die RSS-Auswahl braucht sie nicht.

### Webserver

Jeder Webserver geht, der `publish_dir` ausliefert. Am einfachsten ein Ordner in einem vorhandenen nginx oder Caddy. Ohne Webserver reicht auch Python, z. B. als systemd-Dienst:

```
python3 -m http.server 8080 --directory /var/www/morgenzeitung
```

Auf dem Tolino: Browser öffnen, `http://<server-ip>:8080/` aufrufen, als Lesezeichen speichern. Jeden Morgen auf den obersten Eintrag tippen, der Tolino lädt die EPUB in die Bibliothek. Der Server muss dafür nur im Heimnetz erreichbar sein, nicht aus dem Internet.

### Hinweise

- Artikel hinter Bezahlschranken (SPIEGEL+, Z+, SZ Plus, F+) liefern nur den Anrisstext. Frei lesbare Quellen wie tagesschau.de, Deutschlandfunk, heise oder netzpolitik.org funktionieren am besten. Mit `rss_exclude_keywords` lassen sich z. B. Liveblogs aussortieren.
- Die Feed-Adressen in `config.example.json` ändern sich gelegentlich. Wenn `rss-curate.py` „feed failed“ meldet, die aktuelle RSS-Adresse auf der Website der Zeitung nachschlagen.
- Schriften: Die Frakturschrift für den Zeitungskopf (siehe „Fonts“ unten) passt gut zu einer deutschen Zeitung, ist aber optional.

## How it works

1. **Interest model** (`scripts/kobo-interests.py`, 5:15 AM) reads up to five sources, read-only, and writes one file: `interests.json`.
   - Reading activity 35%: Kobo progress for the last 30 days (from Calibre-Web), plus Audiobookshelf progress.
   - Media requests 30%: titles you asked your server to fetch (a JSONL log and/or Seerr/Overseerr requests).
   - Genres 20%: your standing genres from `config.json`.
   - TikTok & Instagram 10%: public TikTok collections, read with yt-dlp. The code reads TikTok collections only; Instagram has no reader in this repo.
   - Miscellaneous 5%: backed projects, at most one item. The code reads Kickstarter "You just backed" emails over IMAP.
   - If a source is not configured or fails, its weight moves to Reading activity and Media requests (35:30), and `interests.json` says why.
2. **Curation** (5:30 AM): an LLM reads `interests.json` and picks about 10 articles into `queue.txt`. This step is **yours to plug in**. See `curate.example.sh` for the contract. No curation agent ships in this repo.
3. **Fetch + extract** (`scripts/kobo-digest-build.py`, 6:00 AM): trafilatura turns each URL into clean article text.
4. **Build edition**: ebooklib writes one EPUB, newest first, one chapter per article, with a generated cover and a tappable front page.
5. **Calibre**: `calibredb add_format` replaces the format on the same book in place, then `scripts/kepub_ensure.py` adds a KEPUB.
6. **Calibre-Web, Kobo Sync**: Calibre-Web offers the new edition over the Kobo Sync protocol.
7. **Kobo**: tap sync.

`scripts/kobo-queue.py` is a small intake helper. It reads a message, finds lines that look like `kobo: https://...`, and appends them to `queue.txt`. Anything that can run a command can feed it (a chat bot, an SSH shortcut).

## What you need

- A server that runs scheduled jobs (cron) and Docker
- Calibre and Calibre-Web, with Kobo Sync turned on
- A Kobo e-reader
- An LLM, or any tool, for the curation step
- Python 3.10 or newer

## Setup

1. **Install.**
   ```
   git clone https://github.com/jstriblet/kobo-morning-paper.git
   cd kobo-morning-paper
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
   `opencv-python-headless` and `numpy` are only for the lead-image face filter. `yt-dlp` is only for TikTok collections.

2. **Configure.** `cp config.example.json config.json`, then edit it. The keys that matter first:
   - `data_dir`: where the pipeline keeps `queue.txt`, `articles/`, `interests.json` and the EPUB.
   - `paper_title`, `paper_tagline`: printed on the cover and front page.
   - `calibre_library`: the folder that holds Calibre's `metadata.db`.
   - `calibre_web_app_db`: Calibre-Web's `app.db`.
   - `kobo_user_id`: the Calibre-Web user id that owns the Kobo.
   - Source keys (`audiobookshelf_container`, `media_watch_file`, `seerr_*`, `tiktok_collections`, `genres`, `kickstarter_enabled`). Leave a source empty to skip it.

   Scripts find the file through `KOBO_PAPER_CONFIG`, then `./config.json`, then the repo root. `config.json` is in `.gitignore`.

   For the Kickstarter source, set `KOBO_IMAP_USER` and `KOBO_IMAP_PASSWORD` in the environment. The password never goes in the config file.

3. **Fonts (optional).** The cover uses UnifrakturMaguntia and PT Serif TTF files. They are not in this repo. Put them in `<data_dir>/fonts/` (names are set by `masthead_font`, `serif_bold_font`, `serif_regular_font`). Without them the build still works and uses Pillow's built-in font.

4. **Calibre-Web Kobo Sync shelf (required).** Kobo Sync only offers books that are on a shelf with Kobo Sync turned on.
   - In Calibre-Web, create a shelf and turn on "Sync this shelf with Kobo".
   - Put the paper book on it. The build script re-adds the book to the first `kobo_sync` shelf on every run and clears Calibre-Web's "already synced" marker, so each refresh is offered again.
   - Calibre-Web must run with Kobo Sync enabled, and the Kobo must be pointed at it (`api_endpoint` in the Kobo's config).

5. **KEPUB note.** A Kobo handles a KEPUB better than a plain EPUB (for example, highlights survive). `scripts/kepub_ensure.py` converts the EPUB with `kepubify` inside the Calibre-Web container (the linuxserver `calibre-web` image includes it) and adds the KEPUB format to the same book. Set `library_owner` to the uid:gid that owns your library.

6. **Run once by hand.**
   ```
   .venv/bin/python scripts/kobo-interests.py          # writes interests.json
   cp curate.example.sh curate.sh                       # edit it: your LLM step
   printf 'https://example.com/an-article\n' >> ~/kobo-articles/queue.txt
   .venv/bin/python scripts/kobo-digest-build.py       # builds the EPUB, updates Calibre
   ```
   Then sync the Kobo. To build only the EPUB without Calibre, set `"calibre_enabled": false`, or run `kobo-digest-build.py --dry-build DIR` against a folder that holds `articles/*.json`.

7. **Schedule.** `crontab.example` has the 5:15 / 5:30 / 6:00 AM lines. Edit the paths and add them to your cron table.

## Files

- `scripts/kobo-interests.py`: the interest model.
- `scripts/kobo-queue.py`: `kobo:` URL intake.
- `scripts/rss-curate.py`: curation without an LLM, from RSS/Atom feeds.
- `scripts/kobo-digest-build.py`: fetch, extract, build the EPUB, update Calibre.
- `scripts/kepub_ensure.py`: KEPUB conversion.
- `scripts/kobo_config.py`: shared config loader and defaults.
- `curate.example.sh`: the curation contract.
- `tests/test_smoke.py`, `fixtures/`: smoke test, no network and no Calibre.

## Test

```
.venv/bin/python -m pytest
```

The smoke test builds an EPUB from two fixture articles.

## Open-source parts

trafilatura, ebooklib, Calibre and Calibre-Web, yt-dlp, Kobo Sync.

## License

MIT
