"""Video handling: metadata + transcript, temporary download, frame candidates.

Videos are downloaded (video stream only, capped resolution) into a job-local
temp folder, used to pull frames, and deleted as soon as frame picking ends,
even if something fails. Local files the user points to are never deleted.
"""
from __future__ import annotations

import html
import io
import math
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

def _ffmpeg() -> str:
    """Bundled ffmpeg (imageio-ffmpeg wheel), falling back to one on PATH."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg") or "ffmpeg"


FFMPEG = _ffmpeg()
# Hide the console window that would flash up for each ffmpeg call on Windows.
_NOWIN = {"creationflags": 0x08000000} if os.name == "nt" else {}

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}


@dataclass
class VideoInfo:
    id: str
    url: str
    title: str
    channel: str = ""
    duration: float = 0.0
    local_path: str = ""          # set for user-supplied files (never deleted)
    transcript: list[tuple[float, float, str]] = field(default_factory=list)
    error: str = ""

    def as_dict(self) -> dict:
        return {"id": self.id, "url": self.url, "title": self.title, "channel": self.channel,
                "duration": self.duration, "has_transcript": bool(self.transcript),
                "local": bool(self.local_path), "error": self.error}

    def timestamp_url(self, t: float) -> str:
        if self.local_path or not self.url:
            return ""
        sep = "&" if "?" in self.url else "?"
        return f"{self.url}{sep}t={int(t)}s"


def fmt_ts(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def _js_runtimes() -> dict | None:
    """yt-dlp needs a JavaScript runtime for YouTube. Prefer the one bundled with the app."""
    from .config import SHELL_DIR
    exe = "deno.exe" if os.name == "nt" else "deno"
    bundled = SHELL_DIR / "bin" / exe
    if bundled.exists():
        return {"deno": {"path": str(bundled)}}
    found = {name: {"path": p} for name in ("deno", "node", "bun") if (p := shutil.which(name))}
    return found or None


def js_runtime_name() -> str:
    rt = _js_runtimes()
    return next(iter(rt)) if rt else ""


def _ydl_opts(extra: dict | None = None) -> dict:
    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True,
            "socket_timeout": 30, "retries": 3, "ffmpeg_location": FFMPEG}
    rt = _js_runtimes()
    if rt:
        opts["js_runtimes"] = rt
        opts["remote_components"] = ["ejs:github"]
    if extra:
        opts.update(extra)
    return opts


# ----------------------------------------------------------- transcripts

_TS = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{3})|(\d{2}):(\d{2})[.,](\d{3})")


def _to_sec(s: str) -> float:
    parts = s.replace(",", ".").split(":")
    parts = [float(p) for p in parts]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def parse_vtt(text: str) -> list[tuple[float, float, str]]:
    cues, seen_lines = [], []
    blocks = re.split(r"\n\s*\n", text.replace("\r", ""))
    for b in blocks:
        lines = b.strip().split("\n")
        for i, line in enumerate(lines):
            if "-->" in line:
                a, _, rest = line.partition("-->")
                start, end = _to_sec(a.strip()), _to_sec(rest.strip().split(" ")[0])
                body = " ".join(lines[i + 1:])
                body = html.unescape(re.sub(r"<[^>]+>", "", body)).strip()
                if not body:
                    break
                # YouTube auto-captions repeat the previous line; keep only new text.
                if seen_lines and body.startswith(seen_lines[-1]):
                    body = body[len(seen_lines[-1]):].strip()
                if body and (not seen_lines or body != seen_lines[-1]):
                    cues.append((start, end, body))
                    seen_lines.append(body)
                break
    return cues


def chunk_transcript(cues, seconds: float = 20.0) -> str:
    """Group cues into ~20s lines prefixed with [m:ss] for the model."""
    out, buf, t0 = [], [], None
    for start, _end, txt in cues:
        if t0 is not None and start - t0 >= seconds:
            out.append(f"[{fmt_ts(t0)}] {' '.join(buf)}")
            buf, t0 = [], None
        if t0 is None:
            t0 = start
        buf.append(txt)
    if buf:
        out.append(f"[{fmt_ts(t0 or 0)}] {' '.join(buf)}")
    return "\n".join(out)


def probe(url_or_path: str, vid: str, lang: str = "en") -> VideoInfo:
    p = Path(url_or_path).expanduser()
    if p.exists() and p.suffix.lower() in VIDEO_EXT:
        return VideoInfo(vid, "", p.name, duration=_duration(p), local_path=str(p.resolve()))
    import yt_dlp
    with tempfile.TemporaryDirectory(prefix="bs-subs-") as tmp:
        opts = _ydl_opts({"skip_download": True, "writesubtitles": True, "writeautomaticsub": True,
                          "subtitleslangs": [lang, f"{lang}.*", f"{lang}-orig"], "subtitlesformat": "vtt",
                          "outtmpl": str(Path(tmp) / "%(id)s.%(ext)s")})
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url_or_path, download=True)
        except Exception as e:
            return VideoInfo(vid, url_or_path, url_or_path, error=f"Could not read video: {e}")
        cues = []
        subs = sorted(Path(tmp).glob("*.vtt"), key=lambda f: ("orig" in f.name, len(f.name)))
        manual = [f for f in subs if "-orig" not in f.name]
        for f in (manual or subs)[:1]:
            cues = parse_vtt(f.read_text(encoding="utf-8", errors="replace"))
    return VideoInfo(vid, info.get("webpage_url") or url_or_path, info.get("title") or url_or_path,
                     channel=info.get("channel") or info.get("uploader") or "",
                     duration=float(info.get("duration") or 0), transcript=cues)


def download(v: VideoInfo, dest: Path, max_height: int = 720) -> Path:
    if v.local_path:
        return Path(v.local_path)
    import yt_dlp
    dest.mkdir(parents=True, exist_ok=True)
    fmt = (f"bv*[height<={max_height}][ext=mp4]/bv*[height<={max_height}]/"
           f"b[height<={max_height}]/bv*/b")    # video stream only: no audio needed for frames
    opts = _ydl_opts({"format": fmt, "outtmpl": str(dest / f"{v.id}.%(ext)s")})
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(v.url, download=True)
        path = Path(ydl.prepare_filename(info))
    if not path.exists():
        matches = list(dest.glob(f"{v.id}.*"))
        if not matches:
            raise RuntimeError("Download finished but file not found")
        path = matches[0]
    return path


def cleanup(v: VideoInfo, path: Path | None) -> None:
    """Delete a downloaded video (never a user's local file) and leftovers."""
    if v.local_path or path is None:
        return
    for f in path.parent.glob(f"{v.id}.*"):
        try:
            f.unlink()
        except OSError:
            pass


def _duration(path: Path) -> float:
    try:
        out = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                             timeout=60, **_NOWIN)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", out.stderr)
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    except subprocess.SubprocessError:
        return 0.0


