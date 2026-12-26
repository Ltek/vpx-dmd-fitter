#!/usr/bin/env python3
"""VPX DMD Fitter: the page in the browser (``run_fitter.bat`` with no options opens it).

A small server on 127.0.0.1 only, the way the VPX Migration Wizard does it: one page; every action is a POST that
carries the page's token; the page pings the server and the server stops by itself a minute after the page is closed
(never while a scan runs).  Scan runs in the background and reports its progress; Apply, Undo and Launch act on the
tables you tick; Update downloads the newest build, and the app restarts on the same port to install it
(``run_fitter.bat`` copies the new files before Python starts).  Standard library only (Python 3.9+).
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import fitter_selfupdate as upd
import vpx_dmd_fitter as core
from fitter_version import VERSION

LOGO_PNG_B64 = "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"  # LTek's logo, 80 x 80 (the same as the VPX Migration Wizard's)
OVS_HTML = '<div class="ov box"></div><div class="ov blue popper"></div><div class="ov purple vpx"></div>'
APP_SETTINGS = "dmd-fitter-settings.json"  # next to the app: settings kept between runs (the folder ZIPs are saved to)


def load_app_settings() -> dict[str, Any]:
    try:
        d = json.loads((core.HERE / APP_SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def save_app_settings(d: dict[str, Any]) -> None:
    try:
        (core.HERE / APP_SETTINGS).write_text(json.dumps(d, indent=1), encoding="utf-8")
    except OSError:
        pass


IDLE_STOP = 180  # seconds (browsers slow the timers of a background tab to about one a minute) without a ping from the page (and nothing running) before the server stops


class State:
    def __init__(self, a: argparse.Namespace) -> None:
        self.a = a
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.rows: list[dict[str, Any]] = []
        self.job: dict[str, Any] = {"running": False, "n": 0, "total": 0, "table": "", "error": "", "done_at": "", "shown_only": False, "unscanned": 0}
        self.last_ping = time.time()
        self.stop = threading.Event()
        self.restart = False
        self.update: dict[str, Any] | None = None
        a.table_settings = core.load_table_settings()
        self.app = load_app_settings()
        if not getattr(a, "adjust", None):
            a.adjust = [0, 0, 0, 0]

    # the settings the page shows and edits (filled in automatically)
    def settings(self) -> dict[str, Any]:
        a = self.a
        _SCREEN[0] = tuple(a.screen)
        tables = Path(a.tables)
        ddp = core.find_dmddevice(a.dmddevice, tables)
        org = core.dmd_origin(a.dmd_origin, tables)
        ff = core.find_ffmpeg(a.ffmpeg, tables) if tables.is_dir() else core.find_ffmpeg(a.ffmpeg)
        return {
            "tables": str(tables), "tables_ok": tables.is_dir(),
            "dmddevice": str(ddp) if ddp else a.dmddevice, "dmddevice_ok": bool(ddp),
            "origin": f"{org[0]},{org[1]}" if org else a.dmd_origin, "origin_ok": bool(org),
            "ffmpeg": ff or a.ffmpeg, "ffmpeg_ok": bool(ff),
            "screen": f"{a.screen[0]}x{a.screen[1]}", "aspect": a.aspect or "", "adjust": core.global_sides(a), "force": bool(a.force),
            "vpx_root": a.vpx_root,
            "save_dir": self.app.get("save_dir", ""), "save_dir_ok": bool(self.app.get("save_dir")) and Path(self.app.get("save_dir", "")).is_dir(),
        }


_SCREEN: list[tuple[int, int]] = [(1280, 720)]


def st_screen() -> tuple[int, int]:
    return _SCREEN[0]


def _row_out(r: dict[str, Any]) -> dict[str, Any]:
    f = lambda x: ",".join(str(n) for n in x) if x else ""  # noqa: E731
    return {"table": r["table"], "media": r["media"], "popper": f(r.get("popper")), "popper_from": r.get("popper_from", ""),
            "vpx": f(r.get("vpx_now")), "vpx_from": r.get("vpx_from", ""), "new": f(r.get("new")), "method": (r.get("box") or {}).get("method", ""),
            "sides": (r.get("box") or {}).get("sides", ""), "do": bool(r.get("do")), "note": r.get("note", ""), "preview": r.get("preview", ""),
            "cached": bool(r.get("cached")), "applied_at": core.fmt_stamp(r.get("applied_at", "")), "applied_match": bool(r.get("applied_match")),
            "edited": bool(any(r.get("adj") or []) or r.get("manual") or r.get("use") or (r.get("pick") or "auto") != "auto" or r.get("source_pick")),
            "source": r.get("source", ""), "source_auto": r.get("source_auto", ""), "source_pick": r.get("source_pick", ""),
            "sources": r.get("sources") or [], "files": r.get("files") or [], "file": r.get("file", ""),
            "can": bool(r.get("new")), "base": r.get("base") or [], "adj": r.get("adj") or [0, 0, 0, 0],
            "manual": r.get("manual") or [], "pick": r.get("pick", "auto"), "use": r.get("use") or "",
            "popper_r": r.get("popper") or [], "vpx_r": r.get("vpx_now") or [], "box_r": core.box_on_screen(r.get("box"), st_screen()) or []}


def _apply_settings(st: State, body: dict[str, Any]) -> None:
    a = st.a
    if "tables" in body:
        a.tables = str(body["tables"]).strip() or a.tables
    if "dmddevice" in body:
        a.dmddevice = str(body["dmddevice"]).strip()
    if "origin" in body:
        a.dmd_origin = str(body["origin"]).strip()
    if "ffmpeg" in body:
        a.ffmpeg = str(body["ffmpeg"]).strip()
    if "vpx_root" in body:
        a.vpx_root = str(body["vpx_root"]).strip()
    if "screen" in body and str(body["screen"]).strip():
        a.screen = core.parse_size(str(body["screen"]))
    if "aspect" in body:
        v = str(body["aspect"]).strip()
        a.aspect = float(v) if v else None
    if "adjust" in body:
        v = body["adjust"]
        a.adjust = [int(x or 0) for x in v][:4] if isinstance(v, list) and len(v) == 4 else core.parse_sides(str(v))
        a.grow = 0
        with st.lock:
            for r in st.rows:
                if r.get("base"):
                    r["new"] = core.new_rect(r, a)
    if "force" in body:
        a.force = bool(body["force"])
    if "save_dir" in body:
        st.app["save_dir"] = str(body["save_dir"] or "").strip()
        save_app_settings(st.app)


def _scan(st: State, only: list[str], new: bool = False, cached_only: bool = False) -> None:
    a = st.a
    try:
        tables = Path(a.tables)
        ff = core.find_ffmpeg(a.ffmpeg, tables)
        if not ff and not cached_only:
            raise OSError("ffmpeg was not found: put ffmpeg.exe in the app's tools folder, or enter its path.")
        dd = core.read_dmddevice(core.find_dmddevice(a.dmddevice, tables))
        org = core.dmd_origin(a.dmd_origin, tables)
        a.only = only

        def progress(n: int, total: int, name: str) -> None:
            with st.lock:
                st.job.update(n=n, total=total, table=name)

        prev = core.HERE / "dmd-fitter-preview"
        rows = core.plan(tables, a, ff, prev, progress, dd, org, use_cache=new, cache_only=cached_only)
        for r in rows:
            r["rendered"] = list(r["new"]) if r.get("new") else None
        with st.lock:
            if only:  # a partial scan replaces only its own tables
                names = {r["table"] for r in rows}
                st.rows = [r for r in st.rows if r["table"] not in names] + rows
                st.rows.sort(key=lambda r: r["table"].casefold())
            else:
                st.rows = rows
            st.job.update(error="", done_at=datetime.now().strftime("%H:%M:%S"), shown_only=cached_only,
                          unscanned=int(getattr(a, "unscanned", 0) or 0) if cached_only else 0)
            all_rows = list(st.rows)
        core.write_report(all_rows, prev / core.REPORT, a)
    except Exception as exc:  # noqa: BLE001 - shown on the page
        with st.lock:
            st.job["error"] = str(exc)
    finally:
        with st.lock:
            st.job["running"] = False


def export_zip(st: State, names: list[str] | None = None) -> tuple[str, bytes]:
    """The preview folder as a ZIP for a review: every picture with its red DMD as it is now, and the report.
    ``names``: only those tables, with what it takes to look into them (the grey samples the box is measured on, the
    plain and the marked picture, their report rows and their own settings): small enough to send."""

    import io
    import zipfile

    prev = core.HERE / "dmd-fitter-preview"
    with st.lock:
        rows = [dict(r) for r in st.rows]
    if names is not None:
        want = set(names)
        rows = [r for r in rows if r["table"] in want]
        for r in rows:
            if r.get("preview"):
                core.render_full(prev, r["preview"], r.get("new"), st.a.screen, r.get("popper"), r.get("vpx_now"), r.get("box"))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            rp = prev / "troubleshoot-report.csv"
            core.write_report(rows, rp, st.a)
            z.write(rp, "dmd-fitter-troubleshoot/" + core.REPORT)
            rp.unlink()
            settings = {r["table"]: core._table_entry(st.a.table_settings.get(r["table"])) for r in rows}
            z.writestr("dmd-fitter-troubleshoot/table-settings.json", json.dumps(settings, indent=1))
            z.writestr("dmd-fitter-troubleshoot/app.txt", f"VPX DMD Fitter {VERSION}\nscreen {st.a.screen[0]}x{st.a.screen[1]}\n"
                       f"adjust all {core.global_sides(st.a)}\naspect {st.a.aspect or 'whole box'}\nmeasuring {core.fm.ALGO_VERSION}\n")
            for r in rows:
                n = r.get("preview")
                if not n:
                    continue
                for sub, fname in (("", n), (core.BASE_DIR, n), (core.SAMPLE_DIR, n), (core.SAMPLE_DIR, n.replace(".png", ".max.png"))):
                    f = (prev / sub / fname) if sub else (prev / fname)
                    if f.is_file():
                        z.write(f, "dmd-fitter-troubleshoot/" + (sub + "/" if sub else "") + fname)
        tag = rows[0]["table"][:30] if len(rows) == 1 else f"{len(rows)}-tables"
        return f"dmd-fitter-troubleshoot-{core.preview_name(tag)[:-4]}-{datetime.now().strftime('%Y%m%d-%H%M')}.zip", buf.getvalue()
    for r in rows:
        if r.get("preview"):
            core.render_full(prev, r["preview"], r.get("new"), st.a.screen, r.get("popper"), r.get("vpx_now"), r.get("box"))
    with st.lock:
        for r in st.rows:
            r["rendered"] = list(r["new"]) if r.get("new") else None
    core.write_report(rows, prev / core.REPORT, st.a)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(prev.iterdir()) if prev.is_dir() else []:
            if f.is_file():
                z.write(f, f"dmd-fitter-preview/{f.name}")
        sd = prev / core.SAMPLE_DIR  # the grey pictures each table is measured on: what a review needs to check the detection
        for f in sorted(sd.iterdir()) if sd.is_dir() else []:
            if f.is_file():
                z.write(f, f"dmd-fitter-preview/{core.SAMPLE_DIR}/{f.name}")
    return f"dmd-fitter-results-{datetime.now().strftime('%Y%m%d-%H%M')}.zip", buf.getvalue()


def handle(st: State, path: str, body: dict[str, Any]) -> dict[str, Any]:
    """Every POST action; returns the JSON answer.  Raises ValueError for a message the page shows."""

    a = st.a
    if path == "/api/ping":
        st.last_ping = time.time()
        return {"ok": True}
    if path == "/api/state":
        with st.lock:
            return {"version": VERSION, "settings": st.settings(), "job": dict(st.job), "rows": [_row_out(r) for r in st.rows]}
    if path == "/api/settings":
        _apply_settings(st, body)
        return {"settings": st.settings()}
    if path == "/api/scan":
        _apply_settings(st, body.get("settings") or {})
        with st.lock:
            if st.job["running"]:
                raise ValueError("A scan is already running.")
            st.job.update(running=True, n=0, total=0, table="", error="")
        only = [str(x) for x in (body.get("only") or []) if str(x).strip()]
        threading.Thread(target=_scan, args=(st, only, bool(body.get("new")), bool(body.get("cached_only"))), daemon=True).start()
        return {"ok": True}
    if path == "/api/export-save":
        # the ZIP written into the folder chosen under Folders and options (a browser always uses its own Downloads)
        sd = str(st.app.get("save_dir") or "").strip()
        folder = Path(sd)
        if not sd or not folder.is_dir():
            raise ValueError("Set the folder to save ZIPs to (under Folders and options) first, or leave it empty to download them.")
        names = body.get("tables")
        name, data = export_zip(st, [str(x) for x in names] if isinstance(names, list) else None)
        out = folder / name
        out.write_bytes(data)
        return {"path": str(out), "size": len(data)}
    if path in ("/api/nudge", "/api/table"):
        # one table's own settings: "adj" (each edge), "manual" (a box placed by hand, or null to go back to the
        # detected one), "method" (how to detect it: re-detects that table)
        name = str(body.get("table") or "")
        with st.lock:
            row = next((r for r in st.rows if r["table"] == name), None)
        if row is None:
            raise ValueError("Scan that table first.")
        ent = core._table_entry(a.table_settings.get(name))
        if "adj" in body:
            v = body["adj"]
            ent["adj"] = [int(x or 0) for x in v][:4] if isinstance(v, list) and len(v) == 4 else [0, 0, 0, 0]
        if "manual" in body:
            m = body["manual"]
            ent["manual"] = [max(0, int(x)) for x in m][:4] if isinstance(m, list) and len(m) == 4 and int(m[2]) > 0 and int(m[3]) > 0 else None
            if ent["manual"]:
                ent["use"] = ""  # a box placed by hand replaces "Use current setting"
        if "use" in body:
            ent["use"] = body["use"] if body["use"] in ("vpx", "popper") else ""
            if ent["use"]:
                ent["manual"], ent["adj"] = None, [0, 0, 0, 0]
        redetect = "method" in body and body["method"] in core.fm.METHODS and body["method"] != ent["method"]
        if "source" in body or "file" in body:  # another FullDMD media to measure: detect that table again
            src = body.get("source", ent["source"])
            src = src if src in ("medias", "pup") else ""
            fil = str(body.get("file", ent["file"]) or "") if src == "pup" else ""
            if (src, fil) != (ent["source"], ent["file"]):
                ent["source"], ent["file"], redetect = src, fil, True
        if "method" in body and body["method"] in core.fm.METHODS:
            ent["method"] = body["method"]
        if redetect:
            ent["manual"] = None  # a new detection replaces a box placed by hand
        a.table_settings[name] = ent
        core.save_table_settings(a.table_settings)
        if redetect or body.get("redetect"):
            tables = Path(a.tables)
            ff = core.find_ffmpeg(a.ffmpeg, tables)
            if not ff:
                raise ValueError("ffmpeg was not found.")
            new_rows = core.plan(tables, a, ff, core.HERE / "dmd-fitter-preview", None, core.read_dmddevice(core.find_dmddevice(a.dmddevice, tables)),
                                 core.dmd_origin(a.dmd_origin, tables), names=[name])
            if not new_rows:
                raise ValueError("That table folder is gone.")
            nr = new_rows[0]
            nr["rendered"] = list(nr["new"]) if nr.get("new") else None
            with st.lock:
                st.rows = [nr if r["table"] == name else r for r in st.rows]
            return {"row": _row_out(nr), "redetected": True}
        with st.lock:
            row["adj"], row["manual"], row["pick"], row["use"] = ent["adj"], ent["manual"], ent["method"], ent["use"]
            if not ent["use"] and not ent["manual"] and row.get("note", "").startswith(("keeps VPX", "uses the 10.8", "placed by hand")):
                row["note"] = "back to the detected box"
            row["new"] = core.new_rect(row, a)
            core.settle(row, a)
            return {"row": _row_out(row)}
    if path in ("/api/apply", "/api/undo", "/api/launch"):
        names = [str(x) for x in (body.get("tables") or [])]
        if not names:
            raise ValueError("Tick at least one table first.")
        tables = Path(a.tables)
        if path == "/api/launch" and body.get("apply_first"):
            handle(st, "/api/apply", {"tables": names[:1]})
        if path == "/api/launch":
            folder = tables / names[0]
            if not folder.is_dir() or folder.parent != tables:
                raise ValueError("That table folder is not in the Tables folder.")
            why = core.launch_folder(tables, folder, a.vpx_root)
            if why:
                raise ValueError(why)
            return {"message": f"Started {names[0]} in VPX 10.9 (not through Popper)."}
        if path == "/api/undo":
            done: list[str] = []
            for n in names:
                done += core.undo(tables, [n]) if (tables / n).is_dir() else []
            return {"message": f"Put back {len(done)} file(s)." if done else "Nothing to put back.", "done": done}
        with st.lock:
            pick = [dict(r, do=True) for r in st.rows if r["table"] in set(names) and r.get("new")]
        if not pick:
            raise ValueError("None of the ticked tables has a new position (scan them first).")
        done = core.apply(pick, datetime.now().strftime("%Y%m%d-%H%M%S"))
        with st.lock:
            for r in st.rows:
                if r["table"] in set(names) and r.get("new"):
                    r["vpx_now"], r["do"], r["note"] = list(r["new"]), False, "applied"
                    r["applied_at"], r["applied_match"] = datetime.now().strftime("%Y%m%d-%H%M%S"), True
        return {"message": f"Applied {len(pick)} table(s): {len(done)} file(s) written, each backed up first.", "done": done}
    if path == "/api/update-check":
        st.update = upd.check(VERSION)
        return st.update
    if path == "/api/update":
        info = st.update if st.update and st.update.get("status") == "newer" else upd.check(VERSION)
        if info.get("status") != "newer":
            raise ValueError(info.get("text") or "No newer version.")
        z = upd.download(info, core.HERE / "_update")
        upd.stage(z, core.HERE)
        if os.name != "nt" or not (core.HERE / "run_fitter.bat").is_file():
            return {"restart": False, "message": f"Downloaded {info['latest']}: it installs the next time you start run_fitter.bat."}
        st.restart = str(info["latest"])
        st.stop.set()
        return {"restart": True, "message": f"Installing {info['latest']} and starting again ..."}
    if path == "/api/quit":
        st.stop.set()
        return {"ok": True}
    raise ValueError(f"Unknown action {path}.")


def make_handler(st: State, page: str) -> type[BaseHTTPRequestHandler]:
    prev_dir = core.HERE / "dmd-fitter-preview"

    class H(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:  # quiet
            return

        def _send(self, code: int, data: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            u = urlparse(self.path)
            if u.path == "/":
                self._send(200, page.replace("__TOKEN__", st.token).replace("__LOGO__", LOGO_PNG_B64).replace("__OVS__", OVS_HTML).replace("__VERSION__", VERSION).encode("utf-8"), "text/html; charset=utf-8")
                return
            if u.path == "/api/export.zip":
                from urllib.parse import parse_qs

                if not secrets.compare_digest((parse_qs(u.query).get("t") or [""])[0], st.token):
                    self._send(403, b"bad token", "text/plain")
                    return
                only = parse_qs(u.query).get("tables")
                names = None
                if only:
                    try:
                        names = [str(x) for x in json.loads(only[0])]
                    except ValueError:
                        names = None
                name, data = export_zip(st, names)
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", f'attachment; filename="{name}"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if u.path.startswith("/preview/"):
                name = unquote(u.path[len("/preview/"):])
                sub = prev_dir
                if name.startswith(core.BASE_DIR + "/"):
                    sub, name = prev_dir / core.BASE_DIR, name[len(core.BASE_DIR) + 1:]
                f = sub / name
                if "/" in name or "\\" in name or ".." in name or not name.endswith(".png") or not f.is_file():
                    self._send(404, b"not found", "text/plain")
                    return
                self._send(200, f.read_bytes(), "image/png")
                return
            self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            if not secrets.compare_digest(self.headers.get("X-Token", ""), st.token):
                self._send(403, b'{"error": "bad token"}', "application/json")
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                out = handle(st, urlparse(self.path).path, body if isinstance(body, dict) else {})
                self._send(200, json.dumps(out).encode("utf-8"), "application/json")
            except ValueError as exc:
                self._send(400, json.dumps({"error": str(exc)}).encode("utf-8"), "application/json")
            except Exception as exc:  # noqa: BLE001
                self._send(500, json.dumps({"error": f"{type(exc).__name__}: {exc}"}).encode("utf-8"), "application/json")

    return H


def _restart(port: int, version: str = "") -> None:
    """The VPX Migration Wizard's way: a helper in its own console window waits for this app and the window running
    run_fitter.bat to close, installs the staged update and starts run_fitter.bat again on the same port."""

    # the cmd.exe running run_fitter.bat, when the app has a window; without one (pythonw) that window is already gone
    console = os.getppid() if os.name == "nt" and not core.HIDDEN else 0
    upd.launch_helper(upd.helper_script(core.HERE, os.getpid(), ["--ui", "--no-browser", "--port", str(port)], console, version))


def serve(a: argparse.Namespace) -> int:
    st = State(a)
    httpd = ThreadingHTTPServer(("127.0.0.1", int(getattr(a, "port", 0) or 0)), make_handler(st, PAGE))
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print(f"VPX DMD Fitter {VERSION}: {url}\nClose the browser page to stop it (or press Ctrl+C here).", flush=True)
    if not getattr(a, "no_browser", False):
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        while not st.stop.wait(2):
            with st.lock:
                busy = st.job["running"]
            if not busy and time.time() - st.last_ping > IDLE_STOP:
                print("The page was closed: stopping.", flush=True)
                break
    except KeyboardInterrupt:
        pass
    httpd.shutdown()
    if st.restart:
        _restart(port, str(st.restart))
    return 0


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VPX DMD Fitter</title>
<style>
:root{--c-new:#ff2a2a;--c-popper:#2878ff;--c-vpx:#be3cff;--c-box:#00c800;--c-frame:#ff8c00;color-scheme:dark;--bg:#0f131a;--card:#171d27;--card2:#1c2330;--border:#344158;--fg:#f0f4f8;--muted:#9aa6b8;--accent:#4aa3ff;--ok:#56d364;--warn:#f0c14b;--err:#ff6b6b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 'Segoe UI',system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--card);border-bottom:1px solid var(--border);padding:10px 18px;display:flex;gap:14px;align-items:center;flex-wrap:wrap}
header h1{font-size:18px;margin:0}.brand{display:flex;align-items:center;gap:10px;flex:1}.brand .logo{display:block;width:40px;height:40px}
#ver{font-size:12.5px;color:var(--muted);border:1px solid var(--border);border-radius:10px;padding:0 8px}main{padding:14px 18px;max-width:1400px;margin:0 auto}
.card{background:var(--card2);border:1px solid var(--border);border-left:3px solid var(--accent);border-radius:8px;padding:12px 14px;margin:0 0 14px}
.card h2{font-size:15px;margin:0 0 8px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:8px 16px}
label{display:flex;flex-direction:column;gap:3px;font-size:12.5px;color:var(--muted)}label.ck{flex-direction:row;align-items:center;gap:8px;color:var(--fg);font-size:14px}
input[type=text],input[type=number]{background:#0f131a;color:var(--fg);border:1px solid var(--border);border-radius:6px;padding:6px 8px;font:inherit}
button{background:transparent;color:var(--fg);border:1px solid var(--border);border-radius:6px;padding:6px 14px;font:inherit;cursor:pointer}
button.primary{background:#1f6feb;border-color:#1f6feb}button:disabled{opacity:.45;cursor:default}button:hover:not(:disabled){border-color:var(--accent)}
.ok{color:var(--ok)}.warn{color:var(--warn)}.err{color:var(--err)}.muted{color:var(--muted)}.small{font-size:12.5px}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:8px 0}
.legend span{display:inline-flex;align-items:center;gap:5px;margin-right:14px}.sw{width:14px;height:10px;border:2px solid;display:inline-block}
table{width:100%;border-collapse:collapse}th,td{border-bottom:1px solid var(--border);padding:6px;vertical-align:top;text-align:left}
th{position:sticky;top:52px;background:var(--card);font-size:12.5px;color:var(--muted)}td img{width:320px;height:180px;display:block;border-radius:4px;background:#000}
td.v{font-family:Consolas,monospace;font-size:12.5px;white-space:nowrap}.pill{display:inline-block;border:1px solid var(--border);border-radius:10px;padding:0 8px;font-size:12px}
.chip{display:inline-block;border-radius:10px;padding:1px 9px;font-size:12px;font-weight:600;margin:0 4px 4px 0}
.chip.applied{background:#1a7f37;color:#fff}.chip.changed{background:#9a6700;color:#fff}.chip.edited{background:#1f4f8f;color:#fff}
.pills button{border-radius:14px;padding:2px 12px;font-size:13px}.pills button.on{border-color:var(--accent);background:#14304f}
#banner{margin:0 0 12px}#banner div{padding:8px 12px;border-radius:6px;border:1px solid var(--border);background:var(--card2)}
progress{width:260px}
.sides{display:flex;gap:10px;flex-wrap:wrap;color:var(--fg)}.sides input{width:64px}
.pv{position:relative;width:320px;height:180px}.pv img{position:absolute;inset:0}.pv .ov{position:absolute;box-sizing:border-box;pointer-events:none;border:2px solid}
.pv .red{position:absolute;border:2px solid var(--c-new);box-sizing:border-box;pointer-events:none}.ov.blue{border-color:var(--c-popper)}.ov.purple{border-color:var(--c-vpx)}.ov.green{border-color:var(--c-box)}.ov.orange{border-color:var(--c-frame)}
input[type=color]{width:26px;height:20px;padding:0;border:1px solid var(--border);border-radius:4px;background:none;cursor:pointer;vertical-align:middle}
.pv.big .ov{border-width:2px}.shows{display:flex;gap:14px;flex-wrap:wrap;margin:6px 0 0}.shows label{flex-direction:row;align-items:center;gap:5px;color:var(--fg);font-size:13px}
.nudge{display:grid;grid-template-columns:auto auto;gap:3px 6px;font-size:12px;color:var(--muted);margin-top:6px}.nudge input{width:58px;padding:2px 4px}
.nudge .ttl{grid-column:1/3;color:var(--fg)}.pv{cursor:zoom-in}
#modal{position:fixed;inset:0;background:rgba(0,0,0,.75);display:none;z-index:20;align-items:center;justify-content:center}
#modal .box{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px 16px;max-width:96vw}
#modal .pv.big{width:min(1280px,92vw);height:auto;aspect-ratio:16/9;cursor:default}#modal .pv.big img{width:100%;height:100%}
#modal .ctl{display:grid;grid-template-columns:repeat(4,auto) 1fr;gap:6px 14px;align-items:center;margin-top:10px}
#modal .side{display:flex;align-items:center;gap:4px}#modal .side input{width:64px}#modal .side button{padding:2px 9px}
#modal .pv.big .red{pointer-events:auto;cursor:move}#modal .pv.big{cursor:crosshair;user-select:none;touch-action:none}
#modal kbd{border:1px solid var(--border);border-radius:4px;padding:0 5px;font-size:11px;background:#0f131a}
</style></head><body>
<header><div class="brand"><a href="https://github.com/Ltek" target="_blank" rel="noopener" title="LTek on GitHub"><img class="logo" alt="LTek" width="40" height="40" src="data:image/png;base64,__LOGO__"></a>
<h1>VPX DMD Fitter</h1><span id="ver">v__VERSION__</span></div><span id="upd" class="small"></span>
<button id="chk-btn" title="Look on GitHub for a newer version now">Check for update</button>
<button id="upd-btn" style="display:none">Update &amp; restart</button>
<button id="stop-btn" title="Stop the app (it also stops by itself a few minutes after you close this page)">Stop</button></header>
<main>
<div id="banner"></div>
<div class="card"><h2>Folders and options</h2>
 <div class="grid">
  <label>10.9 Tables folder <input type="text" id="s-tables"><span id="ok-tables" class="small"></span></label>
  <label>10.8 DmdDevice.ini (the Popper / 10.8 positions) <input type="text" id="s-dmddevice"><span id="ok-dmddevice" class="small"></span></label>
  <label>DMD screen's top-left on the desktop (X,Y) <input type="text" id="s-origin"><span id="ok-origin" class="small"></span></label>
  <label>ffmpeg <input type="text" id="s-ffmpeg"><span id="ok-ffmpeg" class="small"></span></label>
  <label>DMD screen size <input type="text" id="s-screen" placeholder="1280x720"></label>
  <label>Save ZIPs to this folder (empty: your browser's Downloads) <input type="text" id="s-savedir" placeholder="C:\\vPinball"><span id="ok-savedir" class="small"></span></label>
  <label>Move every DMD's edges out by (pixels; negative: in)
   <span class="sides"><span>Top <input type="number" id="g-0" value="0"></span><span>Right <input type="number" id="g-1" value="0"></span>
   <span>Bottom <input type="number" id="g-2" value="0"></span><span>Left <input type="number" id="g-3" value="0"></span></span></label>
 </div>
 <div class="row">
  <label class="ck"><input type="checkbox" id="s-keep4"> Keep the DMD 4:1, centered in the box (otherwise it fills the box)</label>
  <label class="ck"><input type="checkbox" id="s-force"> Also tick tables that need a look (an open box or a lit frame)</label>
 </div>
 <div class="row"><button class="primary" id="scan-new" title="Measure only the tables that are new, or whose FullDMD video or picture changed, since the last scan. The others keep their last measurement (their positions now are read again).">Scan New</button>
  <button id="scan" title="Measure every table again">Scan All</button>
  <button id="show-scanned" title="Show the tables already measured, as they were measured, without measuring anything">Show Scanned</button>
  <input type="text" id="only" placeholder="or only tables with this in their name" style="width:300px"><button id="scan-only">Scan these</button>
  <span id="prog"></span></div>
 <div class="small muted">A scan changes nothing: it measures each table's FullDMD media and shows what it would do. <strong>Scan New</strong> measures only new or changed tables (the first time, all of them); <strong>Scan All</strong> measures every table again; <strong>Show Scanned</strong> only shows the tables measured before, without measuring. Tables this app fixed (still at the position it wrote) are under <em>Fixed</em>.</div>
</div>
<div class="card" id="res-card" style="display:none"><h2>Tables</h2>
 <div class="legend small"><span><i class="sw" style="border-color:var(--c-popper)"></i>10.8 / Popper (DmdDevice.ini)</span><span><i class="sw" style="border-color:var(--c-vpx)"></i>VPX 10.9 now</span>
  <span><i class="sw" style="border-color:var(--c-new)"></i>the new DMD</span><span><i class="sw" style="border-color:var(--c-box)"></i>dark box found</span><span><i class="sw" style="border-color:var(--c-frame)"></i>frame found</span>
  <span class="muted">(colors: change them in a table's large picture)</span></div>
 <div class="row pills" id="pills"></div>
 <div class="row pills" id="fpills"><button data-e="edited">Edited</button><button data-e="not">Not edited</button>
  <input type="text" id="q" placeholder="Show only tables with this in their name or media" style="width:340px"></div>
 <div class="row"><button class="primary" id="apply">Apply ticked</button><button id="undo">Undo ticked</button>
  <button id="tick-all">Tick all shown</button><button id="tick-none">Untick all</button><span id="ticked" class="small muted"></span>
  <a id="dl" href="#" download><button type="button" title="The pictures (with the red DMD as it is now) and the report in one ZIP, to upload for a review">Download results (ZIP)</button></a>
  <button type="button" id="dl-ticked" title="Only the ticked tables, with what it takes to look into them (the grey samples, the pictures, their report rows and settings): small enough to send">Troubleshooting ZIP (ticked)</button></div>
 <div class="small muted">Click a picture to open it large with the adjust buttons. Nudge a table's red box with Top / Right / Bottom / Left (pixels, + moves that edge out): the picture shows it at once; it is saved for that table and used by Apply. VPX shows it after Apply, the next time the table starts (Launch starts it; in the large picture, Apply &amp; launch does both).</div>
 <table><thead><tr><th></th><th>Table</th><th>Preview</th><th>10.8 / Popper</th><th>VPX now</th><th>New</th><th></th></tr></thead><tbody id="rows"></tbody></table>
</div>
</main>
<div id="modal"><div class="box"><div class="row" style="margin:0 0 8px"><strong id="m-title" style="flex:1"></strong><button id="m-close">Close</button></div>
 <div class="shows small" id="m-shows">Show:
  <label><input type="checkbox" data-k="box"> the box found <input type="color" data-c="box" title="Color of the dark box found"><input type="color" data-c="frame" title="Color of a frame found"></label>
  <label><input type="checkbox" data-k="popper"> 10.8 / Popper <input type="color" data-c="popper" title="Color"></label>
  <label><input type="checkbox" data-k="vpx"> VPX now <input type="color" data-c="vpx" title="Color"></label>
  <label><input type="checkbox" data-k="red" checked> the new DMD <input type="color" data-c="new" title="Color: pick one that stands out against this video"></label>
  <label style="margin-left:auto">Brighten <input type="range" id="m-bright" min="1" max="10" step="0.5" value="1" style="width:140px"> <span id="m-bright-v">1x</span></label></div>
 <div class="pv big" id="m-pv"><img id="m-img" alt="">__OVS__<div class="red"></div></div>
 <div class="small" id="m-note" style="margin-top:6px"></div>
 <div class="ctl" id="m-ctl"></div>
 <div class="row small"><span style="color:#5b9bff">10.8 / Popper: <span id="m-pop"></span></span><span style="color:#cf7bff">VPX now: <span id="m-vpx"></span></span>
  <span style="color:#ff6b6b">New: <span class="nw" id="m-new"></span></span><span class="muted">+ moves that edge out. Saved for this table as you change it.</span></div>
 <div class="row"><button id="m-ch">Center horizontally</button><button id="m-cv">Center vertically</button>
  <button id="m-41" title="Make the new DMD 4:1 (a 128 x 32 DMD), keeping its width and its center">Make it 4:1</button>
  <span class="small muted">on the video</span>
  <span style="flex:1"></span>
  <label class="ck small" style="gap:6px">Detect with <select id="m-method"><option value="auto">Automatic</option><option value="dark">The dark box</option>
   <option value="frame">A frame (dark inside, a logo or digits allowed)</option><option value="frame-lit">A white frame round a bright inside</option></select></label>
  <button id="m-redetect">Detect again</button></div>
 <div class="small muted">Drag the red box to move it, drag one of its edges to push or pull that side, or drag outside it to draw a new one.
  Keys: <kbd>&larr;</kbd><kbd>&uarr;</kbd><kbd>&rarr;</kbd><kbd>&darr;</kbd> move 1 px (<kbd>Shift</kbd> 10 px); <kbd>Ctrl</kbd>+arrows make it wider / narrower, taller / shorter; <kbd>Esc</kbd> closes.</div>
 <div class="row small" id="m-use">Use current setting:
  <label class="ck small" style="display:inline-flex;gap:4px"><input type="checkbox" id="m-use-vpx"> VPX</label>
  <label class="ck small" style="display:inline-flex;gap:4px"><input type="checkbox" id="m-use-popper"> Popper</label>
  <span class="muted">for a video without a frame, where the position you have now is right</span></div>
 <div class="row"><button id="m-reset">Back to the detected box</button><button id="m-dl" title="This table only, with what it takes to look into it: small enough to send">Troubleshooting ZIP</button><span style="flex:1"></span><button id="m-apply">Apply</button><button class="primary" id="m-al">Apply &amp; launch</button></div>
</div></div>
<script>
const TOKEN = "__TOKEN__";
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let S = null, F = 'look', E = '', Q = '', TICK = new Set(), SEEN = false, GLOBAL = [0,0,0,0], GT = null, NT = {}, BYNAME = {};
const SCREEN = () => (S && S.settings && S.settings.screen || '1280x720').split('x').map(Number);
function rectOf(row) {
  const keep = row.use === 'vpx' ? row.vpx_r : row.use === 'popper' ? row.popper_r : null;
  if (keep && keep.length === 4) { const [W, H] = SCREEN(), a = row.adj || [0,0,0,0];
    const x0 = Math.max(0, keep[0] - a[3]), y0 = Math.max(0, keep[1] - a[0]), x1 = Math.min(W, keep[0] + keep[2] + a[1]), y1 = Math.min(H, keep[1] + keep[3] + a[2]);
    return [x0, y0, Math.max(1, x1 - x0), Math.max(1, y1 - y0)]; }
  const man = row.manual && row.manual.length === 4, b = man ? row.manual : row.base;
  if (!b || b.length !== 4) return null;
  const [W, H] = SCREEN(), a = row.adj || [0,0,0,0], g = man ? [0,0,0,0] : GLOBAL, s = [0,1,2,3].map(i => (g[i] || 0) + (a[i] || 0));
  const x0 = Math.max(0, b[0] - s[3]), y0 = Math.max(0, b[1] - s[0]);
  const x1 = Math.min(W, b[0] + b[2] + s[1]), y1 = Math.min(H, b[1] + b[3] + s[2]);
  return [x0, y0, Math.max(1, x1 - x0), Math.max(1, y1 - y0)];
}
const OVS = '<div class="ov box"></div><div class="ov blue popper"></div><div class="ov purple vpx"></div>';
let SHOW = (() => { try { return Object.assign({box:false, popper:false, vpx:false, red:true}, JSON.parse(localStorage.getItem('fitter-show') || '{}')); } catch (e) { return {box:false, popper:false, vpx:false, red:true}; } })();
function place(d, r, W, H) { if (!d) return; if (!r || r.length !== 4) { d.style.display = 'none'; return; }
  Object.assign(d.style, {display:'', left:(r[0] / W * 100) + '%', top:(r[1] / H * 100) + '%', width:(r[2] / W * 100) + '%', height:(r[3] / H * 100) + '%'}); }
function live(row) {
  const r = rectOf(row), [W, H] = SCREEN();
  document.querySelectorAll('.pv').forEach(pv => { if (pv.dataset.t !== row.table) return; const big = pv.id === 'm-pv';
    const bx = pv.querySelector('.ov.box'); if (bx) { bx.classList.toggle('green', row.method === 'dark'); bx.classList.toggle('orange', row.method !== 'dark'); }
    const vis = k => !big || SHOW[k];
    place(bx, vis('box') ? row.box_r : null, W, H); place(pv.querySelector('.ov.popper'), vis('popper') ? row.popper_r : null, W, H);
    place(pv.querySelector('.ov.vpx'), vis('vpx') ? row.vpx_r : null, W, H); });
  document.querySelectorAll('.pv').forEach(pv => { if (pv.dataset.t !== row.table) return; const d = pv.querySelector('.red');
    if (!r || (pv.id === 'm-pv' && !SHOW.red)) { d.style.display = 'none'; return; }
    Object.assign(d.style, {display:'', left:(r[0] / W * 100) + '%', top:(r[1] / H * 100) + '%', width:(r[2] / W * 100) + '%', height:(r[3] / H * 100) + '%'}); });
  document.querySelectorAll('.nw').forEach(td => { if (td.dataset.t === row.table) td.textContent = r ? r.join(',') : '-'; });
}
function liveAll() { (S && S.rows || []).forEach(live); }
let MT = null;
function sendNudge(row) {
  clearTimeout(NT[row.table]); NT[row.table] = setTimeout(() => guard(async () => {
    const body = {table:row.table, adj:row.adj}; if (!row.use) body.manual = (row.manual && row.manual.length === 4) ? row.manual : null;
    const r = await api('/api/table', body);
    Object.assign(row, r.row); live(row); syncInputs(row); if (MT === row.table) modalInfo(row); }), 350);
}
// which FullDMD media is measured: shown only when the table has a choice (medias and a PuP pack, or a pack with several files)
function srcPick(r) {
  const nm = {pup: 'PuP pack', medias: 'medias folder'}, out = [];
  if ((r.sources || []).length > 1) out.push(`<label class="small">Measure <select class="srcsel" data-t="${esc(r.table)}">
    <option value="" ${r.source_pick ? '' : 'selected'}>Automatic (${esc(nm[r.source_auto] || r.source_auto)}${r.source_auto === 'pup' ? ': it draws the DMD screen' : ''})</option>
    ${r.sources.map(k => `<option value="${k}" ${r.source_pick === k ? 'selected' : ''}>${esc(nm[k] || k)}</option>`).join('')}</select></label>`);
  if (r.source === 'pup' && (r.files || []).length > 1) out.push(`<label class="small">File <select class="srcsel file" data-t="${esc(r.table)}">
    ${r.files.map(f => `<option value="${esc(f)}" ${r.file === f ? 'selected' : ''}>${esc(f)}</option>`).join('')}</select>
    <span class="warn" title="The pack shows more than one file on the DMD screen; each can leave the DMD a different place">${r.files.length} files</span></label>`);
  return out.length ? `<div class="row tight" style="margin:4px 0">${out.join(' ')}</div>` : '';
}
async function setSource(t, body) {
  const row = BYNAME[t]; if (!row) return; banner('Measuring ' + t + ' on the media chosen ...');
  await guard(async () => { const r = await api('/api/table', Object.assign({table:t}, body)); Object.assign(row, r.row); banner('');
    S.job.done_at = String(Date.now()); drawRows(); if (MT === t) openModal(t); });
}
async function setUse(t, use) {
  const row = BYNAME[t]; if (!row) return;
  await guard(async () => { const r = await api('/api/table', {table:t, use}); Object.assign(row, r.row);
    if (use) TICK.delete(t); drawRows(); if (MT === t) openModal(t); });
}
function placeManual(row, r) {  // the box as shown becomes the box placed by hand; the nudges are folded into it
  const [W, H] = SCREEN();
  const x = Math.max(0, Math.min(W - 1, Math.round(r[0]))), y = Math.max(0, Math.min(H - 1, Math.round(r[1])));
  row.manual = [x, y, Math.max(8, Math.min(W - x, Math.round(r[2]))), Math.max(4, Math.min(H - y, Math.round(r[3])))];
  row.adj = [0,0,0,0]; row.use = ''; live(row); syncInputs(row); sendNudge(row);
}
function modalInfo(row) {
  $('m-note').textContent = row.note || ''; $('m-method').value = row.pick || 'auto';
  $('m-use-vpx').checked = row.use === 'vpx'; $('m-use-popper').checked = row.use === 'popper';
  $('m-use-vpx').disabled = !(row.vpx_r && row.vpx_r.length); $('m-use-popper').disabled = !(row.popper_r && row.popper_r.length);
}
function syncInputs(row) {
  document.querySelectorAll('.nudge').forEach(box => { if (box.dataset.t === row.table) box.querySelectorAll('.nd').forEach(x => { if (document.activeElement !== x) x.value = row.adj[+x.dataset.i]; }); });
  if (MT === row.table) $('m-ctl').querySelectorAll('input').forEach(x => { if (document.activeElement !== x) x.value = row.adj[+x.dataset.i]; });
}
function openModal(t) {
  const row = BYNAME[t]; if (!row || !row.preview) return; MT = t;
  $('m-title').textContent = t; $('m-pv').dataset.t = t; $('m-new').dataset.t = t;
  $('m-img').src = '/preview/base/' + encodeURIComponent(row.preview) + '?t=' + encodeURIComponent(S.job.done_at || '');
  $('m-pop').textContent = row.popper || '-'; $('m-vpx').textContent = row.vpx || '-';
  const can = !!row.preview;  // a table whose box was not found can still get one drawn by hand
  $('m-ctl').innerHTML = can ? ['Top','Right','Bottom','Left'].map((l, i) => `<span class="side">${l} <button data-i="${i}" data-d="-1">−</button>
    <input type="number" data-i="${i}" value="${row.adj[i]}"><button data-i="${i}" data-d="1">+</button></span>`).join('') + '<span class="small muted">Shift+click: 5 px</span>'
    : '<span class="muted">The media could not be read, so there is no picture to place the DMD on.</span>';
  const set = (i, v) => { row.adj[i] = v; live(row); syncInputs(row); sendNudge(row); };
  $('m-ctl').querySelectorAll('button').forEach(b => b.onclick = e => set(+b.dataset.i, (row.adj[+b.dataset.i] || 0) + (+b.dataset.d) * (e.shiftKey ? 5 : 1)));
  $('m-ctl').querySelectorAll('input').forEach(x => x.oninput = () => set(+x.dataset.i, parseInt(x.value || '0', 10)));
  ['m-reset','m-al','m-apply','m-ch','m-cv','m-41'].forEach(id => $(id).disabled = !can);
  modalInfo(row);
  $('modal').style.display = 'flex'; live(row); applyBright();
}
// drag in the large picture: inside the red box moves it, near an edge moves that edge, outside draws a new box
(() => {
  const pv = $('m-pv'); let drag = null;
  const toScreen = e => { const b = pv.getBoundingClientRect(), [W, H] = SCREEN(); return [(e.clientX - b.left) / b.width * W, (e.clientY - b.top) / b.height * H, W / b.width]; };
  const edgeAt = (r, x, y, k) => { const m = 8 * k, e = [];
    if (Math.abs(y - r[1]) <= m) e.push('t'); if (Math.abs(y - (r[1] + r[3])) <= m) e.push('b');
    if (Math.abs(x - r[0]) <= m) e.push('l'); if (Math.abs(x - (r[0] + r[2])) <= m) e.push('r'); return e; };
  pv.addEventListener('pointermove', e => {
    const row = BYNAME[MT]; if (!row || !row.preview) return;
    if (!drag) { const r = rectOf(row); if (!r) return; const [x, y, k] = toScreen(e), ed = edgeAt(r, x, y, k);
      const inside = x > r[0] && x < r[0] + r[2] && y > r[1] && y < r[1] + r[3];
      pv.querySelector('.red').style.cursor = pv.style.cursor = ed.length ? ({t:'ns-resize',b:'ns-resize',l:'ew-resize',r:'ew-resize'})[ed[0]] : inside ? 'move' : 'crosshair'; return; }
    const [x, y] = toScreen(e), d = drag, dx = x - d.x, dy = y - d.y; let [rx, ry, rw, rh] = d.r;
    if (d.mode === 'new') { rx = Math.min(d.x, x); ry = Math.min(d.y, y); rw = Math.abs(x - d.x); rh = Math.abs(y - d.y); }
    else if (d.mode === 'move') { rx += dx; ry += dy; }
    else { if (d.edges.includes('l')) { rx += dx; rw -= dx; } if (d.edges.includes('r')) rw += dx; if (d.edges.includes('t')) { ry += dy; rh -= dy; } if (d.edges.includes('b')) rh += dy; }
    d.cur = [rx, ry, Math.max(8, rw), Math.max(4, rh)];
    row.manual = d.cur.map(Math.round); row.adj = [0,0,0,0]; live(row);
  });
  pv.addEventListener('pointerdown', e => {
    const row = BYNAME[MT]; if (!row || !row.preview) return; e.preventDefault(); pv.setPointerCapture(e.pointerId);
    const r = rectOf(row), [x, y, k] = toScreen(e), ed = r ? edgeAt(r, x, y, k) : [];
    const inside = r && x > r[0] && x < r[0] + r[2] && y > r[1] && y < r[1] + r[3];
    drag = {x, y, r: r || [x, y, 1, 1], mode: ed.length ? 'edge' : inside ? 'move' : 'new', edges: ed, cur: null};
  });
  const end = () => { if (!drag) return; const row = BYNAME[MT], d = drag; drag = null; if (row && d.cur) placeManual(row, d.cur); };
  pv.addEventListener('pointerup', end); pv.addEventListener('pointercancel', end);
})();
document.addEventListener('keydown', e => {
  if (!MT || !e.key.startsWith('Arrow') || (document.activeElement && ['INPUT','SELECT'].includes(document.activeElement.tagName))) return;
  const row = BYNAME[MT]; if (!row || !row.preview) return; e.preventDefault();
  const r = rectOf(row); if (!r) return; const st = e.shiftKey ? 10 : 1, k = e.key;
  if (e.ctrlKey || e.metaKey) { if (k === 'ArrowRight') r[2] += st; if (k === 'ArrowLeft') r[2] -= st; if (k === 'ArrowDown') r[3] += st; if (k === 'ArrowUp') r[3] -= st; }
  else { if (k === 'ArrowRight') r[0] += st; if (k === 'ArrowLeft') r[0] -= st; if (k === 'ArrowDown') r[1] += st; if (k === 'ArrowUp') r[1] -= st; }
  placeManual(row, r);
});
$('m-ch').onclick = () => { const row = BYNAME[MT], r = row && rectOf(row); if (!r) return; const [W] = SCREEN(); r[0] = (W - r[2]) / 2; placeManual(row, r); };
$('m-41').onclick = () => { const row = BYNAME[MT], r = row && rectOf(row); if (!r) return; const [W, H] = SCREEN();
  let w = r[2], h = w / 4; if (h > H) { h = H; w = h * 4; } if (w > W) { w = W; h = w / 4; }
  const cx = r[0] + r[2] / 2, cy = r[1] + r[3] / 2;
  placeManual(row, [Math.max(0, Math.min(W - w, cx - w / 2)), Math.max(0, Math.min(H - h, cy - h / 2)), w, h]); };
$('m-dl').onclick = () => { if (MT) downloadTables([MT]); };
$('m-cv').onclick = () => { const row = BYNAME[MT], r = row && rectOf(row); if (!r) return; const [, H] = SCREEN(); r[1] = (H - r[3]) / 2; placeManual(row, r); };
$('m-redetect').onclick = () => guard(async () => {
  const t = MT, row = BYNAME[t]; if (!row) return; $('m-redetect').disabled = true; banner('Detecting ' + t + ' again ...');
  try { const r = await api('/api/table', {table:t, method:$('m-method').value, redetect:true}); Object.assign(row, r.row); banner('');
    S.job.done_at = String(Date.now()); drawRows(); openModal(t); } finally { $('m-redetect').disabled = false; }
});
document.querySelectorAll('#m-shows input').forEach(c => { c.checked = !!SHOW[c.dataset.k]; c.onchange = () => {
  SHOW[c.dataset.k] = c.checked; try { localStorage.setItem('fitter-show', JSON.stringify(SHOW)); } catch (e) {}
  const row = BYNAME[MT]; if (row) live(row); }; });
const COLOR_DEF = {new:'#ff2a2a', popper:'#2878ff', vpx:'#be3cff', box:'#00c800', frame:'#ff8c00'};
let COLORS = (() => { try { return Object.assign({}, COLOR_DEF, JSON.parse(localStorage.getItem('fitter-colors') || '{}')); } catch (e) { return Object.assign({}, COLOR_DEF); } })();
function applyColors() {
  const st = document.documentElement.style; Object.entries(COLORS).forEach(([k, v]) => st.setProperty('--c-' + k, v));
  document.querySelectorAll('input[type=color][data-c]').forEach(c => { c.value = COLORS[c.dataset.c] || COLOR_DEF[c.dataset.c]; });
}
document.querySelectorAll('input[type=color][data-c]').forEach(c => {
  c.addEventListener('click', e => e.stopPropagation());
  c.oninput = () => { COLORS[c.dataset.c] = c.value; try { localStorage.setItem('fitter-colors', JSON.stringify(COLORS)); } catch (e) {} applyColors(); };
});
applyColors();
let BRIGHT = (() => { try { return parseFloat(localStorage.getItem('fitter-bright') || '1') || 1; } catch (e) { return 1; } })();
function applyBright() {
  document.querySelectorAll('.pv img').forEach(i => { i.style.filter = BRIGHT > 1 ? `brightness(${BRIGHT})` : ''; });
  $('m-bright').value = BRIGHT; $('m-bright-v').textContent = BRIGHT + 'x';
}
$('m-bright').oninput = () => { BRIGHT = parseFloat($('m-bright').value) || 1; try { localStorage.setItem('fitter-bright', String(BRIGHT)); } catch (e) {} applyBright(); };
function closeModal() { $('modal').style.display = 'none'; MT = null; }
$('m-close').onclick = closeModal;
$('modal').onclick = e => { if (e.target === $('modal')) closeModal(); };
document.addEventListener('keydown', e => { if (e.key === 'Escape' && MT) closeModal(); });
$('m-use-vpx').onchange = () => setUse(MT, $('m-use-vpx').checked ? 'vpx' : '');
$('m-use-popper').onchange = () => setUse(MT, $('m-use-popper').checked ? 'popper' : '');
$('m-reset').onclick = () => guard(async () => { const t = MT, row = BYNAME[t]; if (!row) return;
  const r = await api('/api/table', {table:t, adj:[0,0,0,0], manual:null, use:''}); Object.assign(row, r.row); drawRows(); openModal(t); });
$('m-apply').onclick = () => guard(async () => { const r = await api('/api/apply', {tables:[MT]}); banner(r.message, 'ok'); const t = MT; await refresh(); openModal(t); });
$('m-al').onclick = () => guard(async () => { const r = await api('/api/launch', {tables:[MT], apply_first:true}); banner('Applied, then: ' + r.message, 'ok'); const t = MT; await refresh(); openModal(t); });
async function api(path, body) {
  const r = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json','X-Token':TOKEN}, body:JSON.stringify(body || {})});
  const j = await r.json().catch(() => ({error:'No answer from the app.'}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function banner(msg, kind) { $('banner').innerHTML = msg ? `<div class="${kind || ''}">${esc(msg)}</div>` : ''; }
async function guard(fn) { try { await fn(); } catch (e) { banner(e.message, 'err'); } }
function settingsFromPage() {
  return {tables:$('s-tables').value, dmddevice:$('s-dmddevice').value, origin:$('s-origin').value, ffmpeg:$('s-ffmpeg').value, save_dir:$('s-savedir').value,
          screen:$('s-screen').value, adjust:[0,1,2,3].map(i => parseInt($('g-' + i).value || '0', 10)), aspect:$('s-keep4').checked ? '4' : '', force:$('s-force').checked};
}
function fillSettings(s) {
  const put = (id, v) => { if (document.activeElement !== $(id)) $(id).value = v ?? ''; };
  put('s-savedir', s.save_dir);
  $('ok-savedir').innerHTML = !s.save_dir ? '<span class="muted">ZIPs go to your browser\'s Downloads</span>' : s.save_dir_ok ? '<span class="ok">\u2713 ZIPs are saved here</span>' : '<span class="warn">this folder does not exist</span>';
  put('s-tables', s.tables); put('s-dmddevice', s.dmddevice); put('s-origin', s.origin); put('s-ffmpeg', s.ffmpeg); put('s-screen', s.screen);
  (s.adjust || [0,0,0,0]).forEach((v, i) => put('g-' + i, v)); $('s-keep4').checked = !!s.aspect; $('s-force').checked = !!s.force;
  const mark = (id, ok, good, bad) => $(id).innerHTML = ok ? `<span class="ok">\u2713 ${good}</span>` : `<span class="warn">${bad}</span>`;
  mark('ok-tables', s.tables_ok, 'found', 'not found'); mark('ok-dmddevice', s.dmddevice_ok, 'found', 'not found: the 10.8 / Popper positions are not shown');
  mark('ok-origin', s.origin_ok, 'from VPinballX.ini or entered', 'unknown: enter it, for example 4480,0'); mark('ok-ffmpeg', s.ffmpeg_ok, 'found', 'not found: enter the path to ffmpeg.exe');
}
const groups = r => !r.can ? 'none' : (r.applied_at && r.applied_match) ? 'applied' : r.note === 'already there' ? 'same' : r.do ? 'clear' : 'look';
function drawRows() {
  const rows = S.rows || []; $('res-card').style.display = rows.length ? '' : 'none';
  if (!rows.length) return;
  if (!SEEN) { rows.forEach(r => { if (r.do) TICK.add(r.table); }); SEEN = true; }
  BYNAME = {}; rows.forEach(r => BYNAME[r.table] = r); GLOBAL = (S.settings.adjust || [0,0,0,0]).slice();
  $('dl').href = '/api/export.zip?t=' + encodeURIComponent(TOKEN);
  $('dl').onclick = e => { if (S.settings.save_dir) { e.preventDefault(); saveOrDownload(null); } };
  const q = Q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const textOk = r => q.every(w => (r.table + ' ' + (r.media || '')).toLowerCase().includes(w));
  const base = rows.filter(r => textOk(r) && (!E || (E === 'edited') === !!r.edited));
  $('fpills').querySelectorAll('button').forEach(b => { const k = b.dataset.e, c = rows.filter(r => textOk(r) && (k === 'edited') === !!r.edited).length;
    b.textContent = (k === 'edited' ? 'Edited' : 'Not edited') + ` (${c})`; b.className = E === k ? 'on' : ''; });
  const n = k => base.filter(r => groups(r) === k).length;
  const P = [['look','Need a look',n('look')],['clear','Clear boxes',n('clear')],['applied','Fixed',n('applied')],['same','Already right',n('same')],['none','No box',n('none')],['all','All',base.length]];
  if (!P.some(([k,,c]) => k === F && (c || k === 'all'))) F = n('look') ? 'look' : 'clear';
  $('pills').innerHTML = P.filter(([k,,c]) => c || k === 'all').map(([k,l,c]) => `<button data-f="${k}" class="${F === k ? 'on' : ''}">${l} (${c})</button>`).join('');
  $('pills').querySelectorAll('button').forEach(b => b.onclick = () => { F = b.dataset.f; drawRows(); });
  const shown = base.filter(r => F === 'all' || groups(r) === F);
  $('rows').innerHTML = shown.map(r => `<tr>
    <td><input type="checkbox" class="tk" data-t="${esc(r.table)}" ${TICK.has(r.table) ? 'checked' : ''} ${r.can ? '' : 'disabled'}></td>
    <td><div>${r.applied_at ? (r.applied_match ? `<span class="chip applied" title="This app wrote this table's position, and it is still that">\u2713 Applied ${esc(r.applied_at)}</span>`
        : `<span class="chip changed" title="This app wrote a position for this table on ${esc(r.applied_at)}, but it is different now">Applied ${esc(r.applied_at)}, changed since</span>`) : ''}${r.edited ? '<span class="chip edited" title="You nudged it, placed it by hand, chose a detection method or Use current setting">Edited</span>' : ''}</div>
      <strong>${esc(r.table)}</strong><div class="small muted">${esc(r.media || 'no FullDMD media (medias or a PuP pack)')}</div>${srcPick(r)}
      <div class="small ${r.do ? 'ok' : r.can ? 'warn' : 'muted'}">${esc(r.note)}</div>
      <div class="small usecur" data-t="${esc(r.table)}" style="margin:4px 0">Use current setting:
        <label class="ck small" style="display:inline-flex;gap:4px"><input type="checkbox" class="uc" data-u="vpx" ${r.use === 'vpx' ? 'checked' : ''} ${r.vpx_r && r.vpx_r.length ? '' : 'disabled'}> VPX</label>
        <label class="ck small" style="display:inline-flex;gap:4px"><input type="checkbox" class="uc" data-u="popper" ${r.use === 'popper' ? 'checked' : ''} ${r.popper_r && r.popper_r.length ? '' : 'disabled'}> Popper</label></div>${r.method ? `<span class="pill">${esc(r.method)}${r.method === 'dark' ? ', ' + r.sides + ' sides' : ''}</span>` : ''}${r.cached ? ' <span class="pill" title="The media did not change since it was last measured">unchanged</span>' : ''}</td>
    <td>${r.preview ? `<div class="pv" data-t="${esc(r.table)}"><img loading="lazy" src="/preview/base/${encodeURIComponent(r.preview)}?t=${encodeURIComponent(S.job.done_at || '')}" alt="">${OVS}<div class="red"></div></div>` : ''}
      ${r.can ? `<div class="nudge" data-t="${esc(r.table)}"><span class="ttl">Nudge this table</span>${['Top','Right','Bottom','Left'].map((l, i) => `<span>${l} <input type="number" class="nd" data-i="${i}" value="${(r.adj || [0,0,0,0])[i]}"></span>`).join('')}</div>` : ''}</td>
    <td class="v" style="color:#5b9bff">${esc(r.popper || '-')}<div class="small muted">${esc(r.popper_from)}</div></td>
    <td class="v" style="color:#cf7bff">${esc(r.vpx || '-')}<div class="small muted">${esc(r.vpx_from)}</div></td>
    <td class="v nw" style="color:#ff6b6b" data-t="${esc(r.table)}">${esc(r.new || '-')}</td>
    <td><button class="ln" data-t="${esc(r.table)}" title="Start this table in VPX 10.9 (not through Popper)">Launch</button>
      ${r.can ? `<div style="margin-top:6px"><button class="ap" data-t="${esc(r.table)}" title="Write this table's new position (each file is backed up first); Launch starts the table">Apply</button></div>` : ''}</td></tr>`).join('');
  $('rows').querySelectorAll('.ap').forEach(b => b.onclick = () => guard(async () => { const r = await api('/api/apply', {tables:[b.dataset.t]}); TICK.delete(b.dataset.t); banner(r.message, 'ok'); await refresh(); }));
  $('rows').querySelectorAll('.nudge').forEach(box => box.querySelectorAll('.nd').forEach(inp => inp.oninput = () => {
    const t = box.dataset.t, row = BYNAME[t]; if (!row) return;
    row.adj = [...box.querySelectorAll('.nd')].map(x => parseInt(x.value || '0', 10)); live(row); syncInputs(row); sendNudge(row);
  }));
  $('rows').querySelectorAll('.pv').forEach(pv => pv.onclick = () => openModal(pv.dataset.t));
  $('rows').querySelectorAll('.srcsel').forEach(sel => sel.onchange = () => setSource(sel.dataset.t, sel.classList.contains('file') ? {file: sel.value} : {source: sel.value}));
  $('rows').querySelectorAll('.usecur .uc').forEach(c => c.onchange = () => setUse(c.closest('.usecur').dataset.t, c.checked ? c.dataset.u : ''));
  liveAll(); applyBright();
  $('rows').querySelectorAll('.tk').forEach(c => c.onchange = () => { c.checked ? TICK.add(c.dataset.t) : TICK.delete(c.dataset.t); count(); });
  $('rows').querySelectorAll('.ln').forEach(b => b.onclick = () => guard(async () => { const r = await api('/api/launch', {tables:[b.dataset.t]}); banner(r.message, 'ok'); }));
  count();
}
function count() { $('ticked').textContent = TICK.size + ' ticked'; $('apply').disabled = $('undo').disabled = !TICK.size; }
let polling = null;
async function refresh() {
  S = await api('/api/state');
  $('ver').textContent = 'v' + S.version; fillSettings(S.settings);
  const j = S.job;
  $('scan').disabled = $('scan-only').disabled = $('scan-new').disabled = $('show-scanned').disabled = j.running;
  $('prog').innerHTML = j.running ? `<progress max="${j.total || 1}" value="${j.n}"></progress> <span class="small">${j.n} of ${j.total || '?'}: ${esc(j.table)}</span>`
    : j.error ? `<span class="err">${esc(j.error)}</span>` : j.done_at && j.shown_only ? `<span class="small ok">\u2713 ${(S.rows || []).length} table(s) measured before${j.unscanned ? `; ${j.unscanned} not measured yet (Scan New measures them)` : ''}</span>`
    : j.done_at ? `<span class="small ok">\u2713 Scanned at ${esc(j.done_at)}</span>` : '';
  drawRows();
  if (j.running && !polling) polling = setInterval(() => guard(refresh), 1000);
  if (!j.running && polling) { clearInterval(polling); polling = null; }
}
async function scan(only, isNew, cachedOnly) {
  SEEN = false; TICK = new Set();
  await api('/api/scan', {settings: settingsFromPage(), only: only ? [only] : [], new: !!isNew, cached_only: !!cachedOnly}); banner('');
  await refresh();
}
$('scan').onclick = () => guard(() => scan(''));
$('scan-new').onclick = () => guard(() => scan('', true));
$('show-scanned').onclick = () => guard(() => scan('', false, true));
$('fpills').querySelectorAll('button').forEach(b => b.onclick = () => { E = E === b.dataset.e ? '' : b.dataset.e; drawRows(); });
$('q').oninput = () => { Q = $('q').value; drawRows(); };
$('scan-only').onclick = () => guard(() => { const o = $('only').value.trim(); if (!o) throw new Error('Type part of a table name first.'); return scan(o); });
$('only').onkeydown = e => { if (e.key === 'Enter') $('scan-only').click(); };
['s-tables','s-dmddevice','s-origin','s-ffmpeg','s-screen','s-savedir'].forEach(id => $(id).onchange = () => guard(async () => { const r = await api('/api/settings', settingsFromPage()); fillSettings(r.settings); }));
[0,1,2,3].forEach(i => $('g-' + i).oninput = () => { GLOBAL = settingsFromPage().adjust; liveAll(); clearTimeout(GT); GT = setTimeout(() => guard(async () => { await api('/api/settings', settingsFromPage()); await refresh(); }), 500); });
['s-keep4','s-force'].forEach(id => $(id).onchange = () => guard(async () => { const r = await api('/api/settings', settingsFromPage()); fillSettings(r.settings); banner('Scan again to see the change.', ''); }));
async function saveOrDownload(names) {  // names: null = everything
  if (S && S.settings && S.settings.save_dir) {
    await guard(async () => { banner('Saving the ZIP ...'); const r = await api('/api/export-save', {tables: names});
      banner(`Saved ${r.path} (${Math.round(r.size / 1024)} KB).`, 'ok'); });
    return true;
  }
  return false;
}
async function downloadTables(names) {
  if (!names.length) { banner('Tick the tables to send first.', 'warn'); return; }
  if (await saveOrDownload(names)) return;
  const a = document.createElement('a');
  a.href = '/api/export.zip?t=' + encodeURIComponent(TOKEN) + '&tables=' + encodeURIComponent(JSON.stringify(names));
  a.download = ''; document.body.appendChild(a); a.click(); a.remove();
}
$('dl-ticked').onclick = () => downloadTables([...TICK]);
$('tick-all').onclick = () => { document.querySelectorAll('.tk:not(:disabled)').forEach(c => { c.checked = true; TICK.add(c.dataset.t); }); count(); };
$('tick-none').onclick = () => { TICK.clear(); document.querySelectorAll('.tk').forEach(c => c.checked = false); count(); };
$('apply').onclick = () => guard(async () => {
  if (!confirm(`Write the new DMD position for ${TICK.size} table(s)? Each file is backed up first; Undo puts it back.`)) return;
  const r = await api('/api/apply', {tables:[...TICK]}); banner(r.message, 'ok'); TICK.clear(); await refresh();
});
$('undo').onclick = () => guard(async () => {
  if (!confirm(`Put back what this app changed for ${TICK.size} table(s)?`)) return;
  const r = await api('/api/undo', {tables:[...TICK]}); banner(r.message + ' Scan them again to see the positions now.', 'ok');
});
async function checkUpdate(byHand) {
  try {
    if (byHand) { $('chk-btn').disabled = true; $('upd').innerHTML = '<span class="muted">checking GitHub ...</span>'; }
    const u = await api('/api/update-check');
    if (byHand && u.status === 'current') banner(u.text, 'ok');
    if (byHand && u.status === 'error') banner(u.text, 'warn');
    $('upd').innerHTML = u.status === 'newer' ? `<span class="warn">${esc(u.text)}</span>` : u.status === 'current' ? `<span class="ok">\u2713 the newest</span>` : `<span class="muted">${esc(u.text)}</span>`;
    $('upd-btn').style.display = u.status === 'newer' ? '' : 'none';
  } catch (e) { $('upd').textContent = ''; if (byHand) banner(e.message, 'err'); }
  finally { $('chk-btn').disabled = false; }
}
$('chk-btn').onclick = () => checkUpdate(true);
$('upd-btn').onclick = () => guard(async () => {
  if (!confirm('Download the new version, install it and start again? The page reloads by itself.')) return;
  $('upd-btn').disabled = true; banner('Downloading ...');
  const r = await api('/api/update'); banner(r.message, 'ok');
  if (r.restart) { const t0 = Date.now(); let down = false; const wait = setInterval(async () => {
    try { const x = await fetch('/', {cache:'no-store'}); if (x.ok && down) { clearInterval(wait); location.reload(); } } catch (e) { down = true; }
    if (Date.now() - t0 > 90000) { clearInterval(wait); banner('The app did not come back within 90 seconds. Start run_fitter.bat yourself; if the update did not install, send vpxfitter-update.log from the app\'s folder.', 'err'); }
  }, 1500); }
});
$('stop-btn').onclick = () => guard(async () => {
  if (!confirm('Stop VPX DMD Fitter? Start run_fitter.bat to use it again.')) return;
  await api('/api/quit'); document.querySelectorAll('button').forEach(b => b.disabled = true);
  banner('VPX DMD Fitter has stopped. You can close this page; start run_fitter.bat to use it again.', 'ok');
});
setInterval(() => api('/api/ping').catch(() => {}), 10000);
api('/api/ping').catch(() => {});
guard(refresh); checkUpdate();
</script></body></html>"""


