# PyInstaller spec for Chaucer. Build from the project root:
#     pyinstaller packaging/chaucer.spec --noconfirm
# Output: dist/Chaucer/ (Windows/Linux folder app) or dist/Chaucer.app (macOS)
import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
datas = [(os.path.join(ROOT, "web"), "web"), (os.path.join(ROOT, "templates"), "templates")]
binaries = []
hiddenimports = collect_submodules("chaucer") + collect_submodules("uvicorn")

# Packages that load data files or plugins at runtime
for pkg in ("trafilatura", "justext", "courlan", "htmldate", "yt_dlp", "yt_dlp_ejs",
            "imageio_ffmpeg", "webview", "certifi", "tld"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hiddenimports += h
    except Exception:
        pass
# Only the Drive v3 discovery document (the full set is ~100 MB)
datas += [(src, dst) for src, dst in collect_data_files("googleapiclient")
          if not src.endswith(".json") or os.path.basename(src) == "drive.v3.json"]

# Bundled Deno (yt-dlp's JavaScript runtime for YouTube), if the build script fetched it
bin_dir = os.path.join(ROOT, "build", "bin")
if os.path.isdir(bin_dir) and os.listdir(bin_dir):
    datas.append((bin_dir, "bin"))

icon = os.path.join(SPECPATH, "icon.icns" if sys.platform == "darwin" else "icon.ico")

a = Analysis([os.path.join(ROOT, "run.py")], pathex=[ROOT], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports,
             excludes=["tkinter", "matplotlib", "IPython", "pytest", "pandas", "scipy", "cv2", "sklearn", "PyQt5", "PySide2", "PySide6"]
                      + ([] if sys.platform.startswith("linux") else ["PyQt6", "qtpy"]),
             noarchive=False)
# Drop every Google API discovery doc except Drive v3 (the hook adds ~110 MB of them)
a.datas = [d for d in a.datas
           if "discovery_cache/documents" not in d[0].replace("\\", "/") or d[0].endswith("drive.v3.json")]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Chaucer", console=False, icon=icon,
          upx=False, disable_windowed_traceback=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Chaucer", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(coll, name="Chaucer.app", icon=icon, bundle_identifier="app.chaucer.desktop",
                 info_plist={"CFBundleShortVersionString": "0.2.0", "NSHighResolutionCapable": True,
                             "LSMinimumSystemVersion": "11.0"})
