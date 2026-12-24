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

SAMPLE_W, SAMPLE_H = 320, 180  # the picture is looked at this small (a 4x step to 1280x720)
DARK = 28  # 0..255: at or below this a pixel counts as dark
MIN_ASPECT = 2.2  # a DMD box is wide: 128x32 is 4:1, 192x64 is 3:1
MIN_WIDTH_FRAC = 0.35  # and fills a good part of the screen's width


def grab_gray(
    ffmpeg: str,
    media: str,
    times: tuple[float, ...] = (0.5, 2.0, 4.0),
    w: int = SAMPLE_W,
    h: int = SAMPLE_H,
    run: Callable[..., Any] | None = None,
) -> bytes | None:
    """The darkest-per-pixel grey picture (``w * h`` bytes) over frames of ``media`` at ``times``, or None."""

    runner = run or subprocess.run
    best: bytearray | None = None
    for t in times:
        cmd = [ffmpeg, "-nostdin", "-v", "error", "-ss", str(t), "-i", media, "-frames:v", "1",
               "-vf", f"scale={w}:{h}:flags=area", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
        try:
            res = runner(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        except (OSError, subprocess.SubprocessError):
            continue
        data = getattr(res, "stdout", b"") or b""
        if len(data) != w * h:
            continue  # the media is shorter than t, or ffmpeg failed
        if best is None:
            best = bytearray(data)
        else:
            for i, v in enumerate(data):
                if v < best[i]:
                    best[i] = v
    return bytes(best) if best is not None else None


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


def _bounded_sides(dark: list[list[bool]], w: int, h: int, box: tuple[int, int, int, int], need: float = 0.85) -> tuple[int, list[str]]:
    """How many sides of the box have a non-dark edge right outside them (a frame), and which touch the picture's edge."""

    x, y, bw, bh = box
    sides = 0
    edge: list[str] = []

    def lit(px: int, py: int) -> bool:
        return not dark[py][px]

    for name, cells in (
        ("top", [(x + i, y - 1) for i in range(bw)] if y > 0 else None),
        ("bottom", [(x + i, y + bh) for i in range(bw)] if y + bh < h else None),
        ("left", [(x - 1, y + j) for j in range(bh)] if x > 0 else None),
        ("right", [(x + bw, y + j) for j in range(bh)] if x + bw < w else None),
    ):
        if cells is None:
            edge.append(name)  # the box runs to the picture's edge
            continue
        if sum(1 for px, py in cells if lit(px, py)) >= need * len(cells):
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


def fit_dmd(box: dict[str, Any], screen: tuple[int, int] = (1280, 720), dmd_aspect: float | None = 4.0,
            inset: float = 0.015) -> list[int]:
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

    # fit: 4:1 inside a 4:1.0 box, scaled 4x to 1280x720, centered with an inset
    box = {"x": 24, "y": 99, "w": 272, "h": 72, "image": [W, H], "sides": 4, "edge": [], "aspect": 3.78}
    r = fit_dmd(box)
    assert r[2] / r[3] == 4.0 or abs(r[2] / r[3] - 4.0) < 0.02, r
    assert r[0] >= 96 and r[0] + r[2] <= 1184 and r[1] >= 396 and r[1] + r[3] <= 684, r
    whole = fit_dmd(box, dmd_aspect=None, inset=0.0)
    assert whole == [96, 396, 1088, 288], whole
    print("fitter_measure self-test passed")


if __name__ == "__main__":
    self_test()
