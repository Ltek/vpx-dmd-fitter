#!/usr/bin/env python3
"""VPX DMD Fitter: put each table's DMD in the dark box its own FullDMD video or image leaves for it.

For every table folder it looks at ``medias\\(ScoreView) *`` (the FullDMD video or image), measures the dark rectangle
meant for the DMD (``fitter_measure``), and works out the DMD rectangle on the screen.  It does not assume a size or a
place: each media is measured on its own.  It writes:

  * the table's own .ini:  [Plugin.MediaLoop]  ScoreView.DMD = x,y,w,h   (the MediaLoop plugin draws the DMD there)
  * a PuP pack's pupvideos\\<rom>\\displays.pup: the ScoreView entry's X, Y, W, H, when the table has one

Default is a dry run: a report (CSV) and one preview picture per table with the proposed DMD drawn on the media.
``--apply`` writes (each file is backed up first, and written as a new file so a hardlink to 10.8 is never edited);
``--undo`` puts the backed-up files back.  A table without a clear box is listed and left alone.

  run_fitter.bat --only "Cirqus"                 (dry run for the tables whose folder name has "Cirqus")
  run_fitter.bat --only "Cirqus" --apply
  run_fitter.bat --apply                         (every table with a clear box)
  run_fitter.bat --undo
  run_fitter.bat --launch --only "Cirqus"        (start that table in VPX 10.9; add --apply to apply first)
  run_fitter.bat --list
  run_fitter.bat --check-update  /  --update

Standard library only (Python 3.9+); ffmpeg reads the media.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any

import fitter_measure as fm
import fitter_selfupdate as upd
from fitter_version import VERSION

HERE = Path(__file__).resolve().parent
LOG_FILE = "vpxfitter.log"  # what the app prints, when it runs without a window (pythonw)
HIDDEN = False  # True when there is no console window (started with pythonw by run_fitter.bat)


def _no_window_setup() -> None:
    """pythonw has no console: what the app prints goes to vpxfitter.log next to it (the last run only, kept small)."""

    global HIDDEN
    if sys.stdout is not None and sys.stderr is not None:
        return
    HIDDEN = True
    try:
        f = open(HERE / LOG_FILE, "w", encoding="utf-8", buffering=1)  # noqa: SIM115 - open for the app's life
    except OSError:
        f = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    sys.stdout = sys.stderr = f


def message_box(text: str, title: str = "VPX DMD Fitter") -> None:
    """A Windows message box (when there is no window to print to); prints elsewhere."""

    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)  # MB_ICONERROR
            return
        except Exception:  # noqa: BLE001
            pass
    print(text, file=sys.stderr)
BACKUP_DIR = "vpxwiz-backup"  # the wizard's per-table backup folder: the same place, so a table has one
LOG = "dmd-fitter.json"
MEDIA_EXT = {".mp4", ".mkv", ".webm", ".avi", ".mov", ".mpg", ".mpeg", ".m4v", ".f4v", ".wmv", ".flv", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}
SECTION = re.compile(r"^\s*\[(?P<s>[^\]]+)\]\s*$")
DMD_LINE = re.compile(r"^(?P<k>\s*ScoreView\.DMD\s*=\s*)(?P<v>[^;#\r\n]*?)(?P<rest>\s*(?:[;#].*)?)$", re.I)


# --------------------------------------------------------------------------- finding things

SKIP_DIRS = {"tables", "medias", "popmedia", "media", "roms", "pupvideos", "altsound", "altcolor", "backglass", "backglasses", "nvram",
              "user", "scripts", "music", "cache", "_previous", "_update", ".git", "node_modules", "$recycle.bin", "windows"}


def search_ffmpeg(roots: list[Path], max_depth: int = 5) -> str:
    """The first ``ffmpeg.exe`` found under ``roots`` (a depth-limited walk that skips the big table and media folders)."""

    names = {"ffmpeg.exe", "ffmpeg"}
    seen: set[str] = set()
    for root in roots:
        if not root or str(root) in seen or not root.is_dir():
            continue
        seen.add(str(root))
        stack: list[tuple[Path, int]] = [(root, 0)]
        while stack:
            folder, depth = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for e in entries:
                try:
                    if e.is_file() and e.name.casefold() in names:
                        return e.path
                except OSError:
                    continue
            if depth < max_depth:
                for e in entries:
                    try:
                        if e.is_dir(follow_symlinks=False) and e.name.casefold() not in SKIP_DIRS:
                            stack.append((Path(e.path), depth + 1))
                    except OSError:
                        continue
    return ""


def find_ffmpeg(explicit: str = "", tables: Path | None = None) -> str:
    """``--ffmpeg``, then ``tools\\ffmpeg.exe`` next to the app, then PATH, then a search of the vPin's folders
    (PinUP Popper installs one, its place depends on the version), then the usual program folders."""

    cands = [explicit] if explicit else []
    cands += [str(HERE / "tools" / "ffmpeg.exe"), str(HERE / "ffmpeg.exe")]
    for c in cands:
        if c and Path(c).is_file():
            return c
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    roots: list[Path] = []
    if tables is not None:
        roots += [tables.parent.parent / "PinUPSystem", tables.parent.parent, tables.parent]
    roots += [Path(r"C:\vPinball\PinUPSystem"), Path(r"C:\vPinball"), Path(r"C:\ffmpeg"), Path(r"C:\Tools")]
    for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        if os.environ.get(env):
            roots.append(Path(os.environ[env]))
    roots.append(HERE)
    return search_ffmpeg(roots)


def scoreview_media(folder: Path) -> Path | None:
    med = folder / "medias"
    if not med.is_dir():
        return None
    for c in sorted(med.iterdir(), key=lambda p: p.name.casefold()):
        if c.is_file() and c.name.casefold().startswith("(scoreview)") and c.suffix.casefold() in MEDIA_EXT:
            return c
    return None


PUP_SCOREVIEW = (5, 1)  # VPX 10.9's PuP plugin draws the pack's FullDMD screen (5), else its DMD screen (1), on the ScoreView
PUP_IDLE = {"", "off", "musiconly"}


def _ci(parent: Path | None, name: str, want_dir: bool) -> Path | None:
    """``parent/name`` whatever its case (Windows names, read on any system)."""

    if parent is None or not name:
        return None
    try:
        for c in parent.iterdir():
            if c.name.casefold() == name.casefold() and (c.is_dir() if want_dir else c.is_file()):
                return c
    except OSError:
        return None
    return None


def pup_screen_rows(pack: Path) -> dict[int, list[str]]:
    """``{screen number: [ScreenNum, ScreenDes, PlayList, PlayFile, Loopit, Active, Priority, CustomPos]}`` from the
    pack's ``screens.pup``."""

    f = _ci(pack, "screens.pup", want_dir=False)
    if f is None:
        return {}
    try:
        text = f.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return {}
    rows: dict[int, list[str]] = {}
    for row in list(csv.reader(text.splitlines()))[1:]:
        if row and row[0].strip().isdigit():
            rows[int(row[0].strip())] = ([c.strip() for c in row] + [""] * 8)[:8]
    return rows


def _pup_root(rows: dict[int, list[str]], n: int) -> int:
    """The screen a screen is drawn on: a screen placed on another one (CustomPos ``<screen>,x,y,w,h``) counts as that one."""

    seen: set[int] = set()
    while n in rows and n not in seen:
        seen.add(n)
        tok = rows[n][7].split(",", 1)[0].strip()
        if not tok.isdigit() or int(tok) == n:
            break
        n = int(tok)
    return n


def pup_scoreview_media(folder: Path) -> list[dict[str, Any]]:
    """The media a PuP pack of the table shows on the ScoreView (the DMD screen), from its ``screens.pup``: the
    files of each active screen drawn on screen 5 (FullDMD), else 1 (DMD), the screen itself first.  Each
    ``{path, label, screen}``; ``label`` is ``<pack>\\<playlist>\\<file>``.  Empty: no pack draws the ScoreView."""

    out: list[dict[str, Any]] = []
    pv = _ci(folder, "pupvideos", want_dir=True)
    try:
        packs = sorted((p for p in pv.iterdir() if p.is_dir()), key=lambda p: p.name.casefold()) if pv else []
    except OSError:
        packs = []
    for pack in packs:
        rows = pup_screen_rows(pack)
        if not rows:
            continue
        for target in PUP_SCOREVIEW:
            on = [n for n, r in rows.items() if r[5].casefold() not in PUP_IDLE and _pup_root(rows, n) == target]
            for n in sorted(on, key=lambda n: (n != target, n)):
                playlist, playfile = rows[n][2], rows[n][3]
                d = _ci(pack, playlist, want_dir=True)
                if d is None:
                    continue
                if playfile:
                    f = _ci(d, playfile, want_dir=False)
                    files = [f] if f is not None and f.suffix.casefold() in MEDIA_EXT else []
                else:
                    try:
                        files = sorted((f for f in d.iterdir() if f.is_file() and f.suffix.casefold() in MEDIA_EXT), key=lambda p: p.name.casefold())
                    except OSError:
                        files = []
                for f in files:
                    if all(o["path"] != f for o in out):
                        out.append({"path": f, "label": f"{pack.name}\\{d.name}\\{f.name}", "screen": n})
            if out:
                return out  # the FullDMD screen's media when it has some, else the DMD screen's
    return out


