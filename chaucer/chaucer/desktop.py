"""Chaucer desktop app: a native window around the local engine.

The pipeline still runs as a small server on 127.0.0.1 (only this computer can
reach it); the window is the OS's own web view (Edge WebView2 on Windows,
WebKit on macOS). Sign-ins open in your normal browser, because Google and
OpenAI don't allow logging in inside embedded windows.
"""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

os.environ["CHAUCER_DESKTOP"] = "1"

# The packaged app has no console, so sys.stdout/stderr are None. Libraries that
# print or check isatty() (uvicorn does at start-up) would crash: give them a sink.
for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))

import httpx
import uvicorn
import webview

from .config import APP_NAME, DATA_DIR, PORT, TEMPLATES_DIR


def _free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket() as s:
            if os.name != "nt":   # ignore TIME_WAIT leftovers, as the server itself does
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No free port")


class Server(uvicorn.Server):
    _stopped = False

    def install_signal_handlers(self):   # running in a thread
        pass

    def run(self, sockets=None):
        try:
            super().run(sockets)
        finally:
            self._stopped = True


def _reveal(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class Bridge:
    """Functions the page can call as window.pywebview.api.<name>(…)."""

    def __init__(self, base: str):
        self._base = base
        # Underscore names matter: pywebview exposes every public attribute of this
        # object to the page, and walking a window or server object can hang WebView2.
        self._window: webview.Window | None = None
        self._restarting = False
        self._server: "Server | None" = None

    def open_external(self, url: str) -> bool:
        if url.startswith("/"):
            url = self._base + url
        if not re.match(r"^https?://", url):
            return False
        webbrowser.open(url)
        return True

    def save_export(self, path: str) -> dict:
        """Fetch an export from the engine and save it where the user chooses."""
        if not path.startswith("/api/jobs/"):
            return {"ok": False, "error": "bad path"}
        r = httpx.get(self._base + path, timeout=300)
        if r.status_code != 200:
            return {"ok": False, "error": r.text[:300]}
        m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', r.headers.get("content-disposition", ""))
        name = m.group(1) if m else "export"
        ext = Path(name).suffix.lstrip(".") or "bin"
        label = {"docx": "Word document", "zip": "Zip archive"}.get(ext, ext.upper())
        result = self._window.create_file_dialog(webview.SAVE_DIALOG, directory=str(Path.home() / "Documents"),
                                                save_filename=name, file_types=(f"{label} (*.{ext})",))
        if not result:
            return {"ok": False, "cancelled": True}
        dest = Path(result if isinstance(result, str) else result[0])
        if dest.suffix.lower() != "." + ext:
            dest = dest.with_name(dest.name + "." + ext)
        dest.write_bytes(r.content)
        return {"ok": True, "path": str(dest)}

    def pick_files(self, kind: str) -> list[str]:
        types = {
            "videos": ("Videos (*.mp4;*.mov;*.mkv;*.webm;*.m4v;*.avi)",),
            "sources": ("Documents (*.pdf;*.docx;*.txt;*.md;*.html)",),
            "update": ("Chaucer update (*.zip)",),
        }.get(kind, ("All files (*.*)",))
        result = self._window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=kind != "update",
                                                directory=str(Path.home() / "Downloads"), file_types=types)
        return list(result or [])

    def pick_folder(self) -> str:
        result = self._window.create_file_dialog(webview.FOLDER_DIALOG, directory=str(Path.home()))
        return (result[0] if isinstance(result, (list, tuple)) else result) or ""

    def restart(self) -> bool:
        """Relaunch Chaucer (used after installing an update)."""
        from .updater import restart
        self._restarting = True
        # Stop our engine first so the new copy gets the same port straight away.
        if self._server is not None:
            self._server.should_exit = True
            for _ in range(50):
                if not self._server.started or getattr(self._server, "_stopped", False):
                    break
                time.sleep(0.1)
        restart()
        threading.Timer(0.2, self._window.destroy).start()
        return True

    def reveal(self, what: str) -> bool:
        _reveal(TEMPLATES_DIR if what == "templates" else DATA_DIR)
        return True


