"""ffmpeg helpers: probe, sample frames for Claude, render upload-ready files."""
from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".m4v"}

MAX_REEL_SECONDS = 90.0


class MediaError(RuntimeError):
    pass


@dataclass
class Probe:
    kind: str  # photo | video
    width: int
    height: int
    duration: float
    has_audio: bool


def kind_for(name: str) -> str | None:
    ext = Path(name).suffix.lower()
    if ext in PHOTO_EXT:
        return "photo"
    if ext in VIDEO_EXT:
        return "video"
    return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(cmd: list[str], *, capture: bool = True) -> bytes:
    proc = subprocess.run(cmd, capture_output=capture, check=False)
    if proc.returncode != 0:
        tail = (proc.stderr or b"").decode(errors="replace")[-600:]
        raise MediaError(f"{cmd[0]} failed: {tail}")
    return proc.stdout or b""


def probe(path: Path) -> Probe:
    out = _run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    info = json.loads(out)
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise MediaError(f"No image or video stream in {path.name}")
    width, height = int(video["width"]), int(video["height"])
    # Phones store rotation as metadata; swap so we report what a viewer sees.
    rotation = 0
    for sd in video.get("side_data_list", []) or []:
        if "rotation" in sd:
            rotation = int(sd["rotation"])
    if abs(rotation) in (90, 270):
        width, height = height, width
    duration = float(info.get("format", {}).get("duration") or video.get("duration") or 0.0)
    kind = kind_for(path.name) or ("video" if duration > 0.5 else "photo")
    return Probe(
        kind=kind,
        width=width,
        height=height,
        duration=duration if kind == "video" else 0.0,
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


def _frame_at(path: Path, t: float | None, max_side: int) -> bytes:
    scale = f"scale='if(gt(iw,ih),{max_side},-2)':'if(gt(iw,ih),-2,{max_side})'"
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if t is not None:
        cmd += ["-ss", f"{t:.3f}"]
    cmd += ["-i", str(path), "-frames:v", "1", "-vf", scale, "-q:v", "4", "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
    return _run(cmd)


def sample_frames(path: Path, info: Probe, count: int = 8, max_side: int = 768) -> list[tuple[float, bytes]]:
    """Return [(timestamp_seconds, jpeg_bytes)] spread evenly through the clip."""
    if info.kind == "photo":
        return [(0.0, _frame_at(path, None, max_side=1024))]
    n = max(2, min(count, int(info.duration // 1.5) + 2))
    step = info.duration / n
    frames = []
    for i in range(n):
        t = step * (i + 0.5)
        data = _frame_at(path, t, max_side)
        if data:
            frames.append((round(t, 1), data))
    if not frames:
        raise MediaError(f"Could not read any frames from {path.name}")
    return frames


def render_photo(src: Path, dest: Path) -> None:
    """Instagram accepts JPEG only, aspect between 4:5 and 1.91:1. Pad if outside."""
    vf = (
        "scale='min(1440,iw)':-2,"
        "pad='max(iw,ceil(ih*0.8/2)*2)':'max(ih,ceil(iw/1.91/2)*2)':(ow-iw)/2:(oh-ih)/2:color=black"
    )
    _run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(src), "-frames:v", "1", "-vf", vf, "-q:v", "2", str(dest)])


def render_video(src: Path, dest: Path, info: Probe, start: float | None, end: float | None) -> None:
    """H.264/AAC MP4 with faststart, trimmed to Claude's pick and capped at 90s."""
    start = max(0.0, start or 0.0)
    end = min(info.duration, end) if end else info.duration
    if end - start < 1.0:
        start, end = 0.0, info.duration
    length = min(end - start, MAX_REEL_SECONDS)
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}"]
    cmd += [
        "-vf", "scale='min(1080,iw)':-2,fps=30,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high",
    ]
    if info.has_audio:
        cmd += ["-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]
    else:
        cmd += ["-an"]
    cmd += ["-movflags", "+faststart", str(dest)]
    _run(cmd)


def thumbnail(src: Path, dest: Path, info: Probe) -> None:
    t = min(1.0, info.duration / 2) if info.kind == "video" else None
    dest.write_bytes(_frame_at(src, t, max_side=480))


_whisper_model = None


def transcribe(path: Path, info: Probe) -> str | None:
    """Speech to text with faster-whisper if it is installed. Optional."""
    if info.kind != "video" or not info.has_audio:
        return None
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError:
        return None
    global _whisper_model
    if _whisper_model is None:
        _whisper_model = WhisperModel("small", compute_type="int8")
    segments, _ = _whisper_model.transcribe(str(path), vad_filter=True)
    lines = [f"[{s.start:.1f}-{s.end:.1f}] {s.text.strip()}" for s in segments]
    return "\n".join(lines) or None