def choose_media(folder: Path, ts: dict[str, Any]) -> tuple[Path | None, dict[str, Any]]:
    """The FullDMD media to measure, and what could be chosen instead.

    Default: the PuP pack's media when a pack draws the ScoreView (VPX shows that, not the ``medias`` one), else
    ``medias\\(ScoreView) *``.  The table's own choice (``source`` ``medias`` / ``pup``, and ``file`` for a pack with
    several files) wins when it is there."""

    med = scoreview_media(folder)
    pup = pup_scoreview_media(folder)
    sources = (["pup"] if pup else []) + (["medias"] if med else [])
    auto = sources[0] if sources else ""
    want = ts.get("source") or ""
    src = want if want in sources else auto
    info: dict[str, Any] = {"source": src, "auto": auto, "sources": sources, "files": [p["label"] for p in pup],
                            "file": "", "label": ""}
    if src == "pup":
        hit = next((p for p in pup if p["label"] == ts.get("file")), pup[0])
        info["file"], info["label"] = hit["label"], "PuP pack: " + hit["label"]
        return hit["path"], info
    if src == "medias" and med is not None:
        info["label"] = "medias: " + med.name
        return med, info
    return None, info


def ini_files(folder: Path) -> list[Path]:
    return [p for p in sorted(folder.glob("*.ini")) if p.is_file()]


def read_ini_dmd(folder: Path) -> tuple[Path, str] | None:
    for ini in ini_files(folder):
        sec = ""
        try:
            lines = ini.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for ln in lines:
            m = SECTION.match(ln)
            if m:
                sec = m.group("s").strip().casefold()
            elif sec == "plugin.medialoop":
                d = DMD_LINE.match(ln)
                if d:
                    return ini, d.group("v").strip()
    return None


def pup_displays(folder: Path) -> list[tuple[Path, list[int]]]:
    out: list[tuple[Path, list[int]]] = []
    pv = folder / "pupvideos"
    for disp in sorted(pv.glob("*/displays.pup")) if pv.is_dir() else []:
        try:
            data = json.loads(disp.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        entries = data.get("Displays") if isinstance(data, dict) else None
        sv = [e for e in (entries or []) if isinstance(e, dict) and str(e.get("Target", "")).casefold() == "scoreview"]
        if sv:
            out.append((disp, [int(float(sv[0].get(k, 0))) for k in ("X", "Y", "W", "H")]))
    return out


# --------------------------------------------------------------------------- the current settings (10.8 / Popper and VPX 10.9)

def read_dmddevice(path: Path | None) -> dict[str, dict[str, int]]:
    """``{section (lower case): {left, top, width, height}}`` of every ``virtualdmd`` position in a 10.8 DmdDevice.ini."""

    out: dict[str, dict[str, int]] = {}
    if path is None or not path.is_file():
        return out
    cur = ""
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = SECTION.match(ln)
        if m:
            cur = m.group("s").strip().casefold()
            continue
        m = re.match(r"\s*(?:virtualdmd\s+)?(left|top|width|height)\s*=\s*(-?\d+)\s*$", ln, re.I)
        if m and cur:
            out.setdefault(cur, {})[m.group(1).casefold()] = int(m.group(2))
    return out


def find_dmddevice(explicit: str, tables: Path) -> Path | None:
    if explicit:
        return Path(explicit) if Path(explicit).is_file() else None
    vp = tables.parent.parent
    for c in (vp / "VisualPinball" / "VPinMAME" / "DmdDevice.ini", vp / "Visual Pinball" / "VPinMAME" / "DmdDevice.ini",
              Path(r"C:\vPinball\VisualPinball\VPinMAME\DmdDevice.ini"), Path(r"C:\Visual Pinball\VPinMAME\DmdDevice.ini")):
        if c.is_file():
            return c
    return None


def dmd_origin(explicit: str, tables: Path) -> tuple[int, int] | None:
    """The DMD screen's top-left on the desktop: ``--dmd-origin X,Y``, else VPinballX.ini's ``ScoreViewDisplay = NAME [x, y]``."""

    if explicit:
        m = re.fullmatch(r"\s*(-?\d+)\s*,\s*(-?\d+)\s*", explicit)
        return (int(m.group(1)), int(m.group(2))) if m else None
    for ini in (tables.parent / "Settings" / "10.9" / "VPinballX.ini", Path(os.environ.get("APPDATA", "")) / "VPinballX" / "10.9" / "VPinballX.ini"):
        try:
            text = ini.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"^\s*ScoreViewDisplay\s*=.*\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]", text, re.M | re.I)
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def table_roms(folder: Path) -> list[str]:
    """The ROM names a table may use: its PuP pack folder(s), then its ROM files and NVRAM (10.9 per-table folders)."""

    names: list[str] = []
    for sub, pat in (("pupvideos", "*/screens.pup"), ("pinmame/roms", "*.zip"), ("pinmame/nvram", "*.nv"), ("VPinMAME/roms", "*.zip")):
        base = folder / sub
        if base.is_dir():
            for f in sorted(base.glob(pat)):
                n = f.parent.name if pat.endswith("screens.pup") else f.stem
                if n and n.casefold() not in {x.casefold() for x in names}:
                    names.append(n)
    return names


def popper_rect(folder: Path, dd: dict[str, dict[str, int]], origin: tuple[int, int] | None) -> tuple[list[int] | None, str]:
    """The DMD position 10.8 used when Popper started the table: its ROM's DmdDevice.ini section (else the global
    ``[virtualdmd]``), on the DMD screen.  ``(rect or None, where it comes from)``."""

    if not dd or origin is None:
        return None, ""
    glob_ = dd.get("virtualdmd", {})
    for rom in table_roms(folder) + [folder.name]:
        sec = dd.get(rom.casefold())
        if sec and "left" in sec and "top" in sec:
            w, h = sec.get("width") or glob_.get("width"), sec.get("height") or glob_.get("height")
            if w and h:
                return [sec["left"] - origin[0], sec["top"] - origin[1], w, h], f"[{rom}]"
    if all(k in glob_ for k in ("left", "top", "width", "height")):
        return [glob_["left"] - origin[0], glob_["top"] - origin[1], glob_["width"], glob_["height"]], "[virtualdmd]"
    return None, ""


def _rect(text: str) -> list[int] | None:
    m = re.fullmatch(r"\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*", text or "")
    return [int(m.group(i)) for i in range(1, 5)] if m else None


# --------------------------------------------------------------------------- the picture

def write_png(path: Path, w: int, h: int, rgb: bytes) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


PREVIEW_SCALE = 2


def preview_name(table: str) -> str:
    return re.sub(r"[^\w.\- ]", "_", table) + ".png"

BLUE, PURPLE, RED, GREEN, ORANGE = (40, 120, 255), (190, 60, 255), (230, 0, 0), (0, 200, 0), (255, 140, 0)


BASE_DIR = "base"  # in the preview folder: the pictures without the red box (the page draws it, so it moves as you nudge)
REPORT = "dmd-fitter-report.csv"  # in the preview folder, so zipping that folder takes everything
SAMPLE_DIR = "sample"  # in the preview folder: the small grey picture each table is measured on, exactly (for a review)


def read_png(path: Path) -> tuple[int, int, bytearray]:
    """A PNG this app wrote (RGB, filter 0 on every row)."""

    d = path.read_bytes()
    i, w, h, idat = 8, 0, 0, b""
    while i < len(d):
        n = struct.unpack(">I", d[i:i + 4])[0]
        kind, c = d[i + 4:i + 8], d[i + 8:i + 8 + n]
        if kind == b"IHDR":
            w, h = struct.unpack(">II", c[:8])
        elif kind == b"IDAT":
            idat += c
        i += 12 + n
    raw = zlib.decompress(idat)
    s = w * 3
    return w, h, bytearray(b"".join(raw[y * (s + 1) + 1:(y + 1) * (s + 1)] for y in range(h)))


