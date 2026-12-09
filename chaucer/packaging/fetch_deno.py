"""Download the Deno binary for this platform into build/bin (bundled into the app for yt-dlp)."""
import io
import platform
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
target = {
    ("Windows", "AMD64"): "x86_64-pc-windows-msvc",
    ("Windows", "ARM64"): "x86_64-pc-windows-msvc",
    ("Darwin", "arm64"): "aarch64-apple-darwin",
    ("Darwin", "x86_64"): "x86_64-apple-darwin",
    ("Linux", "x86_64"): "x86_64-unknown-linux-gnu",
    ("Linux", "aarch64"): "aarch64-unknown-linux-gnu",
}.get((platform.system(), platform.machine()))
if not target:
    sys.exit(f"No Deno build for {platform.system()} {platform.machine()}")
url = f"https://github.com/denoland/deno/releases/latest/download/deno-{target}.zip"
out = ROOT / "build" / "bin"
out.mkdir(parents=True, exist_ok=True)
if any(out.glob("deno*")) and "--force" not in sys.argv:
    sys.exit(print("Deno already downloaded (use --force to refresh)."))
print("Downloading", url)
with urllib.request.urlopen(url) as r:
    zipfile.ZipFile(io.BytesIO(r.read())).extractall(out)
for f in out.iterdir():
    f.chmod(0o755)
print("Deno ready in", out)
