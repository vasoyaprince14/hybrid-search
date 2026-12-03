"""Scene builders.

Each returns a list of (PIL.Image, minimum_duration_seconds, narration_or_None).
Durations are *minimums*: render.py stretches a beat to fit its narration.

Every figure shown is taken from ../assets/ — the real experiment output.
"""
import json
import math
import os

import numpy as np
from PIL import ImageDraw

from kit import (
    W, H, BG, PANEL, CHROME, EDGE, FG, DIM, WHITE,
    AMBER, BLUE, GREEN, RED, PURPLE, tint,
    F_MONO, F_MONO_S, F_MONO_XS, F_MONO_B, F_TITLE, F_H, F_SUB, F_NODE_S,
    mono, sans, canvas, caption, heading, window,
    Node, draw_node, arrow, packet, label, chip,
)

HERE = os.path.dirname(os.path.abspath(__file__))
LINE_H = 34


# =============================================================== title =====

def title():
    out = []
    img, d = canvas()
    out.append((img, 0.4, None))

    img, d = canvas()
    d.text((160, 300), "Beyond Keyword Search", font=F_TITLE, fill=WHITE)
    d.text((160, 382), "Hybrid retrieval with Elasticsearch,", font=F_TITLE, fill=BLUE)
    d.text((160, 464), "BM25 and vector embeddings", font=F_TITLE, fill=BLUE)
    d.line([(160, 570), (560, 570)], fill=GREEN, width=4)
    d.text((160, 606), "72 documents · 45 graded queries · Elasticsearch 9.1",
           font=F_SUB, fill=DIM)
    d.text((160, 656), "Measured, not asserted.", font=F_SUB, fill=FG)
    out.append((img, 3.0,
                "Most articles about hybrid search tell you to combine keyword matching "
                "with semantic search, and that you get the best of both. So I built it, "
                "and measured it. The result was not what I expected."))
    return out


# ====================================================== framing / problem ===

def framing():
    """Relevance vs speed — the question the article is actually asking."""
    out = []
    for stage, vo in (
        (0, "There is a lot of good material on making Elasticsearch fast. "
            "Shard sizing, bulk ingestion, pagination."),
        (1, "This is a different question. Given that results come back quickly, "
            "are they the right results?"),
        (2, "A search engine can be flawlessly fast and still useless."),
    ):
        img, d = canvas()
        fast = Node(190, 330, 620, 190, "SPEED", "shards · caching · pagination\np99 latency", PURPLE)
        rel = Node(1110, 330, 620, 190, "RELEVANCE",
                   "did it return the right thing?\nfor the right person", GREEN)
        draw_node(d, fast, active=(stage == 0), dim=(stage >= 1))
        draw_node(d, rel, active=(stage >= 1), dim=(stage == 0))
        d.text((935, 408), "vs", font=F_H, fill=DIM)
        if stage >= 2:
            d.text((190, 596), "“something to stop my neck hurting at my desk”",
                   font=sans(38), fill=WHITE)
            d.text((190, 654), "→  top result: a desk mat, because “desk” appeared twice",
                   font=sans(34), fill=RED)
            d.text((190, 714), "The p99 was fine. The system matched the string and missed the person.",
                   font=sans(30), fill=DIM)
        caption(d, vo)
        out.append((img, 2.6, vo))
    return out


# ================================================= BM25 failure (terminal) ==

_BM25_ROWS = [
    (" 1  Hush 700 Noise Cancelling Headphones", GREEN),
    (" 2  Nimbus Air 13 ARM Edition", FG),
    (" 3  Hush 700 Wired Studio Headphones", FG),
    (" 4  Vertex Studio 15 Creator Laptop", FG),
    (" 5  Clearvoice Boom Arm Desk Mount", FG),
    (" 6  Vertex Studio 15 Linux Edition", FG),
    (" 7  Cedar Book 11 Cloud", FG),
    (" 8  Clarity 27 4K IPS Monitor", FG),
]


def _bm25_frame(n_rows, highlight, cap):
    img, d = canvas()
    cx, cy = window(d, "bash — hybrid-search", y=250, h=450)
    d.text((cx, cy), '$ npx tsx scripts/compare-query.ts "block out office noise"',
           font=F_MONO, fill=WHITE)
    d.text((cx, cy + 56), "BM25", font=F_MONO_B, fill=AMBER)
    for j in range(n_rows):
        txt, col = _BM25_ROWS[j]
        yy = cy + 100 + j * LINE_H
        if highlight and j == 1:
            d.rounded_rectangle([cx - 14, yy - 6, cx + 820, yy + 30], radius=6, fill=(66, 22, 24))
            d.rectangle([cx - 14, yy - 6, cx - 9, yy + 30], fill=RED)
            col = RED
        d.text((cx, yy), txt, font=F_MONO, fill=col)
    caption(d, cap)
    return img


def bm25_fail():
    out = []
    cap = "A keyword search for “block out office noise”."
    for i in range(len(_BM25_ROWS) + 1):
        out.append((_bm25_frame(i, False, cap), 0.15, None))
    out.append((_bm25_frame(8, False, cap), 1.4,
                "Here is a keyword search for: block out office noise."))
    out.append((_bm25_frame(8, True, "The second result is a laptop."), 2.2,
                "The second result is a laptop."))
    out.append((_bm25_frame(8, True,
                            "Its description says “no fan and no noise at all.” "
                            "The word matches. The meaning is the exact opposite."), 3.0,
                "Its description says: no fan, and no noise at all. The word noise is there. "
                "The meaning is the exact opposite of what the user wanted."))
    return out


