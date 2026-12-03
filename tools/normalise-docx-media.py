#!/usr/bin/env python3
"""Rename a .docx's media parts to the conventional image1.png, image2.png, ...

Pandoc names media parts after the relationship that points at them
(`media/rId11.png`). That is legal OOXML — the relationship, the blip reference
and the content-type Override all line up, and Word opens it fine — but it is
not what Word itself emits, and Google Docs' .docx importer silently drops the
images, leaving empty picture frames behind.

This rewrites the three places a media part is named so the package matches the
convention Word produces:

  word/media/<name>            the part itself
  word/_rels/document.xml.rels relationship Target
  [Content_Types].xml          Override PartName

    python3 tools/normalise-docx-media.py BLOG.docx
"""
import os
import re
import shutil
import sys
import zipfile


def normalise(path: str) -> int:
    src = zipfile.ZipFile(path)
    names = src.namelist()

    media = sorted(n for n in names if n.startswith("word/media/"))
    if not media:
        print("no media parts; nothing to do")
        return 0

    # media/rId11.png -> media/image1.png, preserving order of appearance
    mapping = {}
    for i, old in enumerate(media, 1):
        ext = os.path.splitext(old)[1]
        mapping[old] = f"word/media/image{i}{ext}"

    rels_path = "word/_rels/document.xml.rels"
    ct_path = "[Content_Types].xml"
    rels = src.read(rels_path).decode("utf8")
    ct = src.read(ct_path).decode("utf8")

    for old, new in mapping.items():
        old_rel = old[len("word/"):]          # media/rId11.png
        new_rel = new[len("word/"):]          # media/image1.png
        rels = rels.replace(f'Target="{old_rel}"', f'Target="{new_rel}"')
        ct = ct.replace(f'PartName="/{old}"', f'PartName="/{new}"')

    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
        for item in src.infolist():
            data = src.read(item.filename)
            name = item.filename
            if name == rels_path:
                data = rels.encode("utf8")
            elif name == ct_path:
                data = ct.encode("utf8")
            elif name in mapping:
                name = mapping[name]
            out.writestr(name, data)
    src.close()
    shutil.move(tmp, path)
    return len(mapping)


def verify(path: str) -> None:
    import xml.etree.ElementTree as ET

    z = zipfile.ZipFile(path)
    R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

    media = {n for n in z.namelist() if n.startswith("word/media/")}
    rels = ET.fromstring(z.read("word/_rels/document.xml.rels"))
    img_rels = {r.get("Id"): r.get("Target") for r in rels
                if r.get("Type", "").endswith("/image")}
    ct = ET.fromstring(z.read("[Content_Types].xml"))
    declared = {o.get("PartName") for o in ct if o.tag.endswith("Override")}
    declared |= {"/" + e for e in
                 (d.get("Extension") for d in ct if d.tag.endswith("Default")) if e}
    doc = ET.fromstring(z.read("word/document.xml"))
    embeds = [b.get(R + "embed") for b in doc.iter()
              if b.tag.endswith("}blip") and b.get(R + "embed")]

    problems = []
    for rid in embeds:
        if rid not in img_rels:
            problems.append(f"blip {rid} has no relationship")
            continue
        part = "word/" + img_rels[rid]
        if part not in media:
            problems.append(f"{rid} -> {part} not in package")
        ext = os.path.splitext(part)[1].lstrip(".")
        if f"/{part}" not in declared and f"/{ext}" not in declared:
            problems.append(f"{part} has no content type")

    print(f"  media parts:        {len(media)}")
    print(f"  image rels:         {len(img_rels)}")
    print(f"  blip references:    {len(embeds)}")
    print(f"  naming:             {sorted(media)[0].split('/')[-1]} ...")
    print(f"  problems:           {problems or 'none'}")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "BLOG.docx"
    n = normalise(target)
    print(f"renamed {n} media parts in {target}")
    verify(target)
