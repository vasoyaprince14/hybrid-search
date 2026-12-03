"""Shared drawing toolkit for the article's diagrams, GIFs and demo video.

One set of primitives, one palette, so the video and the blog illustrations are
visibly the same system.
"""
import math
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080

# --- palette ---------------------------------------------------------------
BG = (13, 17, 23)
PANEL = (22, 27, 34)
CHROME = (33, 38, 45)
EDGE = (48, 54, 61)
FG = (201, 209, 217)
DIM = (125, 133, 144)
WHITE = (240, 246, 252)

AMBER = (210, 153, 34)     # lexical / BM25
BLUE = (88, 166, 255)      # semantic / vector
GREEN = (63, 185, 80)      # hybrid / good
RED = (248, 81, 73)        # failure
PURPLE = (188, 140, 255)   # infrastructure

def tint(color, amount=0.18):
    """Dark translucent-looking fill derived from an accent colour."""
    return tuple(int(BG[i] + (color[i] - BG[i]) * amount) for i in range(3))

# --- fonts -----------------------------------------------------------------
MONO = "/System/Library/Fonts/Menlo.ttc"
SANS = "/System/Library/Fonts/Supplemental/Arial.ttf"
SANS_B = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"

def mono(size, bold=False):
    return ImageFont.truetype(MONO, size, index=1 if bold else 0)

def sans(size, bold=False):
    return ImageFont.truetype(SANS_B if bold else SANS, size)

F_MONO = mono(25)
F_MONO_S = mono(21)
F_MONO_XS = mono(18)
F_MONO_B = mono(25, True)
F_TITLE = sans(62, True)
F_H = sans(40, True)
F_SUB = sans(34)
F_CAP = sans(31)
F_NODE = sans(26, True)
F_NODE_S = sans(21)

CAPTION_H = 132


def canvas():
    img = Image.new("RGB", (W, H), BG)
    return img, ImageDraw.Draw(img)


