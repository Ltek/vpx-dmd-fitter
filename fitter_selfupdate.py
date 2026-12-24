#!/usr/bin/env python3
"""VPX DMD Fitter: is there a newer version on GitHub, download it, and stage it for the launcher.

The newest ZIP is looked for on the ``release-files`` branch of ``Ltek/vpx-dmd-fitter``
(``vpx-dmd-fitter-v<version>-win64-portable.zip``, plus ``vpx-dmd-fitter-latest.zip`` for the README's link),
the same way the VPX Migration Wizard does it.  The download is checked against the file's git hash.

``stage`` unpacks the ZIP into ``_update\\ready`` next to the app.  ``run_fitter.bat`` copies what is in
``_update\\ready`` over the app *before* it starts Python, keeping each replaced file in ``_previous\\<old version>``,
so nothing that is running is replaced.  Standard library only (Python 3.9+).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any, Callable

REPO = "Ltek/vpx-dmd-fitter"
API = f"https://api.github.com/repos/{REPO}"
FILES_BRANCH = "release-files"
FILES_PREFIX = f"https://raw.githubusercontent.com/{REPO}/{FILES_BRANCH}/"
NAME_RE = re.compile(r"^vpx-dmd-fitter-v(?P<v>[0-9][0-9A-Za-z.\-]*?)-win64-portable\.zip$")
UPDATE_DIR = "_update"
READY = "ready"


def version_key(v: str) -> tuple[int, ...]:
    """``2026.12.24.3`` / ``v2026.12.24.3`` -> ``(2026, 12, 24, 3)``."""

    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(n) for n in nums) or (0,)


def _http_json(url: str, timeout: int = 15) -> Any:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "vpx-dmd-fitter", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https GitHub URLs
        return json.loads(resp.read().decode("utf-8"))


def check(current: str, http: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """``{status, current, latest, text, ...}``: ``status`` is ``newer``, ``current`` or ``error``."""

    get = http or _http_json
    out: dict[str, Any] = {"status": "error", "current": current, "latest": "", "text": ""}
    try:
        files = get(f"{API}/contents/?ref={FILES_BRANCH}")
    except Exception as exc:  # noqa: BLE001 - offline, rate limit, no branch yet
        out["text"] = f"Could not look for a newer version on GitHub ({exc})."
        return out
    best: dict[str, Any] | None = None
    for f in files if isinstance(files, list) else []:
        name = str(f.get("name") or "")
        m = NAME_RE.match(name)
        url = str(f.get("download_url") or "")
        if not m or not url.startswith(FILES_PREFIX):
            continue
        cand = {"asset": name, "latest": m.group("v"), "size": int(f.get("size") or 0), "url": url, "git_sha": str(f.get("sha") or "")}
        if best is None or version_key(cand["latest"]) > version_key(best["latest"]):
            best = cand
    if best is not None and version_key(best["latest"]) > version_key(current):
        out.update(best)
        out.update(status="newer", text=f"Version {best['latest']} is available (installed: {current}).")
    else:
        out.update(status="current", latest=(best or {}).get("latest", current), text=f"The newest version is installed ({current}).")
    return out


def download(info: dict[str, Any], dest_dir: Path, opener: Callable[[str], Any] | None = None) -> Path:
    """Download the ZIP named in ``info`` (from ``check``) and check it against GitHub's git hash; returns the file."""

    import urllib.request

    url, name = str(info.get("url") or ""), str(info.get("asset") or "")
    if not url.startswith(FILES_PREFIX) or not NAME_RE.match(name):
        raise OSError("Not a VPX DMD Fitter download.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    final, part = dest_dir / name, dest_dir / (name + ".part")
    size = int(info.get("size") or 0)
    g = hashlib.sha1(f"blob {size}\0".encode())  # noqa: S324 - git's own file hash, compared with GitHub's
    done = 0
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "vpx-dmd-fitter"})
        with (opener or (lambda u: urllib.request.urlopen(req, timeout=60)))(url) as resp, open(part, "wb") as fh:  # noqa: S310
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                g.update(chunk)
                done += len(chunk)
        if size and done != size:
            raise OSError("The download is incomplete; it was deleted. Try again.")
        want = str(info.get("git_sha") or "").lower()
        if want and g.hexdigest() != want:
            raise OSError("The download does not match the file on GitHub (its git hash); it was deleted. Try again.")
        os.replace(part, final)
    except Exception:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    return final


