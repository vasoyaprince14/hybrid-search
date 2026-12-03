#!/usr/bin/env python3
"""Exports the article's illustrations: looping GIFs and static PNGs.

Same scene builders as the video, so the blog and the video cannot drift apart.
Captions are stripped — in an article the surrounding prose does that job, and
a subtitle bar inside a figure just repeats the paragraph above it.

    /tmp/vidvenv/bin/python make_gifs.py
"""
import os
import subprocess

from PIL import Image

import scenes
from kit import H, CAPTION_H

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.path.join(HERE, "..", "assets", "figures"))
TMP = os.path.join(HERE, "_gif_tmp")

# width the blog renders figures at; 1200 is plenty for a 2x retina column
GIF_W = 1200
PNG_W = 1600


def crop(img):
    """Drop the caption bar so figures stand on their own."""
    return img.crop((0, 0, img.width, H - CAPTION_H))


def write_gif(name, frames, durations, loop_pause=1.8):
    """Palette-optimised GIF via ffmpeg (Pillow's own GIF quantiser is poor)."""
    if os.path.isdir(TMP):
        subprocess.run(["rm", "-rf", TMP], check=True)
    os.makedirs(TMP)

    durs = list(durations)
    durs[-1] = max(durs[-1], loop_pause)

    for i, f in enumerate(frames):
        crop(f).resize((GIF_W, int(crop(f).height * GIF_W / f.width)),
                       Image.LANCZOS).save(os.path.join(TMP, f"g{i:04d}.png"))

    concat = os.path.join(TMP, "concat.txt")
    with open(concat, "w") as fh:
        for i, dur in enumerate(durs):
            fh.write(f"file 'g{i:04d}.png'\nduration {dur:.3f}\n")
        fh.write(f"file 'g{len(frames)-1:04d}.png'\n")

    palette = os.path.join(TMP, "palette.png")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                    "-i", concat, "-vf", "palettegen=max_colors=128", palette], check=True)
    path = os.path.join(OUT, name)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                    "-i", concat, "-i", palette,
                    "-lavfi", "fps=12[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=3",
                    "-loop", "0", path], check=True)
    size = os.path.getsize(path) / 1024
    print(f"  {name:<34} {len(frames):>3} frames  {size:>7.0f} KB")


def write_png(name, frame):
    img = crop(frame)
    img = img.resize((PNG_W, int(img.height * PNG_W / img.width)), Image.LANCZOS)
    path = os.path.join(OUT, name)
    img.save(path, optimize=True)
    print(f"  {name:<34} {os.path.getsize(path)/1024:>19.0f} KB")


def main():
    os.makedirs(OUT, exist_ok=True)

    # --- 1. the query pipeline, built up step by step ---------------------
    pipe = scenes.pipeline()
    build = [f for f, _, _ in pipe[:7]]                      # the 7 reveal stages
    flow = [f for f, dur, _ in pipe[7:] if dur < 0.1]        # the packet animation
    write_gif("pipeline-build.gif", build, [1.5] * 7, loop_pause=2.6)
    write_gif("pipeline-flow.gif", flow, [1 / 18] * len(flow), loop_pause=0.6)
    write_png("pipeline.png", pipe[6][0])

    # --- 2. BM25 vs vector on the same query ------------------------------
    bm = scenes.bm25_fail()
    write_gif("bm25-failure.gif", [f for f, _, _ in bm[:9]] + [bm[-2][0], bm[-1][0]],
              [0.18] * 9 + [1.6, 2.4], loop_pause=2.8)
    # static counterpart — Google Docs and print cannot animate a GIF
    write_png("bm25-failure.png", bm[-1][0])
    write_png("bm25-vs-vector.png", scenes.side_by_side()[0][0])
    write_png("identifier-query.png", scenes.identifier()[1][0])

    # --- 3. what BM25 counts ----------------------------------------------
    ex = scenes.bm25_explainer()
    write_gif("bm25-explained.gif", [f for f, _, _ in ex], [1.5] * len(ex), loop_pause=2.6)
    write_png("bm25-blind-spot.png", ex[-1][0])

    # --- 4. the embedding space (real PCA) --------------------------------
    emb = scenes.embedding_space()
    write_gif("embedding-space.gif", [f for f, _, _ in emb], [1.7] * len(emb), loop_pause=3.0)
    write_png("embedding-space.png", emb[-1][0])

    # --- 5. RRF, and the document it gets wrong ---------------------------
    r = scenes.rrf()
    write_gif("rrf-worked-example.gif", [r[0][0], r[2][0], r[3][0]],
              [2.0, 2.2, 2.2], loop_pause=3.0)
    write_png("rrf-worked-example.png", r[2][0])

    # --- 6. results -------------------------------------------------------
    res = scenes.results()
    write_gif("results-reveal.gif", [f for f, _, _ in res], [1.3] * len(res), loop_pause=3.4)
    write_png("results.png", res[-1][0])
    write_png("significance.png", scenes.significance()[1][0])

    bt = scenes.by_type()
    write_gif("by-query-type.gif", [f for f, _, _ in bt], [1.8] * len(bt), loop_pause=3.0)
    write_png("by-query-type.png", bt[-1][0])

    write_png("reranking.png", scenes.rerank()[1][0])
    write_png("decision-guide.png", scenes.decision()[0][0])
    write_png("speed-vs-relevance.png", scenes.framing()[2][0])

    if os.path.isdir(TMP):
        subprocess.run(["rm", "-rf", TMP], check=True)
    print(f"\nwrote {OUT}")

    export_docs_set()


# Static, numbered copies for Google Docs / print, in the order the article
# uses them. Docs cannot animate a GIF, so every animated figure is replaced by
# its final frame — the state the animation builds up to.
DOCS_ORDER = [
    ("01", "speed-vs-relevance.png"),
    ("02", "bm25-failure.png"),
    ("03", "bm25-vs-vector.png"),
    ("04", "identifier-query.png"),
    ("05", "bm25-blind-spot.png"),
    ("06", "embedding-space.png"),
    ("07", "pipeline.png"),
    ("08", "pipeline.png"),
    ("09", "rrf-worked-example.png"),
    ("10", "results.png"),
    ("11", "by-query-type.png"),
    ("12", "significance.png"),
    ("13", "reranking.png"),
    ("14", "decision-guide.png"),
]


def export_docs_set(width=1200):
    docs_dir = os.path.join(OUT, "docs")
    os.makedirs(docs_dir, exist_ok=True)
    print("\nGoogle Docs set (static, numbered in article order):")
    for num, src in DOCS_ORDER:
        img = Image.open(os.path.join(OUT, src))
        img = img.resize((width, int(img.height * width / img.width)), Image.LANCZOS)
        name = f"fig-{num}-{src}"
        path = os.path.join(docs_dir, name)
        img.save(path, optimize=True)
        print(f"  {name:<40} {os.path.getsize(path)/1024:>6.0f} KB")


if __name__ == "__main__":
    main()