def side_by_side():
    bm = ["Hush 700 Noise Cancelling He", "Nimbus Air 13 ARM Edition",
          "Hush 700 Wired Studio Headph", "Vertex Studio 15 Creator Lap",
          "Clearvoice Boom Arm Desk Mou", "Vertex Studio 15 Linux Editi",
          "Cedar Book 11 Cloud", "Clarity 27 4K IPS Monitor"]
    vec = ["Hush 700 Noise Cancelling He", "Clearvoice Headset Pro w/Boom",
           "Clearvoice Conference Speake", "Hush 700 Wired Studio Headph",
           "Hush Buds Pro Wireless Earbu", "Clearvoice Pop Filter + Shoc",
           "Hush 300 On-Ear Headphones", "Clearvoice Boom Arm Desk Mou"]
    bad = {1, 3, 5, 6, 7}
    out = []
    for vo in (
        "Switch to vector search, and the audio products come back. All the way down.",
        "Two retrievers. Two completely different ways of being wrong.",
    ):
        img, d = canvas()
        cx, cy = window(d, "BM25  vs  vector — same query", y=270, h=410)
        d.text((cx, cy), "BM25", font=F_MONO_B, fill=AMBER)
        d.text((cx + 860, cy), "Vector", font=F_MONO_B, fill=BLUE)
        d.line([(cx + 820, cy - 10), (cx + 820, cy + 330)], fill=EDGE, width=2)
        for j in range(8):
            yy = cy + 56 + j * LINE_H
            d.text((cx, yy), f"{j+1:2d}  {bm[j]}", font=F_MONO, fill=RED if j in bad else FG)
            d.text((cx + 860, yy), f"{j+1:2d}  {vec[j]}", font=F_MONO, fill=GREEN)
        caption(d, vo)
        out.append((img, 2.4, vo))
    return out


def identifier():
    bm = ["Relay AX-2200 Wi-Fi 6 Router", "Relay AX-5400 Mesh System",
          "Lumen Forge 14 Developer Lap", "Lumen Forge 14 (Refurbished)",
          "Vault NVMe 2TB PCIe Gen4 SSD"]
    vec = ["Relay AX-2200 Wi-Fi 6 Router", "Relay AX-5400 Mesh System",
           "Orion Rig 17 Gaming Laptop", "Nimbus Air 13 Ultralight",
           "Tactile 87 Hot-Swap Barebone", "Lumen Forge 14 Developer Lap",
           "Nimbus Air 13 ARM Edition", "Atlas Frame 15 Modular Noteb"]
    out = []
    for show, vo in (
        (False, "So delete BM25? No — because this breaks something else. "
                "This is a part number."),
        (True, "BM25 returns five results and stops. Vector search confidently returns fifty."),
        (True, "For a part number, I found one thing and nothing else matched is the "
               "correct answer. Dense retrieval cannot say that."),
    ):
        img, d = canvas()
        cx, cy = window(d, "bash — hybrid-search", y=200, h=570)
        d.text((cx, cy), '$ npx tsx scripts/compare-query.ts "AX-2200"', font=F_MONO, fill=WHITE)
        d.text((cx, cy + 62), "BM25", font=F_MONO_B, fill=AMBER)
        d.text((cx + 860, cy + 62), "Vector", font=F_MONO_B, fill=BLUE)
        for j, t in enumerate(bm):
            d.text((cx, cy + 116 + j * LINE_H), f"{j+1:2d}  {t}", font=F_MONO,
                   fill=GREEN if j == 0 else FG)
        for j, t in enumerate(vec):
            d.text((cx + 860, cy + 116 + j * LINE_H), f"{j+1:2d}  {t}", font=F_MONO,
                   fill=GREEN if j == 0 else (FG if j < 2 else DIM))
        if show:
            chip(d, cx - 10, cy + 404, "5 results — then nothing matched", AMBER)
            chip(d, cx + 850, cy + 404, "50 results — everything is a bit similar", BLUE)
        caption(d, vo)
        out.append((img, 2.6, vo))
    return out


# ============================================================ BM25 explainer =

def bm25_explainer():
    """What BM25 actually counts, and the one thing it cannot see."""
    out = []
    steps = [
        (0, "So why does that happen? BM25 scores on three things.",
         None),
        (1, "Term frequency — how often your word appears, with diminishing returns, "
            "so keyword stuffing cannot win.",
         "term frequency"),
        (2, "Inverse document frequency — rare words count for more. "
            "Laptop appears in 22 of the 72 documents. GaN appears in exactly one.",
         "inverse document frequency"),
        (3, "And length normalisation, so a match in a short title outweighs one "
            "buried in a long paragraph.",
         "length normalisation"),
        (4, "What BM25 has no access to is meaning. It cannot know that containers "
            "implies Docker, or that echoey describes a room.",
         "meaning"),
    ]
    for stage, vo, _ in steps:
        img, d = canvas()
        heading(d, "What BM25 counts", "term statistics — no notion of meaning", y=90)

        boxes = [
            (Node(130, 260, 500, 210, "Term frequency",
                  "how often the word appears\nsaturating, not linear", AMBER), 1),
            (Node(710, 260, 500, 210, "Inverse doc. frequency",
                  "rare words count for more\n“GaN” in 1 doc · “laptop” in 22", AMBER), 2),
            (Node(1290, 260, 500, 210, "Length normalisation",
                  "a short title beats\na long description", AMBER), 3),
        ]
        for node, at in boxes:
            draw_node(d, node, active=(stage == at), dim=(stage < at))

        blind = Node(460, 560, 1000, 180, "No notion of meaning",
                     "“containers” ⇏ “Docker”     “echoey” ⇏ reverberant room", RED)
        draw_node(d, blind, active=(stage >= 4), dim=(stage < 4), dashed=True)

        if stage >= 4:
            d.text((470, 772), "This is the gap embeddings exist to close.",
                   font=sans(30), fill=DIM)
        caption(d, vo)
        out.append((img, 2.4, vo))
    return out


