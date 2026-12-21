"""Media discovery and settings. No GUI dependency; safe to test independently."""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import time
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Iterable
from media_intelligence import search_match, clean_tags, clean_bookmarks
from settings_safety import backup_settings_once_daily, recover_settings_from_backup
from media_collections import clean_collections
from streamdeck_hotkeys import ACTIONS, BROADCAST_BINDINGS, DEFAULT_BINDINGS, LEGACY_BINDINGS, validated_bindings


def migrate_hotkeys_for_screenshot(value, version: int = 1) -> dict[str, str]:
    """Fix 0.4.4 migration: 0.4.3 already stamped layout version 2.

    Upgrade only untouched 0.4.3 default chords or unassigned actions.
    Do not overwrite user-selected or deliberately disabled shortcuts.
    """
    result = dict(value) if isinstance(value, dict) else {}
    if not isinstance(version, int) or version < 3:
        for action, requested in BROADCAST_BINDINGS.items():
            if action not in result or result.get(action) == LEGACY_BINDINGS[action]:
                result[action] = requested
    # 0.4.7 used F18/F19; the user's physical keyboard sends PgDown/PgUp.
    # Update ONLY these untouched old defaults and preserve custom chords.
    if not isinstance(version, int) or version < 4:
        for action, old in (("frame_back", "F18"), ("frame_forward", "F19")):
            if action not in result or result[action] == old:
                result[action] = DEFAULT_BINDINGS[action]
    return result


def clean_saved_hotkeys(value) -> dict[str, str]:
    """Carry explicit disabled keys through settings validation and relaunch."""
    cleaned = validated_bindings(value)
    if isinstance(value, dict):
        cleaned.update({key: "" for key, raw in value.items()
                        if key in ACTIONS and raw == ""})
    return cleaned

VIDEO_EXTS = frozenset({
    '.mp4', '.mkv', '.mov', '.avi', '.webm', '.m4v', '.wmv', '.mpeg',
    '.mpg', '.ts', '.m2ts', '.mts', '.flv', '.vob', '.3gp', '.mp3',
    '.wav', '.m4a', '.aac', '.flac', '.ogg', '.wma', '.opus',
})
IMAGE_EXTS = frozenset({
    '.jpg', '.jpeg', '.png', '.bmp', '.webp', '.gif', '.tif', '.tiff',
})
SPEED_PRESETS = tuple(round(step / 10, 1) for step in range(5, 21))
MEDIA_EXTS = VIDEO_EXTS | IMAGE_EXTS
SKIP_DIRS = frozenset({'$recycle.bin', 'system volume information', '.git', '__pycache__'})


@dataclass(frozen=True)
class MediaItem:
    path: str
    name: str
    kind: str
    size: int
    added_at: float = 0.0  # Windows filesystem creation timestamp; 0 for legacy entries

    @property
    def folder(self) -> str:
        return str(Path(self.path).parent)


def perceptual_volume(percent: int | float) -> float:
    """Convert UI loudness 0..100 into output amplitude.

    QAudioOutput expects a linear amplitude, while perceived loudness is
    approximately logarithmic. A cubic curve gives useful control below 30%.
    """
    value = max(0.0, min(100.0, float(percent))) / 100.0
    return value ** 3


def media_name_sort_key(item: MediaItem) -> tuple:
    """Sort dotted leading numeric sequences by their integer components.

    1, 1.1, 1.2, 1.10, 2; leading zeros and trailing separators work.
    The nonnumeric suffix breaks ties before the stable full path.
    """
    name = display_media_name(item.name)
    match = re.match(r'^\s*(\d+(?:\.\d+)*)', name)
    if match:
        parts = tuple(int(part) for part in match.group(1).split('.'))
        suffix = name[match.end():].lstrip(' ._-').casefold()
        return (0, parts, suffix, name.casefold(), item.path.casefold())
    return (1, (), name.casefold(), name.casefold(), item.path.casefold())


def display_media_name(name: str) -> str:
    """Human-readable filename without a recognized media extension."""
    base, ext = os.path.splitext(name)
    return base if base and ext.casefold() in MEDIA_EXTS else name

def normalize_path(path: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(os.path.expanduser(path))))