def stage(zip_path: Path, app_dir: Path) -> Path:
    """Unpack the ZIP's files (without its one top folder) into ``<app>\\_update\\ready``; refuses unsafe names."""

    target = app_dir / UPDATE_DIR / READY
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        tops = {n.split("/", 1)[0] for n in names}
        strip = len(tops) == 1 and all("/" in n for n in names)
        for info in z.infolist():
            if info.filename.endswith("/"):
                continue
            rel = info.filename.split("/", 1)[1] if strip else info.filename
            parts = [p for p in re.split(r"[\\/]+", rel) if p]
            if not parts or any(p in ("..", ".") or ":" in p for p in parts):
                raise OSError(f"The ZIP holds an unsafe path: {info.filename}")
            dest = target.joinpath(*parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
    if not (target / "vpx_dmd_fitter.py").is_file():
        shutil.rmtree(target)
        raise OSError("The ZIP is not a VPX DMD Fitter build (vpx_dmd_fitter.py is missing); nothing was staged.")
    return target


def self_test() -> None:
    import tempfile

    assert version_key("v2026.12.24.3") == (2026, 12, 24, 3) and version_key("2026.12.24.10") > version_key("2026.12.24.9")
    base = FILES_PREFIX
    listing = [
        {"name": "vpx-dmd-fitter-latest.zip", "download_url": base + "vpx-dmd-fitter-latest.zip", "size": 1, "sha": "x"},
        {"name": "vpx-dmd-fitter-v2026.12.24.1-win64-portable.zip", "download_url": base + "vpx-dmd-fitter-v2026.12.24.1-win64-portable.zip", "size": 5, "sha": "a"},
        {"name": "vpx-dmd-fitter-v2026.12.25.2-win64-portable.zip", "download_url": base + "vpx-dmd-fitter-v2026.12.25.2-win64-portable.zip", "size": 7, "sha": "b"},
        {"name": "evil.zip", "download_url": "https://example.com/evil.zip", "size": 1, "sha": "c"},
    ]
    r = check("2026.12.24.1", http=lambda u: listing)
    assert r["status"] == "newer" and r["latest"] == "2026.12.25.2" and r["asset"].endswith("2026.12.25.2-win64-portable.zip"), r
    assert check("2026.12.25.2", http=lambda u: listing)["status"] == "current"

    def boom(u):
        raise OSError("offline")

    assert check("1", http=boom)["status"] == "error"

    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        z = t / "vpx-dmd-fitter-v2026.12.25.2-win64-portable.zip"
        with zipfile.ZipFile(z, "w") as zz:
            zz.writestr("vpxfitter-2026.12.25.2-portable/vpx_dmd_fitter.py", "print(1)")
            zz.writestr("vpxfitter-2026.12.25.2-portable/python/python.exe", "x")
        data = z.read_bytes()
        sha = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()  # noqa: S324

        class Resp:
            def __init__(self, d):
                self.d, self.i = d, 0

            def read(self, n):
                c = self.d[self.i:self.i + n]
                self.i += n
                return c

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        info = {"url": base + z.name, "asset": z.name, "size": len(data), "git_sha": sha}
        got = download(info, t / "dl", opener=lambda u: Resp(data))
        assert got.read_bytes() == data
        try:
            download(dict(info, git_sha="0" * 40), t / "dl2", opener=lambda u: Resp(data))
            raise AssertionError("a wrong hash was accepted")
        except OSError as exc:
            assert "git hash" in str(exc) and not list((t / "dl2").glob("*.part"))
        try:
            download(dict(info, url="https://example.com/x.zip"), t / "dl3")
            raise AssertionError("a foreign url was accepted")
        except OSError:
            pass
        app = t / "app"
        app.mkdir()
        ready = stage(got, app)
        assert (ready / "vpx_dmd_fitter.py").is_file() and (ready / "python" / "python.exe").is_file()
        bad = t / "bad.zip"
        with zipfile.ZipFile(bad, "w") as zz:
            zz.writestr("x/../../evil.txt", "x")
            zz.writestr("x/vpx_dmd_fitter.py", "")
        try:
            stage(bad, app)
            raise AssertionError("an unsafe path was staged")
        except OSError as exc:
            assert "unsafe" in str(exc)
    print("fitter_selfupdate self-test passed")


if __name__ == "__main__":
    self_test()
