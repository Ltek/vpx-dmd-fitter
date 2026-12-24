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


# --------------------------------------------------------------------------- the picture

def write_png(path: Path, w: int, h: int, rgb: bytes) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def preview(path: Path, gray: bytes, box: dict[str, Any] | None, rect: list[int] | None, screen: tuple[int, int]) -> None:
    """The grey sample with the dark box (green) and the proposed DMD (red) drawn on it."""

    w, h = fm.SAMPLE_W, fm.SAMPLE_H
    px = bytearray()
    for v in gray:
        px += bytes((v, v, v))

    def frame(x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int]) -> None:
        for x in range(max(x0, 0), min(x1, w)):
            for y in (y0, y1 - 1):
                if 0 <= y < h:
                    px[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes(col)
        for y in range(max(y0, 0), min(y1, h)):
            for x in (x0, x1 - 1):
                if 0 <= x < w:
                    px[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes(col)

    if box:
        frame(box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"], (0, 200, 0) if box.get("method", "dark") == "dark" else (255, 140, 0))
    if rect:
        k = w / screen[0]
        frame(int(rect[0] * k), int(rect[1] * k), int((rect[0] + rect[2]) * k), int((rect[1] + rect[3]) * k), (230, 0, 0))
    write_png(path, w, h, bytes(px))


# --------------------------------------------------------------------------- plan

def plan(tables: Path, a: argparse.Namespace, ffmpeg: str, prev_dir: Path | None, progress: Any = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    folders = [p for p in sorted(tables.iterdir()) if p.is_dir() and (not a.only or any(o.casefold() in p.name.casefold() for o in a.only))]
    for n, folder in enumerate(folders, 1):
        if progress is not None:
            progress(n, len(folders), folder.name)
        media = scoreview_media(folder)
        row: dict[str, Any] = {"table": folder.name, "folder": str(folder), "media": media.name if media else "", "box": None, "new": None,
                               "do": False, "note": "", "now_ini": "", "now_pup": ""}
        ini = read_ini_dmd(folder)
        pups = pup_displays(folder)
        row["now_ini"] = ini[1] if ini else ""
        row["now_pup"] = ",".join(str(n) for n in pups[0][1]) if pups else ""
        if media is None:
            row["note"] = "no (ScoreView) media: left alone"
        else:
            gray = fm.grab_gray(ffmpeg, str(media)) if ffmpeg else None
            if gray is None:
                row["note"] = "ffmpeg could not read the media: left alone" if ffmpeg else "ffmpeg not found: left alone"
            else:
                box = fm.measure(gray)
                row["box"] = box
                if box is None:
                    row["note"] = "no clear box in the media: place the DMD by hand"
                else:
                    new = fm.grow(fm.fit_dmd(box, a.screen, a.aspect), a.grow, a.screen)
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
                if prev_dir is not None:
                    prev_dir.mkdir(parents=True, exist_ok=True)
                    preview(prev_dir / (re.sub(r"[^\w.\- ]", "_", folder.name) + ".png"), gray, box, row["new"], a.screen)
        rows.append(row)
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
            log.append({"file": str(p), "backup": str(dest), "where": where, "after": r["new"], "at": stamp})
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
    ap.add_argument("--min-sides", type=int, default=3, help="apply only boxes closed by a frame on at least this many sides (default 3)")
    ap.add_argument("--force", action="store_true", help="apply boxes with fewer closed sides too")
    ap.add_argument("--only", action="append", default=[], help="only tables whose folder name contains this (repeatable)")
    ap.add_argument("--ffmpeg", default="", help="path to ffmpeg (default: it is searched for: tools folder, PATH, the vPin's folders)")
    ap.add_argument("--launch", action="store_true", help="start the one table named by --only in VPX 10.9 (after --apply, to look at the result)")
    ap.add_argument("--list", action="store_true", help="list the table folders (those matching --only)")
    ap.add_argument("--vpx-root", default="", help="the VPX 10.9 folder (default: the folder above --tables)")
    ap.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    ap.add_argument("--undo", action="store_true", help="put back what this tool changed")
    ap.add_argument("--check-update", action="store_true", help="look on GitHub for a newer version")
    ap.add_argument("--update", action="store_true", help="download the newer version; run_fitter.bat installs it next start")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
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
    prev = HERE / "dmd-fitter-preview"

    def progress(n: int, total: int, name: str) -> None:
        print(f"[{n}/{total}] {name[:70]}", flush=True)

    rows = plan(tables, a, ffmpeg, prev, progress)
    print(flush=True)
    todo = [r for r in rows if r["do"]]
    for r in rows:
        cur = r["now_pup"] or r["now_ini"] or "-"
        new = ",".join(str(n) for n in r["new"]) if r["new"] else "-"
        print(f"{r['table'][:44]:44} now {cur:20} {'->' if r['do'] else '  '} {new:20} {r['note']}")
    print(f"\n{len(todo)} table(s) would change, {len(rows) - len(todo)} left alone.")
    rep = HERE / "dmd-fitter-report.csv"
    with rep.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["table", "media", "now (ini)", "now (displays.pup)", "method", "box sides", "new", "action", "note"])
        for r in rows:
            w.writerow([r["table"], r["media"], r["now_ini"], r["now_pup"], (r["box"] or {}).get("method", ""), r["box"]["sides"] if r["box"] else "",
                        ",".join(map(str, r["new"])) if r["new"] else "", "apply" if r["do"] else "leave", r["note"]])
    print(f"Report: {rep}\nPreview pictures (green: the dark box, orange: a frame, red: the DMD): {prev}")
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
            a = argparse.Namespace(only=[], screen=(1280, 720), aspect=None, fill=False, grow=0, min_sides=3, force=False)
            rows = {r["table"]: r for r in plan(t, a, "ffmpeg", t / "prev")}
            r1 = rows["Framed"]
            assert r1["do"] and r1["box"]["sides"] == 4 and r1["new"] == [96, 396, 1088, 288], r1
            assert not rows["Plain"]["do"] and "no clear box" in rows["Plain"]["note"], rows["Plain"]
            assert not rows["NoMedia"]["do"] and "no (ScoreView) media" in rows["NoMedia"]["note"]
            assert (t / "prev" / "Framed.png").read_bytes().startswith(b"\x89PNG")
            before = src.read_bytes()
            res = apply(list(rows.values()), "T1")
            assert len(res) == 2 and src.read_bytes() == before, res  # the hardlink partner is untouched
            assert b"ScoreView.DMD = %d,%d,%d,%d" % tuple(r1["new"]) in (f1 / "Framed.ini").read_bytes()
            assert f"{r1['new'][0]}".encode() in (f1 / "pupvideos" / "rom" / "displays.pup").read_bytes()
            rows2 = {r["table"]: r for r in plan(t, a, "ffmpeg", None)}
            assert not rows2["Framed"]["do"] and rows2["Framed"]["note"] == "already there", rows2["Framed"]
            assert len(undo(t, [])) == 2 and b"19,314,985,265" in (f1 / "Framed.ini").read_bytes() and (f1 / "pupvideos" / "rom" / "displays.pup").read_bytes() == pup
    finally:
        fm.grab_gray = real_grab  # type: ignore[assignment]
    print("vpx_dmd_fitter self-test passed")


if __name__ == "__main__":
    sys.exit(main())