def scan_media(roots: Iterable[str], stop: Callable[[], bool] | None = None,
               progress: Callable[[int], None] | None = None) -> list[MediaItem]:
    """Iterative walk without following folder symlinks/junctions."""
    found: list[MediaItem] = []
    seen_dirs: set[str] = set()
    seen_files: set[str] = set()
    stack = [str(x) for x in roots if x]
    while stack:
        if stop and stop():
            break
        folder = stack.pop()
        canonical = normalize_path(folder)
        if canonical in seen_dirs:
            continue
        seen_dirs.add(canonical)
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if stop and stop():
                        return found
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.casefold() not in SKIP_DIRS:
                                stack.append(entry.path)
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        suffix = os.path.splitext(entry.name)[1].casefold()
                        if suffix not in MEDIA_EXTS:
                            continue
                        file_key = normalize_path(entry.path)
                        if file_key in seen_files:
                            continue
                        stat = entry.stat(follow_symlinks=False)
                        seen_files.add(file_key)
                        found.append(MediaItem(
                            entry.path, entry.name,
                            'photo' if suffix in IMAGE_EXTS else 'video',
                            stat.st_size,
                            getattr(stat, 'st_birthtime', stat.st_ctime),
                        ))
                        if progress and len(found) % 500 == 0:
                            progress(len(found))
                    except (PermissionError, OSError):
                        continue
        except (PermissionError, OSError):
            continue
    found.sort(key=lambda x: (x.name.casefold(), x.path.casefold()))
    return found


def filter_media(items: Iterable[MediaItem], query: str, kind: str = 'all',
                 favorites: set[str] | None = None, favorites_only: bool = False,
                 tags: dict[str, list[str]] | None = None) -> list[MediaItem]:
    tags = tags or {}
    favorites = favorites or set()
    matches = (
        item for item in items
        if (kind == 'all' or item.kind == kind)
        and (not favorites_only or normalize_path(item.path) in favorites)
        and search_match(query, item.name, tags.get(normalize_path(item.path), []))
    )
    return sorted(matches, key=lambda item: (
        normalize_path(item.path) not in favorites,
        item.name.casefold(), item.path.casefold(),
    ))


def should_stop_current_on_selection(current: MediaItem | None, selected: MediaItem | None,
                                     enabled: bool) -> bool:
    """Stop playing live video/audio on deliberate selection of a different file."""
    return bool(enabled and current is not None and selected is not None
                and current.kind == 'video' and current.path != selected.path)


def settings_path() -> Path:
    base = os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_CONFIG_HOME')
    if not base:
        base = str(Path.home() / '.config')
    return Path(base) / 'RGMediaDeck' / 'settings.json'



def persist_first_seen(items: list[MediaItem], database: Path | None = None) -> list[MediaItem]:
    """First discovery time, persisted independently from filesystem creation time.

    Never delete temporarily offline files; a NAS reconnect must retain their
    original library-added timestamps. Existing installations begin tracking
    on their first scan after upgrading.
    """
    if not items:
        return items
    db = database or settings_path().with_name('first_seen.sqlite3')
    db.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.time()
    keys = [normalize_path(item.path) for item in items]
    conn = sqlite3.connect(str(db), timeout=5)
    try:
        conn.execute('CREATE TABLE IF NOT EXISTS first_seen (path TEXT PRIMARY KEY, added REAL NOT NULL)')
        conn.executemany('INSERT OR IGNORE INTO first_seen(path, added) VALUES (?, ?)',
                         ((key, stamp) for key in keys))
        timestamps = {}
        for pos in range(0, len(keys), 500):
            chunk = keys[pos:pos + 500]
            marks = ','.join('?' for _ in chunk)
            timestamps.update(conn.execute(
                f'SELECT path, added FROM first_seen WHERE path IN ({marks})', chunk))
        conn.commit()
    finally:
        conn.close()
    return [replace(item, added_at=timestamps.get(key, stamp))
            for item, key in zip(items, keys)]

