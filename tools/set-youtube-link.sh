#!/usr/bin/env bash
# Drop the YouTube URL into the article and rebuild every artifact that carries it.
#
#   bash tools/set-youtube-link.sh https://youtu.be/XXXXXXXXXXX
#
# Replaces the [YOUTUBE_LINK] placeholders in BLOG.md and README.md, then
# regenerates BLOG.html and BLOG.docx so the Doc and the web export cannot
# drift from the Markdown.
set -euo pipefail
cd "$(dirname "$0")/.."

URL="${1:-}"
if [[ -z "$URL" ]]; then
  echo "usage: bash tools/set-youtube-link.sh <youtube-url>" >&2
  exit 1
fi
if [[ ! "$URL" =~ ^https://(www\.)?(youtube\.com/watch\?v=|youtu\.be/) ]]; then
  echo "that does not look like a YouTube URL: $URL" >&2
  exit 1
fi

found=0
for f in BLOG.md README.md; do
  [[ -f "$f" ]] || continue
  n=$(grep -c '\[YOUTUBE_LINK\]' "$f" || true)
  if (( n > 0 )); then
    python3 - "$f" "$URL" <<'PY'
import sys
path, url = sys.argv[1], sys.argv[2]
s = open(path).read()
open(path, "w").write(s.replace("[YOUTUBE_LINK]", url))
PY
    echo "  $f: replaced $n placeholder(s)"
    found=$((found + n))
  fi
done

if (( found == 0 )); then
  echo "no [YOUTUBE_LINK] placeholders left — already set?" >&2
  exit 1
fi

echo
echo "rebuilding artifacts..."
python3 tools/md2html.py BLOG.md > BLOG.html
bash tools/make-docx.sh 2>&1 | grep -vi deprecated | tail -3
echo
python3 tools/verify-claims.py | tail -2
echo
echo "done. Re-upload BLOG.docx to Drive for the Google Doc."
