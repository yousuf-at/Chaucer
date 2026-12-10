"""Install Chaucer updates from a zip, without rebuilding the app.

An update zip is simply the Chaucer project folder zipped (as you receive it).
It must contain chaucer/__init__.py, web/index.html and version.json side by side.
version.json says which version it is and the oldest app "shell" it can run on:
    {"version": "0.4.0", "min_shell": 1}
Updates are unpacked into <data>/code/<version>/; the launcher (run.py) picks the
newest compatible one at start-up. Your posts, settings and templates aren't touched.
"""
from __future__ import annotations

import io
import json
import os
import time
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

from .config import CODE_DIR, DATA_DIR, code_version

CODE_ROOT = DATA_DIR / "code"
POINTER = CODE_ROOT / "current.json"
REQUIRED = ("chaucer/__init__.py", "chaucer/app.py", "web/index.html", "version.json")


class UpdateError(Exception):
    pass


def _vt(v: str) -> tuple:
    return tuple(int(x) for x in v.split(".")[:3])


def shell_version() -> int:
    return int(os.environ.get("CHAUCER_SHELL_VERSION", "0"))


def _bundled_version() -> str:
    frozen = getattr(sys, "_MEIPASS", None)
    base = Path(frozen) / "app" if frozen else None
    if base is None:
        launcher = os.environ.get("CHAUCER_LAUNCHER")
        base = Path(launcher).parent if launcher else CODE_DIR
    try:
        return json.loads((base / "version.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return "0.0.0"


def status() -> dict:
    ptr = {}
    try:
        ptr = json.loads(POINTER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {
        "version": code_version(),
        "built_in_version": _bundled_version(),
        "running_update": Path(os.environ.get("CHAUCER_CODE_DIR", CODE_DIR)).resolve().is_relative_to(CODE_ROOT.resolve()),
        "shell": shell_version(),
        "can_update": shell_version() > 0,          # launched through run.py / the packaged app
        "installed": None if ptr.get("bad") else ptr.get("version"),
        "failed": ptr.get("failed_update"),
    }


def _zip_folder(folder: Path) -> io.BytesIO:
    """Pack an extracted Chaucer folder the same way as an update zip."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.write(folder / "version.json", "version.json")
        for sub in ("chaucer", "web", "templates"):
            for f in (folder / sub).rglob("*"):
                if f.is_file() and "__pycache__" not in f.parts:
                    z.write(f, f.relative_to(folder).as_posix())
    buf.seek(0)
    return buf


def install(source: str | Path) -> dict:
    """Validate and unpack an update (a zip, or an extracted folder). Takes effect after restart."""
    if shell_version() == 0:
        raise UpdateError("Updates can only be installed when Chaucer is started normally.")
    src = Path(source)
    if src.is_dir():
        src = _project_root(src)
        if src is None:
            raise UpdateError("That folder doesn't contain a Chaucer update.")
        zp = _zip_folder(src)
    elif src.is_file() and zipfile.is_zipfile(src):
        zp = src
    else:
        raise UpdateError("That isn't a zip file or a Chaucer folder.")
    with zipfile.ZipFile(zp) as z:
        names = [n for n in z.namelist() if not n.startswith("__MACOSX/")]
        # Find the folder that holds version.json + chaucer/ (zip may have a top folder or not)
        prefix = None
        for n in names:
            if n.endswith("chaucer/__init__.py") and n.count("/") <= 3:
                cand = n[: -len("chaucer/__init__.py")]
                if all(cand + r in names for r in REQUIRED):
                    prefix = cand
                    break
        if prefix is None:
            raise UpdateError("This zip isn't a Chaucer update (missing chaucer/, web/ or version.json).")
        try:
            meta = json.loads(z.read(prefix + "version.json"))
            new_v, min_shell = str(meta["version"]), int(meta.get("min_shell", 1))
            _vt(new_v)
        except (ValueError, KeyError) as e:
            raise UpdateError(f"version.json in the update is invalid ({e}).")
        if not re.fullmatch(r"\d+\.\d+\.\d+", new_v):
            raise UpdateError(f"Unexpected version number “{new_v}”.")
        if min_shell > shell_version():
            raise UpdateError(
                f"Version {new_v} needs a newer app build (it adds new components). "
                "Rebuild or reinstall Chaucer once with this version; after that, in-app updates work again.")
        if _vt(new_v) <= _vt(code_version()):
            raise UpdateError(f"You already have version {code_version()}; this update is {new_v}.")

        for stale in CODE_ROOT.glob(".*.incoming"):
            shutil.rmtree(stale, ignore_errors=True)
        dest = CODE_ROOT / new_v
        tmp = CODE_ROOT / f".{new_v}.incoming"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        wanted = ("chaucer/", "web/", "templates/", "version.json")
        for n in names:
            rel = n[len(prefix):] if n.startswith(prefix) else None
            if not rel or n.endswith("/") or not rel.startswith(wanted) or "__pycache__" in rel:
                continue
            pp = PurePosixPath(rel)
            if pp.is_absolute() or ".." in pp.parts:
                raise UpdateError("The zip contains unsafe paths.")
            out = tmp / Path(*pp.parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as src, open(out, "wb") as f:
                shutil.copyfileobj(src, f)

    # Catch broken code before switching to it
    for py in (tmp / "chaucer").rglob("*.py"):
        try:
            compile(py.read_bytes(), str(py), "exec")
        except (SyntaxError, ValueError) as e:
            shutil.rmtree(tmp, ignore_errors=True)
            line = f" line {e.lineno}" if getattr(e, "lineno", None) else ""
            raise UpdateError(f"The update has an error in {py.name}{line}: {e}")

    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    running = Path(os.environ.get("CHAUCER_CODE_DIR", CODE_DIR)).resolve()
    previous = ({"version": code_version(), "dir": str(running), "min_shell": shell_version()}
                if running.is_relative_to(CODE_ROOT.resolve()) else None)
    POINTER.write_text(json.dumps({"version": new_v, "dir": str(dest), "min_shell": min_shell,
                                   "previous": previous}, indent=2), encoding="utf-8")
    _prune(keep={new_v, code_version()})
    return {"ok": True, "version": new_v, "previous": code_version()}


# ------------------------------------------------------------ update folder

def _project_root(folder: Path) -> Path | None:
    """The folder itself, or a chaucer/ folder inside it (how Windows "Extract All" lays it out)."""
    for cand in (folder, folder / "chaucer", folder / "Chaucer", folder / "Chaucer" / "chaucer"):
        if all((cand / r).is_file() for r in REQUIRED):
            return cand
    return None


def build_source_dir() -> str:
    """The project folder this app was built from (recorded by the build)."""
    frozen = getattr(sys, "_MEIPASS", None)
    if not frozen:
        return ""
    try:
        return json.loads((Path(frozen) / "build_info.json").read_text(encoding="utf-8")).get("source_dir", "")
    except (OSError, ValueError):
        return ""


def watch_folder() -> str:
    """Where Chaucer looks for extracted updates: your setting, else the folder it was built from."""
    from .config import load_settings
    return (load_settings().get("update_folder") or build_source_dir() or "").strip()


def check_folder(settle_seconds: float = 8.0) -> dict:
    """Is there a newer Chaucer extracted in the update folder?"""
    folder = watch_folder()
    out = {"folder": folder, "found": None}
    if not folder or shell_version() == 0:
        return out
    root = _project_root(Path(folder).expanduser())
    if root is None:
        return out
    if getattr(sys, "_MEIPASS", None) is None and root.resolve() == CODE_DIR.resolve():
        return out   # running from this very folder (development): nothing to install
    try:
        meta = json.loads((root / "version.json").read_text(encoding="utf-8"))
        v, min_shell = str(meta["version"]), int(meta.get("min_shell", 1))
        newer = _vt(v) > _vt(code_version())
    except (OSError, ValueError, KeyError):
        return out
    if not newer:
        return out
    try:
        ptr = json.loads(POINTER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ptr = {}
    # Still being extracted? Unzippers often keep the zip's old timestamps, so also check that
    # the file count and sizes hold still for a moment.
    def snap():
        files = [f for sub in ("chaucer", "web", "templates") for f in (root / sub).rglob("*") if f.is_file()]
        st = [f.stat() for f in files]
        return len(st), sum(x.st_size for x in st), max((x.st_mtime for x in st), default=0)
    first = snap()
    time.sleep(0.7)
    second = snap()
    newest = second[2]
    out["found"] = {
        "version": v, "path": str(root),
        "needs_rebuild": min_shell > shell_version(),
        "already_installed": ptr.get("version") == v and not ptr.get("bad"),
        "settling": first != second or time.time() - newest < settle_seconds,
        "previously_failed": (ptr.get("failed_update") or {}).get("version") == v,
    }
    return out


def install_from_folder() -> dict:
    found = check_folder(settle_seconds=0)["found"]
    if not found:
        raise UpdateError("No newer version found in the update folder.")
    if found["needs_rebuild"]:
        raise UpdateError(f"Version {found['version']} needs a rebuild: run packaging\\build_windows.bat "
                          "(or build_mac.sh) in that folder once.")
    if found["settling"]:
        raise UpdateError("The new version is still being extracted. Try again in a few seconds.")
    if found["already_installed"]:
        return {"ok": True, "version": found["version"], "previous": code_version()}
    return install(found["path"])


def revert() -> dict:
    """Go back to the version built into the app (after restart)."""
    POINTER.unlink(missing_ok=True)
    return {"ok": True, "version": _bundled_version()}


def _prune(keep: set[str]) -> None:
    if not CODE_ROOT.exists():
        return
    for d in CODE_ROOT.iterdir():
        if d.is_dir() and d.name not in keep:
            shutil.rmtree(d, ignore_errors=True)


def restart() -> None:
    """Start a fresh copy of Chaucer; the caller then closes this one."""
    env = dict(os.environ, CHAUCER_RESTARTED="1")
    for k in ("CHAUCER_CODE_DIR", "CHAUCER_PORT", "CHAUCER_DESKTOP"):
        env.pop(k, None)
    launcher = os.environ.get("CHAUCER_LAUNCHER")
    cmd = [sys.executable] if getattr(sys, "frozen", False) or not launcher else [sys.executable, launcher]
    kw = {"env": env, "close_fds": True}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen(cmd, **kw)