# ======================================================== embedding space ===

_VEC_CACHE = {}


def _projection():
    """PCA of the real 384-dim vectors down to 2D. Cached."""
    if _VEC_CACHE:
        return _VEC_CACHE
    data = json.load(open(os.path.join(HERE, "vectors.json")))
    docs = data["docs"]
    X = np.array([d["embedding"] for d in docs], dtype=np.float64)
    Q = {q["text"]: np.array(q["embedding"], dtype=np.float64) for q in data["queries"]}

    mu = X.mean(axis=0)
    Xc = X - mu
    # Top-2 principal components via SVD.
    _, _, Vt = np.linalg.svd(Xc, full_matrices=False)
    comp = Vt[:2]

    P = Xc @ comp.T
    QP = {k: (v - mu) @ comp.T for k, v in Q.items()}

    lo, hi = P.min(axis=0), P.max(axis=0)
    _VEC_CACHE.update(docs=docs, P=P, QP=QP, lo=lo, hi=hi, X=X, Q=Q)
    return _VEC_CACHE


CAT_COLOR = {
    "audio": BLUE, "laptops": AMBER, "monitors": GREEN, "keyboards": PURPLE,
    "mice": (255, 140, 180), "storage": (120, 220, 220), "networking": (255, 180, 90),
    "furniture": (160, 170, 190), "accessories": (190, 150, 120), "power": (220, 200, 120),
}


def embedding_space():
    """Real PCA projection, with a real query and its real nearest neighbours."""
    pr = _projection()
    docs, P, QP, lo, hi = pr["docs"], pr["P"], pr["QP"], pr["lo"], pr["hi"]
    X, Q = pr["X"], pr["Q"]

    PX0, PY0, PW, PH = 520, 190, 1180, 640

    def to_px(p):
        x = PX0 + (p[0] - lo[0]) / (hi[0] - lo[0]) * PW
        y = PY0 + PH - (p[1] - lo[1]) / (hi[1] - lo[1]) * PH
        return x, y

    qtext = "block out office noise"
    qv = Q[qtext]
    sims = X @ qv / (np.linalg.norm(X, axis=1) * np.linalg.norm(qv))
    top = np.argsort(-sims)[:5]

    out = []
    stages = [
        (0, "An embedding model turns text into a list of numbers — here, "
            "384 of them — positioned so that similar meanings land near each other."),
        (1, "This is a real projection of all seventy two products. Colour is category. "
            "Remember we are looking at two dimensions out of three hundred and eighty four."),
        (2, "Nothing told the model what a category was, yet audio and laptops "
            "land in different regions, from the product copy alone."),
        (3, "Now drop the query into the same space."),
        (4, "Its nearest neighbours are the headphones, the headset and the speakerphone. "
            "Not one of them shares a useful word with the query."),
    ]
    for stage, vo in stages:
        img, d = canvas()
        heading(d, "The embedding space",
                "PCA of the real 384-dim vectors · 2-D keeps only a slice of it", y=70)

        # left-hand explainer column
        d.text((100, 230), "“block out", font=mono(27), fill=WHITE)
        d.text((100, 264), "  office noise”", font=mono(27), fill=WHITE)
        arrow(d, (150, 318), (150, 372), BLUE, 3)
        d.rounded_rectangle([100, 384, 430, 474], radius=10,
                            fill=tint(BLUE, 0.16), outline=BLUE, width=2)
        d.text((122, 400), "[0.021, −0.118,", font=mono(21), fill=BLUE)
        d.text((122, 428), "  0.077, … ]", font=mono(21), fill=BLUE)
        d.text((122, 448), "384 dimensions", font=mono(17), fill=DIM)
        if stage >= 1:
            arrow(d, (150, 492), (150, 548), BLUE, 3)
            d.text((100, 562), "nearest", font=sans(26, True), fill=WHITE)
            d.text((100, 594), "neighbours", font=sans(26, True), fill=WHITE)
            d.text((100, 634), "= most similar", font=sans(22), fill=DIM)
            d.text((100, 662), "  meaning", font=sans(22), fill=DIM)

        # plot frame
        d.rounded_rectangle([PX0 - 30, PY0 - 30, PX0 + PW + 30, PY0 + PH + 30],
                            radius=14, fill=PANEL, outline=EDGE, width=2)

        if stage >= 1:
            for i, doc in enumerate(docs):
                x, y = to_px(P[i])
                col = CAT_COLOR.get(doc["category"], FG)
                is_top = stage >= 4 and i in top
                if stage >= 3 and not is_top and stage >= 4:
                    col = tuple(int(c * 0.40 + BG[j] * 0.60) for j, c in enumerate(col))
                r = 11 if is_top else 7
                if is_top:
                    d.ellipse([x - r - 7, y - r - 7, x + r + 7, y + r + 7], fill=tint(GREEN, 0.5))
                d.ellipse([x - r, y - r, x + r, y + r],
                          fill=col, outline=WHITE if is_top else None, width=2)

        if stage >= 2:
            # name the regions the eye should find, on a pill so they stay legible
            for cat, dy in (("audio", 86), ("laptops", -92)):
                idx = [i for i, dd in enumerate(docs) if dd["category"] == cat]
                mx = float(np.mean([to_px(P[i])[0] for i in idx]))
                my = float(np.mean([to_px(P[i])[1] for i in idx])) + dy
                my = max(PY0 + 16, min(PY0 + PH - 54, my))
                col = CAT_COLOR[cat]
                f = sans(26, True)
                tw = d.textlength(cat, font=f)
                d.rounded_rectangle([mx - tw / 2 - 14, my - 7, mx + tw / 2 + 14, my + 37],
                                    radius=9, fill=BG, outline=col, width=2)
                d.text((mx - tw / 2, my), cat, font=f, fill=col)

        if stage >= 3:
            qx, qy = to_px(QP[qtext])
            for rad, alpha in ((54, 0.30), (38, 0.45)):
                d.ellipse([qx - rad, qy - rad, qx + rad, qy + rad],
                          outline=tint(WHITE, alpha), width=3)
            d.polygon([(qx, qy - 17), (qx + 15, qy), (qx, qy + 17), (qx - 15, qy)], fill=WHITE)
            label(d, qx, qy + 62, "query", WHITE, sans(24, True), anchor="mt")

        if stage >= 4:
            yy = PY0 + PH + 70
            d.text((PX0 - 30, yy + 8), "nearest:", font=F_MONO_S, fill=DIM)
            xx = PX0 + 80
            for i in top[:3]:
                t = docs[i]["title"][:24]
                xx += chip(d, xx, yy, t, GREEN, font=F_MONO_XS) + 16

        caption(d, vo)
        out.append((img, 2.6, vo))
    return out