LOG_DIR = DATA_DIR / "logs"


def _setup_logging() -> Path:
    """Everything that goes wrong is written to <data>/logs/chaucer.log (the app has no console)."""
    import faulthandler
    import logging
    from logging.handlers import RotatingFileHandler
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = LOG_DIR / "chaucer.log"
    handler = RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for name in ("uvicorn", "uvicorn.error", "pywebview"):
        logging.getLogger(name).setLevel(logging.INFO)
    # Hard crashes (native code) still leave a trace.
    global _fault_file
    _fault_file = open(LOG_DIR / "crash.log", "a", encoding="utf-8")
    faulthandler.enable(_fault_file)
    log = logging.getLogger("chaucer")
    sys.excepthook = lambda t, v, tb: log.critical("Uncaught error", exc_info=(t, v, tb))
    threading.excepthook = lambda a: log.critical("Uncaught error in thread %s", a.thread, exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    from .config import code_version
    log.info("Chaucer %s starting (%s, Python %s)", code_version(), sys.platform, sys.version.split()[0])
    return log_file


def _error_page(log_file: Path, detail: str) -> str:
    import html
    return f"""<!doctype html><meta charset=utf-8><body style="font:15px system-ui;max-width:36rem;margin:12vh auto;padding:0 24px;color:#17171a">
<h2>Chaucer couldn't start</h2><p>{html.escape(detail)}</p>
<p>The details are in this file. Please send it along:</p><pre style="background:#f3f3f5;padding:10px;border-radius:8px;white-space:pre-wrap">{html.escape(str(log_file))}</pre>
<p>Your posts and settings are safe.</p></body>"""


_fault_file = None


def main() -> None:
    log_file = _setup_logging()
    import logging
    log = logging.getLogger("chaucer")
    port = _free_port(PORT)
    os.environ["CHAUCER_PORT"] = str(port)
    base = f"http://127.0.0.1:{port}"
    from .app import app   # imported directly (not by string) so the packaged build includes it
    # log_config=None: use Chaucer's own log file, not uvicorn's console logging.
    server = Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None,
                                   log_level="warning", access_log=False))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(300):                       # up to 15 s
        if server.started or server._stopped:
            break
        time.sleep(0.05)
    if not server.started:
        log.error("The local engine did not start on port %s", port)
        webview.create_window(APP_NAME, html=_error_page(log_file, "Its local engine didn't start."), width=720, height=520)
        webview.start(private_mode=False, storage_path=str(DATA_DIR / "webview"))
        return
    log.info("Engine running on %s", base)
    try:   # record where updates are looked for, so "nothing happened" can be explained
        from . import updater
        c = updater.check_folder(settle_seconds=0)
        log.info("Update folder: %s | newer version there: %s", c.get("folder") or "(not set)",
                 (c.get("found") or {}).get("version") or "none")
    except Exception:
        log.exception("Update check failed")

    bridge = Bridge(base)
    bridge._server = server
    window = webview.create_window(APP_NAME, base + "/", js_api=bridge, width=1320, height=880,
                                   min_size=(720, 560), background_color="#f6f4ef", text_select=True)
    bridge._window = window

    def on_closing():
        if bridge._restarting:
            return True
        try:
            running = [j for j in httpx.get(base + "/api/jobs", timeout=3).json()["jobs"] if j["status"] == "running"]
        except Exception:
            running = []
        if running and not window.create_confirmation_dialog(
                "Quit Chaucer?", "A post is still being drafted. If you quit now it stops, "
                                 "and you can retry it from where it stopped next time."):
            return False
        return True

    window.events.closing += on_closing
    webview.start(private_mode=False, storage_path=str(DATA_DIR / "webview"))
    server.should_exit = True


if __name__ == "__main__":
    main()