def normalize_playback_rate(value) -> float:
    """Snap legacy or malformed user settings to a safe, supported preset."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 1.0
    return min(SPEED_PRESETS, key=lambda speed: abs(speed - value))


def valid_manual_crops(value) -> dict[str, list[float]]:
    """Accept only valid normalized per-file crops from user settings."""
    if not isinstance(value, dict):
        return {}
    accepted = {}
    for key, rect in list(value.items())[:10000]:
        if not isinstance(key, str) or not isinstance(rect, (list, tuple)) or len(rect) != 4:
            continue
        if any(type(x) not in (float, int) or not math.isfinite(x) for x in rect):
            continue
        left, top, right, bottom = [float(x) for x in rect]
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            continue
        if right-left < 0.06 or bottom-top < 0.06:
            continue
        accepted[key] = [left, top, right, bottom]
    return accepted


def load_settings(path: Path | None = None) -> dict:
    p = path or settings_path()
    defaults = {'roots': [], 'favorites': [], 'volume': 80, 'muted': False, 'playback_rate': 1.0, 'auto_crop': True, 'safe_selection': True, 'file_fit_modes': {}, 'file_manual_crops': {}, 'tags': {}, 'bookmarks': {}, 'hover_thumbnails': True, 'collections': {}, 'auto_library_updates': True, 'news_folder': '', 'news_tab_active': False, 'workspace_tab': 0, 'player_side': 'right', 'global_query': '', 'streamdeck_bindings': clean_saved_hotkeys({}), 'hotkeys_layout_version': 4, 'deck_collections': {}, 'quick_slots': [], 'play_history': [], 'news_autoplay': True, 'media_sort': 'name_asc', 'media_kind': 'all', 'media_favorites_only': False, 'media_queries': ['', ''], 'audio_pitch_compensation': True, 'auto_loudness': True, 'audio_file_gains': {}}
    try:
        try:
            data = json.loads(p.read_text(encoding='utf-8'))
        except (ValueError, OSError, UnicodeError):
            data = recover_settings_from_backup(p)
            if data is None:
                return defaults
        if not isinstance(data, dict):
            return defaults
        roots = data.get('roots', [])
        favs = data.get('favorites', [])
        if not isinstance(roots, list) or not isinstance(favs, list):
            return defaults
        volume = data.get('volume', 80)
        if not isinstance(volume, (int, float)):
            volume = 80
        return {
            'news_autoplay': data.get('news_autoplay', True) is not False,
            'audio_pitch_compensation': data.get('audio_pitch_compensation', True) is not False,
            'auto_loudness': data.get('auto_loudness', True) is not False,
            'audio_file_gains': {
                k: v for k, v in list(data.get('audio_file_gains', {}).items())[:10000]
                if isinstance(k, str) and type(v) is int and -20 <= v <= 20
            } if isinstance(data.get('audio_file_gains'), dict) else {},
            'media_sort': data.get('media_sort') if data.get('media_sort') in ('name_asc', 'name_desc', 'date_desc', 'date_asc') else 'name_asc',
            'media_kind': data.get('media_kind') if data.get('media_kind') in ('all', 'video', 'photo') else 'all',
            'media_favorites_only': data.get('media_favorites_only') is True,
            'media_queries': [(x[:180] if isinstance(x, str) else '') for x in (data.get('media_queries', ['', '']) if isinstance(data.get('media_queries'), list) and len(data.get('media_queries')) == 2 else ['', ''])],
            'roots': [x for x in roots if isinstance(x, str)],
            'favorites': [x for x in favs if isinstance(x, str)],
            'volume': max(0, min(100, int(volume))),
            'muted': data.get('muted', False) is True,
            'playback_rate': normalize_playback_rate(data.get('playback_rate', 1.0)),
            'auto_crop': data.get('auto_crop', True) is not False,
            'safe_selection': data.get('safe_selection', True) is not False,
            'file_fit_modes': {k: v for k, v in data.get('file_fit_modes', {}).items()
                               if isinstance(k, str) and v in ('fit', 'fill', 'auto', 'manual')}
                              if isinstance(data.get('file_fit_modes'), dict) else {},
            'tags': {k: clean_tags(v) for k, v in list(data.get('tags', {}).items())[:10000]
                     if isinstance(k, str)}
                    if isinstance(data.get('tags'), dict) else {},
            'bookmarks': clean_bookmarks(data.get('bookmarks', {})),
            'hover_thumbnails': data.get('hover_thumbnails', True) is not False,
            'auto_library_updates': data.get('auto_library_updates', True) is not False,
            'news_folder': data.get('news_folder', '') if isinstance(data.get('news_folder', ''), str) else '',
            'news_tab_active': data.get('news_tab_active', False) is True,
            'workspace_tab': (
                data.get('workspace_tab') if type(data.get('workspace_tab')) is int
                and 0 <= data['workspace_tab'] <= 3 else
                (1 if data.get('news_tab_active') is True else 0)),
            'player_side': (
                data.get('player_side') if data.get('player_side') in ('left', 'right')
                else 'right'),
            'global_query': (
                data.get('global_query', '')[:180]
                if isinstance(data.get('global_query', ''), str) else ''),
            'collections': clean_collections(data.get('collections', {})),
            'quick_slots': [x[:2048] for x in data.get('quick_slots', [])[:8] if isinstance(x, str)] if isinstance(data.get('quick_slots'), list) else [],
            'play_history': [x[:2048] for x in data.get('play_history', [])[:30] if isinstance(x, str)] if isinstance(data.get('play_history'), list) else [],
            'streamdeck_bindings': clean_saved_hotkeys(migrate_hotkeys_for_screenshot(
                data.get('streamdeck_bindings', {}), data.get('hotkeys_layout_version', 1))),
            'hotkeys_layout_version': 4,
            'deck_collections': {key: value for key, value in data.get('deck_collections', {}).items()
                                 if key in ('collection_1', 'collection_2') and isinstance(value, str)}
                                if isinstance(data.get('deck_collections'), dict) else {},
            'file_manual_crops': valid_manual_crops(data.get('file_manual_crops', {})),
        }
    except (ValueError, OSError, UnicodeError):
        return defaults


def save_settings(data: dict, path: Path | None = None) -> None:
    p = path or settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='settings_', suffix='.tmp', dir=p.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
        try:
            backup_settings_once_daily(p)
        except (OSError, ValueError):
            # Backups are best-effort: do not fail an otherwise successful save.
            pass
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