# =========================================================== the pipeline ===

def _pipeline_nodes():
    """Filters sit between the two retrievers on purpose: one compiled filter
    set, handed to both, is the point the diagram needs to make."""
    q = Node(810, 110, 300, 64, "User query", None, FG)
    api = Node(760, 212, 400, 64, "Search API", "validate · auth · bound size", PURPLE)
    qu = Node(700, 316, 520, 80, "Query understanding",
              "normalise · extract filters · classify", PURPLE)
    bm = Node(170, 452, 430, 120, "BM25 retriever",
              "multi_match · phrase\nSKU boost ×15", AMBER)
    flt = Node(755, 462, 410, 100, "Filters",
               "visibility · status · price", RED)
    kn = Node(1320, 452, 430, 120, "Vector retriever",
              "embed query\nHNSW approximate kNN", BLUE)
    fus = Node(700, 626, 520, 86, "Fusion",
               "RRF or weighted · per-query weights", GREEN)
    rr = Node(760, 748, 400, 64, "Rerank?", "only if measured", DIM)
    res = Node(810, 850, 300, 60, "Results", None, GREEN)
    return q, api, qu, bm, kn, flt, fus, rr, res


def _pipeline_edges(d, stage=99):
    q, api, qu, bm, kn, flt, fus, rr, res = _pipeline_nodes()
    arrow(d, q.bottom, (api.cx, api.y - 6), FG, 3)
    if stage >= 2:
        arrow(d, api.bottom, (qu.cx, qu.y - 6), FG, 3)
    if stage >= 4:
        arrow(d, (qu.cx - 140, qu.y + qu.h), (bm.cx, bm.y - 6), AMBER, 3,
              elbow=(bm.cx, qu.y + qu.h + 34))
        arrow(d, (qu.cx + 140, qu.y + qu.h), (kn.cx, kn.y - 6), BLUE, 3,
              elbow=(kn.cx, qu.y + qu.h + 34))
        arrow(d, (bm.cx, bm.y + bm.h), (fus.cx - 140, fus.y - 6), AMBER, 3,
              elbow=(bm.cx, fus.y - 36))
        arrow(d, (kn.cx, kn.y + kn.h), (fus.cx + 140, fus.y - 6), BLUE, 3,
              elbow=(kn.cx, fus.y - 36))
    if stage >= 5:
        arrow(d, flt.left, (bm.x + bm.w + 6, bm.cy), RED, 3, dashed=True)
        arrow(d, flt.right, (kn.x - 6, kn.cy), RED, 3, dashed=True)
    if stage >= 7:
        arrow(d, fus.bottom, (rr.cx, rr.y - 6), GREEN, 3)
        arrow(d, rr.bottom, (res.cx, res.y - 6), GREEN, 3)


