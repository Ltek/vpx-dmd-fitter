#!/usr/bin/env python3
"""VPX DMD Fitter: find the dark box in a FullDMD video or image where the DMD is meant to sit.

A FullDMD video (Popper's, a PuP pack's) is a picture with a dark rectangle, often inside a frame, left empty for the
DMD.  ``grab_gray`` takes a few small grey frames of the media with ffmpeg and keeps, per pixel, the darkest value over
the frames (so animated bright bits do not close the box).  ``dark_box`` finds the largest dark rectangle with a DMD-like
shape in that picture.  ``fit_dmd`` places a DMD of a given shape inside it and scales it to the screen.

Nothing here assumes a size or a place: every media is measured on its own.  Standard library only (Python 3.9+).
"""

from __future__ import annotations

import subprocess
from typing import Any, Callable

ALGO_VERSION = "2026.12.24.21"  # change it whenever the measuring changes: "Scan New" then measures every table again
SAMPLE_W, SAMPLE_H = 320, 180  # the picture is looked at this small (a 4x step to 1280x720)
DARK = 28  # 0..255: at or below this a pixel counts as dark
MIN_ASPECT = 2.2  # a DMD box is wide: 128x32 is 4:1, 192x64 is 3:1
MIN_WIDTH_FRAC = 0.35  # and fills a good part of the screen's width
STILLS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp")  # one picture: no seek (-ss past its only frame gives nothing)


