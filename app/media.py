"""Video and audio processing: keyframes and transcription.

ON "ALL THE FRAMES". A 10 minute clip at 25 fps is 15 000 frames, and adjacent
frames carry almost no additional information. Extracting all of them costs
storage and GPU time and tells you nothing that a keyframe set does not. So this
does SCENE DETECTION first (ffmpeg's scene filter), and falls back to a fixed
interval sample when a video has no detectable cuts. That is the same
information at roughly 1/500th of the cost. Raise KEYFRAME_MAX if a client
genuinely needs denser coverage.

Transcription uses faster-whisper (CTranslate2, not torch). It runs on CPU by
default because the 4090 on this host is already fully committed to vLLM. For
production, set WHISPER_DEVICE=cuda and give it its own capacity.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from . import config

_WHISPER = None


# ------------------------------------------------------------------- keyframes
def probe_duration(path: str) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", path],
            capture_output=True, text=True, timeout=90)
        return float(json.loads(out.stdout or "{}").get("format", {}).get("duration", 0) or 0)
    except Exception:                                    # noqa: BLE001
        return 0.0


def extract_keyframes(path: str, out_dir: str) -> list[dict[str, Any]]:
    """Scene change keyframes, falling back to interval sampling."""
    os.makedirs(out_dir, exist_ok=True)
    pattern = os.path.join(out_dir, "kf_%04d.jpg")
    try:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-i", path,
             "-vf", f"select='gt(scene,{config.KEYFRAME_SCENE_THRESHOLD})',"
                    f"scale={config.KEYFRAME_WIDTH}:-1",
             "-vsync", "vfr", "-frames:v", str(config.KEYFRAME_MAX),
             "-q:v", "4", pattern],
            capture_output=True, timeout=config.MEDIA_TIMEOUT, check=False)
    except Exception:                                    # noqa: BLE001
        pass

    frames = sorted(Path(out_dir).glob("kf_*.jpg"))
    if not frames:
        duration = probe_duration(path) or 1.0
        every = max(1.0, duration / max(1, min(config.KEYFRAME_MAX, 12)))
        try:
            subprocess.run(
                ["ffmpeg", "-v", "error", "-i", path,
                 "-vf", f"fps=1/{every:.3f},scale={config.KEYFRAME_WIDTH}:-1",
                 "-frames:v", str(config.KEYFRAME_MAX), "-q:v", "4", pattern],
                capture_output=True, timeout=config.MEDIA_TIMEOUT, check=False)
        except Exception:                                # noqa: BLE001
            pass
        frames = sorted(Path(out_dir).glob("kf_*.jpg"))

    return [{"index": i, "path": str(p), "bytes": p.stat().st_size}
            for i, p in enumerate(frames)]


# ---------------------------------------------------------------- transcription
def extract_audio(path: str) -> str | None:
    """16 kHz mono wav, which is what whisper wants."""
    fd, wav = tempfile.mkstemp(suffix=".wav", dir=config.UPLOAD_TMP)
    os.close(fd)
    try:
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", path,
             "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", wav],
            capture_output=True, timeout=config.MEDIA_TIMEOUT)
        if r.returncode != 0 or os.path.getsize(wav) < 1024:
            os.unlink(wav)
            return None
        return wav
    except Exception:                                    # noqa: BLE001
        try:
            os.unlink(wav)
        except OSError:
            pass
        return None


def whisper_available() -> bool:
    if not config.ENABLE_WHISPER:
        return False
    try:
        import faster_whisper                            # noqa: F401
        return True
    except ImportError:
        return False


def _model():
    global _WHISPER
    if _WHISPER is None:
        from faster_whisper import WhisperModel
        _WHISPER = WhisperModel(
            config.WHISPER_MODEL,
            device=config.WHISPER_DEVICE,
            compute_type=config.WHISPER_COMPUTE,
            download_root=config.WHISPER_CACHE)
    return _WHISPER


def transcribe(path: str) -> dict[str, Any]:
    """Returns {text, language, segments, duration}. Never raises."""
    if not whisper_available():
        return {"text": "", "language": None,
                "note": "whisper not enabled in this build"}
    wav = extract_audio(path)
    if not wav:
        return {"text": "", "language": None, "note": "no audio track"}
    try:
        segments, info = _model().transcribe(
            wav, beam_size=1, vad_filter=True,
            condition_on_previous_text=False)
        parts, count = [], 0
        for s in segments:
            parts.append(f"[{s.start:.0f}s] {s.text.strip()}")
            count += 1
            if count >= config.TRANSCRIPT_MAX_SEGMENTS:
                parts.append("... transcript truncated")
                break
        return {"text": "\n".join(parts),
                "language": getattr(info, "language", None),
                "duration": getattr(info, "duration", None),
                "segments": count}
    except Exception as exc:                             # noqa: BLE001
        return {"text": "", "language": None,
                "note": f"transcription failed: {type(exc).__name__}: {exc}"[:300]}
    finally:
        try:
            os.unlink(wav)
        except OSError:
            pass
