#!/bin/sh
# 5:30 AM curation step. Copy this file to curate.sh (and chmod +x it).
#
# Contract:
#   input : $DATA_DIR/interests.json   (written by kobo-interests.py)
#   output: lines appended to $DATA_DIR/queue.txt, one article URL per line
#           (queue.txt may also contain "# comment" lines)
#
# Default below: no LLM. scripts/rss-curate.py takes the newest items from the
# "rss_feeds" in config.json. Replace it with your own tool if you want an LLM to pick
# articles from interests.json instead, e.g.:
#   your-llm-cli --prompt-file curation-prompt.txt --input "$DATA_DIR/interests.json" >> "$DATA_DIR/queue.txt"
REPO="$(cd "$(dirname "$0")" && pwd)"
PY="${PY:-$REPO/.venv/bin/python}"
exec "$PY" "$REPO/scripts/rss-curate.py"
