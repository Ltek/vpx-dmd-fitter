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

IDLE_STOP = 180  # seconds (browsers slow the timers of a background tab to about one a minute) without a ping from the page (and nothing running) before the server stops


class State:
    def __init__(self, a: argparse.Namespace) -> None:
        self.a = a
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.rows: list[dict[str, Any]] = []
        self.job: dict[str, Any] = {"running": False, "n": 0, "total": 0, "table": "", "error": "", "done_at": ""}
        self.last_ping = time.time()
        self.stop = threading.Event()
        self.restart = False
        self.update: dict[str, Any] | None = None

    # the settings the page shows and edits (filled in automatically)
    def settings(self) -> dict[str, Any]:
        a = self.a
        tables = Path(a.tables)
        ddp = core.find_dmddevice(a.dmddevice, tables)
        org = core.dmd_origin(a.dmd_origin, tables)
        ff = core.find_ffmpeg(a.ffmpeg, tables) if tables.is_dir() else core.find_ffmpeg(a.ffmpeg)
        return {
            "tables": str(tables), "tables_ok": tables.is_dir(),
            "dmddevice": str(ddp) if ddp else a.dmddevice, "dmddevice_ok": bool(ddp),
            "origin": f"{org[0]},{org[1]}" if org else a.dmd_origin, "origin_ok": bool(org),
            "ffmpeg": ff or a.ffmpeg, "ffmpeg_ok": bool(ff),
            "screen": f"{a.screen[0]}x{a.screen[1]}", "aspect": a.aspect or "", "grow": a.grow, "force": bool(a.force),
            "vpx_root": a.vpx_root,
        }


def _row_out(r: dict[str, Any]) -> dict[str, Any]:
    f = lambda x: ",".join(str(n) for n in x) if x else ""  # noqa: E731
    return {"table": r["table"], "media": r["media"], "popper": f(r.get("popper")), "popper_from": r.get("popper_from", ""),
            "vpx": f(r.get("vpx_now")), "vpx_from": r.get("vpx_from", ""), "new": f(r.get("new")), "method": (r.get("box") or {}).get("method", ""),
            "sides": (r.get("box") or {}).get("sides", ""), "do": bool(r.get("do")), "note": r.get("note", ""), "preview": r.get("preview", ""),
            "can": bool(r.get("new"))}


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
    if "grow" in body:
        a.grow = int(body["grow"] or 0)
    if "force" in body:
        a.force = bool(body["force"])


def _scan(st: State, only: list[str]) -> None:
    a = st.a
    try:
        tables = Path(a.tables)
        ff = core.find_ffmpeg(a.ffmpeg, tables)
        if not ff:
            raise OSError("ffmpeg was not found: put ffmpeg.exe in the app's tools folder, or enter its path.")
        dd = core.read_dmddevice(core.find_dmddevice(a.dmddevice, tables))
        org = core.dmd_origin(a.dmd_origin, tables)
        a.only = only

        def progress(n: int, total: int, name: str) -> None:
            with st.lock:
                st.job.update(n=n, total=total, table=name)

        rows = core.plan(tables, a, ff, core.HERE / "dmd-fitter-preview", progress, dd, org)
        with st.lock:
            if only:  # a partial scan replaces only its own tables
                names = {r["table"] for r in rows}
                st.rows = [r for r in st.rows if r["table"] not in names] + rows
                st.rows.sort(key=lambda r: r["table"].casefold())
            else:
                st.rows = rows
            st.job.update(error="", done_at=datetime.now().strftime("%H:%M:%S"))
    except Exception as exc:  # noqa: BLE001 - shown on the page
        with st.lock:
            st.job["error"] = str(exc)
    finally:
        with st.lock:
            st.job["running"] = False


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
        threading.Thread(target=_scan, args=(st, only), daemon=True).start()
        return {"ok": True}
    if path in ("/api/apply", "/api/undo", "/api/launch"):
        names = [str(x) for x in (body.get("tables") or [])]
        if not names:
            raise ValueError("Tick at least one table first.")
        tables = Path(a.tables)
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
        st.restart = True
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
                self._send(200, page.replace("__TOKEN__", st.token).encode("utf-8"), "text/html; charset=utf-8")
                return
            if u.path.startswith("/preview/"):
                name = unquote(u.path[len("/preview/"):])
                f = prev_dir / name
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