def pipeline():
    out = []
    stages = [
        (1, "So the architecture has to use both. Here is the query path."),
        (2, "The API validates and bounds the request. Query understanding normalises "
            "the text and pulls out any filters hiding in it."),
        (3, "It also decides whether to embed at all. A bare part number skips the "
            "model entirely, which is faster, cheaper, and more accurate."),
        (4, "Then both retrievers run, in a single round trip, because they do not "
            "depend on each other."),
        (5, "And they get an identical filter set. Not applied afterwards. If you filter "
            "one branch and not the other, your result counts collapse, and for a moment "
            "you are holding documents the user is not allowed to see."),
        (6, "The two ranked lists meet at the fusion layer. This is where almost all of "
            "the outcome lives."),
        (7, "Reranking is optional. Measure before you add it."),
    ]
    for stage, vo in stages:
        img, d = canvas()
        q, api, qu, bm, kn, flt, fus, rr, res = _pipeline_nodes()
        heading(d, "Query-time retrieval", None, y=40)
        _pipeline_edges(d, stage)
        draw_node(d, q, active=(stage == 1))
        draw_node(d, api, active=(stage == 2), dim=(stage < 2))
        draw_node(d, qu, active=(stage in (2, 3)), dim=(stage < 2))
        draw_node(d, bm, active=(stage == 4), dim=(stage < 4))
        draw_node(d, kn, active=(stage == 4), dim=(stage < 4))
        draw_node(d, flt, active=(stage == 5), dim=(stage < 5), dashed=True)
        draw_node(d, fus, active=(stage == 6), dim=(stage < 6))
        draw_node(d, rr, active=(stage == 7), dim=(stage < 7), dashed=True)
        draw_node(d, res, active=(stage == 7), dim=(stage < 7))
        if stage == 3:
            chip(d, 1330, 330, "identifier? → skip the embedding", AMBER)
        if stage == 4:
            chip(d, 1420, 120, "one msearch round trip", WHITE)
        if stage == 5:
            chip(d, 60, 470, "same filters, both branches", RED)
        caption(d, vo)
        out.append((img, 2.6, vo))

    # --- flow animation -----------------------------------------------------
    vo_flow = ("End to end: parse, embed, retrieve twice, fuse, return. "
               "About sixteen milliseconds on this index.")
    path = [("q", 16), ("api", 13), ("qu", 13), ("split", 20), ("fuse", 20), ("out", 18)]
    last = None
    for seg, n in path:
        for i in range(n):
            t = i / max(1, n - 1)
            img, d = canvas()
            q, api, qu, bm, kn, flt, fus, rr, res = _pipeline_nodes()
            heading(d, "Query-time retrieval", None, y=40)
            _pipeline_edges(d)
            for nd in (q, api, qu, bm, kn, fus, rr, res):
                draw_node(d, nd)
            draw_node(d, flt, dashed=True)

            if seg == "q":
                packet(d, q.bottom, (api.cx, api.y), t, WHITE)
            elif seg == "api":
                packet(d, api.bottom, (qu.cx, qu.y), t, WHITE)
            elif seg == "qu":
                packet(d, qu.bottom, (qu.cx, qu.y + qu.h + 30), t, WHITE)
            elif seg == "split":
                packet(d, (qu.cx - 140, qu.y + qu.h), (bm.cx, bm.y), t, AMBER,
                       elbow=(bm.cx, qu.y + qu.h + 34))
                packet(d, (qu.cx + 140, qu.y + qu.h), (kn.cx, kn.y), t, BLUE,
                       elbow=(kn.cx, qu.y + qu.h + 34))
            elif seg == "fuse":
                packet(d, (bm.cx, bm.y + bm.h), (fus.cx - 140, fus.y), t, AMBER,
                       elbow=(bm.cx, fus.y - 36))
                packet(d, (kn.cx, kn.y + kn.h), (fus.cx + 140, fus.y), t, BLUE,
                       elbow=(kn.cx, fus.y - 36))
            else:
                packet(d, fus.bottom, (res.cx, res.y), t, GREEN, elbow=(fus.cx, rr.cy))
            caption(d, vo_flow)
            out.append((img, 0.055, None))
            last = img
    # hold the completed path while the line is spoken
    out.append((last, 1.0, vo_flow))
    return out


# ================================================================ fusion ====

_RRF_ROWS = [
    ("Hush 700 Noise Cancelling Headphones", "1", "1", "1/61 + 1/61 = 0.03279", GREEN, False),
    ("Hush 700 Wired Studio Headphones", "3", "4", "1/63 + 1/64 = 0.03150", FG, False),
    ("Nimbus Air 13 ARM Edition", "2", "9", "1/62 + 1/69 = 0.03062", FG, True),
    ("Clearvoice Boom Arm Desk Mount", "5", "8", "1/65 + 1/68 = 0.03009", FG, False),
    ("Vertex Studio 15 Creator Laptop", "4", "19", "1/64 + 1/79 = 0.02828", FG, False),
]


