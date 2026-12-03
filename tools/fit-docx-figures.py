#!/usr/bin/env python3
"""Make the figures legible in a Google Doc.

The figures are composed on a 1920x1080 video frame, so they carry margins that
are fine on screen and wasteful on a page. Pandoc then sizes them at their
native 1200px (5.83in), inside a 6.5in text column. The result is roughly a
0.39x reduction of the original composition — a 25px label lands at under 10px
on the page, which is why the figures read as unreadable smudges.

Two changes, applied together:

  1. Crop each figure to its content, reclaiming 10-24% of the width.
  2. Widen the page (0.5in margins -> 7.5in text column) and stretch every
     image to fill it.

Net effect is about 1.4x larger type in the figures, with no re-rendering.

    python3 tools/fit-docx-figures.py BLOG.docx
"""
import io
import os
import re
import shutil
import sys
import zipfile
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops

BG = (13, 17, 23)          # the figures' background colour
EMU_PER_INCH = 914400
TWIPS_PER_INCH = 1440
MARGIN_IN = 0.5
PAGE_WIDTH_IN = 8.5
TEXT_WIDTH_IN = PAGE_WIDTH_IN - 2 * MARGIN_IN      # 7.5in
PAD = 16                   # keep a little breathing room after cropping


def crop_to_content(data: bytes) -> tuple[bytes, int, int]:
    im = Image.open(io.BytesIO(data)).convert("RGB")
    bg = Image.new("RGB", im.size, BG)
    mask = ImageChops.difference(im, bg).convert("L").point(
        lambda v: 255 if v > 8 else 0)
    box = mask.getbbox()
    if box:
        l, t, r, b = box
        l, t = max(0, l - PAD), max(0, t - PAD)
        r, b = min(im.width, r + PAD), min(im.height, b + PAD)
        im = im.crop((l, t, r, b))
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue(), im.width, im.height


def main(path: str) -> None:
    src = zipfile.ZipFile(path)
    media = sorted(n for n in src.namelist() if n.startswith("word/media/"))

    sizes = {}
    new_media = {}
    for name in media:
        data = src.read(name)
        cropped, w, h = crop_to_content(data)
        new_media[name] = cropped
        sizes[name] = (w, h)
        before = Image.open(io.BytesIO(data)).size
        print(f"  {os.path.basename(name):<16} {before[0]}x{before[1]} -> {w}x{h}")

    # rId -> media part, so each drawing can be resized to its own aspect ratio
    rels = ET.fromstring(src.read("word/_rels/document.xml.rels"))
    rid_to_part = {r.get("Id"): "word/" + r.get("Target") for r in rels
                   if r.get("Type", "").endswith("/image")}

    doc = src.read("word/document.xml").decode("utf8")

    # Widen the page. Pandoc emits a <w:sectPr> carrying only footnote settings
    # and no <w:pgSz>/<w:pgMar> at all, leaving page setup to the reading
    # application's defaults (Letter, 1in margins -> a 6.5in column). Sizing
    # images to 7.5in without fixing that would make every figure wider than
    # the column, so the page setup is written explicitly here.
    mar = int(MARGIN_IN * TWIPS_PER_INCH)
    page_setup = (
        f'<w:pgSz w:w="{int(PAGE_WIDTH_IN * TWIPS_PER_INCH)}" '
        f'w:h="{int(11 * TWIPS_PER_INCH)}"/>'
        f'<w:pgMar w:top="{mar}" w:right="{mar}" w:bottom="{mar}" w:left="{mar}" '
        f'w:header="720" w:footer="720" w:gutter="0"/>'
    )
    if "<w:pgSz" in doc:
        doc = re.sub(r'(<w:pgMar\b[^>]*?)w:left="\d+"',
                     lambda m: f'{m.group(1)}w:left="{mar}"', doc)
        doc = re.sub(r'(<w:pgMar\b[^>]*?)w:right="\d+"',
                     lambda m: f'{m.group(1)}w:right="{mar}"', doc)
    elif "</w:sectPr>" in doc:
        # pgSz/pgMar belong after footnotePr/endnotePr in the schema's order
        doc = doc.replace("</w:sectPr>", page_setup + "</w:sectPr>", 1)
    else:
        sys.exit("no <w:sectPr> to attach page setup to")

    # stretch each drawing to the full text column, preserving aspect ratio
    target_cx = int(TEXT_WIDTH_IN * EMU_PER_INCH)
    order = re.findall(r'r:embed="([^"]+)"', doc)
    extents = list(re.finditer(r'<wp:extent cx="\d+" cy="\d+"', doc))
    if len(order) != len(extents):
        sys.exit(f"drawing/extent mismatch: {len(order)} vs {len(extents)}")

    out_parts = []
    last = 0
    for rid, m in zip(order, extents):
        part = rid_to_part.get(rid)
        w, h = sizes.get(part, (1200, 592))
        cy = int(target_cx * h / w)
        out_parts.append(doc[last:m.start()])
        out_parts.append(f'<wp:extent cx="{target_cx}" cy="{cy}"')
        last = m.end()
    out_parts.append(doc[last:])
    doc = "".join(out_parts)

    # The inner <a:ext> is the shape frame; it must match <wp:extent> or the
    # picture is drawn at the old size inside a larger box and comes out
    # squashed. They appear in the same document order, so zip them.
    new_extents = re.findall(r'<wp:extent cx="(\d+)" cy="(\d+)"', doc)
    inner = list(re.finditer(r'<a:ext cx="\d+" cy="\d+"', doc))
    if len(inner) != len(new_extents):
        sys.exit(f"a:ext/wp:extent mismatch: {len(inner)} vs {len(new_extents)}")
    parts, last = [], 0
    for (cx, cy), m in zip(new_extents, inner):
        parts.append(doc[last:m.start()])
        parts.append(f'<a:ext cx="{cx}" cy="{cy}"')
        last = m.end()
    parts.append(doc[last:])
    doc = "".join(parts)

    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
        for item in src.infolist():
            name = item.filename
            if name == "word/document.xml":
                out.writestr(name, doc.encode("utf8"))
            elif name in new_media:
                out.writestr(name, new_media[name])
            else:
                out.writestr(name, src.read(name))
    src.close()
    shutil.move(tmp, path)

    print(f"\n  page text column: {TEXT_WIDTH_IN}in  (margins {MARGIN_IN}in)")
    print(f"  images sized to:  {TEXT_WIDTH_IN}in wide")
    print(f"  effective figure scale vs before: "
          f"{(TEXT_WIDTH_IN / 5.83) * (1200 / max(w for w, _ in sizes.values())):.2f}x")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "BLOG.docx")