def self_test() -> None:
    import tempfile
    import urllib.request

    with tempfile.TemporaryDirectory() as td:
        t = Path(td) / "VPinballX" / "Tables"
        (t / "Cirqus Voltaire (Bally 1997)" / "medias").mkdir(parents=True)
        (t / "Cirqus Voltaire (Bally 1997)" / "medias" / "(ScoreView) C.mp4").write_bytes(b"x")
        (t / "Cirqus Voltaire (Bally 1997)" / "C.ini").write_bytes(b"[Plugin.MediaLoop]\r\nScoreView.DMD = 19,394,1244,317\r\n")
        a = argparse.Namespace(tables=str(t), dmddevice="", dmd_origin="4480,0", ffmpeg="", vpx_root="", screen=(1280, 720), aspect=None, grow=0,
                               force=False, min_sides=3, only=[], port=0, no_browser=True)
        a.cache_path = Path(td) / "cache.json"
        st = State(a)
        s0 = handle(st, "/api/state", {})
        assert s0["version"] == VERSION and s0["settings"]["tables_ok"] and s0["settings"]["origin_ok"] and s0["rows"] == []
        assert handle(st, "/api/settings", {"adjust": "20", "aspect": "4", "force": True})["settings"]["adjust"] == [20] * 4 and a.aspect == 4.0 and a.force
        handle(st, "/api/settings", {"adjust": [0, 0, 0, 0], "aspect": "", "force": False})
        # a scan in the background, with ffmpeg replaced by a picture with a framed dark box
        W, H = 320, 180
        g = bytearray([200]) * (W * H)
        for (x, y, bw, bh, v) in ((20, 95, 280, 80, 120), (24, 99, 272, 72, 0)):
            for yy in range(y, y + bh):
                for xx in range(x, x + bw):
                    g[yy * W + xx] = v
        real = (core.fm.grab_gray, core.find_ffmpeg)
        core.fm.grab_gray = lambda ff, m, **k: bytes(g)  # type: ignore[assignment]
        core.find_ffmpeg = lambda *x, **k: "ffmpeg"  # type: ignore[assignment]
        try:
            handle(st, "/api/scan", {})
            for _ in range(100):
                if not handle(st, "/api/state", {})["job"]["running"]:
                    break
                time.sleep(0.05)
            s1 = handle(st, "/api/state", {})
            assert not s1["job"]["error"] and len(s1["rows"]) == 1, s1["job"]
            r = s1["rows"][0]
            assert r["new"] == "96,396,1088,288" and r["vpx"] == "19,394,1244,317" and r["do"] and r["preview"].endswith(".png"), r
            try:
                handle(st, "/api/apply", {"tables": []})
                raise AssertionError("an empty apply was accepted")
            except ValueError:
                pass
            out = handle(st, "/api/apply", {"tables": [r["table"]]})
            assert "Applied 1" in out["message"], out
            assert b"ScoreView.DMD = 96,396,1088,288" in (t / "Cirqus Voltaire (Bally 1997)" / "C.ini").read_bytes()
            s_ap = handle(st, "/api/state", {})["rows"][0]
            assert s_ap["note"] == "applied" and s_ap["applied_at"] and s_ap["applied_match"], s_ap
            assert "Put back 1" in handle(st, "/api/undo", {"tables": [r["table"]]})["message"]
            # a nudge for one table, and the edges of all: the new position follows at once and is saved
            core_file = core.HERE / core.ADJUST_FILE
            had = core_file.read_bytes() if core_file.exists() else None
            try:
                rr = handle(st, "/api/nudge", {"table": r["table"], "adj": [4, 0, 0, -6]})["row"]
                assert rr["new"] == "102,392,1082,292" and rr["adj"] == [4, 0, 0, -6], rr
                assert core.load_table_settings()[r["table"]]["adj"] == [4, 0, 0, -6]
                handle(st, "/api/settings", {"adjust": [1, 1, 1, 1]})
                assert handle(st, "/api/state", {})["rows"][0]["new"] == "101,391,1084,294"
                assert handle(st, "/api/state", {})["settings"]["adjust"] == [1, 1, 1, 1]
                handle(st, "/api/settings", {"adjust": [0, 0, 0, 0]})
                handle(st, "/api/nudge", {"table": r["table"], "adj": [0, 0, 0, 0]})
                assert r["table"] not in core.load_table_settings()
                # a box placed by hand: used as it is (the global edges do not move it), and cleared again
                handle(st, "/api/settings", {"adjust": [5, 5, 5, 5]})
                mr = handle(st, "/api/table", {"table": r["table"], "manual": [10, 20, 300, 80]})["row"]
                assert mr["new"] == "10,20,300,80" and mr["note"] == "placed by hand" and mr["do"], mr
                mr = handle(st, "/api/table", {"table": r["table"], "adj": [1, 0, 0, 0]})["row"]
                assert mr["new"] == "10,19,300,81", mr
                assert core.load_table_settings()[r["table"]]["manual"] == [10, 20, 300, 80]
                mr = handle(st, "/api/table", {"table": r["table"], "manual": None, "adj": [0, 0, 0, 0]})["row"]
                assert mr["new"] == "91,391,1098,298" and not mr["manual"], mr
                handle(st, "/api/settings", {"adjust": [0, 0, 0, 0]})
                # "Use current setting": VPX's position as it is, nothing to write; a drawn box clears it
                ur = handle(st, "/api/table", {"table": r["table"], "use": "vpx"})["row"]
                assert ur["use"] == "vpx" and ur["new"] == ur["vpx"] and ur["vpx"] and not ur["do"] and "VPX" in ur["note"], ur
                ur = handle(st, "/api/table", {"table": r["table"], "manual": [10, 20, 300, 80]})["row"]
                assert ur["use"] == "" and ur["new"] == "10,20,300,80", ur
                ur = handle(st, "/api/table", {"table": r["table"], "use": "", "manual": None})["row"]
                assert ur["new"] == "96,396,1088,288" and ur["note"] == "back to the detected box", ur
                # Detect again with another method: that table is measured again
                rd = handle(st, "/api/table", {"table": r["table"], "method": "frame"})
                assert rd.get("redetected") and rd["row"]["pick"] == "frame", rd
                handle(st, "/api/table", {"table": r["table"], "method": "auto"})
                assert r["table"] not in core.load_table_settings()
                try:
                    handle(st, "/api/nudge", {"table": "nothing", "adj": [1, 1, 1, 1]})
                    raise AssertionError("a nudge for an unscanned table was accepted")
                except ValueError:
                    pass
            finally:
                if had is None:
                    core_file.unlink(missing_ok=True)
                else:
                    core_file.write_bytes(had)
            # the ZIP for a review: the full pictures and the report, not the base pictures
            import io
            import zipfile

            name, data = export_zip(st)
            zn = zipfile.ZipFile(io.BytesIO(data)).namelist()
            assert name.endswith(".zip") and "dmd-fitter-preview/" + core.REPORT in zn and "dmd-fitter-preview/" + r["preview"] in zn, zn
            assert not any("/base/" in n for n in zn), zn
            assert any("/sample/" in n for n in zn), zn
            tname, tdata = export_zip(st, [r["table"]])
            tz = zipfile.ZipFile(io.BytesIO(tdata)).namelist()
            assert tname.startswith("dmd-fitter-troubleshoot-") and "dmd-fitter-troubleshoot/" + core.REPORT in tz and "dmd-fitter-troubleshoot/table-settings.json" in tz, tz
            assert any(n.startswith("dmd-fitter-troubleshoot/sample/") for n in tz) and any(n.startswith("dmd-fitter-troubleshoot/base/") for n in tz), tz
            assert not (core.HERE / "dmd-fitter-preview" / "troubleshoot-report.csv").exists()
            assert len(export_zip(st, ["no such table"])[1]) < 2000
            # the folder ZIPs are saved to: kept between runs, the ZIP written there
            had_set = (core.HERE / APP_SETTINGS).read_bytes() if (core.HERE / APP_SETTINGS).exists() else None
            try:
                try:
                    handle(st, "/api/export-save", {"tables": [r["table"]]})
                    raise AssertionError("saved without a folder")
                except ValueError:
                    pass
                sd = Path(td) / "saves"
                sd.mkdir()
                assert handle(st, "/api/settings", {"save_dir": str(sd)})["settings"]["save_dir_ok"]
                assert load_app_settings()["save_dir"] == str(sd)
                sv = handle(st, "/api/export-save", {"tables": [r["table"]]})
                assert Path(sv["path"]).parent == sd and Path(sv["path"]).read_bytes()[:2] == b"PK", sv
                handle(st, "/api/settings", {"save_dir": ""})
            finally:
                if had_set is None:
                    (core.HERE / APP_SETTINGS).unlink(missing_ok=True)
                else:
                    (core.HERE / APP_SETTINGS).write_bytes(had_set)
            rep_text = zipfile.ZipFile(io.BytesIO(data)).read("dmd-fitter-preview/" + core.REPORT).decode()
            assert "adjust this table" in rep_text and r["table"] in rep_text
            assert b"19,394,1244,317" in (t / "Cirqus Voltaire (Bally 1997)" / "C.ini").read_bytes()
            try:
                handle(st, "/api/launch", {"tables": ["../evil"]})
                raise AssertionError("a folder outside Tables was launched")
            except ValueError:
                pass

            # the real server: the page, a preview, the token check
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st, PAGE))
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                page = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()  # noqa: S310
                assert st.token in page and "__TOKEN__" not in page and "VPX DMD Fitter" in page
                assert "__LOGO__" not in page and "data:image/png;base64,iVBOR" in page and f">v{VERSION}<" in page
                img = urllib.request.urlopen(f"http://127.0.0.1:{port}/preview/{urllib.request.quote(r['preview'])}").read()  # noqa: S310
                assert img.startswith(b"\x89PNG")
                img = urllib.request.urlopen(f"http://127.0.0.1:{port}/preview/base/{urllib.request.quote(r['preview'])}").read()  # noqa: S310
                assert img.startswith(b"\x89PNG")
                z = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/export.zip?t={st.token}").read()  # noqa: S310
                assert z[:2] == b"PK"
                q = urllib.request.quote(json.dumps([r["table"]]))
                z1 = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/export.zip?t={st.token}&tables={q}").read()  # noqa: S310
                assert z1[:2] == b"PK" and len(z1) < len(z) + 10**6
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/api/export.zip?t=wrong")  # noqa: S310
                    raise AssertionError("the export without the token was served")
                except urllib.error.HTTPError as exc:
                    assert exc.code == 403
                for bad in ("/preview/..%2Fx.png", "/preview/nothere.png"):
                    try:
                        urllib.request.urlopen(f"http://127.0.0.1:{port}{bad}")  # noqa: S310
                        raise AssertionError("served " + bad)
                    except urllib.error.HTTPError as exc:
                        assert exc.code == 404
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/state", data=b"{}", method="POST")
                try:
                    urllib.request.urlopen(req)  # noqa: S310
                    raise AssertionError("a POST without the token was accepted")
                except urllib.error.HTTPError as exc:
                    assert exc.code == 403
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/state", data=b"{}", method="POST", headers={"X-Token": st.token})
                assert json.loads(urllib.request.urlopen(req).read())["version"] == VERSION  # noqa: S310
            finally:
                httpd.shutdown()
        finally:
            core.fm.grab_gray, core.find_ffmpeg = real  # type: ignore[assignment]
    print("fitter_ui self-test passed")


if __name__ == "__main__":
    self_test()
