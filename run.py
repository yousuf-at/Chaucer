#!/usr/bin/env python3
"""Chaucer launcher.

The packaged app is a fixed "shell" (Python, libraries, ffmpeg, Deno, the window)
plus Chaucer's own code, which is kept as plain files so it can be updated
in-app without rebuilding. At start-up this picks which copy of the code to run:

  1. an update installed from Settings → Updates (in the app-data folder), if it's
     newer than the built-in copy and this shell can run it, otherwise
  2. the copy that came with the app.

If an installed update fails to load, it's marked bad and the built-in copy runs.

    python run.py            desktop app
    python run.py --browser  same app in your web browser
"""
import json
import os
import sys
import time
from pathlib import Path

# A windowed (no console) build has no stdout/stderr; anything that prints would crash.
for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))

SHELL_VERSION = 1      # bump when the shell gains libraries/binaries that new code needs

FROZEN = getattr(sys, "frozen", False)
BUNDLED_CODE = Path(sys._MEIPASS) / "app" if FROZEN else Path(__file__).resolve().parent


def _vtuple(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split(".")[:3])
    except ValueError:
        return (0,)


def _data_dir() -> Path:
    from platformdirs import user_data_dir
    return Path(os.environ.get("CHAUCER_DATA") or user_data_dir("Chaucer", appauthor=False, roaming=True))


def _read_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def choose_code_dir() -> Path:
    bundled = _read_json(BUNDLED_CODE / "version.json")
    pointer = _data_dir() / "code" / "current.json"
    cur = _read_json(pointer)
    d = Path(cur.get("dir", ""))
    if (cur and not cur.get("bad") and (d / "chaucer" / "__init__.py").exists()
            and int(cur.get("min_shell", 1)) <= SHELL_VERSION
            and _vtuple(cur.get("version")) > _vtuple(bundled.get("version", "0"))):
        return d
    return BUNDLED_CODE


def _use(code_dir: Path):
    for name in [m for m in sys.modules if m == "chaucer" or m.startswith("chaucer.")]:
        del sys.modules[name]
    sys.path[:] = [p for p in sys.path if p != os.environ.get("CHAUCER_CODE_DIR")]
    sys.path.insert(0, str(code_dir))
    os.environ["CHAUCER_CODE_DIR"] = str(code_dir)


def _mark_bad(code_dir: Path, err: Exception) -> Path:
    """Record the failure and switch back to the previous update, or the built-in code."""
    pointer = _data_dir() / "code" / "current.json"
    cur = _read_json(pointer)
    if cur.get("dir") != str(code_dir):
        return BUNDLED_CODE
    failed = {"version": cur.get("version"), "error": f"{type(err).__name__}: {err}"}
    prev = cur.get("previous") or {}
    if prev.get("dir") and (Path(prev["dir"]) / "chaucer" / "__init__.py").exists():
        pointer.write_text(json.dumps({**prev, "failed_update": failed}, indent=2))
        return Path(prev["dir"])
    pointer.write_text(json.dumps({**cur, "bad": True, "failed_update": failed}, indent=2))
    return BUNDLED_CODE


def _apply_folder_update(code_dir: Path) -> Path:
    """If a newer Chaucer has been extracted into the update folder, install it before opening."""
    try:
        from chaucer import updater
        found = updater.check_folder()["found"]
        if (found and not found["needs_rebuild"] and not found["settling"]
                and not found["already_installed"] and not found["previously_failed"]):
            updater.install(found["path"])
            code_dir = choose_code_dir()
    except Exception:
        pass               # never let an update problem stop Chaucer from opening
    _use(code_dir)
    return code_dir


def _wait_for_port(port: int, timeout: float = 12.0) -> None:
    """After a restart, wait for the previous copy to close so we get the same port back."""
    import socket
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            if os.name != "nt":   # ignore TIME_WAIT leftovers, as the server itself does
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return
            except OSError:
                time.sleep(0.3)


def main():
    os.environ["CHAUCER_SHELL_VERSION"] = str(SHELL_VERSION)
    os.environ["CHAUCER_LAUNCHER"] = "" if FROZEN else str(Path(__file__).resolve())
    if os.environ.pop("CHAUCER_RESTARTED", None):
        _wait_for_port(int(os.environ.get("CHAUCER_PORT_PREFERRED", "8765")))
    code_dir = choose_code_dir()
    _use(code_dir)
    code_dir = _apply_folder_update(code_dir)
    try:
        if "--browser" in sys.argv:
            from chaucer.app import app  # noqa: F401  (import check)
        else:
            from chaucer.desktop import main as desktop_main
            from chaucer.app import app  # noqa: F401  (import check before opening a window)
    except Exception as e:
        if code_dir == BUNDLED_CODE:
            raise
        # Broken update: go back to the previous working version (or the built-in one)
        code_dir = _mark_bad(code_dir, e)
        _use(code_dir)
        try:
            from chaucer.desktop import main as desktop_main  # noqa: F811
            from chaucer.app import app  # noqa: F401,F811
        except Exception:
            _use(BUNDLED_CODE)
            from chaucer.desktop import main as desktop_main  # noqa: F811

    if "--browser" in sys.argv:
        import threading
        import webbrowser

        import uvicorn

        from chaucer.app import app
        from chaucer.config import PORT
        url = f"http://127.0.0.1:{PORT}"
        print(f"\n  Chaucer running at {url}\n")
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
        uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
    else:
        desktop_main()


if __name__ == "__main__":
    main()
