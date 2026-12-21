"""Offline-safe audio normalization for RG Media Deck.

FFmpeg remuxes the original video stream unchanged and processes only audio.
Heavy work runs outside Qt's UI thread. Completed files are cached by path,
mtime, length, user gain and processing version. The source is never modified.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Callable

TARGET_LUFS = -16
TRUE_PEAK_DB = -1.5
MAX_CACHE_MB = 4096
AUDIO_VERSION = "loudnorm16-truepeak15-v1"


def normalize_gain(value: object) -> int:
    return int(value) if type(value) is int and -20 <= value <= 20 else 0


def cached_audio_path(source: str, gain_db: int, cache_dir: Path) -> Path:
    path = Path(source)
    stat = path.stat()
    signature = json.dumps((os.path.normcase(os.path.abspath(source)),
                            stat.st_size, stat.st_mtime_ns,
                            normalize_gain(gain_db), AUDIO_VERSION),
                           ensure_ascii=False, separators=(',', ':'))
    digest = hashlib.sha256(signature.encode('utf-8')).hexdigest()
    return cache_dir / (digest + '.mkv')


def prepared_audio_path(source: str, gain_db: int, cache_dir: Path) -> str | None:
    try:
        target = cached_audio_path(source, gain_db, cache_dir)
        if target.is_file() and target.stat().st_size > 0:
            return str(target)
    except (OSError, ValueError):
        pass
    return None


def audio_filter(gain_db: int) -> str:
    gain = normalize_gain(gain_db)
    # Order matters: normalize to the speech target, then apply individual
    # adjustment; limiter catches peaks after manual boost. level=0 prevents
    # ffmpeg alimiter from amplifying everything again.
    return (f'loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK_DB}:LRA=11:linear=false,'
            f'volume={gain}dB,alimiter=limit=0.84:level=0:attack=5:release=60')


def prepare_audio(source: str, gain_db: int, cache_dir: Path,
                  cancelled: Callable[[], bool] = lambda: False,
                  ffmpeg_exe: str | None = None,
                  timeout_seconds: int = 900) -> str | None:
    """Build ready-to-play MKV or return None on failure/cancellation.

    Uses a temporary file then atomic rename: a partially processed video
    must never enter the on-air playlist. Video is stream-copied.
    """
    if cancelled():
        return None
    try:
        target = cached_audio_path(source, gain_db, cache_dir)
        if target.exists() and target.stat().st_size > 0:
            return str(target)
        cache_dir.mkdir(parents=True, exist_ok=True)
        if ffmpeg_exe is None:
            from imageio_ffmpeg import get_ffmpeg_exe
            ffmpeg_exe = get_ffmpeg_exe()
    except (OSError, ValueError, RuntimeError):
        # A NAS source can disappear between selection and preparation.
        return None
    temp = target.with_suffix('.pending.mkv')
    args = [ffmpeg_exe, '-hide_banner', '-loglevel', 'error',
            '-nostdin', '-y', '-i', source, '-map', '0:v:0?',
            '-map', '0:a:0?', '-map', '0:s?',
            '-c:v', 'copy', '-c:s', 'copy', '-c:a', 'aac',
            '-b:a', '192k', '-af', audio_filter(gain_db),
            '-max_muxing_queue_size', '1024', '-f', 'matroska',
            str(temp)]
    proc = None
    try:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        deadline = time.monotonic() + timeout_seconds
        while proc.poll() is None:
            if cancelled() or time.monotonic() > deadline:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
                return None
            time.sleep(0.15)
        if proc.returncode != 0 or not temp.is_file() or temp.stat().st_size == 0:
            return None
        os.replace(temp, target)
        return str(target)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass


def purge_cache(cache_dir: Path, max_bytes: int = MAX_CACHE_MB * 1024 * 1024):
    """Keep bounded local cache, oldest files first, never touch sources."""
    if not cache_dir.is_dir():
        return
    files = []
    for p in cache_dir.glob('*.mkv'):
        try:
            st = p.stat()
            files.append((st.st_mtime, st.st_size, p))
        except OSError:
            pass
    total = sum(size for _, size, _ in files)
    for _, size, path in sorted(files):
        if total <= max_bytes:
            break
        try:
            path.unlink()
            total -= size
        except OSError:
            pass
