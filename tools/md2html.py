#!/usr/bin/env python3
"""Markdown -> HTML, shaped for Google Docs' import converter.

Docs' importer is not a browser. It honours a narrow subset of HTML and throws
away most CSS, so this emits plain structural tags with inline styles only
where Docs actually respects them (tables, backgrounds, monospace).

Local images cannot be embedded by the importer, so each one becomes a labelled
placeholder telling the editor which file to drop in.

    python3 tools/md2html.py BLOG.md > /tmp/blog.html
"""
import html
import re
import sys

# Google Docs cannot fetch a local file and cannot animate a GIF, so each
# figure becomes a labelled placeholder naming the exact static file to drop
# in. Order matches assets/figures/docs/ (see video/make_gifs.py).
DOCS_FIGURE = {
    "speed-vs-relevance.png": "fig-01-speed-vs-relevance.png",
    "bm25-failure.gif": "fig-02-bm25-failure.png",
    "bm25-vs-vector.png": "fig-03-bm25-vs-vector.png",
    "identifier-query.png": "fig-04-identifier-query.png",
    "bm25-explained.gif": "fig-05-bm25-blind-spot.png",
    "embedding-space.gif": "fig-06-embedding-space.png",
    "pipeline-build.gif": "fig-07-pipeline.png",
    "pipeline-flow.gif": "fig-08-pipeline.png",
    "rrf-worked-example.gif": "fig-09-rrf-worked-example.png",
    "results-reveal.gif": "fig-10-results.png",
    "by-query-type.gif": "fig-11-by-query-type.png",
    "significance.png": "fig-12-significance.png",
    "reranking.png": "fig-13-reranking.png",
    "decision-guide.png": "fig-14-decision-guide.png",
}


def inline(text):
    """Inline spans. Code first, so its contents are not re-processed."""
    placeholders = []

    def stash(markup):
        placeholders.append(markup)
        return f"\x00{len(placeholders) - 1}\x00"

    text = re.sub(r"`([^`]+)`",
                  lambda m: stash("<code>" + html.escape(m.group(1)) + "</code>"),
                  text)
    text = html.escape(text)
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><i>\1</i></b>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    for i, markup in enumerate(placeholders):
        text = text.replace(f"\x00{i}\x00", markup)
    return text


def convert(md):
    out = ["<html><head><meta charset='utf-8'></head><body>"]
    lines = md.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]

        # fenced code
        if line.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            body = html.escape("\n".join(buf))
            out.append("<pre>" + body + "</pre>")
            continue

        # image -> placeholder, since Docs cannot fetch a local file
        m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", line)
        if m:
            alt, src = m.group(1), m.group(2)
            base = src.rsplit("/", 1)[-1]
            target = DOCS_FIGURE.get(base)
            label = (f"[ FIGURE — insert assets/figures/docs/{target} ]"
                     if target else f"[ FIGURE: {base} ]")
            out.append("<p><b>" + html.escape(label) + "</b><br><i>"
                       + html.escape(alt) + "</i></p>")
            i += 1
            continue

        # table
        if line.strip().startswith("|") and i + 1 < len(lines) \
                and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            out.append("<table border='1' cellpadding='5' cellspacing='0'>")
            out.append("<tr>" + "".join(f"<td><b>{inline(c)}</b></td>" for c in header) + "</tr>")
            for r in rows:
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
            out.append("</table><p></p>")
            continue

        # headings
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            level = min(len(m.group(1)) + 0, 6)
            out.append(f"<h{level}>{inline(m.group(2))}</h{level}>")
            i += 1
            continue

        # horizontal rule
        if re.match(r"^\s*---+\s*$", line):
            out.append("<hr>")
            i += 1
            continue

        # blockquote
        if line.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].startswith(">"):
                buf.append(lines[i].lstrip("> ").rstrip())
                i += 1
            out.append("<blockquote><i>" + inline(" ".join(buf)) + "</i></blockquote>")
            continue

        # lists
        if re.match(r"^\s*[-*]\s+", line) or re.match(r"^\s*\d+\.\s+", line):
            ordered = bool(re.match(r"^\s*\d+\.\s+", line))
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>")
            while i < len(lines) and (re.match(r"^\s*[-*]\s+", lines[i])
                                      or re.match(r"^\s*\d+\.\s+", lines[i])):
                item = re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", lines[i])
                out.append(f"<li>{inline(item)}</li>")
                i += 1
            out.append(f"</{tag}>")
            continue

        if not line.strip():
            i += 1
            continue

        # paragraph
        buf = [line]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r"^(#{1,6}\s|```|\||>|\s*[-*]\s|\s*\d+\.\s|!\[|\s*---+\s*$)", lines[i]):
            buf.append(lines[i])
            i += 1
        out.append("<p>" + inline(" ".join(buf)) + "</p>")

    out.append("</body></html>")
    return "\n".join(out)


if __name__ == "__main__":
    with open(sys.argv[1]) as fh:
        sys.stdout.write(convert(fh.read()))