def _restart(port: int) -> None:
    """Start run_fitter.bat again on the same port once this process is gone (it installs the staged update first)."""

    bat = core.HERE / "run_fitter.bat"
    helper = Path(os.environ.get("TEMP", str(core.HERE))) / f"vpxfitter-restart-{os.getpid()}.bat"
    helper.write_text("\r\n".join([
        "@echo off",
        f":wait\r\ntasklist /FI \"PID eq {os.getpid()}\" 2>nul | find \"{os.getpid()}\" >nul && (timeout /t 1 >nul & goto wait)",
        f'start "" /D "{core.HERE}" cmd /c ""{bat}" --ui --no-browser --port {port}"',
        'del "%~f0"',
    ]) + "\r\n", encoding="utf-8")
    subprocess.Popen(["cmd", "/c", str(helper)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0),
                     close_fds=True)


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
        _restart(port)
    return 0


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VPX DMD Fitter</title>
<style>
:root{color-scheme:dark;--bg:#0f131a;--card:#171d27;--card2:#1c2330;--border:#344158;--fg:#f0f4f8;--muted:#9aa6b8;--accent:#4aa3ff;--ok:#56d364;--warn:#f0c14b;--err:#ff6b6b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 'Segoe UI',system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--card);border-bottom:1px solid var(--border);padding:10px 18px;display:flex;gap:14px;align-items:center;flex-wrap:wrap}
header h1{font-size:18px;margin:0;flex:1}main{padding:14px 18px;max-width:1400px;margin:0 auto}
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
.pills button{border-radius:14px;padding:2px 12px;font-size:13px}.pills button.on{border-color:var(--accent);background:#14304f}
#banner{margin:0 0 12px}#banner div{padding:8px 12px;border-radius:6px;border:1px solid var(--border);background:var(--card2)}
progress{width:260px}
</style></head><body>
<header><h1>VPX DMD Fitter</h1><span id="ver" class="small muted"></span><span id="upd" class="small"></span>
<button id="upd-btn" style="display:none">Update &amp; restart</button></header>
<main>
<div id="banner"></div>
<div class="card"><h2>Folders and options</h2>
 <div class="grid">
  <label>10.9 Tables folder <input type="text" id="s-tables"><span id="ok-tables" class="small"></span></label>
  <label>10.8 DmdDevice.ini (the Popper / 10.8 positions) <input type="text" id="s-dmddevice"><span id="ok-dmddevice" class="small"></span></label>
  <label>DMD screen's top-left on the desktop (X,Y) <input type="text" id="s-origin"><span id="ok-origin" class="small"></span></label>
  <label>ffmpeg <input type="text" id="s-ffmpeg"><span id="ok-ffmpeg" class="small"></span></label>
  <label>DMD screen size <input type="text" id="s-screen" placeholder="1280x720"></label>
  <label>Make every DMD larger by (pixels on each side; negative: smaller) <input type="number" id="s-grow" value="0" step="1"></label>
 </div>
 <div class="row">
  <label class="ck"><input type="checkbox" id="s-keep4"> Keep the DMD 4:1, centered in the box (otherwise it fills the box)</label>
  <label class="ck"><input type="checkbox" id="s-force"> Also tick tables that need a look (an open box or a lit frame)</label>
 </div>
 <div class="row"><button class="primary" id="scan">Scan all tables</button>
  <input type="text" id="only" placeholder="or only tables with this in their name" style="width:300px"><button id="scan-only">Scan these</button>
  <span id="prog"></span></div>
 <div class="small muted">A scan changes nothing: it measures each table's FullDMD media and shows what it would do.</div>
</div>
<div class="card" id="res-card" style="display:none"><h2>Tables</h2>
 <div class="legend small"><span><i class="sw" style="border-color:#2878ff"></i>10.8 / Popper (DmdDevice.ini)</span><span><i class="sw" style="border-color:#be3cff"></i>VPX 10.9 now</span>
  <span><i class="sw" style="border-color:#e60000"></i>the new DMD</span><span><i class="sw" style="border-color:#00c800"></i>dark box found</span><span><i class="sw" style="border-color:#ff8c00"></i>frame found</span></div>
 <div class="row pills" id="pills"></div>
 <div class="row"><button class="primary" id="apply">Apply ticked</button><button id="undo">Undo ticked</button>
  <button id="tick-all">Tick all shown</button><button id="tick-none">Untick all</button><span id="ticked" class="small muted"></span></div>
 <table><thead><tr><th></th><th>Table</th><th>Preview</th><th>10.8 / Popper</th><th>VPX now</th><th>New</th><th></th></tr></thead><tbody id="rows"></tbody></table>
</div>
</main>
<script>
const TOKEN = "__TOKEN__";
let S = null, F = 'look', TICK = new Set(), SEEN = false;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path, body) {
  const r = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json','X-Token':TOKEN}, body:JSON.stringify(body || {})});
  const j = await r.json().catch(() => ({error:'No answer from the app.'}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function banner(msg, kind) { $('banner').innerHTML = msg ? `<div class="${kind || ''}">${esc(msg)}</div>` : ''; }
async function guard(fn) { try { await fn(); } catch (e) { banner(e.message, 'err'); } }
function settingsFromPage() {
  return {tables:$('s-tables').value, dmddevice:$('s-dmddevice').value, origin:$('s-origin').value, ffmpeg:$('s-ffmpeg').value,
          screen:$('s-screen').value, grow:parseInt($('s-grow').value || '0', 10), aspect:$('s-keep4').checked ? '4' : '', force:$('s-force').checked};
}
function fillSettings(s) {
  const put = (id, v) => { if (document.activeElement !== $(id)) $(id).value = v ?? ''; };
  put('s-tables', s.tables); put('s-dmddevice', s.dmddevice); put('s-origin', s.origin); put('s-ffmpeg', s.ffmpeg); put('s-screen', s.screen);
  put('s-grow', s.grow); $('s-keep4').checked = !!s.aspect; $('s-force').checked = !!s.force;
  const mark = (id, ok, good, bad) => $(id).innerHTML = ok ? `<span class="ok">\u2713 ${good}</span>` : `<span class="warn">${bad}</span>`;
  mark('ok-tables', s.tables_ok, 'found', 'not found'); mark('ok-dmddevice', s.dmddevice_ok, 'found', 'not found: the 10.8 / Popper positions are not shown');
  mark('ok-origin', s.origin_ok, 'from VPinballX.ini or entered', 'unknown: enter it, for example 4480,0'); mark('ok-ffmpeg', s.ffmpeg_ok, 'found', 'not found: enter the path to ffmpeg.exe');
}
const groups = r => !r.can ? 'none' : r.note === 'applied' ? 'applied' : r.note === 'already there' ? 'same' : r.do ? 'clear' : 'look';
function drawRows() {
  const rows = S.rows || []; $('res-card').style.display = rows.length ? '' : 'none';
  if (!rows.length) return;
  if (!SEEN) { rows.forEach(r => { if (r.do) TICK.add(r.table); }); SEEN = true; }
  const n = k => rows.filter(r => groups(r) === k).length;
  const P = [['look','Need a look',n('look')],['clear','Clear boxes',n('clear')],['applied','Applied',n('applied')],['same','Already right',n('same')],['none','No box',n('none')],['all','All',rows.length]];
  if (!P.some(([k,,c]) => k === F && (c || k === 'all'))) F = n('look') ? 'look' : 'clear';
  $('pills').innerHTML = P.filter(([k,,c]) => c || k === 'all').map(([k,l,c]) => `<button data-f="${k}" class="${F === k ? 'on' : ''}">${l} (${c})</button>`).join('');
  $('pills').querySelectorAll('button').forEach(b => b.onclick = () => { F = b.dataset.f; drawRows(); });
  const shown = rows.filter(r => F === 'all' || groups(r) === F);
  $('rows').innerHTML = shown.map(r => `<tr>
    <td><input type="checkbox" class="tk" data-t="${esc(r.table)}" ${TICK.has(r.table) ? 'checked' : ''} ${r.can ? '' : 'disabled'}></td>
    <td><strong>${esc(r.table)}</strong><div class="small muted">${esc(r.media || 'no (ScoreView) media')}</div>
      <div class="small ${r.do ? 'ok' : r.can ? 'warn' : 'muted'}">${esc(r.note)}</div>${r.method ? `<span class="pill">${esc(r.method)}${r.method === 'dark' ? ', ' + r.sides + ' sides' : ''}</span>` : ''}</td>
    <td>${r.preview ? `<img loading="lazy" src="/preview/${encodeURIComponent(r.preview)}?t=${encodeURIComponent(S.job.done_at || '')}" alt="">` : ''}</td>
    <td class="v" style="color:#5b9bff">${esc(r.popper || '-')}<div class="small muted">${esc(r.popper_from)}</div></td>
    <td class="v" style="color:#cf7bff">${esc(r.vpx || '-')}<div class="small muted">${esc(r.vpx_from)}</div></td>
    <td class="v" style="color:#ff6b6b">${esc(r.new || '-')}</td>
    <td><button class="ln" data-t="${esc(r.table)}" title="Start this table in VPX 10.9 (not through Popper)">Launch</button></td></tr>`).join('');
  $('rows').querySelectorAll('.tk').forEach(c => c.onchange = () => { c.checked ? TICK.add(c.dataset.t) : TICK.delete(c.dataset.t); count(); });
  $('rows').querySelectorAll('.ln').forEach(b => b.onclick = () => guard(async () => { const r = await api('/api/launch', {tables:[b.dataset.t]}); banner(r.message, 'ok'); }));
  count();
}
function count() { $('ticked').textContent = TICK.size + ' ticked'; $('apply').disabled = $('undo').disabled = !TICK.size; }
let polling = null;
async function refresh() {
  S = await api('/api/state');
  $('ver').textContent = 'version ' + S.version; fillSettings(S.settings);
  const j = S.job;
  $('scan').disabled = $('scan-only').disabled = j.running;
  $('prog').innerHTML = j.running ? `<progress max="${j.total || 1}" value="${j.n}"></progress> <span class="small">${j.n} of ${j.total || '?'}: ${esc(j.table)}</span>`
    : j.error ? `<span class="err">${esc(j.error)}</span>` : j.done_at ? `<span class="small ok">\u2713 Scanned at ${esc(j.done_at)}</span>` : '';
  drawRows();
  if (j.running && !polling) polling = setInterval(() => guard(refresh), 1000);
  if (!j.running && polling) { clearInterval(polling); polling = null; }
}
async function scan(only) {
  SEEN = false; TICK = new Set();
  await api('/api/scan', {settings: settingsFromPage(), only: only ? [only] : []}); banner('');
  await refresh();
}
$('scan').onclick = () => guard(() => scan(''));
$('scan-only').onclick = () => guard(() => { const o = $('only').value.trim(); if (!o) throw new Error('Type part of a table name first.'); return scan(o); });
$('only').onkeydown = e => { if (e.key === 'Enter') $('scan-only').click(); };
['s-tables','s-dmddevice','s-origin','s-ffmpeg','s-screen','s-grow'].forEach(id => $(id).onchange = () => guard(async () => { const r = await api('/api/settings', settingsFromPage()); fillSettings(r.settings); }));
['s-keep4','s-force'].forEach(id => $(id).onchange = () => guard(async () => { const r = await api('/api/settings', settingsFromPage()); fillSettings(r.settings); banner('Scan again to see the change.', ''); }));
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
async function checkUpdate() {
  try {
    const u = await api('/api/update-check');
    $('upd').innerHTML = u.status === 'newer' ? `<span class="warn">${esc(u.text)}</span>` : u.status === 'current' ? `<span class="ok">\u2713 the newest</span>` : `<span class="muted">${esc(u.text)}</span>`;
    $('upd-btn').style.display = u.status === 'newer' ? '' : 'none';
  } catch (e) { $('upd').textContent = ''; }
}
$('upd-btn').onclick = () => guard(async () => {
  if (!confirm('Download the new version, install it and start again? The page reloads by itself.')) return;
  $('upd-btn').disabled = true; banner('Downloading ...');
  const r = await api('/api/update'); banner(r.message, 'ok');
  if (r.restart) { const t0 = Date.now(); const wait = setInterval(async () => {
    try { const x = await fetch('/', {cache:'no-store'}); if (x.ok && Date.now() - t0 > 3000) { clearInterval(wait); location.reload(); } } catch (e) {}
  }, 1500); }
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
        st = State(a)
        s0 = handle(st, "/api/state", {})
        assert s0["version"] == VERSION and s0["settings"]["tables_ok"] and s0["settings"]["origin_ok"] and s0["rows"] == []
        assert handle(st, "/api/settings", {"grow": 20, "aspect": "4", "force": True})["settings"]["grow"] == 20 and a.aspect == 4.0 and a.force
        handle(st, "/api/settings", {"grow": 0, "aspect": "", "force": False})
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
            assert handle(st, "/api/state", {})["rows"][0]["note"] == "applied"
            assert "Put back 1" in handle(st, "/api/undo", {"tables": [r["table"]]})["message"]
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
                img = urllib.request.urlopen(f"http://127.0.0.1:{port}/preview/{urllib.request.quote(r['preview'])}").read()  # noqa: S310
                assert img.startswith(b"\x89PNG")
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