def rrf():
    out = []
    for hl, vo in (
        (-1, "The standard way to combine two ranked lists is Reciprocal Rank Fusion. "
             "It ignores the scores entirely and reads only position."),
        (-1, "That is clever, because a BM25 score of fourteen point seven and a cosine "
             "similarity of zero point eight three are not comparable quantities. "
             "But ranked third, and ranked third, are."),
        (2, "Here it is on our query. And there is the laptop again — third place, "
            "in the fused ranking."),
        (2, "BM25 ranked it second. Under equal weights, BM25's opinion counts exactly "
            "as much as the vector retriever's. The vector retriever ranked it ninth. "
            "It did not matter enough."),
    ):
        img, d = canvas()
        heading(d, "Fusion:  RRF(d) = Σ  weight / (k + rank)",
                "k = 60, equal weights — real ranks from the repository", y=120)
        cx, cy = window(d, "block out office noise — fused", y=270, h=330)
        d.text((cx, cy), "Document", font=F_MONO_S, fill=DIM)
        d.text((cx + 700, cy), "BM25", font=F_MONO_S, fill=AMBER)
        d.text((cx + 830, cy), "Vector", font=F_MONO_S, fill=BLUE)
        d.text((cx + 990, cy), "RRF score", font=F_MONO_S, fill=DIM)
        d.line([(cx, cy + 32), (cx + 1480, cy + 32)], fill=EDGE, width=2)
        for j, (name, r1, r2, calc, col, _) in enumerate(_RRF_ROWS):
            yy = cy + 50 + j * 40
            if hl == j:
                d.rounded_rectangle([cx - 14, yy - 7, cx + 1480, yy + 33], radius=6,
                                    fill=(66, 22, 24))
                d.rectangle([cx - 14, yy - 7, cx - 9, yy + 33], fill=RED)
                col = RED
            d.text((cx, yy), name, font=F_MONO_S, fill=col)
            d.text((cx + 700, yy), r1, font=F_MONO_S, fill=col)
            d.text((cx + 830, yy), r2, font=F_MONO_S, fill=col)
            d.text((cx + 990, yy), calc, font=F_MONO_S, fill=col)
        caption(d, vo)
        out.append((img, 2.8, vo))
    return out


def licence():
    out = []
    for vo in (
        "One practical note. Elasticsearch has a native RRF retriever. "
        "On a basic licence, it is a four oh three.",
        "So fusion happens in your application — which turns out to be an advantage, "
        "because that is what lets you weight the retrievers per query.",
    ):
        img, d = canvas()
        cx, cy = window(d, "curl — elasticsearch 9.1.0, basic licence", y=270, h=440)
        d.text((cx, cy), "$ curl -X POST localhost:9200/products/_search \\", font=F_MONO, fill=WHITE)
        d.text((cx, cy + 34), "    -d '{\"retriever\":{\"rrf\":{ ... }}}'", font=F_MONO, fill=WHITE)
        d.text((cx, cy + 100), "HTTP 403", font=F_MONO_B, fill=RED)
        d.text((cx, cy + 148), '{"error":{"type":"security_exception",', font=F_MONO, fill=RED)
        d.text((cx, cy + 182), '  "reason":"current license is non-compliant', font=F_MONO, fill=RED)
        d.text((cx, cy + 216), '             for [Reciprocal Rank Fusion (RRF)]"}}', font=F_MONO, fill=RED)
        d.text((cx, cy + 282), "App-side RRF vs native rrf retriever (trial licence):",
               font=F_MONO, fill=DIM)
        d.text((cx, cy + 320), "100% top-10 agreement across all 45 queries",
               font=F_MONO_B, fill=GREEN)
        caption(d, vo)
        out.append((img, 2.8, vo))
    return out


# =============================================================== results ====

_RESULT_ROWS = [
    ("BM25 only", "0.721", "0.680", AMBER),
    ("Vector only", "0.921", "0.891", BLUE),
    ("Hybrid — RRF, equal weights", "0.867", "0.799", RED),
    ("Hybrid — weighted, routed", "0.932", "0.899", GREEN),
    ("Hybrid + cross-encoder rerank", "0.828", "0.777", RED),
]