def grab_gray(
    ffmpeg: str,
    media: str,
    times: tuple[float, ...] = (0.5, 2.0, 4.0),
    w: int = SAMPLE_W,
    h: int = SAMPLE_H,
    run: Callable[..., Any] | None = None,
    keep_max: bool = False,
) -> Any:
    """The darkest-per-pixel grey picture (``w * h`` bytes) over frames of ``media`` at ``times``, or None.
    ``keep_max``: ``(darkest, brightest)``: a flickering neon frame is lit in the brightest, while a dark box stays clean
    in the darkest (something moving through it)."""

    runner = run or subprocess.run
    best: bytearray | None = None
    top: bytearray | None = None
    still = media.casefold().endswith(STILLS)
    for t in ((0.0,) if still else times):
        seek = [] if still else ["-ss", str(t)]
        cmd = [ffmpeg, "-nostdin", "-v", "error", *seek, "-i", media, "-frames:v", "1",
               "-vf", f"scale={w}:{h}:flags=area", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
        try:
            res = runner(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        except (OSError, subprocess.SubprocessError):
            continue
        data = getattr(res, "stdout", b"") or b""
        if len(data) != w * h:
            continue  # the media is shorter than t, or ffmpeg failed
        if best is None:
            best, top = bytearray(data), bytearray(data)
        else:
            for i, v in enumerate(data):
                if v < best[i]:
                    best[i] = v
                elif v > top[i]:
                    top[i] = v
    if best is None:
        return None
    return (bytes(best), bytes(top)) if keep_max else bytes(best)


def grab_rgb(ffmpeg: str, media: str, w: int = SAMPLE_W * 2, h: int = SAMPLE_H * 2, t: float = 2.0,
             run: Callable[..., Any] | None = None) -> bytes | None:
    """One color frame of ``media`` (``w * h * 3`` bytes, RGB), for the pictures the page shows; None when it cannot."""

    runner = run or subprocess.run
    still = media.casefold().endswith(STILLS)
    for tt in ((0.0,) if still else (t, 0.5)):
        seek = [] if still else ["-ss", str(tt)]
        cmd = [ffmpeg, "-nostdin", "-v", "error", *seek, "-i", media, "-frames:v", "1",
               "-vf", f"scale={w}:{h}:flags=area", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
        try:
            res = runner(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return None
        data = getattr(res, "stdout", b"") or b""
        if len(data) == w * h * 3:
            return data
    return None

def _largest_rects(dark: list[list[bool]], w: int, h: int) -> list[tuple[int, int, int, int]]:
    """Every maximal dark rectangle ``(x, y, width, height)`` found by the histogram stack, row by row."""

    heights = [0] * w
    found: list[tuple[int, int, int, int]] = []
    for y in range(h):
        row = dark[y]
        for x in range(w):
            heights[x] = heights[x] + 1 if row[x] else 0
        stack: list[tuple[int, int]] = []  # (start x, height)
        for x in range(w + 1):
            cur = heights[x] if x < w else 0
            start = x
            while stack and stack[-1][1] >= cur:
                sx, sh = stack.pop()
                if sh > 0:
                    found.append((sx, y - sh + 1, x - sx, sh))
                start = sx
            stack.append((start, cur))
    return found


def _bounded_sides(dark: list[list[bool]], w: int, h: int, box: tuple[int, int, int, int], need: float = 0.80,
                   band: int = 4) -> tuple[int, list[str]]:
    """How many sides of the box have a non-dark pixel within ``band`` pixels outside them along most of their length
    (a frame, also a double line or one with rounded corners), and which sides touch the picture's edge."""

    x, y, bw, bh = box
    sides = 0
    edge: list[str] = []
    checks = (
        ("top", [any(not dark[yy][x + i] for yy in range(max(0, y - band), y)) for i in range(bw)] if y > 0 else None),
        ("bottom", [any(not dark[yy][x + i] for yy in range(y + bh, min(h, y + bh + band))) for i in range(bw)] if y + bh < h else None),
        ("left", [any(not dark[y + j][xx] for xx in range(max(0, x - band), x)) for j in range(bh)] if x > 0 else None),
        ("right", [any(not dark[y + j][xx] for xx in range(x + bw, min(w, x + bw + band))) for j in range(bh)] if x + bw < w else None),
    )
    for name, cells in checks:
        if cells is None:
            edge.append(name)  # the box runs to the picture's edge
            continue
        if sum(cells) >= need * len(cells):
            sides += 1
    return sides, edge


def dark_box(gray: bytes, w: int = SAMPLE_W, h: int = SAMPLE_H, dark: int = DARK, min_aspect: float = MIN_ASPECT,
             min_width_frac: float = MIN_WIDTH_FRAC, max_aspect: float = 8.0) -> dict[str, Any] | None:
    """The largest dark rectangle of DMD shape: ``{x, y, w, h, sides, edge, aspect, image: [w, h]}`` in the picture's pixels."""

    if len(gray) != w * h:
        raise ValueError("the picture is not w x h bytes")
    grid = [[gray[y * w + x] <= dark for x in range(w)] for y in range(h)]
    best: tuple[int, int, int, int] | None = None
    best_area = 0
    for (x, y, bw, bh) in _largest_rects(grid, w, h):
        if bh < 4 or bw < min_width_frac * w:
            continue
        aspect = bw / bh
        if aspect < min_aspect or aspect > max_aspect:
            continue
        if bw * bh > best_area:
            best, best_area = (x, y, bw, bh), bw * bh
    if best is None:
        return None
    sides, edge = _bounded_sides(grid, w, h, best)
    x, y, bw, bh = best
    return {"x": x, "y": y, "w": bw, "h": bh, "sides": sides, "edge": edge, "aspect": round(bw / bh, 2), "image": [w, h]}


LIT = 90  # 0..255: a frame line is at least this bright
DIM_LIT = 45  # a dim frame line on a dark picture
MAX_LINES = 60  # more candidate frame lines than this: a busy picture, not a frame
GREY_PASSES = ((70, 60), (110, 90))  # (frame at least, inside at most): a frame round a grey inside


def _runs(vals: list[bool]) -> list[tuple[int, int]]:
    out, start = [], None
    for i, v in enumerate(vals + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i - start))
            start = None
    return out


def frame_box(gray: bytes, w: int = SAMPLE_W, h: int = SAMPLE_H, lit: int = LIT, dark: int = DARK,
              min_aspect: float = 1.8, min_width_frac: float = MIN_WIDTH_FRAC, min_dark: float = 0.55,
              lit_gray: bytes | None = None) -> dict[str, Any] | None:
    """The inside of the largest lit rectangular frame of DMD shape (lit lines on all four sides, the inside mostly dark),
    so a logo or score digits drawn inside the box do not cut it.  Same dict as ``dark_box``, ``method`` = ``frame``."""

    lg = lit_gray if lit_gray is not None and len(lit_gray) == len(gray) else gray  # the lines: the brightest over the frames
    L = [[lg[y * w + x] >= lit for x in range(w)] for y in range(h)]
    SL = L if lit <= LIT else [[lg[y * w + x] >= LIT for x in range(w)] for y in range(h)]  # the sides: a softer glow counts
    D = [[gray[y * w + x] <= dark for x in range(w)] for y in range(h)]
    hlines: list[tuple[int, int, int]] = []  # (y, x0, x1)
    gap = int(0.15 * w)  # a figure or a light standing in front of the frame may break its line
    for y in range(h):
        merged: list[list[int]] = []  # [x0, x1, lit]
        for x0, n in _runs(L[y]):
            if merged and x0 - merged[-1][1] <= gap:
                merged[-1][1], merged[-1][2] = x0 + n, merged[-1][2] + n
            else:
                merged.append([x0, x0 + n, n])
        for x0, x1, lit_n in merged:
            if x1 - x0 >= min_width_frac * w and lit_n >= 0.7 * (x1 - x0):
                hlines.append((y, x0, x1))
    # a thick line (or a bright area) is many rows: keep only the first and last row of each band of neighbouring rows,
    # so the pairs to try stay few (a bright picture made this search very slow)
    banded: list[tuple[int, int, int]] = []
    i = 0
    while i < len(hlines):
        j = i
        while j + 1 < len(hlines) and hlines[j + 1][0] == hlines[j][0] + 1 and abs(hlines[j + 1][1] - hlines[j][1]) <= 6 and abs(hlines[j + 1][2] - hlines[j][2]) <= 6:
            j += 1
        banded.append(hlines[i])
        if j != i:
            banded.append(hlines[j])
        i = j + 1
    hlines = banded
    if len(hlines) > MAX_LINES:
        return None  # a busy picture with lines everywhere: no frame to find
    best: tuple[int, int, int, int] | None = None
    best_area = 0
    for i, (ty, tx0, tx1) in enumerate(hlines):
        for (by, bx0, bx1) in hlines[i + 1:]:
            if by - ty < 6:
                continue
            x0, x1 = max(tx0, bx0), min(tx1, bx1)
            if x1 - x0 < min_width_frac * w:
                continue
            # the left and right sides: a lit column near each end, spanning most of the height between the lines
            def side(cands: range) -> int | None:
                for x in cands:
                    if sum(1 for y in range(ty, by + 1) if SL[y][x]) >= 0.7 * (by - ty + 1):
                        return x
                return None
            # rounded corners: the sides can stand a few pixels outside where the top and bottom lines end
            lx = side(range(x0, min(x0 + 12, x1)))
            if lx is None:
                lx = side(range(x0 - 1, max(-1, x0 - 9), -1))
            rx = side(range(x1 - 1, max(x1 - 13, x0), -1))
            if rx is None:
                rx = side(range(x1, min(w, x1 + 8)))
            if lx is None or rx is None:
                continue
            # the inside: step in past the frame's own lit pixels
            ix0, ix1, iy0, iy1 = lx + 1, rx, ty + 1, by
            while ix0 < ix1 and sum(1 for y in range(iy0, iy1) if L[y][ix0]) > 0.5 * (iy1 - iy0):
                ix0 += 1
            while ix1 > ix0 and sum(1 for y in range(iy0, iy1) if L[y][ix1 - 1]) > 0.5 * (iy1 - iy0):
                ix1 -= 1
            while iy0 < iy1 and sum(1 for x in range(ix0, ix1) if L[iy0][x]) > 0.5 * (ix1 - ix0):
                iy0 += 1
            while iy1 > iy0 and sum(1 for x in range(ix0, ix1) if L[iy1 - 1][x]) > 0.5 * (ix1 - ix0):
                iy1 -= 1
            bw, bh = ix1 - ix0, iy1 - iy0
            if bw < min_width_frac * w or bh < 4 or bw / bh < min_aspect or bw / bh > 8.0:
                continue
            area = bw * bh
            if area <= best_area:
                continue
            darkn = sum(1 for y in range(iy0, iy1) for x in range(ix0, ix1) if D[y][x])
            if darkn < min_dark * area:
                continue
            best, best_area = (ix0, iy0, bw, bh), area
    if best is None:
        return None
    x, y, bw, bh = best
    return {"x": x, "y": y, "w": bw, "h": bh, "sides": 4, "edge": [], "aspect": round(bw / bh, 2), "image": [w, h], "method": "frame"}


METHODS = ("auto", "dark", "frame", "frame-lit")


def _dark_share_outside(gray: bytes, w: int, outer: dict[str, Any], inner: dict[str, Any], dark: int) -> float:
    """How much of ``outer`` that is not ``inner`` is dark (1.0 when nothing is left)."""

    n = d = 0
    for y in range(outer["y"], outer["y"] + outer["h"]):
        for x in range(outer["x"], outer["x"] + outer["w"]):
            if inner["x"] <= x < inner["x"] + inner["w"] and inner["y"] <= y < inner["y"] + inner["h"]:
                continue
            n += 1
            d += gray[y * w + x] <= dark
    return d / n if n else 1.0


def _lit_frames(gray: bytes, w: int, h: int, dark: int, lit_gray: bytes | None) -> dict[str, Any] | None:
    """The largest of the frames found round a grey or bright inside: a frame a little brighter than a grey inside
    (Defender), and a white frame round a bright inside (Deadpool, JP's IT).  The largest wins, so a smaller framed
    shape inside the box (a logo) does not stop the search before the real frame is looked for."""

    cands: list[dict[str, Any]] = []
    for glit, gdark in GREY_PASSES:
        c = frame_box(gray, w, h, lit=glit, dark=gdark, lit_gray=lit_gray)
        if c is not None:
            cands.append(c)
    c = frame_box(gray, w, h, lit=200, dark=dark, min_dark=0.0, lit_gray=lit_gray)
    if c is not None:
        cands.append(c)
    if not cands:
        return None
    best = max(cands, key=lambda b: b["w"] * b["h"])
    best["method"] = "frame-lit"
    return best


def _frame_or_dark(gray: bytes, w: int, fb: dict[str, Any], db: dict[str, Any] | None, dark: int) -> dict[str, Any]:
    """The frame's inside, unless the dark box lies within it and the rest of the frame's inside is mostly lit: then the
    frame also takes in part of the picture next to the box (Daredevil), and the dark box is the DMD's place."""

    if db is not None and _inside(db, fb) and db["w"] * db["h"] < 0.9 * fb["w"] * fb["h"] and _dark_share_outside(gray, w, fb, db, dark) < 0.5:
        return db
    return fb


def _inside(a: dict[str, Any], b: dict[str, Any], tol: int = 3) -> bool:
    return (a["x"] >= b["x"] - tol and a["y"] >= b["y"] - tol and a["x"] + a["w"] <= b["x"] + b["w"] + tol
            and a["y"] + a["h"] <= b["y"] + b["h"] + tol)


def measure(gray: bytes, w: int = SAMPLE_W, h: int = SAMPLE_H, method: str = "auto", dark: int = DARK,
            lit_gray: bytes | None = None) -> dict[str, Any] | None:
    """The DMD's box.  ``auto``: a clean dark box, else a lit frame, else a white frame round a bright inside.
    ``dark`` / ``frame`` / ``frame-lit``: only that way (the page's "Detect again")."""

    if method == "dark":
        db = dark_box(gray, w, h, dark=dark)
        if db is not None:
            db["method"] = "dark"
        return db
    if method == "frame":
        return frame_box(gray, w, h, lit_gray=lit_gray, dark=dark) or frame_box(gray, w, h, lit_gray=lit_gray, lit=DIM_LIT, dark=dark)
    if method == "frame-lit":
        return _lit_frames(gray, w, h, dark, lit_gray)
    db = dark_box(gray, w, h, dark=dark)
    if db is not None:
        db["method"] = "dark"
        if db["sides"] >= 4:
            return db  # a clean dark box closed all round: the most exact answer
    closed = db is not None and db["sides"] >= 3
    fb = frame_box(gray, w, h, lit_gray=lit_gray, dark=dark)
    if fb is not None:
        if closed and db["w"] * db["h"] > fb["w"] * fb["h"] * 1.05:
            return db  # a closed dark box clearly bigger than the frame's inside: the frame is a smaller thing in the picture
        return _frame_or_dark(gray, w, fb, db, dark)  # a logo, digits or a bright bit inside the box cut the dark box: the frame around it
    if closed:
        return db
    dim = frame_box(gray, w, h, lit_gray=lit_gray, lit=DIM_LIT, dark=dark)  # a dim grey frame on a dark picture (the inside merges with the dark round it)
    if dim is not None:
        return _frame_or_dark(gray, w, dim, db, dark)
    lf = _lit_frames(gray, w, h, dark, lit_gray)  # a frame round a grey or bright inside (Defender, Deadpool, JP's IT)
    if lf is not None:
        return _frame_or_dark(gray, w, lf, db, dark)
    return db

def grow(rect: list[int], px: int, screen: tuple[int, int]) -> list[int]:
    """``rect`` made ``px`` larger on every side (smaller when negative), kept on the screen."""

    x, y, w, h = rect
    x0, y0 = max(0, x - px), max(0, y - px)
    x1, y1 = min(screen[0], x + w + px), min(screen[1], y + h + px)
    return [x0, y0, max(1, x1 - x0), max(1, y1 - y0)]


def fit_dmd(box: dict[str, Any], screen: tuple[int, int] = (1280, 720), dmd_aspect: float | None = None,
            inset: float = 0.0) -> list[int]:
    """``[x, y, w, h]`` on the screen: a DMD of shape ``dmd_aspect`` (None: the whole box) inside ``box``, centered, with a
    small inset so it does not touch the frame."""

    iw, ih = box["image"]
    sx, sy = screen[0] / iw, screen[1] / ih
    bx, by, bw, bh = box["x"] * sx, box["y"] * sy, box["w"] * sx, box["h"] * sy
    mx, my = bw * inset, bh * inset
    bx, by, bw, bh = bx + mx, by + my, bw - 2 * mx, bh - 2 * my
    if dmd_aspect:
        w = min(bw, bh * dmd_aspect)
        h = w / dmd_aspect
    else:
        w, h = bw, bh
    x = bx + (bw - w) / 2
    y = by + (bh - h) / 2
    return [int(round(x)), int(round(y)), int(round(w)), int(round(h))]


def self_test() -> None:
    W, H = SAMPLE_W, SAMPLE_H

    def picture(bg: int, boxes: list[tuple[int, int, int, int, int]]) -> bytes:
        g = bytearray([bg]) * (W * H)
        for (x, y, bw, bh, val) in boxes:
            for yy in range(y, y + bh):
                for xx in range(x, x + bw):
                    g[yy * W + xx] = val
        return bytes(g)

    # a bright picture with a dark box
    g = picture(200, [(10, 100, 300, 70, 0)])
    b = dark_box(g)
    assert b and (b["x"], b["y"], b["w"], b["h"]) == (10, 100, 300, 70), b
    assert b["sides"] == 4 and not b["edge"] and b["aspect"] == round(300 / 70, 2), b  # lit pixels round all four sides

    # a box that runs to the bottom of the picture: that side is "edge", not a frame
    b = dark_box(picture(200, [(10, 110, 300, 70, 0)]))
    assert b and b["edge"] == ["bottom"] and b["sides"] == 3, b

    # the same box with a frame all round it
    g = picture(200, [(20, 95, 280, 80, 120), (24, 99, 272, 72, 0)])
    b = dark_box(g)
    assert b and (b["x"], b["y"], b["w"], b["h"]) == (24, 99, 272, 72) and b["sides"] == 4 and not b["edge"], b

    # a tall dark area and a small dark spot are not DMD boxes; the wide one is taken
    g = picture(200, [(0, 0, 40, 180, 0), (100, 10, 30, 30, 0), (60, 120, 200, 50, 0)])
    b = dark_box(g)
    assert b and (b["x"], b["y"], b["w"], b["h"]) == (60, 120, 200, 50), b

    # no dark box at all, and a box that is too narrow
    assert dark_box(picture(200, [])) is None
    assert dark_box(picture(200, [(10, 10, 60, 20, 0)])) is None

    # an animated bright bit inside the box in one frame does not close it (the darkest frame is kept)
    f1 = picture(200, [(20, 95, 280, 80, 120), (24, 99, 272, 72, 0), (100, 120, 40, 20, 255)])
    f2 = picture(200, [(20, 95, 280, 80, 120), (24, 99, 272, 72, 0)])

    class R:
        def __init__(self, data):
            self.stdout = data

    seq = iter([f1, f2, f2])
    got = grab_gray("ffmpeg", "m.mp4", run=lambda cmd, **k: R(next(seq)))
    b = dark_box(got)
    assert b and (b["x"], b["y"], b["w"], b["h"]) == (24, 99, 272, 72), b
    assert grab_gray("ffmpeg", "m.mp4", run=lambda cmd, **k: R(b"")) is None  # a media shorter than the times

    # fit: by default the whole box, scaled 4x to 1280x720; or a 4:1 DMD centered in it
    box = {"x": 24, "y": 99, "w": 272, "h": 72, "image": [W, H], "sides": 4, "edge": [], "aspect": 3.78}
    assert fit_dmd(box) == [96, 396, 1088, 288], fit_dmd(box)
    r = fit_dmd(box, dmd_aspect=4.0, inset=0.015)
    assert abs(r[2] / r[3] - 4.0) < 0.02 and r[0] >= 96 and r[0] + r[2] <= 1184 and r[1] >= 396 and r[1] + r[3] <= 684, r
    assert grow([96, 396, 1088, 288], 20, (1280, 720)) == [76, 376, 1128, 328]
    assert grow([10, 600, 1260, 110], 20, (1280, 720)) == [0, 580, 1280, 140]  # kept on the screen

    # a lit frame with a logo inside: the dark box is cut by the logo, the frame gives the whole inside
    g = picture(40, [(20, 95, 280, 80, 230), (24, 99, 272, 72, 0), (60, 120, 200, 30, 220)])
    m = measure(g)
    assert m and m["method"] == "frame" and (m["x"], m["y"], m["w"], m["h"]) == (24, 99, 272, 72), m
    # a clean dark box closed all round wins over the frame search
    m = measure(picture(200, [(20, 95, 280, 80, 120), (24, 99, 272, 72, 0)]))
    assert m and m["method"] == "dark" and m["sides"] == 4, m
    # a frame round a bright inside (a video playing in it): found, but marked frame-lit
    m = measure(picture(40, [(20, 95, 280, 80, 230), (24, 99, 272, 72, 150)]))
    assert m and m["method"] == "frame-lit" and (m["x"], m["y"], m["w"], m["h"]) == (24, 99, 272, 72), m
    # a white frame with a figure standing in front of it, breaking the top line (JP's IT): the frame is still found
    it = picture(30, [(20, 95, 280, 80, 240), (24, 99, 272, 72, 20), (140, 60, 30, 110, 170)])
    m = measure(it)
    assert m and m["method"] in ("frame", "frame-lit") and (m["x"], m["y"], m["w"], m["h"]) == (24, 99, 272, 72), m
    assert measure(it, method="dark") is None or measure(it, method="dark")["method"] == "dark"
    m = measure(picture(150, [(20, 95, 280, 80, 120), (24, 99, 272, 72, 0)]), method="frame-lit")  # a grey ring round black: a frame too
    assert m and (m["x"], m["y"], m["w"], m["h"]) == (24, 99, 272, 72), m
    assert measure(picture(150, []), method="frame-lit") is None  # nothing at all

    # a dim grey frame on a dark picture: the dark inside merges with the dark above it, the frame gives the box
    dimp = picture(12, [(20, 95, 280, 80, 60), (23, 98, 274, 74, 5)])
    m = measure(dimp)
    assert m and m["method"] == "frame" and (m["x"], m["y"], m["w"], m["h"]) == (23, 98, 274, 74), m
    # a lit frame wins over a bigger dark area that is not closed (Predator: a dark strip above the framed box)
    pred = picture(60, [(0, 20, 320, 40, 8), (40, 110, 240, 60, 130), (43, 113, 234, 54, 0)])
    m = measure(pred)
    assert m and m["method"] == "frame" and (m["x"], m["y"], m["w"], m["h"]) == (43, 113, 234, 54), m

    # a thin white frame, blurred to ~80 in the sample, round a grey inside (~45), a dark strip above it (Defender)
    dfd = picture(5, [(10, 99, 300, 72, 82), (12, 101, 296, 68, 45)])
    m = measure(dfd)
    assert m and m["method"] == "frame-lit" and (m["x"], m["y"], m["w"], m["h"]) == (12, 101, 296, 68), m

    # a dim, rounded frame on black, the black above it as dark as inside (Spiderman): the sides stand outside the lines' ends
    sp = bytearray(picture(0, [(4, 89, 312, 89, 65), (5, 90, 310, 87, 0)]))
    for (cx, cy) in ((4, 89), (315, 89), (4, 177), (315, 177)):  # round the corners off
        for dx in range(3):
            for dy in range(3):
                xx, yy = (cx + dx if cx < 100 else cx - dx), (cy + dy if cy < 100 else cy - dy)
                sp[yy * W + xx] = 0
    for x in range(4, 316):  # the lines start a little in from the sides
        if x < 7 or x > 312:
            sp[89 * W + x] = sp[177 * W + x] = 0
    m = measure(bytes(sp))
    assert m and m["method"] == "frame" and m["y"] >= 89 and m["y"] + m["h"] <= 178 and m["w"] >= 300, m

    # speed: a bright, busy picture (lines everywhere at the low thresholds) is measured in well under a second
    import random
    import time as _t

    rnd = random.Random(1)
    busy = bytes(rnd.choice((80, 120, 200, 240)) if (yy // 2) % 2 else rnd.randrange(60, 255) for yy in range(H) for _x in range(W))
    t0 = _t.time()
    measure(busy)
    assert _t.time() - t0 < 3.0, f"measure took {_t.time() - t0:.1f} s on a busy picture"

    # a flickering neon frame (Deadpool): dark in one of the frames, so not in the darkest picture; white letters stay
    lit_frame = picture(90, [(14, 100, 292, 70, 245), (16, 102, 288, 66, 95), (40, 120, 230, 3, 240), (40, 150, 230, 3, 240),
                             (40, 120, 3, 33, 240), (267, 120, 3, 33, 240)])
    dim_frame = picture(90, [(14, 100, 292, 70, 95), (16, 102, 288, 66, 95), (40, 120, 230, 3, 240), (40, 150, 230, 3, 240),
                             (40, 120, 3, 33, 240), (267, 120, 3, 33, 240)])
    seq2 = iter([lit_frame, dim_frame, lit_frame])
    mn, mx = grab_gray("ffmpeg", "m.mp4", run=lambda cmd, **k: R(next(seq2)), keep_max=True)
    m = measure(mn, lit_gray=mx)
    assert m and (m["x"], m["y"], m["w"], m["h"]) == (16, 102, 288, 66), m  # the neon frame, not the letters
    m_old = measure(mn)
    assert not m_old or (m_old["x"], m_old["y"]) != (16, 102), m_old  # without the brightest picture it was missed

    # a small grey-framed shape inside a white neon frame round a bright inside (Deadpool): the neon frame wins
    neon = picture(100, [(12, 101, 297, 70, 250), (14, 103, 293, 66, 120), (60, 125, 200, 30, 75), (63, 128, 194, 24, 40)])
    m = measure(neon)
    assert m and (m["x"], m["y"], m["w"], m["h"]) == (14, 103, 293, 66), m
    m = measure(neon, method="frame-lit")
    assert m and (m["x"], m["y"], m["w"], m["h"]) == (14, 103, 293, 66), m

    # a double frame line (lit, dark gap, lit) still closes the dark box's sides
    m = measure(picture(200, [(18, 93, 284, 84, 0), (20, 95, 280, 80, 120), (24, 99, 272, 72, 0)]))
    assert m and m["sides"] == 4, m

    # a still image is read once, without a seek
    calls: list[list[str]] = []
    f = picture(200, [(24, 99, 272, 72, 0)])
    grab_gray("ffmpeg", "x.PNG", run=lambda cmd, **k: (calls.append(cmd), R(f))[1])
    assert len(calls) == 1 and "-ss" not in calls[0], calls
    rgb = bytes([10, 20, 30]) * (640 * 360)
    assert grab_rgb("ffmpeg", "m.mp4", run=lambda cmd, **k: R(rgb)) == rgb
    assert grab_rgb("ffmpeg", "m.mp4", run=lambda cmd, **k: R(b"")) is None

    def boom(cmd, **k):
        raise OSError("no ffmpeg")

    assert grab_rgb("ffmpeg", "m.png", run=boom) is None
    print("fitter_measure self-test passed")


if __name__ == "__main__":
    self_test()
