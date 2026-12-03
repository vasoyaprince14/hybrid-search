#!/usr/bin/env bash
# Builds BLOG.docx with every figure embedded.
#
# Google Docs has no File > Import. The reliable route into Docs is a .docx:
# upload it to Drive and open it with Google Docs, and Drive converts it —
# images, tables and heading structure included.
#
# Animated GIFs are swapped for their static counterparts first, because a
# GIF in a Word document renders as its FIRST frame, which for these figures
# is a mostly-empty build-up state rather than the finished diagram.
#
#   bash tools/make-docx.sh
set -euo pipefail
cd "$(dirname "$0")/.."

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

python3 - "$TMP/blog-docx.md" <<'PY'
import re, sys

# figure path in BLOG.md  ->  static file in assets/figures/docs/
SWAP = {
    "speed-vs-relevance.png":  "fig-01-speed-vs-relevance.png",
    "bm25-failure.gif":        "fig-02-bm25-failure.png",
    "bm25-vs-vector.png":      "fig-03-bm25-vs-vector.png",
    "identifier-query.png":    "fig-04-identifier-query.png",
    "bm25-explained.gif":      "fig-05-bm25-blind-spot.png",
    "embedding-space.gif":     "fig-06-embedding-space.png",
    "pipeline-build.gif":      "fig-07-pipeline.png",
    "pipeline-flow.gif":       "fig-08-pipeline.png",
    "rrf-worked-example.gif":  "fig-09-rrf-worked-example.png",
    "results-reveal.gif":      "fig-10-results.png",
    "by-query-type.gif":       "fig-11-by-query-type.png",
    "significance.png":        "fig-12-significance.png",
    "reranking.png":           "fig-13-reranking.png",
    "decision-guide.png":      "fig-14-decision-guide.png",
}

src = open("BLOG.md").read()
missed = []

def repl(m):
    alt, path = m.group(1), m.group(2)
    base = path.rsplit("/", 1)[-1]
    target = SWAP.get(base)
    if not target:
        missed.append(base)
        return m.group(0)
    return f"![{alt}](assets/figures/docs/{target})"

out = re.sub(r"!\[([^\]]*)\]\((assets/figures/[^)]+)\)", repl, src)
if missed:
    sys.exit(f"no static counterpart for: {missed}")

open(sys.argv[1], "w").write(out)
print(f"  swapped {len(SWAP)} figures to static PNGs")
PY

pandoc "$TMP/blog-docx.md" \
  --from=gfm \
  --to=docx \
  --resource-path=. \
  --toc --toc-depth=2 \
  --syntax-highlighting=tango \
  --metadata title="Beyond Keyword Search: Building a Hybrid Search Engine with Elasticsearch, BM25, and Vector Embeddings" \
  --metadata author="Prince Vasoya" \
  -o BLOG.docx

printf "  wrote BLOG.docx (%s)\n" "$(du -h BLOG.docx | cut -f1)"

python3 tools/normalise-docx-media.py BLOG.docx
/tmp/vidvenv/bin/python tools/fit-docx-figures.py BLOG.docx