def _results_frame(shown, hot, boxed, cap):
    img, d = canvas()
    heading(d, "Relevance evaluation", "72 documents · 45 graded queries · NDCG@10", y=130)
    cx, cy = window(d, "npm run evaluate", y=270, h=400)
    d.text((cx, cy), "System", font=F_MONO_B, fill=DIM)
    d.text((cx + 760, cy), "MRR", font=F_MONO_B, fill=DIM)
    d.text((cx + 980, cy), "NDCG@10", font=F_MONO_B, fill=DIM)
    d.line([(cx, cy + 34), (cx + 1350, cy + 34)], fill=EDGE, width=2)
    for j in range(shown):
        name, mrr, ndcg, col = _RESULT_ROWS[j]
        yy = cy + 58 + j * 54
        if hot == j:
            d.rounded_rectangle([cx - 14, yy - 8, cx + 1350, yy + 38], radius=6, fill=(30, 36, 46))
        d.text((cx, yy), name, font=F_MONO, fill=col)
        d.text((cx + 760, yy), mrr, font=F_MONO, fill=FG)
        d.text((cx + 980, yy), ndcg, font=F_MONO_B, fill=col)
    if boxed:
        yv, yr = cy + 58 + 54, cy + 58 + 2 * 54
        d.rounded_rectangle([cx + 950, yv - 10, cx + 1150, yv + 40], radius=8,
                            fill=(20, 54, 93), outline=BLUE, width=3)
        d.text((cx + 980, yv), "0.891", font=F_MONO_B, fill=WHITE)
        d.rounded_rectangle([cx + 950, yr - 10, cx + 1150, yr + 40], radius=8,
                            fill=(92, 26, 28), outline=RED, width=3)
        d.text((cx + 980, yr), "0.799", font=F_MONO_B, fill=WHITE)
        d.line([(cx + 1160, yv + 15), (cx + 1215, yv + 15), (cx + 1215, yr + 15),
                (cx + 1160, yr + 15)], fill=RED, width=3)
        d.text((cx + 1235, (yv + yr) // 2 - 4), "worse", font=F_MONO_B, fill=RED)
    caption(d, cap)
    return img


def results():
    out = []
    reveal = [
        (1, "BM25 alone scores zero point six eight."),
        (2, "Vector alone, zero point eight nine one. A large, real improvement."),
        (3, "Equal-weight RRF — the standard recipe — zero point seven nine nine."),
        (4, "Weighted, query-adaptive fusion recovers it. Zero point eight nine nine."),
        (5, "And the reranker, which we will come back to."),
    ]
    for shown, vo in reveal:
        out.append((_results_frame(shown, shown - 1, False, vo), 2.2, vo))
    vo = ("Look at that third row again. Equal-weight RRF is below vector search on its own. "
          "We added a retriever and a fusion step, and made it worse.")
    out.append((_results_frame(5, None, True, vo), 3.4, vo))
    return out


def significance():
    rows = [
        ("Vector vs BM25", "+0.2113", "<0.0001", "better", GREEN),
        ("Weighted hybrid vs BM25", "+0.2189", "<0.0001", "better", GREEN),
        ("Weighted hybrid vs equal RRF", "+0.0994", "<0.0001", "better", GREEN),
        ("Weighted hybrid vs vector", "+0.0076", "  0.1252", "not separable", AMBER),
        ("Rerank vs no rerank", "−0.0989", " 0.0001", "WORSE", RED),
    ]
    out = []
    for hl, vo in (
        (-1, "And here is the part most benchmark posts skip: testing whether the "
             "differences are real."),
        (3, "Weighted hybrid versus pure vector. A gap of zero point zero zero seven six. "
            "Eight wins, seven losses, thirty ties. p equals zero point one two five."),
        (3, "On forty-five queries, that is not separable. So I am not going to call it a win."),
    ):
        img, d = canvas()
        heading(d, "Paired bootstrap — 20,000 resamples",
                "is the difference real, or is it noise with a decimal point?", y=120)
        cx, cy = window(d, "npx tsx scripts/significance.ts", y=280, h=400)
        d.text((cx, cy), "Comparison", font=F_MONO_B, fill=DIM)
        d.text((cx + 700, cy), "Δ NDCG", font=F_MONO_B, fill=DIM)
        d.text((cx + 920, cy), "p", font=F_MONO_B, fill=DIM)
        d.text((cx + 1120, cy), "Verdict", font=F_MONO_B, fill=DIM)
        d.line([(cx, cy + 34), (cx + 1480, cy + 34)], fill=EDGE, width=2)
        for j, (name, delta, p, verdict, col) in enumerate(rows):
            yy = cy + 58 + j * 54
            if hl == j:
                d.rounded_rectangle([cx - 14, yy - 8, cx + 1480, yy + 38], radius=6,
                                    fill=(56, 45, 14))
                d.rectangle([cx - 14, yy - 8, cx - 9, yy + 38], fill=AMBER)
            d.text((cx, yy), name, font=F_MONO, fill=FG)
            d.text((cx + 700, yy), delta, font=F_MONO, fill=col)
            d.text((cx + 920, yy), p, font=F_MONO, fill=FG)
            d.text((cx + 1120, yy), verdict, font=F_MONO_B, fill=col)
        caption(d, vo)
        out.append((img, 2.8, vo))
    return out


def by_type():
    types = ["exact-identifier", "semantic", "typo", "jargon-spec", "ambiguous", "mixed"]
    bm25 = ["0.997", "0.331", "0.843", "0.878", "0.628", "0.953"]
    vec = ["0.956", "0.780", "0.940", "0.974", "0.907", "0.988"]
    hyb = ["1.000", "0.776", "0.948", "0.974", "0.908", "0.988"]
    out = []
    for mode, vo in (
        (0, "So where does hybrid actually earn its place? Not in the average. In this table."),
        (1, "BM25 on natural-language queries scores zero point three three one. "
            "That is a collapse, not a shortfall."),
        (2, "Pure vector gives up exact part numbers, and it can never return a small result set."),
        (3, "Weighted hybrid is the only column that never falls off a cliff. "
            "That is the real argument for it."),
    ):
        img, d = canvas()
        heading(d, "NDCG@10 by query type", "the same systems, split by what was asked", y=110)
        cx, cy = window(d, "results — per query type", y=250, h=455)
        d.text((cx, cy), "Query type", font=F_MONO_B, fill=DIM)
        d.text((cx + 540, cy), "BM25", font=F_MONO_B, fill=AMBER)
        d.text((cx + 820, cy), "Vector", font=F_MONO_B, fill=BLUE)
        d.text((cx + 1110, cy), "Weighted hybrid", font=F_MONO_B, fill=GREEN)
        d.line([(cx, cy + 34), (cx + 1480, cy + 34)], fill=EDGE, width=2)
        for j, t in enumerate(types):
            yy = cy + 58 + j * 54
            d.text((cx, yy), t, font=F_MONO, fill=FG)
            bad1 = mode >= 1 and j == 1
            bad2 = mode >= 2 and j == 0
            if bad1:
                d.rounded_rectangle([cx + 520, yy - 8, cx + 700, yy + 38], radius=6, fill=(66, 22, 24))
            if bad2:
                d.rounded_rectangle([cx + 800, yy - 8, cx + 980, yy + 38], radius=6, fill=(66, 22, 24))
            d.text((cx + 540, yy), bm25[j], font=F_MONO_B if bad1 else F_MONO,
                   fill=RED if bad1 else FG)
            d.text((cx + 820, yy), vec[j], font=F_MONO_B if bad2 else F_MONO,
                   fill=RED if bad2 else FG)
            d.text((cx + 1110, yy), hyb[j], font=F_MONO, fill=GREEN if mode >= 3 else FG)
        if mode >= 3:
            d.rounded_rectangle([cx + 1090, cy + 48, cx + 1300, cy + 58 + 6 * 54 - 10],
                                radius=8, outline=GREEN, width=3)
        caption(d, vo)
        out.append((img, 2.6, vo))
    return out


def rerank():
    rows = [("−0.818", "laptop that lasts a full day unplugged"),
            ("−0.472", "budget setup"),
            ("−0.448", "LF14-2200"),
            ("+0.307", "Hush 700")]
    out = []
    for vo in (
        "One last thing. I added a cross-encoder reranker — the sophisticated component, "
        "the one everybody reaches for next.",
        "It made relevance significantly worse. Twenty-five queries degraded, nine improved, "
        "at roughly ten times the latency.",
        "It is trained on web search passages. Product copy is out of domain. A reranker is a "
        "model you are adopting, with its own training data — not a generic quality multiplier.",
    ):
        img, d = canvas()
        heading(d, "Cross-encoder reranking", None, y=130)
        d.text((100, 184), "−0.0989 NDCG   ·   p = 0.0001   ·   ~10× latency",
               font=F_SUB, fill=RED)
        cx, cy = window(d, "per-query impact", y=290, h=330)
        for j, (delta, qtext) in enumerate(rows):
            yy = cy + 20 + j * 62
            col = RED if delta.startswith("−") else GREEN
            d.rounded_rectangle([cx - 10, yy - 10, cx + 150, yy + 36], radius=6,
                                fill=(66, 22, 24) if col == RED else (16, 52, 26))
            d.text((cx + 14, yy), delta, font=F_MONO_B, fill=col)
            d.text((cx + 190, yy), qtext, font=F_MONO, fill=FG)
        caption(d, vo)
        out.append((img, 2.8, vo))
    return out


# ======================================================= decision guide =====

def decision():
    rows = [
        ("Product codes, SKUs, identifiers", "BM25 / exact", AMBER),
        ("Logs and error messages", "Lexical", AMBER),
        ("Knowledge-base questions", "Hybrid", GREEN),
        ("Product discovery", "Hybrid", GREEN),
        ("“More like this”", "Vector", BLUE),
        ("Internal enterprise search", "Hybrid + ACL filters", GREEN),
        ("RAG retrieval", "Hybrid, evaluated", GREEN),
        ("Small or highly structured data", "Lexical — hybrid won’t pay for itself", AMBER),
    ]
    out = []
    for n, vo in ((len(rows), "So: route by query type. Lexical for identifiers. "
                              "Vector-dominant for everything else. Tune the weights "
                              "against an evaluation set, not against intuition."),):
        img, d = canvas()
        heading(d, "Where to start", "hybrid is not the answer to every search problem", y=100)
        cx, cy = window(d, "decision guide", y=230, h=560)
        for j in range(n):
            use, rec, col = rows[j]
            yy = cy + 18 + j * 60
            d.text((cx, yy), use, font=F_MONO, fill=FG)
            d.text((cx + 820, yy), "→", font=F_MONO, fill=DIM)
            d.text((cx + 890, yy), rec, font=F_MONO_B, fill=col)
        caption(d, vo)
        out.append((img, 3.0, vo))
    return out


def outro():
    out = []
    vo = ("Build the retrieval, the fusion, and the evaluation set in the same week. "
          "Without the third one, you are not engineering relevance. "
          "You are guessing, with extra infrastructure.")
    img, d = canvas()
    d.text((150, 250), "Build the retrieval, the fusion,", font=F_TITLE, fill=WHITE)
    d.text((150, 332), "and the evaluation set", font=F_TITLE, fill=WHITE)
    d.text((150, 414), "in the same week.", font=F_TITLE, fill=GREEN)
    d.text((150, 540), "Without the third one you’re not engineering relevance —",
           font=F_SUB, fill=DIM)
    d.text((150, 586), "you’re guessing with extra infrastructure.", font=F_SUB, fill=DIM)
    d.line([(150, 676), (480, 676)], fill=BLUE, width=4)
    d.text((150, 712), "Full code, corpus and results:", font=F_SUB, fill=FG)
    d.text((150, 762), "github.com/vasoyaprince14/hybrid-search", font=F_MONO, fill=BLUE)
    d.rectangle([0, H - 86, W, H], fill=(8, 11, 16))
    d.text((150, H - 64), "72-document synthetic corpus · single annotator · 45 queries "
                          "· results on your corpus will differ", font=F_MONO_XS, fill=DIM)
    out.append((img, 5.0, vo))
    img2 = img.copy()
    out.append((img2, 1.6, None))
    return out


ALL = [title, framing, bm25_fail, side_by_side, identifier, bm25_explainer,
       embedding_space, pipeline, rrf, licence, results, significance,
       by_type, rerank, decision, outro]