def caption(d, text):
    """Burned-in subtitle bar so every frame reads with the sound off."""
    if not text:
        return
    d.rectangle([0, H - CAPTION_H, W, H], fill=(8, 11, 16))
    d.line([(0, H - CAPTION_H), (W, H - CAPTION_H)], fill=(40, 46, 56), width=2)
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=F_CAP) > W - 160:
            lines.append(cur); cur = w
        else:
            cur = t
    lines.append(cur)
    lines = lines[:2]
    y = H - CAPTION_H + (CAPTION_H - len(lines) * 42) // 2
    for ln in lines:
        d.text(((W - d.textlength(ln, font=F_CAP)) // 2, y), ln, font=F_CAP, fill=WHITE)
        y += 42


def heading(d, text, sub=None, x=100, y=56):
    d.text((x, y), text, font=F_H, fill=WHITE)
    if sub:
        d.text((x, y + 54), sub, font=F_SUB, fill=DIM)


def window(d, title, x=90, y=150, w=W - 180, h=600):
    d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=PANEL)
    d.rounded_rectangle([x, y, x + w, y + 48], radius=14, fill=CHROME)
    d.rectangle([x, y + 34, x + w, y + 48], fill=CHROME)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([x + 20 + i * 26, y + 17, x + 34 + i * 26, y + 31], fill=c)
    d.text((x + 110, y + 13), title, font=F_MONO_S, fill=DIM)
    return x + 28, y + 72


# --- diagram primitives ----------------------------------------------------

class Node:
    def __init__(self, x, y, w, h, label, sub=None, color=FG, mono_label=False):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.label, self.sub, self.color = label, sub, color
        self.mono_label = mono_label

    @property
    def cx(self): return self.x + self.w / 2
    @property
    def cy(self): return self.y + self.h / 2
    @property
    def top(self): return (self.cx, self.y)
    @property
    def bottom(self): return (self.cx, self.y + self.h)
    @property
    def left(self): return (self.x, self.cy)
    @property
    def right(self): return (self.x + self.w, self.cy)


def draw_node(d, n, active=False, dim=False, dashed=False):
    """Rounded box. `active` gives it an accent glow; `dim` fades it back."""
    col = n.color
    if dim:
        col = tuple(int(c * 0.38 + BG[i] * 0.62) for i, c in enumerate(col))
    fill = tint(col, 0.30 if active else 0.13)
    outline = col if active else tuple(int(c * 0.65) for c in col)
    width = 4 if active else 2

    if dashed:
        d.rounded_rectangle([n.x, n.y, n.x + n.w, n.y + n.h], radius=12, fill=fill)
        _dashed_rect(d, n.x, n.y, n.x + n.w, n.y + n.h, outline, width)
    else:
        d.rounded_rectangle([n.x, n.y, n.x + n.w, n.y + n.h], radius=12,
                            fill=fill, outline=outline, width=width)

    lf = mono(26, True) if n.mono_label else F_NODE
    tw = d.textlength(n.label, font=lf)
    n_sub = len(n.sub.split("\n")) if n.sub else 0
    ly = n.cy - (14 if n_sub == 0 else (26 if n_sub == 1 else 38))
    d.text((n.cx - tw / 2, ly), n.label, font=lf, fill=WHITE if not dim else DIM)
    if n.sub:
        for i, line in enumerate(n.sub.split("\n")):
            sw = d.textlength(line, font=F_NODE_S)
            d.text((n.cx - sw / 2, ly + 34 + i * 25), line, font=F_NODE_S,
                   fill=col if not dim else DIM)


def _dashed_rect(d, x0, y0, x1, y1, color, width, dash=12, gap=9):
    for (ax, ay, bx, by) in ((x0, y0, x1, y0), (x1, y0, x1, y1),
                             (x1, y1, x0, y1), (x0, y1, x0, y0)):
        length = math.hypot(bx - ax, by - ay)
        if length == 0:
            continue
        ux, uy = (bx - ax) / length, (by - ay) / length
        t = 0.0
        while t < length:
            seg = min(dash, length - t)
            d.line([(ax + ux * t, ay + uy * t),
                    (ax + ux * (t + seg), ay + uy * (t + seg))], fill=color, width=width)
            t += dash + gap


def arrow(d, p0, p1, color=EDGE, width=3, head=13, dashed=False, elbow=None):
    """Straight or single-elbow arrow with a filled head."""
    pts = [p0] + ([elbow] if elbow else []) + [p1]
    for a, b in zip(pts, pts[1:]):
        if dashed:
            _dashed_line(d, a, b, color, width)
        else:
            d.line([a, b], fill=color, width=width)
    ax, ay = pts[-2]
    bx, by = pts[-1]
    ang = math.atan2(by - ay, bx - ax)
    d.polygon([
        (bx, by),
        (bx - head * math.cos(ang - 0.42), by - head * math.sin(ang - 0.42)),
        (bx - head * math.cos(ang + 0.42), by - head * math.sin(ang + 0.42)),
    ], fill=color)


def _dashed_line(d, a, b, color, width, dash=11, gap=8):
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if length == 0:
        return
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    t = 0.0
    while t < length:
        seg = min(dash, length - t)
        d.line([(a[0] + ux * t, a[1] + uy * t),
                (a[0] + ux * (t + seg), a[1] + uy * (t + seg))], fill=color, width=width)
        t += dash + gap


def packet(d, p0, p1, progress, color=WHITE, r=9, elbow=None):
    """A dot travelling an edge, used to animate flow through the pipeline."""
    pts = [p0] + ([elbow] if elbow else []) + [p1]
    segs = list(zip(pts, pts[1:]))
    lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs]
    total = sum(lengths) or 1
    want = max(0.0, min(1.0, progress)) * total
    for (a, b), ln in zip(segs, lengths):
        if want <= ln or ln == 0:
            t = (want / ln) if ln else 0
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            d.ellipse([x - r - 4, y - r - 4, x + r + 4, y + r + 4], fill=tint(color, 0.35))
            d.ellipse([x - r, y - r, x + r, y + r], fill=color)
            return
        want -= ln


def label(d, x, y, text, color=DIM, font=None, anchor="lt"):
    font = font or F_MONO_S
    tw = d.textlength(text, font=font)
    if anchor == "mt":
        x -= tw / 2
    elif anchor == "rt":
        x -= tw
    d.text((x, y), text, font=font, fill=color)
    return tw


def chip(d, x, y, text, color, font=None, pad=12):
    font = font or F_MONO_S
    tw = d.textlength(text, font=font)
    d.rounded_rectangle([x, y, x + tw + pad * 2, y + 36], radius=8,
                        fill=tint(color, 0.28), outline=color, width=2)
    d.text((x + pad, y + 7), text, font=font, fill=WHITE)
    return tw + pad * 2
