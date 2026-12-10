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
        self.base = base
        self.window: webview.Window | None = None
        self.restarting = False
        self.server: "Server | None" = None

    def open_external(self, url: str) -> bool:
        if url.startswith("/"):
            url = self.base + url
        if not re.match(r"^https?://", url):
            return False
        webbrowser.open(url)
        return True

    def save_export(self, path: str) -> dict:
        """Fetch an export from the engine and save it where the user chooses."""
        if not path.startswith("/api/jobs/"):
            return {"ok": False, "error": "bad path"}
        r = httpx.get(self.base + path, timeout=300)
        if r.status_code != 200:
            return {"ok": False, "error": r.text[:300]}
        m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', r.headers.get("content-disposition", ""))
        name = m.group(1) if m else "export"
        ext = Path(name).suffix.lstrip(".") or "bin"
        label = {"docx": "Word document", "zip": "Zip archive"}.get(ext, ext.upper())
        result = self.window.create_file_dialog(webview.SAVE_DIALOG, directory=str(Path.home() / "Documents"),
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
        result = self.window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=kind != "update",
                                                directory=str(Path.home() / "Downloads"), file_types=types)
        return list(result or [])

    def restart(self) -> bool:
        """Relaunch Chaucer (used after installing an update)."""
        from .updater import restart
        self.restarting = True
        # Stop our engine first so the new copy gets the same port straight away.
        if self.server is not None:
            self.server.should_exit = True
            for _ in range(50):
                if not self.server.started or getattr(self.server, "_stopped", False):
                    break
                time.sleep(0.1)
        restart()
        threading.Timer(0.2, self.window.destroy).start()
        return True

    def reveal(self, what: str) -> bool:
        _reveal(TEMPLATES_DIR if what == "templates" else DATA_DIR)
        return True


def main() -> None:
    port = _free_port(PORT)
    os.environ["CHAUCER_PORT"] = str(port)
    base = f"http://127.0.0.1:{port}"
    from .app import app   # imported directly (not by string) so the packaged build includes it
    server = Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                   log_level="warning", access_log=False))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)

    bridge = Bridge(base)
    bridge.server = server
    window = webview.create_window(APP_NAME, base + "/", js_api=bridge, width=1320, height=880,
                                   min_size=(960, 640), background_color="#f6f4ef", text_select=True)
    bridge.window = window

    def on_closing():
        if bridge.restarting:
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