def _draw_rect(px: bytearray, w: int, h: int, r: list[int] | None, screen: tuple[int, int], col: tuple[int, int, int], thick: int = 2) -> None:
    if not r:
        return
    k = w / screen[0]
    for t in range(thick):
        x0, y0, x1, y1 = int(r[0] * k) + t, int(r[1] * k) + t, int((r[0] + r[2]) * k) - t, int((r[1] + r[3]) * k) - t
        for x in range(max(x0, 0), min(x1, w)):
            for y in (y0, y1 - 1):
                if 0 <= y < h:
                    px[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes(col)
        for y in range(max(y0, 0), min(y1, h)):
            for x in (x0, x1 - 1):
                if 0 <= x < w:
                    px[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes(col)


def box_on_screen(box: dict[str, Any] | None, screen: tuple[int, int]) -> list[int] | None:
    """The measured box (in the small sample's pixels) on the screen."""

    if not box:
        return None
    iw, ih = box.get("image") or [fm.SAMPLE_W, fm.SAMPLE_H]
    kx, ky = screen[0] / iw, screen[1] / ih
    return [round(box["x"] * kx), round(box["y"] * ky), round(box["w"] * kx), round(box["h"] * ky)]


def render_full(prev_dir: Path, name: str, rect: list[int] | None, screen: tuple[int, int], popper: list[int] | None = None,
                vpx: list[int] | None = None, box: dict[str, Any] | None = None) -> Path | None:
    """``<name>`` = the plain picture ``base/<name>`` with the box found (green / orange), the 10.8 / Popper position
    (blue), VPX's now (purple) and the new DMD (red) drawn on it: what is zipped for a review."""

    base = prev_dir / BASE_DIR / name
    if not base.is_file():
        return None
    w, h, px = read_png(base)
    if box:
        _draw_rect(px, w, h, box_on_screen(box, screen), screen, GREEN if box.get("method", "dark") == "dark" else ORANGE, 2)
    _draw_rect(px, w, h, popper, screen, BLUE, 2)
    _draw_rect(px, w, h, vpx, screen, PURPLE, 2)
    _draw_rect(px, w, h, rect, screen, RED, 2)
    out = prev_dir / name
    write_png(out, w, h, bytes(px))
    return out


def preview(path: Path, gray: bytes, box: dict[str, Any] | None, rect: list[int] | None, screen: tuple[int, int],
            popper: list[int] | None = None, vpx: list[int] | None = None, rgb: bytes | None = None) -> None:
    """The media (grey, twice the sample size): saved plain in ``base/`` (the page draws the boxes on it, each one can
    be hidden), and as ``path`` with the box found (green: dark box, orange: frame), the 10.8 / Popper position (blue),
    VPX's now (purple) and the new DMD (red) drawn on it."""

    sw, k2 = fm.SAMPLE_W, PREVIEW_SCALE
    w, h = sw * k2, fm.SAMPLE_H * k2
    if len(gray) == sw * fm.SAMPLE_H:
        (path.parent / SAMPLE_DIR).mkdir(parents=True, exist_ok=True)
        write_png(path.parent / SAMPLE_DIR / path.name, sw, fm.SAMPLE_H, b"".join(bytes((v, v, v)) for v in gray))
    px = bytearray(w * h * 3)
    if rgb is not None and len(rgb) == w * h * 3:
        px[:] = rgb  # a color frame of the video: easier to see than the grey one the box is measured on
        (path.parent / BASE_DIR).mkdir(parents=True, exist_ok=True)
        write_png(path.parent / BASE_DIR / path.name, w, h, bytes(px))
        render_full(path.parent, path.name, rect, screen, popper, vpx, box)
        return
    for y in range(h):
        row = gray[(y // k2) * sw:(y // k2 + 1) * sw]
        for x in range(w):
            v = row[x // k2]
            px[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes((v, v, v))
    (path.parent / BASE_DIR).mkdir(parents=True, exist_ok=True)
    write_png(path.parent / BASE_DIR / path.name, w, h, bytes(px))
    render_full(path.parent, path.name, rect, screen, popper, vpx, box)


# --------------------------------------------------------------------------- adjustments

ADJUST_FILE = "dmd-fitter-adjust.json"  # next to the app: the per-table nudges, kept between runs


def parse_sides(text: str) -> list[int]:
    """``"T,R,B,L"`` (pixels each side moves out; negative: in) -> ``[t, r, b, l]``.  One number means all four."""

    parts = [p for p in re.split(r"[\s,;]+", str(text or "").strip()) if p]
    if not parts:
        return [0, 0, 0, 0]
    nums = [int(float(p)) for p in parts]
    if len(nums) == 1:
        return nums * 4
    if len(nums) != 4:
        raise ValueError("give four numbers: top, right, bottom, left")
    return nums


def adjust(rect: list[int], sides: list[int], screen: tuple[int, int]) -> list[int]:
    """Move each edge of ``rect`` out by ``sides`` = ``[top, right, bottom, left]`` pixels (in when negative), on the screen."""

    t, r, b, l = (list(sides) + [0, 0, 0, 0])[:4]
    x0, y0 = max(0, rect[0] - l), max(0, rect[1] - t)
    x1, y1 = min(screen[0], rect[0] + rect[2] + r), min(screen[1], rect[1] + rect[3] + b)
    return [x0, y0, max(1, x1 - x0), max(1, y1 - y0)]


def _table_entry(v: Any) -> dict[str, Any]:
    """One table's saved settings: ``{"adj": [t, r, b, l], "manual": [x, y, w, h] or None, "method": "auto"}``
    (a plain ``[t, r, b, l]`` list is the older form)."""

    if isinstance(v, list) and len(v) == 4:
        return {"adj": [int(x) for x in v], "manual": None, "method": "auto", "use": "", "source": "", "file": ""}
    if not isinstance(v, dict):
        return {"adj": [0, 0, 0, 0], "manual": None, "method": "auto", "use": "", "source": "", "file": ""}
    adj = v.get("adj") if isinstance(v.get("adj"), list) and len(v["adj"]) == 4 else [0, 0, 0, 0]
    man = v.get("manual") if isinstance(v.get("manual"), list) and len(v["manual"]) == 4 else None
    meth = v.get("method") if v.get("method") in fm.METHODS else "auto"
    use = v.get("use") if v.get("use") in ("vpx", "popper") else ""
    src = v.get("source") if v.get("source") in ("medias", "pup") else ""  # which FullDMD media to measure ("": automatic)
    fil = str(v.get("file") or "") if src == "pup" else ""  # the pack's file, when it has several
    return {"adj": [int(x) for x in adj], "manual": [int(x) for x in man] if man else None, "method": meth, "use": use,
            "source": src, "file": fil}


def load_table_settings(path: Path | None = None) -> dict[str, dict[str, Any]]:
    p = path or HERE / ADJUST_FILE
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): _table_entry(v) for k, v in data.items()} if isinstance(data, dict) else {}


def save_table_settings(data: dict[str, dict[str, Any]], path: Path | None = None) -> None:
    p = path or HERE / ADJUST_FILE
    keep = {}
    for k, v in sorted(data.items()):
        e = _table_entry(v)
        if any(e["adj"]) or e["manual"] or e["method"] != "auto" or e["use"] or e["source"]:
            keep[k] = e
    p.write_text(json.dumps(keep, indent=1), encoding="utf-8")


def load_table_adjust(path: Path | None = None) -> dict[str, list[int]]:
    """Only the nudges (older callers)."""
    return {k: v["adj"] for k, v in load_table_settings(path).items() if any(v["adj"])}


def save_table_adjust(data: dict[str, list[int]], path: Path | None = None) -> None:
    save_table_settings({k: {"adj": v} for k, v in data.items()}, path)


def global_sides(a: argparse.Namespace) -> list[int]:
    g = list(getattr(a, "adjust", None) or [0, 0, 0, 0])
    grow_px = int(getattr(a, "grow", 0) or 0)
    return [v + grow_px for v in g]


def new_rect(row: dict[str, Any], a: argparse.Namespace) -> list[int] | None:
    """The DMD to write: the box placed by hand (with the table's nudge), else the fitted box moved by the global
    sides and the table's nudge."""

    t = row.get("adj") or [0, 0, 0, 0]
    use = row.get("use") or ""
    keep = row.get("vpx_now") if use == "vpx" else row.get("popper") if use == "popper" else None
    if keep:
        return adjust(list(keep), t, a.screen)  # "Use current setting": VPX's or 10.8 / Popper's position as it is
    if row.get("manual"):
        return adjust(row["manual"], t, a.screen)
    if not row.get("base"):
        return None
    g = global_sides(a)
    return adjust(row["base"], [g[i] + t[i] for i in range(4)], a.screen)


def write_report(rows: list[dict[str, Any]], path: Path, a: argparse.Namespace) -> Path:
    def fmt(rr: list[int] | None) -> str:
        return ",".join(str(n) for n in rr) if rr else ""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["table", "media", "10.8 / Popper (DmdDevice.ini)", "10.8 from", "VPX 10.9 now", "VPX from", "now (ini)", "now (displays.pup)",
                    "method", "box sides", "box (fitted)", "adjust all (T,R,B,L)", "adjust this table (T,R,B,L)", "new", "action", "note", "preview"])
        for r in rows:
            w.writerow([r["table"], r["media"], fmt(r.get("popper")), r.get("popper_from", ""), fmt(r.get("vpx_now")), r.get("vpx_from", ""),
                        r["now_ini"], r["now_pup"], (r["box"] or {}).get("method", ""), r["box"]["sides"] if r["box"] else "",
                        fmt(r.get("base")), fmt(global_sides(a)), fmt(r.get("adj")), fmt(r.get("new")), "apply" if r["do"] else "leave", r["note"],
                        r.get("preview", "")])
    return path


CACHE_FILE = "dmd-fitter-cache.json"  # next to the app: what each table's media measured, so "Scan New" skips it


def media_signature(media: Path) -> list[Any]:
    """Name, size and modified time: a replaced or edited video gets another one."""

    try:
        st = media.stat()
    except OSError:
        return [media.name, -1, -1]
    return [media.name, st.st_size, st.st_mtime_ns]


def measure_key(a: argparse.Namespace, method: str) -> str:
    """What the measurement depends on besides the media: the measuring code's version and the detection method."""

    return f"{fm.ALGO_VERSION}|{method}"


def load_cache(path: Path | None = None) -> dict[str, Any]:
    p = path or HERE / CACHE_FILE
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def save_cache(cache: dict[str, Any], path: Path | None = None) -> None:
    p = path or HERE / CACHE_FILE
    try:
        p.write_text(json.dumps(cache, indent=0, sort_keys=True), encoding="utf-8")
    except OSError:
        pass


def last_applied(folder: Path) -> dict[str, Any] | None:
    """The last position this app wrote for the table (from its vpxwiz-backup log), or None."""

    try:
        log = json.loads((folder / BACKUP_DIR / LOG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for e in reversed(log if isinstance(log, list) else []):
        if isinstance(e, dict) and isinstance(e.get("after"), list) and len(e["after"]) == 4:
            return e
    return None


def fixed_unchanged(folder: Path, vpx_now: list[int] | None, sig: list[Any]) -> dict[str, Any] | None:
    """The table's last Apply when the table is still at the position this app wrote and its media did not change since.
    An Apply recorded before the media's signature was kept (2026.12.24.17) gets the media as it is now, once
    (the position still being the app's says the table was not touched since)."""

    if not vpx_now:
        return None
    lp = folder / BACKUP_DIR / LOG
    try:
        log = json.loads(lp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entries = [e for e in (log if isinstance(log, list) else []) if isinstance(e, dict) and isinstance(e.get("after"), list) and len(e["after"]) == 4]
    if not entries or list(entries[-1]["after"]) != list(vpx_now):
        return None
    last = entries[-1]
    if "media" not in last:  # an older record: take the media as it is now, and keep it
        stamp = last.get("at")
        for e in log:
            if isinstance(e, dict) and e.get("at") == stamp and "media" not in e:
                e["media"] = sig
        try:
            lp.write_text(json.dumps(log, indent=1), encoding="utf-8")
        except OSError:
            pass
        return last
    return last if last.get("media") == sig else None


def fmt_stamp(stamp: str) -> str:
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})\d{2}", stamp or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)} {m.group(4)}:{m.group(5)}" if m else stamp


def settle(row: dict[str, Any], a: argparse.Namespace) -> None:
    """A table's own choice wins over the detection: "Use current setting" (VPX's or 10.8 / Popper's), or a box
    placed by hand."""

    use = row.get("use") or ""
    if use == "vpx" and row.get("vpx_now"):
        row["new"] = new_rect(row, a)
        row["do"] = row["new"] != list(row["vpx_now"])  # nothing to write unless it was nudged
        row["note"] = "keeps VPX's current position"
    elif use == "popper" and row.get("popper"):
        row["new"] = new_rect(row, a)
        row["do"], row["note"] = True, "uses the 10.8 / Popper position"
    elif row.get("manual"):
        row["new"] = new_rect(row, a)
        row["do"], row["note"] = True, "placed by hand"


# --------------------------------------------------------------------------- plan

def plan(tables: Path, a: argparse.Namespace, ffmpeg: str, prev_dir: Path | None, progress: Any = None,
         dd: dict[str, dict[str, int]] | None = None, origin: tuple[int, int] | None = None, names: list[str] | None = None,
         use_cache: bool = False, cache_only: bool = False) -> list[dict[str, Any]]:
    """Measure the tables.  ``use_cache`` ("Scan New"): a table whose media and way of measuring did not change since
    it was last measured keeps that measurement (no ffmpeg); every other value (VPX now, 10.8, the new position) is
    read again.  Every measurement is remembered in ``dmd-fitter-cache.json`` next to the app.

    ``cache_only`` ("Show Scanned"): measures nothing; only the tables with a measurement (or fixed by this app and
    unchanged) are returned, and tables without media.  ``a.unscanned`` gets the number of the others."""

    use_cache = use_cache or cache_only
    unscanned = 0

    rows: list[dict[str, Any]] = []
    cache_path = getattr(a, "cache_path", None)
    cache = load_cache(cache_path)
    cache_dirty_ok = True
    tset = getattr(a, "table_settings", None)
    if tset is None:
        tset = load_table_settings()
    only = getattr(a, "only", None) or []
    folders = [p for p in sorted(tables.iterdir()) if p.is_dir() and (names is None or p.name in names)
               and (names is not None or not only or any(o.casefold() in p.name.casefold() for o in only))]
    for n, folder in enumerate(folders, 1):
        if progress is not None:
            progress(n, len(folders), folder.name)
        ts = _table_entry(tset.get(folder.name))
        media, src = choose_media(folder, ts)
        row: dict[str, Any] = {"adj": list(ts["adj"]), "manual": ts["manual"], "pick": ts["method"], "use": ts["use"], "table": folder.name, "folder": str(folder),
                               "media": src["label"], "media_path": str(media) if media else "", "source": src["source"], "source_auto": src["auto"],
                               "source_pick": ts["source"], "sources": src["sources"], "files": src["files"], "file": src["file"],
                               "box": None, "new": None, "do": False, "note": "", "now_ini": "", "now_pup": ""}
        ini = read_ini_dmd(folder)
        pups = pup_displays(folder)
        row["now_ini"] = ini[1] if ini else ""
        row["now_pup"] = ",".join(str(n) for n in pups[0][1]) if pups else ""
        # what VPX 10.9 uses now: a PuP pack's displays.pup draws the DMD screen when there is one, else MediaLoop's line
        row["vpx_now"] = pups[0][1] if pups else _rect(row["now_ini"])
        row["vpx_from"] = "displays.pup" if pups else ("table .ini" if row["vpx_now"] else (row["now_ini"] or "not set"))
        row["popper"], row["popper_from"] = popper_rect(folder, dd or {}, origin)
        if media is None:
            row["note"] = "no (ScoreView) media: left alone"
        else:
            sig = media_signature(media)
            key = measure_key(a, ts["method"])
            hit = cache.get(folder.name) if use_cache else None
            pv = (prev_dir / BASE_DIR / preview_name(folder.name)) if prev_dir is not None else None
            fixed = fixed_unchanged(folder, row.get("vpx_now"), sig) if use_cache and not (hit and hit.get("sig") == sig and hit.get("key") == key) else None
            if fixed is not None:
                # Fixed earlier by this app, still at that position, and its media did not change since: nothing to measure
                row.update(new=list(row["vpx_now"]), do=False, cached=True, skipped=True, applied_at=fixed.get("at", ""), applied_match=True,
                           note="fixed earlier (applied by this app" + (f", {fmt_stamp(fixed.get('at', ''))})" if fixed.get("at") else ")") + ": not measured again")
                if prev_dir is not None and pv is not None and pv.is_file():
                    row["preview"] = preview_name(folder.name)
                    render_full(prev_dir, row["preview"], row["new"], a.screen, row["popper"], row["vpx_now"], None)
                rows.append(row)
                continue
            if hit and hit.get("sig") == sig and hit.get("key") == key and (pv is None or pv.is_file()):
                measured, box, gray = True, hit.get("box"), None  # the media and the way it is measured did not change
                row["cached"] = True
            elif cache_only:
                unscanned += 1  # not measured yet, or its media changed: "Show Scanned" leaves it out
                continue
            else:
                got = fm.grab_gray(ffmpeg, str(media), keep_max=True) if ffmpeg else None
                gray, gmax = (got if isinstance(got, tuple) else (got, None))
                measured = gray is not None
                box = fm.measure(gray, method=ts["method"], lit_gray=gmax) if measured else None
                if measured:
                    cache[folder.name] = {"sig": sig, "key": key, "box": box, "at": datetime.now().strftime("%Y-%m-%d %H:%M")}
                    if n % 10 == 0:
                        save_cache(cache, cache_path)  # as it goes: a scan that is stopped keeps what it measured
            if not measured:
                row["note"] = "ffmpeg could not read the media: left alone" if ffmpeg else "ffmpeg not found: left alone"
            else:
                row["box"] = box
                if box is None:
                    row["note"] = "no clear box in the media: place the DMD by hand"
                else:
                    row["base"] = fm.fit_dmd(box, a.screen, a.aspect)
                    new = new_rect(row, a)
                    row["new"] = new
                    method = box.get("method", "dark")
                    ok = method == "frame" or (method == "dark" and box["sides"] >= a.min_sides)
                    row["do"] = ok or a.force
                    cur = row["now_ini"] or row["now_pup"]
                    if cur and re.fullmatch(r"\s*-?\d+\s*,\s*-?\d+\s*,\s*-?\d+\s*,\s*-?\d+\s*", cur) and [int(x) for x in cur.split(",")] == new:
                        row["do"], row["note"] = False, "already there"
                    elif method == "frame":
                        row["note"] = "fit to the frame (a logo or digits inside it)"
                    elif method == "frame-lit":
                        row["note"] = "a frame round a bright inside: check the preview; --force to apply"
                    elif ok:
                        row["note"] = "fit to the dark box"
                    else:
                        row["note"] = f"box closed on only {box['sides']} side(s): check the preview; --force to apply"
                settle(row, a)
                if prev_dir is not None:
                    prev_dir.mkdir(parents=True, exist_ok=True)
                    row["preview"] = preview_name(folder.name)
                    if gray is not None:
                        preview(prev_dir / row["preview"], gray, box, row["new"], a.screen,
                                row["popper"], row["vpx_now"], fm.grab_rgb(ffmpeg, str(media)))
                        if gmax is not None and len(gmax) == fm.SAMPLE_W * fm.SAMPLE_H:  # the brightest too (frame lines are found on it)
                            write_png(prev_dir / SAMPLE_DIR / row["preview"].replace(".png", ".max.png"), fm.SAMPLE_W, fm.SAMPLE_H,
                                      b"".join(bytes((v, v, v)) for v in gmax))
                    else:
                        render_full(prev_dir, row["preview"], row["new"], a.screen, row["popper"], row["vpx_now"], box)
        settle(row, a)
        last = last_applied(folder)
        row["applied_at"] = last.get("at", "") if last else ""
        row["applied_match"] = bool(last and row.get("vpx_now") and list(last["after"]) == list(row["vpx_now"]))
        if row["applied_match"]:  # fixed by this app earlier, and still so
            if row.get("new") == list(row["vpx_now"]):
                row["do"], row["note"] = False, "fixed earlier (applied by this app" + (f", {fmt_stamp(row['applied_at'])})" if row["applied_at"] else ")")
        rows.append(row)
    if cache_dirty_ok and not cache_only:
        save_cache(cache, cache_path)
    a.unscanned = unscanned
    return rows


# --------------------------------------------------------------------------- writing

def write_new(path: Path, data: bytes) -> None:
    """Write a new file and move it over the old one, so a hardlink is replaced, not edited."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".new")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def set_ini_dmd(raw: bytes, rect: list[int]) -> bytes:
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig", errors="replace")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    value = ",".join(str(n) for n in rect)
    sec, last_in_sec, done = "", -1, False
    for i, ln in enumerate(lines):
        m = SECTION.match(ln)
        if m:
            sec = m.group("s").strip().casefold()
            if sec == "plugin.medialoop":
                last_in_sec = i
            continue
        if sec == "plugin.medialoop":
            last_in_sec = i
            d = DMD_LINE.match(ln)
            if d and not done:
                lines[i] = f"{d.group('k')}{value}{d.group('rest')}"
                done = True
    if not done:
        if last_in_sec >= 0:
            lines.insert(last_in_sec + 1, f"ScoreView.DMD = {value}")
        else:
            lines += ["", "; DMD position in the FullDMD video's box (VPX DMD Fitter)", "[Plugin.MediaLoop]", f"ScoreView.DMD = {value}"]
    out = nl.join(lines) + (nl if text.endswith(("\n", "\r")) or not text else "")
    return (b"\xef\xbb\xbf" if bom else b"") + out.encode("utf-8")


def set_pup_rect(raw: bytes, rect: list[int]) -> bytes:
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig", errors="replace")
    for k, v in zip(("X", "Y", "W", "H"), rect):
        pat = re.compile(r'("Target"\s*:\s*"ScoreView"[^{}]*?"%s"\s*:\s*)-?\d+(\.\d+)?' % k, re.I | re.S)
        text, n = pat.subn(lambda m, v=v: m.group(1) + str(v), text, count=1)
        if n == 0:
            pat2 = re.compile(r'("%s"\s*:\s*)-?\d+(\.\d+)?(?=[^{}]*"Target"\s*:\s*"ScoreView")' % k, re.I | re.S)
            text, n = pat2.subn(lambda m, v=v: m.group(1) + str(v), text, count=1)
        if n == 0:
            raise ValueError(f"could not find {k} in the ScoreView entry")
    return (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")


def apply(rows: list[dict[str, Any]], stamp: str) -> list[str]:
    done: list[str] = []
    for r in rows:
        if not r["do"] or not r["new"]:
            continue
        folder = Path(r["folder"])
        bak = folder / BACKUP_DIR / f"dmd-fitter-{stamp}"
        bak.mkdir(parents=True, exist_ok=True)
        log_path = folder / BACKUP_DIR / LOG
        try:
            log = json.loads(log_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log = []
        targets: list[tuple[str, Path, Any]] = []
        ini = read_ini_dmd(folder)
        inis = [ini[0]] if ini else ini_files(folder)[:1]
        for p in inis:
            targets.append(("ScoreView.DMD", p, set_ini_dmd))
        for p, _cur in pup_displays(folder):
            targets.append(("displays.pup", p, set_pup_rect))
        for where, p, fn in targets:
            dest = bak / (p.parent.name + "__" + p.name if where == "displays.pup" else p.name)
            shutil.copy2(p, dest)
            write_new(p, fn(p.read_bytes(), r["new"]))
            med = Path(r["media_path"]) if r.get("media_path") else scoreview_media(folder)  # the media it was measured on
            log.append({"file": str(p), "backup": str(dest), "where": where, "after": r["new"], "at": stamp,
                        "media": media_signature(med) if med else None})
            done.append(f"{r['table']}: {where} -> {r['new']}")
        log_path.write_text(json.dumps(log, indent=1), encoding="utf-8")
    return done


def undo(tables: Path, only: list[str]) -> list[str]:
    done: list[str] = []
    for folder in sorted(p for p in tables.iterdir() if p.is_dir()):
        if only and not any(o.casefold() in folder.name.casefold() for o in only):
            continue
        lp = folder / BACKUP_DIR / LOG
        try:
            log = json.loads(lp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for e in reversed(log):
            b, f = Path(e["backup"]), Path(e["file"])
            if b.is_file():
                write_new(f, b.read_bytes())
                done.append(f"{folder.name}: {e['where']} put back")
        lp.unlink()
    return done


# --------------------------------------------------------------------------- launching a table

EXE_NAME = "VPinballX_BGFX64.exe"


def table_folders(tables: Path, only: list[str]) -> list[Path]:
    return [p for p in sorted(tables.iterdir()) if p.is_dir() and (not only or any(o.casefold() in p.name.casefold() for o in only))]


def vpx_command(tables: Path, folder: Path, vpx_root: str = "") -> tuple[list[str], Path] | str:
    """``(command, working folder)`` that starts the table in ``folder`` with VPX 10.9 the way Popper's launch script
    does (the settings folder of a Unified install, ``-LessCPUThreads``, ``-play``), or a sentence saying why not."""

    root = Path(vpx_root) if vpx_root else tables.parent
    exe = root / EXE_NAME
    if not exe.is_file():
        return f"{EXE_NAME} is not in {root}: give the VPX folder with --vpx-root."
    vpx = folder / f"{folder.name}.vpx"
    if not vpx.is_file():
        found = sorted(folder.glob("*.vpx"))
        if not found:
            return f"No .vpx file in {folder}."
        vpx = found[0]
    cmd = [str(exe)]
    pref = root / "Settings" / "10.9"
    if pref.is_dir():
        cmd += ["-PrefPath", str(pref)]
    return cmd + ["-LessCPUThreads", "-play", str(vpx)], root


def launch_folder(tables: Path, folder: Path, vpx_root: str = "", popen: Any = None) -> str:
    """Start the table in ``folder``; returns "" or why it did not start."""

    res = vpx_command(tables, folder, vpx_root)
    if isinstance(res, str):
        return res
    cmd, cwd = res
    import subprocess

    (popen or subprocess.Popen)(cmd, cwd=str(cwd))
    return ""


def launch(tables: Path, only: list[str], vpx_root: str = "", popen: Any = None) -> int:
    folders = table_folders(tables, only)
    if len(folders) != 1:
        print("Name one table (--only): " + (f"{len(folders)} match." if folders else "none match."))
        for f in folders[:15]:
            print("  " + f.name)
        return 2
    res = vpx_command(tables, folders[0], vpx_root)
    if isinstance(res, str):
        print(res, file=sys.stderr)
        return 2
    cmd, cwd = res
    import subprocess

    (popen or subprocess.Popen)(cmd, cwd=str(cwd))
    print(f"Started {folders[0].name} in VPX 10.9 (not through Popper).")
    return 0


# --------------------------------------------------------------------------- command line

def parse_size(s: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d+)\s*[xX]\s*(\d+)", s.strip())
    if not m:
        raise argparse.ArgumentTypeError("use WIDTHxHEIGHT, for example 1280x720")
    return int(m.group(1)), int(m.group(2))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Put each table's DMD in the dark box of its own FullDMD video or image.")
    ap.add_argument("--tables", default=r"C:\vPinball\VPinballX\Tables", help="the 10.9 Tables folder")
    ap.add_argument("--screen", type=parse_size, default=(1280, 720), help="the DMD screen's size")
    ap.add_argument("--aspect", type=float, default=None, help="keep this DMD shape (width / height, 128x32 is 4) centered in the box; default: the whole box")
    ap.add_argument("--fill", action="store_true", help=argparse.SUPPRESS)  # the default since 2026.12.24.5
    ap.add_argument("--grow", type=int, default=0, help="make the DMD this many pixels larger on every side (negative: smaller)")
    ap.add_argument("--adjust", type=parse_sides, default=[0, 0, 0, 0], metavar="T,R,B,L",
                    help="move each edge of every DMD out by these pixels (top, right, bottom, left; negative: in). Per-table nudges set on the page are added")
    ap.add_argument("--min-sides", type=int, default=3, help="apply only boxes closed by a frame on at least this many sides (default 3)")
    ap.add_argument("--force", action="store_true", help="apply boxes with fewer closed sides too")
    ap.add_argument("--only", action="append", default=[], help="only tables whose folder name contains this (repeatable)")
    ap.add_argument("--dmddevice", default="", help="10.8's DmdDevice.ini, for the Popper (10.8) position (default: found next to the VPX install)")
    ap.add_argument("--dmd-origin", default="", help="the DMD screen's top-left on the desktop, X,Y (default: from VPinballX.ini's ScoreViewDisplay)")
    ap.add_argument("--ffmpeg", default="", help="path to ffmpeg (default: it is searched for: tools folder, PATH, the vPin's folders)")
    ap.add_argument("--new", action="store_true", help="measure only the tables that are new or whose media changed since the last scan")
    ap.add_argument("--launch", action="store_true", help="start the one table named by --only in VPX 10.9 (after --apply, to look at the result)")
    ap.add_argument("--list", action="store_true", help="list the table folders (those matching --only)")
    ap.add_argument("--vpx-root", default="", help="the VPX 10.9 folder (default: the folder above --tables)")
    ap.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    ap.add_argument("--undo", action="store_true", help="put back what this tool changed")
    ap.add_argument("--check-update", action="store_true", help="look on GitHub for a newer version")
    ap.add_argument("--update", action="store_true", help="download the newer version; run_fitter.bat installs it next start")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--ui", action="store_true", help="open the page in the browser (the default with no other option)")
    ap.add_argument("--port", type=int, default=0, help="the page's port (default: a free one)")
    ap.add_argument("--no-browser", action="store_true", help="with --ui: do not open the browser")
    raw = list(sys.argv[1:] if argv is None else argv)
    a = ap.parse_args(raw)
    others = [x for x in raw if x.startswith("--") and x not in ("--ui", "--no-browser", "--port") and not x.startswith("--port=")]
    if a.ui or not others:
        import fitter_ui

        try:
            return fitter_ui.serve(a)
        except Exception as exc:  # noqa: BLE001 - without a window this is the only way to say so
            import traceback

            traceback.print_exc()
            message_box(f"VPX DMD Fitter could not start its page:\n\n{exc}\n\nDetails are in {HERE / LOG_FILE}. "
                        "run_fitter_console.bat shows them in a window.")
            return 1
    if a.self_test:
        self_test()
        return 0
    if a.version:
        print(VERSION)
        return 0
    if a.check_update or a.update:
        info = upd.check(VERSION)
        print(info["text"])
        if a.update and info["status"] == "newer":
            z = upd.download(info, HERE / "_update")
            upd.stage(z, HERE)
            print(f"Downloaded and staged {info['latest']}. It installs the next time you start run_fitter.bat.")
        return 0 if info["status"] != "error" else 1
    tables = Path(a.tables)
    if not tables.is_dir():
        print(f"{tables} is not a folder.", file=sys.stderr)
        return 2
    if a.undo:
        res = undo(tables, a.only)
        print("\n".join(res) if res else "Nothing to put back.")
        return 0
    if a.list:
        print("\n".join(f.name for f in table_folders(tables, a.only)))
        return 0
    if a.launch and not a.apply:
        return launch(tables, a.only, a.vpx_root)
    print(f"VPX DMD Fitter {VERSION}", flush=True)
    print("Looking for ffmpeg ...", flush=True)
    ffmpeg = find_ffmpeg(a.ffmpeg, tables)
    if not ffmpeg:
        print("ffmpeg was not found anywhere. Put ffmpeg.exe in the tools folder next to this app, or give --ffmpeg <path>.", file=sys.stderr)
        return 3
    print(f"ffmpeg: {ffmpeg}", flush=True)
    ddp = find_dmddevice(a.dmddevice, tables)
    dd = read_dmddevice(ddp)
    origin = dmd_origin(a.dmd_origin, tables)
    print(f"10.8 / Popper positions: {ddp} ({len(dd)} sections)" if ddp else "10.8 / Popper positions: DmdDevice.ini not found (--dmddevice)", flush=True)
    print(f"DMD screen top-left: {origin[0]},{origin[1]}" if origin else "DMD screen top-left: unknown (--dmd-origin X,Y), so the 10.8 positions are not shown", flush=True)
    prev = HERE / "dmd-fitter-preview"

    def progress(n: int, total: int, name: str) -> None:
        print(f"[{n}/{total}] {name[:70]}", flush=True)

    rows = plan(tables, a, ffmpeg, prev, progress, dd, origin, use_cache=a.new)
    print(flush=True)
    todo = [r for r in rows if r["do"]]
    def fmt(rr: list[int] | None) -> str:
        return ",".join(str(n) for n in rr) if rr else "-"

    print(f"{'table':40} {'10.8/Popper':19} {'VPX now':19}    {'new':19} note")
    for r in rows:
        print(f"{r['table'][:40]:40} {fmt(r['popper']):19} {fmt(r['vpx_now']):19} {'->' if r['do'] else '  '} {fmt(r['new']):19} {r['note']}")
    print(f"\n{len(todo)} table(s) would change, {len(rows) - len(todo)} left alone.")
    rep = write_report(rows, prev / REPORT, a)
    print(f"Report: {rep}\nPreview pictures: {prev}\n  blue: 10.8 / Popper (DmdDevice.ini)   purple: VPX 10.9 now   red: the new DMD   green / orange: the box found (dark box / frame)")
    if not a.apply:
        print("Dry run: nothing was changed. Add --apply to write.")
        return 0
    done = apply(rows, datetime.now().strftime("%Y%m%d-%H%M%S"))
    print("\n".join(done) if done else "Nothing changed.")
    print("Backups are in each table's vpxwiz-backup folder; --undo puts them back.")
    if a.launch:
        return launch(tables, a.only, a.vpx_root)
    return 0


def self_test() -> None:
    fm.self_test()
    upd.self_test()
    import fitter_ui

    fitter_ui.self_test()
    # ini writing: replace a line, add to the section, add a section; line endings and comments kept
    assert set_ini_dmd(b"[Plugin.MediaLoop]\r\nScoreView.DMD = 1,2,3,4 ; x\r\n", [5, 6, 7, 8]) == b"[Plugin.MediaLoop]\r\nScoreView.DMD = 5,6,7,8 ; x\r\n"
    assert set_ini_dmd(b"[A]\nx=1\n[Plugin.MediaLoop]\nScoreView = x\n[B]\ny=2\n", [5, 6, 7, 8]) == b"[A]\nx=1\n[Plugin.MediaLoop]\nScoreView = x\nScoreView.DMD = 5,6,7,8\n[B]\ny=2\n"
    out = set_ini_dmd(b"[A]\r\nx=1\r\n", [5, 6, 7, 8])
    assert out.endswith(b"[Plugin.MediaLoop]\r\nScoreView.DMD = 5,6,7,8\r\n") and out.startswith(b"[A]\r\nx=1\r\n"), out
    pup = b'{\r\n "Displays": [\r\n  {\r\n   "Target": "ScoreView",\r\n   "X": 1,\r\n   "Y": 2,\r\n   "W": 3,\r\n   "H": 4\r\n  }\r\n ]\r\n}\r\n'
    assert b'"X": 5' in set_pup_rect(pup, [5, 6, 7, 8]) and b'"H": 8' in set_pup_rect(pup, [5, 6, 7, 8]) and b"\r\n" in set_pup_rect(pup, [5, 6, 7, 8])

    # finding ffmpeg: a depth-limited search that skips the big folders
    with tempfile.TemporaryDirectory() as td:
        r = Path(td) / "vPinball"
        (r / "PinUPSystem" / "Launch" / "bin").mkdir(parents=True)
        (r / "PinUPSystem" / "Launch" / "bin" / "ffmpeg.exe").write_bytes(b"x")
        (r / "VPinballX" / "Tables" / "T" / "tools").mkdir(parents=True)
        (r / "VPinballX" / "Tables" / "T" / "tools" / "ffmpeg.exe").write_bytes(b"decoy")
        got = search_ffmpeg([r])
        assert got.endswith(os.path.join("Launch", "bin", "ffmpeg.exe")), got  # not the one inside a Tables folder
        assert search_ffmpeg([r / "VPinballX"]) == "" and search_ffmpeg([Path(td) / "nowhere"]) == ""
        deep = r / "a" / "b" / "c" / "d" / "e" / "f" / "g"
        deep.mkdir(parents=True)
        (deep / "ffmpeg.exe").write_bytes(b"x")
        assert search_ffmpeg([r / "a"], max_depth=5) == "" and search_ffmpeg([r / "a"], max_depth=7)

    # per-side adjustments: parse, move each edge, keep on the screen; the global sides and a table's nudge add up
    assert parse_sides("") == [0, 0, 0, 0] and parse_sides("5") == [5, 5, 5, 5] and parse_sides("1, -2,3;4") == [1, -2, 3, 4]
    try:
        parse_sides("1,2")
        raise AssertionError("two numbers were accepted")
    except ValueError:
        pass
    assert adjust([100, 100, 200, 50], [10, 20, 30, 40], (1280, 720)) == [60, 90, 260, 90]
    assert adjust([5, 5, 100, 100], [10, 0, 0, 10], (1280, 720)) == [0, 0, 105, 105]
    ns = argparse.Namespace(adjust=[1, 2, 3, 4], grow=10, screen=(1280, 720))
    assert global_sides(ns) == [11, 12, 13, 14]
    assert new_rect({"base": [100, 100, 200, 50], "adj": [-11, -12, -13, -14]}, ns) == [100, 100, 200, 50]
    assert new_rect({"base": None}, ns) is None
    assert new_rect({"base": [100, 100, 200, 50], "use": "vpx", "vpx_now": [1, 2, 3, 4]}, ns) == [1, 2, 3, 4]  # as it is: no global edges
    assert new_rect({"base": [100, 100, 200, 50], "use": "popper", "popper": [5, 6, 7, 8], "adj": [1, 0, 0, 0]}, ns) == [5, 5, 7, 9]
    assert new_rect({"base": [100, 100, 200, 50], "use": "popper", "popper": None, "adj": [0, 0, 0, 0]}, argparse.Namespace(adjust=[0, 0, 0, 0], grow=0, screen=(1280, 720))) == [100, 100, 200, 50]
    rw = {"base": [100, 100, 200, 50], "use": "vpx", "vpx_now": [1, 2, 3, 4], "adj": [0, 0, 0, 0], "do": True, "note": ""}
    settle(rw, ns)
    assert rw["new"] == [1, 2, 3, 4] and not rw["do"] and "VPX" in rw["note"], rw
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "adj.json"
        save_table_adjust({"A": [1, 0, 0, 0], "B": [0, 0, 0, 0]}, f)
        assert load_table_adjust(f) == {"A": [1, 0, 0, 0]}  # all-zero nudges are not kept
        assert load_table_adjust(Path(td) / "none.json") == {}
        # the base picture (no red) and the full one (red drawn on the base)
        pv = Path(td) / "prev"
        pv.mkdir()
        preview(pv / "T.png", bytes([60]) * (fm.SAMPLE_W * fm.SAMPLE_H), {"x": 0, "y": 0, "w": 320, "h": 180, "image": [320, 180]}, [0, 0, 640, 360], (1280, 720),
                popper=[640, 360, 640, 360])
        assert box_on_screen({"x": 10, "y": 20, "w": 30, "h": 40, "image": [320, 180]}, (1280, 720)) == [40, 80, 120, 160]
        bw, bh, bpx = read_png(pv / BASE_DIR / "T.png")
        assert (bw, bh) == (640, 360) and bpx[0:3] == bytes((60, 60, 60))
        assert read_png(pv / "T.png")[2][0:3] == bytes(RED)
        assert read_png(pv / BASE_DIR / "T.png")[2][(100 * 640 + 320) * 3:(100 * 640 + 320) * 3 + 3] == bytes((60, 60, 60))  # the plain picture has no boxes
        sw_, sh_, spx = read_png(pv / SAMPLE_DIR / "T.png")
        assert (sw_, sh_) == (fm.SAMPLE_W, fm.SAMPLE_H) and spx[0:3] == bytes((60, 60, 60))  # the grey sample, exactly
        assert BLUE in [tuple(read_png(pv / "T.png")[2][(y * 640 + 320) * 3:(y * 640 + 320) * 3 + 3]) for y in range(178, 184)]
        render_full(pv, "T.png", [640, 0, 640, 360], (1280, 720))
        fpx = read_png(pv / "T.png")[2]
        assert fpx[0:3] == bytes((60, 60, 60)) and fpx[(10 * 640 + 320) * 3:(10 * 640 + 320) * 3 + 3] == bytes(RED)
        assert render_full(pv, "missing.png", None, (1280, 720)) is None

    # the current settings: a DmdDevice.ini section by ROM, the global one, the screen's origin from VPinballX.ini
    with tempfile.TemporaryDirectory() as td:
        t = Path(td) / "vPinball"
        tbl = t / "VPinballX" / "Tables"
        cc = tbl / "Cactus Canyon (Bally 1998)"
        (cc / "pinmame" / "roms").mkdir(parents=True)
        (cc / "pinmame" / "roms" / "cc_13.zip").write_bytes(b"x")
        other = tbl / "Original"
        other.mkdir()
        dd_path = t / "VisualPinball" / "VPinMAME" / "DmdDevice.ini"
        dd_path.parent.mkdir(parents=True)
        dd_path.write_text("[virtualdmd]\nenabled = true\nleft = 4625\ntop = 333\nwidth = 1008\nheight = 331\n\n[cc_13]\nvirtualdmd left = 4499\nvirtualdmd top = 314\n"
                           "virtualdmd width = 985\nvirtualdmd height = 265\n", encoding="utf-8")
        (tbl.parent / "Settings" / "10.9").mkdir(parents=True)
        (tbl.parent / "Settings" / "10.9" / "VPinballX.ini").write_text("[ScoreView]\nScoreViewDisplay = HETECH [4480, 0]\n", encoding="utf-8")
        assert find_dmddevice("", tbl) == dd_path
        dd = read_dmddevice(dd_path)
        org = dmd_origin("", tbl)
        assert org == (4480, 0) and dmd_origin("10,20", tbl) == (10, 20)
        assert table_roms(cc) == ["cc_13"]
        assert popper_rect(cc, dd, org) == ([19, 314, 985, 265], "[cc_13]"), popper_rect(cc, dd, org)
        assert popper_rect(other, dd, org) == ([145, 333, 1008, 331], "[virtualdmd]")
        assert popper_rect(cc, dd, None) == (None, "")

    # launching: the command Popper's script would run, and the refusals
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "VPinballX"
        tbl = root / "Tables"
        (tbl / "Cirqus Voltaire (Bally 1997)").mkdir(parents=True)
        (tbl / "Cirqus Voltaire (Bally 1997)" / "Cirqus Voltaire (Bally 1997).vpx").write_bytes(b"x")
        (tbl / "Cactus Canyon (Bally 1998)").mkdir()
        (tbl / "Cactus Canyon (Bally 1998)" / "other name.vpx").write_bytes(b"x")
        assert isinstance(vpx_command(tbl, tbl / "Cirqus Voltaire (Bally 1997)"), str)  # no exe yet
        (root / EXE_NAME).write_bytes(b"x")
        cmd, cwd = vpx_command(tbl, tbl / "Cirqus Voltaire (Bally 1997)")  # type: ignore[misc]
        assert cmd[0].endswith(EXE_NAME) and "-PrefPath" not in cmd and cmd[-2] == "-play" and cmd[-1].endswith("Cirqus Voltaire (Bally 1997).vpx") and cwd == root, cmd
        (root / "Settings" / "10.9").mkdir(parents=True)
        cmd, _cwd = vpx_command(tbl, tbl / "Cactus Canyon (Bally 1998)")  # type: ignore[misc]
        assert cmd[1] == "-PrefPath" and cmd[2].endswith(os.path.join("Settings", "10.9")) and cmd[-1].endswith("other name.vpx"), cmd
        started: list[Any] = []
        assert launch(tbl, ["Cirqus"], popen=lambda c, cwd=None: started.append((c, cwd))) == 0 and len(started) == 1
        assert launch(tbl, ["Bally"], popen=lambda c, cwd=None: started.append((c, cwd))) == 2 and len(started) == 1  # two match: nothing starts
        assert launch(tbl, ["Nothing"], popen=lambda c, cwd=None: started.append((c, cwd))) == 2

    # a whole run on made-up tables, with ffmpeg replaced by a fake that returns a picture with a framed dark box
    W, H = fm.SAMPLE_W, fm.SAMPLE_H
    g = bytearray([200]) * (W * H)
    for (x, y, bw, bh, v) in ((20, 95, 280, 80, 120), (24, 99, 272, 72, 0)):
        for yy in range(y, y + bh):
            for xx in range(x, x + bw):
                g[yy * W + xx] = v
    pic = bytes(g)
    real_grab = fm.grab_gray
    fm.grab_gray = lambda ffmpeg, media, **k: pic if "Framed" in media else bytes([200]) * (W * H)  # type: ignore[assignment]
    try:
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            f1 = t / "Framed"
            (f1 / "medias").mkdir(parents=True)
            (f1 / "medias" / "(ScoreView) Framed.mp4").write_bytes(b"x")
            (f1 / "Framed.ini").write_bytes(b"[Plugin.MediaLoop]\r\nScoreView.DMD = 19,314,985,265\r\n")
            (f1 / "pupvideos" / "rom").mkdir(parents=True)
            src = t / "old.pup"
            src.write_bytes(pup)
            os.link(src, f1 / "pupvideos" / "rom" / "displays.pup")
            f2 = t / "Plain"
            (f2 / "medias").mkdir(parents=True)
            (f2 / "medias" / "(ScoreView) Plain.png").write_bytes(b"x")
            f3 = t / "NoMedia"
            f3.mkdir()
            a = argparse.Namespace(only=[], screen=(1280, 720), aspect=None, fill=False, grow=0, min_sides=3, force=False, cache_path=t / "cache.json",
                                   table_settings={})
            rows = {r["table"]: r for r in plan(t, a, "ffmpeg", t / "prev")}
            r1 = rows["Framed"]
            assert r1["do"] and r1["box"]["sides"] == 4 and r1["new"] == [96, 396, 1088, 288], r1
            assert not rows["Plain"]["do"] and "no clear box" in rows["Plain"]["note"], rows["Plain"]
            assert not rows["NoMedia"]["do"] and "no (ScoreView) media" in rows["NoMedia"]["note"]
            assert (t / "prev" / "Framed.png").read_bytes().startswith(b"\x89PNG")
            assert r1["vpx_now"] == [1, 2, 3, 4] and r1["vpx_from"] == "displays.pup", r1  # the PuP pack's position is the one VPX uses
            before = src.read_bytes()
            res = apply(list(rows.values()), "T1")
            assert len(res) == 2 and src.read_bytes() == before, res  # the hardlink partner is untouched
            assert b"ScoreView.DMD = %d,%d,%d,%d" % tuple(r1["new"]) in (f1 / "Framed.ini").read_bytes()
            assert f"{r1['new'][0]}".encode() in (f1 / "pupvideos" / "rom" / "displays.pup").read_bytes()
            rows2 = {r["table"]: r for r in plan(t, a, "ffmpeg", None)}
            assert not rows2["Framed"]["do"] and rows2["Framed"]["note"].startswith("fixed earlier"), rows2["Framed"]
            # "Scan New": an unchanged media is not measured again; a changed one, or another way of measuring, is
            calls = []
            fm.grab_gray = lambda ffmpeg, media, **k: (calls.append(media), pic if "Framed" in media else bytes([200]) * (W * H))[1]  # type: ignore[assignment]
            rows3 = {r["table"]: r for r in plan(t, a, "ffmpeg", t / "prev", use_cache=True)}
            assert not calls and rows3["Framed"].get("cached") and rows3["Framed"]["new"] == r1["new"], (calls, rows3["Framed"])
            mfile = f1 / "medias" / "(ScoreView) Framed.mp4"
            mfile.write_bytes(b"xy")  # replaced
            plan(t, a, "ffmpeg", t / "prev", use_cache=True)
            assert [c for c in calls if "Framed" in c], calls
            calls.clear()
            plan(t, a, "ffmpeg", t / "prev", use_cache=False)  # "Scan All" measures everything
            assert len(calls) == 2, calls
            # a Fixed table whose media did not change since it was applied: not measured by Scan New, even without the cache
            (t / "cache.json").unlink()
            apply([dict(rr, do=True) for rr in plan(t, a, "ffmpeg", t / "prev") if rr["table"] == "Framed"], "T2")
            (t / "cache.json").unlink()
            calls.clear()
            r4 = {rr["table"]: rr for rr in plan(t, a, "ffmpeg", t / "prev", use_cache=True)}
            assert not [c for c in calls if "Framed" in c] and r4["Framed"].get("skipped") and r4["Framed"]["applied_match"], (calls, r4["Framed"])
            assert json.loads((f1 / BACKUP_DIR / LOG).read_text())[-1]["media"] == media_signature(mfile)
            mfile.write_bytes(b"xyz")  # the video changed after it was applied: measured again
            calls.clear()
            plan(t, a, "ffmpeg", t / "prev", use_cache=True)
            assert [c for c in calls if "Framed" in c], calls
            # an Apply recorded by an older version (no media): taken as unchanged once, and the media is written into it
            lg = json.loads((f1 / BACKUP_DIR / LOG).read_text())
            for e in lg:
                e.pop("media", None)
            (f1 / BACKUP_DIR / LOG).write_text(json.dumps(lg))
            (t / "cache.json").unlink()
            calls.clear()
            r5 = {rr["table"]: rr for rr in plan(t, a, "ffmpeg", t / "prev", use_cache=True)}
            vpx_ok = r5["Framed"].get("skipped")
            assert vpx_ok and not [c for c in calls if "Framed" in c], (calls, r5["Framed"])
            assert all("media" in e for e in json.loads((f1 / BACKUP_DIR / LOG).read_text()) if e.get("at") == lg[-1]["at"])
            assert len(undo(t, [])) >= 2 and b"19,314,985,265" in (f1 / "Framed.ini").read_bytes() and (f1 / "pupvideos" / "rom" / "displays.pup").read_bytes() == pup

        # the PuP pack's FullDMD media (screens.pup) is the default when a pack draws the ScoreView; the table can choose
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            f = t / "TRON_NEON-3.0"
            (f / "medias").mkdir(parents=True)
            (f / "medias" / "(ScoreView) TRON_NEON-3.0.mp4").write_bytes(b"x")
            pk = f / "pupvideos" / "TRON-NEON"
            (pk / "PuPAlphas").mkdir(parents=True)
            (pk / "PuPAlphas" / "TRON_FullDMD.png").write_bytes(b"x")
            (pk / "Attract").mkdir()
            (pk / "screens.pup").write_text(
                "ScreenNum,ScreenDes,PlayList,PlayFile,Loopit,Active,Priority,CustomPos\n"
                "1,DMD,,,0,Off,0,\n"
                "2,BackGlass,Attract,,1,Show,0,\n"
                "5,FullDMD,PuPAlphas,TRON_FullDMD.png,1,ForcePopBack,0,\n"
                '3,Topper - FullDMD center,Attract,,1,Off,0,"5,5.1,32.7,90.9,36.8"\n', encoding="utf-8")
            m, info = choose_media(f, _table_entry(None))
            assert m is not None and m.name == "TRON_FullDMD.png" and info["source"] == "pup" and info["sources"] == ["pup", "medias"], info
            assert info["label"] == "PuP pack: TRON-NEON\\PuPAlphas\\TRON_FullDMD.png", info
            m, info = choose_media(f, _table_entry({"source": "medias"}))
            assert m is not None and m.name == "(ScoreView) TRON_NEON-3.0.mp4" and info["source"] == "medias" and info["auto"] == "pup", info
            # a playlist with no file named: every file of the folder, the first by default, another one when chosen
            (pk / "screens.pup").write_text("ScreenNum,ScreenDes,PlayList,PlayFile,Loopit,Active,Priority,CustomPos\n"
                                            "5,FullDMD,PuPAlphas,,1,ForceBack,0,\n", encoding="utf-8")
            (pk / "PuPAlphas" / "B.mp4").write_bytes(b"x")
            (pk / "PuPAlphas" / "notes.txt").write_bytes(b"x")
            m, info = choose_media(f, _table_entry(None))
            assert m is not None and m.name == "B.mp4" and len(info["files"]) == 2, info
            m, info = choose_media(f, _table_entry({"source": "pup", "file": "TRON-NEON\\PuPAlphas\\TRON_FullDMD.png"}))
            assert m is not None and m.name == "TRON_FullDMD.png", info
            # a pack whose FullDMD and DMD screens are off: the medias one, as before
            (pk / "screens.pup").write_text("ScreenNum,ScreenDes,PlayList,PlayFile,Loopit,Active,Priority,CustomPos\n"
                                            "5,FullDMD,PuPAlphas,,1,Off,0,\n1,DMD,PuPAlphas,,1,,0,\n", encoding="utf-8")
            m, info = choose_media(f, _table_entry({"source": "pup"}))
            assert m is not None and m.name.startswith("(ScoreView)") and info["sources"] == ["medias"], info
            assert _table_entry({"source": "bad", "file": "x"})["source"] == "" and _table_entry({"source": "medias", "file": "x"})["file"] == ""

        # "Show Scanned": nothing is measured; only the tables measured before are shown
        calls.clear()
        fm.grab_gray = lambda ffmpeg, media, **k: (calls.append(media), pic)[1]  # type: ignore[assignment]
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            for nm in ("Measured", "NotYet"):
                (t / nm / "medias").mkdir(parents=True)
                (t / nm / "medias" / f"(ScoreView) {nm}.mp4").write_bytes(b"x")
            (t / "NoMedia").mkdir()
            a = argparse.Namespace(only=[], screen=(1280, 720), aspect=None, fill=False, grow=0, min_sides=3, force=False, cache_path=t / "cache.json",
                                   table_settings={})
            pv = Path(td + "-prev")
            plan(t, a, "ffmpeg", pv, names=["Measured"])
            calls.clear()
            shown = {r["table"]: r for r in plan(t, a, "", pv, cache_only=True)}
            shutil.rmtree(pv, ignore_errors=True)
            assert not calls and set(shown) == {"Measured", "NoMedia"} and shown["Measured"]["new"] and a.unscanned == 1, (calls, shown, a.unscanned)
    finally:
        fm.grab_gray = real_grab  # type: ignore[assignment]
    print("vpx_dmd_fitter self-test passed")


if __name__ == "__main__":
    _no_window_setup()
    sys.exit(main())