# ----------------------------------------------------------- frames

_N = 32
_DCT = np.array([[np.cos(np.pi * (2 * x + 1) * u / (2 * _N)) for x in range(_N)] for u in range(_N)])


class PHash:
    """Perceptual hash (DCT of a 32×32 greyscale thumbnail). `a - b` = Hamming distance."""
    __slots__ = ("bits",)

    def __init__(self, img: Image.Image):
        g = np.asarray(img.convert("L").resize((_N, _N), Image.LANCZOS), dtype=np.float64)
        low = (_DCT @ g @ _DCT.T)[:8, :8].flatten()
        self.bits = low > np.median(low)

    def __sub__(self, other: "PHash") -> int:
        return int(np.count_nonzero(self.bits != other.bits))


@dataclass
class Frame:
    t: float
    thumb: Image.Image
    score: float
    phash: PHash


def _quality(img: Image.Image) -> float:
    g = np.asarray(img.convert("L"), dtype=np.float32)
    mean = g.mean()
    if mean < 25 or mean > 235:          # near-black / near-white (fades, transitions)
        return 0.0
    if g.std() < 18:                     # flat frames (title cards with no content)
        return 0.0
    lap = (np.abs(4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:])).var()
    return float(math.log1p(lap)) * min(1.0, g.std() / 50)


def sample_window(video: Path, start: float, end: float, max_samples: int = 90) -> list[Frame]:
    """Grab low-res frames across [start, end] with ffmpeg and score them."""
    start = max(0.0, start)
    span = max(1.0, end - start)
    fps = min(2.0, max_samples / span)
    with tempfile.TemporaryDirectory(prefix="bs-frames-") as tmp:
        cmd = [FFMPEG, "-v", "error", "-ss", f"{start:.2f}", "-t", f"{span:.2f}", "-i", str(video),
               "-vf", f"fps={fps:.4f},scale=480:-2", "-q:v", "4", str(Path(tmp) / "f_%05d.jpg")]
        subprocess.run(cmd, check=False, timeout=600, **_NOWIN)
        frames = []
        for i, f in enumerate(sorted(Path(tmp).glob("f_*.jpg"))):
            img = Image.open(f).convert("RGB")
            img.load()
            t = start + i / fps
            frames.append(Frame(t, img, _quality(img), PHash(img)))
    return frames


def pick_diverse(frames: list[Frame], n: int, min_distance: int = 12) -> list[Frame]:
    """Best-scoring frames that don't look alike (perceptual-hash distance)."""
    chosen: list[Frame] = []
    for f in sorted(frames, key=lambda f: f.score, reverse=True):
        if f.score <= 0:
            break
        if all(f.phash - c.phash >= min_distance for c in chosen):
            chosen.append(f)
        if len(chosen) >= n:
            break
    if len(chosen) < n:   # relax similarity if the window is visually uniform
        for f in sorted(frames, key=lambda f: f.score, reverse=True):
            if f.score > 0 and f not in chosen and all(f.phash - c.phash >= 4 for c in chosen):
                chosen.append(f)
            if len(chosen) >= n:
                break
    return sorted(chosen, key=lambda f: f.t)


def contact_sheet(frames: list[Frame], cols: int = 4, cell_w: int = 384) -> bytes:
    """Numbered grid so the vision model can choose by number in one request."""
    rows = math.ceil(len(frames) / cols)
    cell_h = int(cell_w * 9 / 16)
    sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + 4)), "white")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 28)
    except OSError:
        font = ImageFont.load_default()
    for i, f in enumerate(frames):
        im = f.thumb.copy()
        im.thumbnail((cell_w, cell_h))
        x, y = (i % cols) * cell_w, (i // cols) * (cell_h + 4)
        sheet.paste(im, (x + (cell_w - im.width) // 2, y + (cell_h - im.height) // 2))
        label = str(i + 1)
        draw.rectangle([x + 4, y + 4, x + 48, y + 40], fill="black")
        draw.text((x + 12, y + 6), label, fill="yellow", font=font)
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def export_frame(video: Path, t: float, out: Path, max_width: int = 1600, fmt: str = "jpg") -> Path:
    out = out.with_suffix("." + fmt)
    cmd = [FFMPEG, "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
           "-vf", f"scale='min({max_width},iw)':-2"]
    cmd += ["-q:v", "2"] if fmt == "jpg" else ["-quality", "85"]
    subprocess.run(cmd + [str(out)], check=True, timeout=120, **_NOWIN)
    return out
