# PyInstaller spec for Chaucer. Build from the project root:
#     pyinstaller packaging/chaucer.spec --noconfirm
# Output: dist/Chaucer/ (Windows/Linux folder app) or dist/Chaucer.app (macOS)
#
# Layout: the "shell" (Python, every library, ffmpeg, Deno) is compiled in; Chaucer's
# own code ships as plain files in app/ so it can be updated from inside the app.
import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# Chaucer's updatable code → app/
datas = [(os.path.join(ROOT, d), os.path.join("app", d)) for d in ("chaucer", "web", "templates")]
datas.append((os.path.join(ROOT, "version.json"), "app"))
binaries = []

# Everything Chaucer's code might import, so future in-app updates have it available.
hiddenimports = collect_submodules("chaucer")
for pkg in ("uvicorn", "fastapi", "starlette", "pydantic", "pydantic_core", "anyio", "httpx", "httpcore",
            "h11", "multipart", "python_multipart", "jwt", "cryptography", "yaml", "PIL", "numpy",
            "docx", "pypdf", "markdown", "markdown_it", "mdurl", "platformdirs", "google.auth",
            "google_auth_oauthlib", "googleapiclient", "lxml", "charset_normalizer", "dateutil"):
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception:
        pass
for pkg in ("trafilatura", "justext", "courlan", "htmldate", "yt_dlp", "yt_dlp_ejs",
            "imageio_ffmpeg", "webview", "certifi", "tld"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hiddenimports += h
    except Exception:
        pass
# The whole standard library (minus GUI/test bits), so updates can use any of it.
skip_std = {"tkinter", "turtle", "turtledemo", "idlelib", "test", "lib2to3", "ensurepip", "venv", "pydoc_data",
            "msilib", "winsound", "_tkinter", "antigravity", "this"}
for name in sorted(getattr(sys, "stdlib_module_names", ())):
    if name not in skip_std and not name.startswith("_"):
        hiddenimports.append(name)

# Remember which folder this was built from: Chaucer watches it for newly extracted versions.
import json as _json, time as _time
_info = os.path.join(ROOT, "build", "build_info.json")
os.makedirs(os.path.dirname(_info), exist_ok=True)
with open(_info, "w") as _f:
    _json.dump({"source_dir": "" if os.environ.get("CI") else ROOT, "built": _time.strftime("%Y-%m-%d %H:%M")}, _f)
datas.append((_info, "."))

# Bundled Deno (yt-dlp's JavaScript runtime for YouTube), if the build script fetched it
bin_dir = os.path.join(ROOT, "build", "bin")
if os.path.isdir(bin_dir) and os.listdir(bin_dir):
    datas.append((bin_dir, "bin"))

icon = os.path.join(SPECPATH, "icon.icns" if sys.platform == "darwin" else "icon.ico")

a = Analysis([os.path.join(ROOT, "run.py")], pathex=[ROOT], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports,
             excludes=["tkinter", "matplotlib", "IPython", "pytest", "pandas", "scipy", "cv2", "sklearn",
                       "PyQt5", "PySide2", "PySide6"]
                      + ([] if sys.platform.startswith("linux") else ["PyQt6", "qtpy"]),
             noarchive=False)
# Chaucer's modules run from app/ (files), not from the frozen archive
a.pure = [m for m in a.pure if not (m[0] == "chaucer" or m[0].startswith("chaucer."))]
# Drop every Google API discovery doc except Drive v3 (the hook adds ~110 MB of them)
a.datas = [d for d in a.datas
           if "discovery_cache/documents" not in d[0].replace("\\", "/") or d[0].endswith("drive.v3.json")]
a.datas = [d for d in a.datas if "__pycache__" not in d[0]]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Chaucer", console=False, icon=icon,
          upx=False, disable_windowed_traceback=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Chaucer", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(coll, name="Chaucer.app", icon=icon, bundle_identifier="app.chaucer.desktop",
                 info_plist={"CFBundleShortVersionString": "0.4.0", "NSHighResolutionCapable": True,
                             "LSMinimumSystemVersion": "11.0"})
