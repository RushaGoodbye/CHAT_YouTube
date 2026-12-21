"""RG Media Deck - local photo/video playout for OBS Studio."""
from __future__ import annotations

import logging
import time
import os
import sys
import subprocess
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QEvent, QModelIndex, QObject, Qt, QThread, QTimer, QUrl, Signal, QSize
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QImageReader, QKeySequence, QPixmap, QShortcut, QPainter, QPen
from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSlider, QMenu, QInputDialog, QSpinBox,
    QSplitter, QStackedWidget, QTabBar, QTabWidget, QTableView, QVBoxLayout, QWidget,
    QHeaderView, QAbstractItemView, QSizePolicy, QStyle, QStyleOptionSlider,
)

import updater
import zip_updates
import update_rollback
from broadcast_guard import BroadcastGuard
from ui_hang_watch import UIHangWatch
from unified_research import normalize_query
from media_intelligence import add_bookmark, clean_tags
from media_search_index import IndexedMediaLibrary
from news_library import combined_roots, in_tab, scoped_count
from news_playlist import next_news_item
from audio_autolevel import (prepare_audio, prepared_audio_path, normalize_gain, purge_cache)
from thumbnails import ThumbnailThread
from hover_preview import MediaHoverPopup
from file_operations import trash_file, rename_file, move_file
from recycle_utils import normalize_recycle_path
from video_fit import Crop, detect_letterbox, stable_crop, fitted_frame_rect, fill_frame_crop
from content_region import detect_content_region
from playback_health import DynamicCropState, PlaybackHealth
from frame_seek import FrameSeekPlanner
from crop_selection import CropSelectionDialog
from media_collections import add_files, remove_file_references, migrate_path
from live_library import RecursiveMediaWatcher, changed_files, keep_offline_entries, unavailable_roots, relocated_path, FileIdentityIndex
from streamdeck_hotkeys import GlobalMediaHotkeys, hotkey_guide, ACTIONS, DEFAULT_BINDINGS, validated_bindings, parse_hotkey
from hotkey_dialog import HotkeyEditor
from mini_keyboard_diagnostics import MiniKeyboardDiagnostics
from maintenance import clean_thumbnail_cache, write_diagnostics, restore_latest_backup

from library import perceptual_volume, media_name_sort_key, persist_first_seen, MediaItem, SPEED_PRESETS, display_media_name, filter_media, load_settings, normalize_path, save_settings, scan_media, settings_path

VERSION = '0.6.2'

STYLE = """
/* RG AUTO EDIT STUDIO inspired production workstation: graphite, YouTube red, restrained blue/yellow */
QWidget { background:#111318; color:#e9edf4; font-family:'Segoe UI'; font-size:13px; }
QMainWindow { background:#0e1014; }
QFrame#Panel { background:#191c22; border:1px solid #303640; border-radius:7px; }
QLineEdit { background:#11151b; border:1px solid #353d48; border-radius:5px; padding:9px 12px; font-size:14px; color:#f4f6fa; selection-background-color:#b71929; }
QLineEdit:focus { background:#151b22; border:1px solid #e63843; }
QPushButton { border:1px solid #3a414d; border-radius:5px; background:#252a32; padding:6px 11px; color:#edf1f7; font-size:12px; font-weight:600; }
QPushButton:hover { background:#323944; border-color:#687586; }
QPushButton:pressed { background:#414957; }
QPushButton:disabled { background:#1b1e23; color:#77818d; border-color:#282e37; }
QPushButton#PlayButton { background:#be1425; border:1px solid #e02c3e; color:#ffffff; font-size:16px; font-weight:700; padding:0; }
QPushButton#PlayButton:hover { background:#dd2034; border-color:#f04b5c; }
QPushButton#PauseButton, QPushButton#StopButton { background:#2b3039; border:1px solid #424c59; font-size:15px; font-weight:700; padding:0; }
QPushButton#MuteButton { background:#29303a; border:1px solid #424c59; font-size:12px; font-weight:600; padding:0 5px; }
QPushButton#MuteButton:checked { background:#741b25; color:#ffffff; border-color:#ee3748; }
QPushButton#SettingsGear { background:#222833; color:#e9edf3; font-size:21px; padding:0; border-color:#36404e; }
QPushButton#SettingsGear:hover { background:#303a48; }
QPushButton#SpeedStep { font-size:15px; font-weight:700; padding:0; }
QTableView { border:0; background:#191c22; alternate-background-color:#20242b; selection-background-color:#713039; selection-color:#ffffff; gridline-color:#2b333d; font-size:13px; outline:0; }
QHeaderView::section { background:#252a33; border:0; border-bottom:2px solid #cc202f; padding:8px; color:#cbd4df; font-weight:700; }
QComboBox { border:1px solid #3c4653; background:#242a33; padding:6px 9px; border-radius:5px; min-width:65px; font-size:12px; }
QComboBox:hover { border-color:#657384; }
QComboBox QAbstractItemView { background:#20262e; color:#f2f4f7; selection-background-color:#8b2331; }
QSlider::groove:horizontal { background:#3c454f; height:5px; border-radius:2px; }
QSlider::sub-page:horizontal { background:#e32636; border-radius:2px; }
QSlider::handle:horizontal { background:#f3f6fa; border:1px solid #f3f6fa; width:13px; margin:-5px 0; border-radius:7px; }
QLabel#Status { color:#a8b5c2; font-size:11px; }
QLabel#SectionTitle { color:#f1f5f9; font-size:13px; font-weight:700; }
QLabel#SelectedFilename { color:#b8c4d0; font-size:12px; }
QCheckBox { spacing:7px; }
QSplitter::handle { background:#0e1014; }
QTabBar { background:transparent; }
QTabBar::tab { background:#222731; border:1px solid #38404a; color:#c2ccd7; padding:10px 20px; margin-right:5px; border-radius:5px; font-weight:700; }
QTabBar::tab:selected { background:#b81729; border-color:#ee3948; color:#ffffff; }
QTabBar::tab:hover:!selected { background:#303945; }
QScrollBar:vertical { background:#16191f; width:9px; margin:1px; }
QScrollBar::handle:vertical { background:#424c58; border-radius:4px; min-height:30px; }
QScrollBar::handle:vertical:hover { background:#647181; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QScrollBar:horizontal { background:#16191f; height:9px; }
QScrollBar::handle:horizontal { background:#424c58; border-radius:4px; min-width:30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width:0; }
QToolTip { background:#29313a; color:#f3f5f7; border:1px solid #596778; padding:5px; }
QMenu { background:#20252d; color:#edf0f5; border:1px solid #3d4653; padding:5px; }
QMenu::item { padding:7px 24px; border-radius:4px; }
QMenu::item:selected { background:#a21c2c; }
QProgressBar { background:#252b34; color:#eef2f7; border:1px solid #38414b; border-radius:4px; text-align:center; }
QProgressBar::chunk { background:#e02033; border-radius:3px; }
"""


def make_button(label: str, callback, name: str = '') -> QPushButton:
    button = QPushButton(label)
    if name:
        button.setObjectName(name)
    button.clicked.connect(callback)
    return button


def human_size(size: int) -> str:
    if size < 1024:
        return f'{size} Б'
    if size < 1024**2:
        return f'{size / 1024:.0f} КБ'
    if size < 1024**3:
        return f'{size / (1024**2):.1f} МБ'
    return f'{size / (1024**3):.1f} ГБ'


def timestamp(ms: int) -> str:
    seconds = max(0, int(ms) // 1000)
    hours, remain = divmod(seconds, 3600)
    minutes, second = divmod(remain, 60)
    return f'{hours:02d}:{minutes:02d}:{second:02d}' if hours else f'{minutes:02d}:{second:02d}'


class ElidedLabel(QLabel):
    """A single-line label that preserves the full text in its tooltip."""
    def __init__(self, initial: str = ''):
        super().__init__('')
        self.full_text = ''
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(95)
        self.setText(initial)

    def setText(self, text: str):
        self.full_text = str(text)
        self.setToolTip(self.full_text)
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(
            self.full_text, Qt.TextElideMode.ElideMiddle, max(30, self.width() - 8)
        ))


class AspectImage(QLabel):
    """Image widget that rescales only the cached original on resize."""
    def __init__(self, placeholder: str = ''):
        super().__init__(placeholder)
        self.pixmap_source: QPixmap | None = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet('background:#05070b; color:#7d8c9a; border-radius:4px;')
        self.setMinimumSize(160, 90)

    def set_file(self, path: str) -> bool:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        dims = reader.size()
        if dims.isValid() and max(dims.width(), dims.height()) > 4096:
            dims.scale(4096, 4096, Qt.AspectRatioMode.KeepAspectRatio)
            reader.setScaledSize(dims)
        pic = reader.read()
        if pic.isNull():
            self.pixmap_source = None
            self.setPixmap(QPixmap())
            self.setText('Не вдалося відкрити зображення')
            return False
        self.pixmap_source = QPixmap.fromImage(pic)
        self._rescale()
        return True

    def clear_image(self, message: str = ''):
        self.pixmap_source = None
        self.setPixmap(QPixmap())
        self.setText(message)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self):
        if self.pixmap_source is not None and not self.pixmap_source.isNull():
            self.setPixmap(self.pixmap_source.scaled(
                self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))


class FitVideoViewport(QWidget):
    """Fixed OBS capture area. Crop only image pixels, NEVER resize the widget.

    QVideoSink supplies video frames and QPainter draws them inside this
    widget's existing rectangle. Thus automatic matte removal cannot grow any
    Qt child window, QSplitter pane or OBS capture region.
    """
    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setStyleSheet('background:#000;')
        self.source_size = (0, 0)
        self.crop = None
        self.auto_crop = True
        self.fit_mode = 'auto'
        self.manual_crop = None
        self.forced_portrait = False
        self._dynamic_crop = DynamicCropState()
        self._image = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def reset_crop(self):
        self.crop = None
        self._dynamic_crop.reset()
        self.source_size = (0, 0)
        self._image = None
        self.update()

    def set_auto_crop(self, enabled):
        self.set_fit_mode('auto' if enabled else 'fit')

    def set_fit_mode(self, mode: str):
        if mode not in ('fit', 'fill', 'auto', 'manual'):
            raise ValueError('Некоректний режим масштабу')
        self.fit_mode = mode
        self.auto_crop = mode == 'auto'
        self.forced_portrait = False
        self.reset_crop()
        if mode == 'manual':
            self.crop = self.manual_crop

    def set_manual_crop(self, crop: Crop):
        if not (0 <= crop.left < crop.right <= 1
                and 0 <= crop.top < crop.bottom <= 1
                and crop.width >= .06 and crop.height >= .06):
            raise ValueError('Некоректний ручний кадр')
        self.manual_crop = crop
        self.fit_mode = 'manual'
        self.auto_crop = False
        self.forced_portrait = False
        self.crop = crop
        self._dynamic_crop.reset()
        self.update()

    def set_forced_portrait(self, enabled: bool):
        self.forced_portrait = bool(enabled)
        self.crop = None
        self._dynamic_crop.reset()
        self._force_portrait_if_possible()
        self.update()

    def _force_portrait_if_possible(self):
        if not self.forced_portrait:
            return
        sw, sh = self.source_size
        if sw > sh > 0:
            active_width = sh * 9 / 16
            x = (sw - active_width) / (2 * sw)
            from video_fit import Crop
            self.crop = Crop(x, 0, 1 - x, 1)
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if self._image is None or self._image.isNull():
            return
        crop = (self.crop if self.forced_portrait or self.fit_mode in ('auto', 'manual')
                else fill_frame_crop(self.width(), self.height(),
                                     self._image.width(), self._image.height())
                if self.fit_mode == 'fill' else None)
        target, source = fitted_frame_rect(self.width(), self.height(),
                                           self._image.width(), self._image.height(), crop)
        from PySide6.QtCore import QRectF
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(QRectF(*target), self._image, QRectF(*source))

    def observe_frame(self, frame):
        if not frame.isValid():
            return
        # Conversion is needed for pixel-space cropping; no separate decoder,
        # and no resize of a GPU-backed QVideoWidget that could escape OBS.
        picture = frame.toImage()
        if picture.isNull():
            return
        self._image = picture
        self.source_size = (picture.width(), picture.height())
        self.update()
        if self.forced_portrait:
            self._force_portrait_if_possible()
            return
        if not self.auto_crop or not self._dynamic_crop.next_frame():
            return
        small = picture.scaled(192, 108, Qt.AspectRatioMode.IgnoreAspectRatio,
                               Qt.TransformationMode.FastTransformation)
        mask = []
        colors = []
        for y in range(small.height()):
            row = []
            rgb_row = []
            for x in range(small.width()):
                c = small.pixelColor(x, y)
                rgb = (c.red(), c.green(), c.blue())
                rgb_row.append(rgb)
                row.append(max(rgb) > 34)
            mask.append(row)
            colors.append(rgb_row)
        # The content-region detector handles title cards or colored captions
        # outside a composited video. Letterbox detection remains a fallback.
        inset = detect_content_region(colors)
        if self._dynamic_crop.observe(inset if inset is not None else detect_letterbox(mask)):
            self.crop = self._dynamic_crop.crop
            self.update()

class MarkedSlider(QSlider):
    """Clickable / draggable timeline with non-interactive amber bookmark ticks."""

    seekRequested = Signal(int)

    def __init__(self, orientation):
        super().__init__(orientation)
        self.markers = []
        self.duration_ms = 0
        self._groove_drag = False

    def _position_for_mouse(self, point) -> int:
        """Map click to timestamp using Qt style groove + handle geometry."""
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        style = self.style()
        groove = style.subControlRect(QStyle.ComplexControl.CC_Slider, option,
                                      QStyle.SubControl.SC_SliderGroove, self)
        handle = style.subControlRect(QStyle.ComplexControl.CC_Slider, option,
                                      QStyle.SubControl.SC_SliderHandle, self)
        if self.orientation() == Qt.Orientation.Horizontal:
            distance = round(point.x() - groove.left() - handle.width() / 2)
            span = max(1, groove.width() - handle.width())
        else:
            distance = round(point.y() - groove.top() - handle.height() / 2)
            span = max(1, groove.height() - handle.height())
        return QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), distance, span, option.upsideDown)

    def mousePressEvent(self, event):
        if (event.button() != Qt.MouseButton.LeftButton or
                not self.isEnabled() or self.maximum() <= self.minimum()):
            super().mousePressEvent(event)
            return
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option,
            QStyle.SubControl.SC_SliderHandle, self)
        if handle.contains(event.position().toPoint()):
            super().mousePressEvent(event)
            return
        self._groove_drag = True
        self.setSliderDown(True)
        position = self._position_for_mouse(event.position())
        self.setSliderPosition(position)
        self.seekRequested.emit(position)
        event.accept()

    def mouseMoveEvent(self, event):
        if not self._groove_drag:
            super().mouseMoveEvent(event)
            return
        position = self._position_for_mouse(event.position())
        if self.sliderPosition() != position:
            self.setSliderPosition(position)
            self.seekRequested.emit(position)
        event.accept()

    def mouseReleaseEvent(self, event):
        if not self._groove_drag or event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        position = self._position_for_mouse(event.position())
        self.setSliderPosition(position)
        self.setSliderDown(False)
        self.seekRequested.emit(position)
        self._groove_drag = False
        event.accept()

    def update_markers(self, markers, duration_ms: int):
        self.markers = [int(mark['ms']) for mark in markers if isinstance(mark, dict) and
                        isinstance(mark.get('ms'), int)]
        self.duration_ms = max(0, int(duration_ms))
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.duration_ms <= 0:
            return
        painter = QPainter(self)
        painter.setPen(QPen(QColor('#e4b354'), 2))
        width = max(1, self.width() - 14)
        for ms in self.markers:
            x = 7 + round(width * max(0, min(1, ms / self.duration_ms)))
            painter.drawLine(x, 0, x, 7)
        painter.end()


class ScanThread(QThread):
    scanned = Signal(object)
    counted = Signal(int)
    def __init__(self, roots: list[str], known_file_ids=None):
        super().__init__()
        self.roots = roots[:]
        self.known_file_ids = dict(known_file_ids or {})
        self.new_file_ids = {}
        self.moved_files = []

    def run(self):
        items = scan_media(self.roots, self.isInterruptionRequested, self.counted.emit)
        if self.isInterruptionRequested():
            return
        # NAS stat() can stall: identify and correlate files on the worker.
        for item in items:
            if self.isInterruptionRequested():
                return
            ident = FileIdentityIndex.identity(item.path)
            if ident is not None:
                self.new_file_ids[ident] = item.path
                old = self.known_file_ids.get(ident)
                if old and normalize_path(old) != normalize_path(item.path) and not os.path.exists(old):
                    self.moved_files.append((old, item.path))
        if not self.isInterruptionRequested():
            self.scanned.emit(items)


class AudioPreparationThread(QThread):
    prepared = Signal(str, str)

    def __init__(self, source: str, gain_db: int, folder: Path):
        super().__init__()
        self.source, self.gain_db, self.folder = source, gain_db, folder

    def run(self):
        output = prepare_audio(
            self.source, self.gain_db, self.folder,
            cancelled=self.isInterruptionRequested)
        self.prepared.emit(self.source, output or '')


class MediaModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.rows: list[MediaItem] = []
        self.headings = ['Тип', 'Назва']

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 2

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.headings[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        item = self.rows[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return [
                ('▣ ФОТО' if item.kind == 'photo' else
                 '♫ АУДІО' if os.path.splitext(item.name)[1].casefold() in
                 {'.mp3', '.wav', '.m4a', '.aac', '.flac', '.ogg', '.wma', '.opus'}
                 else '▶ ВІДЕО'),
                display_media_name(item.name),
            ][index.column()]
        if role == Qt.ItemDataRole.ToolTipRole:
            when = datetime.fromtimestamp(item.added_at).strftime('%d.%m.%Y %H:%M') if item.added_at else 'невідомо'
            return f'{item.path}\nДодано до бібліотеки: {when}'
        if role == Qt.ItemDataRole.ForegroundRole and index.column() == 0:
            return QColor('#69c6ff' if item.kind == 'photo' else
                          '#f3c465' if os.path.splitext(item.name)[1].casefold() in
                          {'.mp3', '.wav', '.m4a', '.aac', '.flac', '.ogg', '.wma', '.opus'}
                          else '#ff717a')
        if role == Qt.ItemDataRole.FontRole and index.column() == 0:
            font = QFont('Segoe UI', 9)
            font.setBold(True)
            return font
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() == 0:
            return Qt.AlignmentFlag.AlignCenter
        return None

    def replace(self, items: list[MediaItem]):
        self.beginResetModel()
        self.rows = items
        self.endResetModel()

    def item_at(self, row: int) -> MediaItem | None:
        return self.rows[row] if 0 <= row < len(self.rows) else None


class PlayerSurface(QWidget):
    """A single fixed OBS surface; next video can be staged muted.

    Old video frame stays visible until the first valid frame from the new
    player. At most ONE QAudioOutput is unmuted at any moment.
    """
    mediaStatusChanged = Signal(object)
    errorOccurred = Signal(object, str)
    positionChanged = Signal(int)
    durationChanged = Signal(int)
    playbackStateChanged = Signal(object)

    def __init__(self):
        super().__init__()
        self._volume = 1.0
        self._output_gain = 1.0
        self._gain_start = 1.0
        self._gain_target = 1.0
        self._gain_started = 0.0
        self._gain_timer = QTimer(self)
        self._gain_timer.setInterval(30)
        self._gain_timer.timeout.connect(self._ramp_gain)
        self._muted = False
        self._playback_rate = 1.0
        self._pitch_compensation = True
        self.player: QMediaPlayer | None = None
        self.audio: QAudioOutput | None = None
        self.current: MediaItem | None = None
        self._staged_item: MediaItem | None = None
        self._staged_player = None
        self._staged_audio = None
        self._staged_sink = None
        self._staged_image = None
        self.frame_seek = FrameSeekPlanner()
        self._last_present_ms = -1_000_000
        self._last_switch_ms = 0
        self._switch_count = 0
        self.setStyleSheet('background:black;')
        self.stack = QStackedWidget()
        self.stack.setStyleSheet('background:black;')
        self.black = QLabel('')
        self.black.setStyleSheet('background:black;')
        self.video_view = FitVideoViewport()
        self.video_sink = QVideoSink(self)
        self.video_sink.videoFrameChanged.connect(self._present_video_frame)
        self.photo = AspectImage()
        for widget in (self.black, self.video_view, self.photo):
            self.stack.addWidget(widget)
        container = QVBoxLayout(self)
        container.setContentsMargins(0, 0, 0, 0)
        container.addWidget(self.stack)
        self._create_player()

    def _present_video_frame(self, frame):
        if not frame.isValid() or self.current is None or self.current.kind != 'video':
            return
        # Qt emits at native 60/120fps. Converting a 4K GPU frame to QImage,
        # scanning its matte and repainting the OBS viewport in the GUI
        # thread on every callback can starve input while switching files.
        # Always keep frame timestamps, but paint at most ~30fps (4K: ~20fps).
        self.frame_seek.observe(frame.startTime(), frame.endTime())
        now = time.monotonic() * 1000
        interval = 50 if frame.width() >= 3200 else 33
        if now - self._last_present_ms < interval:
            return
        self._last_present_ms = now
        self.video_view.observe_frame(frame)
        if self.stack.currentWidget() is not self.video_view:
            self.stack.setCurrentWidget(self.video_view)

    def _wire_player(self, player):
        player.mediaStatusChanged.connect(
            lambda status, source=player: self._emit_current(source, self.mediaStatusChanged, status))
        player.errorOccurred.connect(
            lambda error, description, source=player:
                self._emit_current(source, self.errorOccurred, error, description))
        player.positionChanged.connect(
            lambda position, source=player: self._emit_current(source, self.positionChanged, position))
        player.durationChanged.connect(
            lambda duration, source=player: self._emit_current(source, self.durationChanged, duration))
        player.playbackStateChanged.connect(
            lambda state, source=player: self._emit_current(source, self.playbackStateChanged, state))

    def _create_player(self):
        player = QMediaPlayer(self)
        self.player = player
        player.setVideoSink(self.video_sink)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(self._output_gain)
        self.audio.setMuted(self._muted)
        player.setAudioOutput(self.audio)
        player.setPlaybackRate(self._playback_rate)
        self._configure_pitch_compensation(player)
        self._wire_player(player)

    def _emit_current(self, source, signal, *args):
        if self.player is source:
            signal.emit(*args)

    def _sync_player_metadata(self, source):
        """An already preloaded media source emitted duration before UI connected.

        Replay the current metadata only for the active player, never a retired
        or background player. This keeps timeline range correct on transitions.
        """
        if source is self.player and self.current is not None and self.current.kind == 'video':
            self.durationChanged.emit(max(0, int(source.duration())))
            self.positionChanged.emit(max(0, int(source.position())))

    def _retire(self, player, audio):
        if audio is not None:
            audio.setMuted(True)
            audio.setVolume(0.0)
        if player is not None:
            player.stop()
            player.setSource(QUrl())
            player.setAudioOutput(None)
            player.setVideoOutput(None)
            player.deleteLater()
        if audio is not None:
            audio.deleteLater()

    def _release_player(self):
        old, old_audio = self.player, self.audio
        self.player, self.audio = None, None
        self._retire(old, old_audio)

    def _cancel_staged(self):
        player, audio, sink = self._staged_player, self._staged_audio, self._staged_sink
        self._staged_player = self._staged_audio = self._staged_sink = None
        self._staged_item = self._staged_image = None
        self._retire(player, audio)
        if sink is not None:
            sink.deleteLater()

    def prepare_item(self, item: MediaItem | None):
        """Broadcast-safe selection: do NOT start a second video decoder.

        The old eager preload opened another QMediaPlayer and QAudioOutput on
        every highlighted row. With rapid switches, multiple FFmpeg decoder
        threads kept running while Qt deferred destruction, freezing the UI.
        Keep one playback decoder; selecting files must be cheap and silent.
        """
        if self._staged_player is not None:
            self._cancel_staged()
        return

    def is_prepared(self, item: MediaItem) -> bool:
        return (self._staged_item is not None and
                self._staged_item.path == item.path and
                self._staged_player is not None and
                self._staged_image is not None)

    def _restart_player(self):
        self._release_player()
        self._create_player()

    def set_volume(self, value: float):
        """Smooth audible volume changes without touching the decoder.

        Slider values describe perceived loudness, not linear amplitude.
        Changing the target is cheap even for fast hotkeys / slider drag.
        """
        self._volume = max(0.0, min(1.0, float(value)))
        target = perceptual_volume(self._volume * 100)
        self._gain_target = target
        if self.audio is None:
            self._output_gain = target
            self._gain_timer.stop()
            return
        if abs(self._output_gain - target) < 0.00001:
            self._gain_timer.stop()
            return
        self._gain_start = self._output_gain
        self._gain_started = time.monotonic()
        self._gain_timer.start()

    def _ramp_gain(self):
        if self.audio is None:
            self._gain_timer.stop()
            return
        portion = min(1.0, (time.monotonic() - self._gain_started) / 0.16)
        # Smoothstep prevents an abrupt jump at either end of the ramp.
        ease = portion * portion * (3 - 2 * portion)
        new_gain = self._gain_start + (self._gain_target - self._gain_start) * ease
        if abs(new_gain - self._output_gain) > 0.00001 or portion >= 1:
            self._output_gain = new_gain
            self.audio.setVolume(new_gain)
        if portion >= 1:
            self._output_gain = self._gain_target
            self._gain_timer.stop()

    def set_muted(self, muted: bool):
        self._muted = bool(muted)
        if self.audio is not None:
            self.audio.setMuted(self._muted)

    def _configure_pitch_compensation(self, player):
        # Qt 6.10 supports optional pitch compensation. Some Windows
        # installations expose no setter; never block audio in that case.
        setter = getattr(player, 'setPitchCompensation', None)
        if setter is not None:
            try:
                setter(self._pitch_compensation)
            except (RuntimeError, TypeError, AttributeError):
                pass

    def set_pitch_compensation(self, enabled: bool):
        self._pitch_compensation = bool(enabled)
        if self.player is not None:
            self._configure_pitch_compensation(self.player)

    def set_playback_rate(self, rate: float):
        if rate not in SPEED_PRESETS:
            raise ValueError('Непідтримувана швидкість відтворення')
        rate = float(rate)
        if self._playback_rate == rate:
            return
        self._playback_rate = rate
        if self.player is not None:
            # Only adjust the existing decoder. No stop, play, seek,
            # source reattachment, audio output recreation or black frame.
            self.player.setPlaybackRate(rate)

    def set_position(self, value: int):
        self.frame_seek.sync_external_seek()
        if self.player is not None:
            self.player.setPosition(value)

    def frame_step_target(self, direction: int) -> tuple[int, float] | None:
        if self.current is None or self.current.kind != 'video' or self.player is None:
            return None
        player = self.player
        try:
            metadata = player.metaData()
            self.frame_seek.set_fps(metadata.value(QMediaMetaData.Key.VideoFrameRate))
            for track in player.videoTracks():
                self.frame_seek.set_fps(track.value(QMediaMetaData.Key.VideoFrameRate))
                if self.frame_seek.fps:
                    break
        except (AttributeError, TypeError, RuntimeError, ValueError):
            pass
        target = self.frame_seek.step(direction, player.position(), player.duration())
        return target, self.frame_seek.frame_ms

    def play_item(self, item: MediaItem, source_path: str | None = None):
        """Reuse ONE player/audio/sink instead of retiring and spawning decoders.

        This is intentionally conservative for uninterrupted OBS broadcasting:
        rapid changes do not accumulate QMediaPlayer/FFmpeg worker threads,
        and selecting a file does not trigger decoding.
        """
        if not os.path.isfile(item.path):
            return False
        self._cancel_staged()
        prior_image = self.video_view._image
        self.frame_seek.reset()
        self._last_present_ms = -1_000_000
        self.video_view.forced_portrait = False
        self.video_view.reset_crop()
        if self.player is None:
            self._create_player()
        if self.audio is not None:
            self.audio.setMuted(True)  # no residual sound from previous file
        player = self.player
        if player.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
            player.stop()
        if item.kind == 'photo':
            if not self.photo.set_file(item.path):
                if self.audio:
                    self.audio.setMuted(self._muted)
                return False
            self.current = item
            self.stack.setCurrentWidget(self.photo)
            return True
        # Preserve the old image while the one active decoder loads the next
        # file; the viewport/OBS output remains the same widget and size.
        if prior_image is not None and not prior_image.isNull():
            self.video_view._image = prior_image
            self.video_view.update()
        self.current = item
        self._switch_count += 1
        self._last_switch_ms = time.monotonic() * 1000
        player.setSource(QUrl.fromLocalFile(source_path or item.path))
        player.setPlaybackRate(self._playback_rate)
        if self.audio is not None:
            self.audio.setVolume(self._output_gain)
            self.audio.setMuted(self._muted)
        player.play()
        return True

    def black_out(self):
        self.frame_seek.reset()
        self.current = None
        self._cancel_staged()
        if self.audio is not None:
            self.audio.setMuted(True)
        if self.player is not None:
            self.player.stop()
        self.stack.setCurrentWidget(self.black)
        self.photo.clear_image()
        self.video_view.reset_crop()
        if self.audio is not None:
            self.audio.setMuted(self._muted)

    def shutdown(self):
        self._gain_timer.stop()
        self.frame_seek.reset()
        self.current = None
        self._cancel_staged()
        self.stack.setCurrentWidget(self.black)
        self._release_player()


class UpdateThread(QThread):
    checked = Signal(object)
    downloaded = Signal(object)
    progress = Signal(int)
    failed = Signal(str)

    def __init__(self, action: str, release: dict | None = None):
        super().__init__()
        self.action = action
        self.release = release

    def run(self):
        try:
            if self.action == 'check':
                self.checked.emit(updater.fetch_latest(VERSION))
            else:
                self.downloaded.emit(updater.download_update(
                    self.release, self.progress.emit, self.isInterruptionRequested))
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdatesDialog(QDialog):
    def __init__(self, parent, install_callback):
        super().__init__(parent)
        self.setWindowTitle('Налаштування - ZIP-оновлення RG Media Deck')
        self.setMinimumWidth(520)
        self.release = None
        self.staged = None
        self.worker = None
        self.install_callback = install_callback
        self._checking_safety = False
        layout = QVBoxLayout(self)
        layout.setSpacing(13)
        self.version_info = QLabel(f'Поточна версія: {VERSION}')
        self.version_info.setStyleSheet('font-size:16px; font-weight:700;')
        layout.addWidget(self.version_info)
        self.info = QLabel('Оновлення ZIP без інсталятора. Медіатека, налаштування й OBS не змінюються.')
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.check_btn = make_button('↻ Перевірити оновлення', self.check_updates)
        layout.addWidget(self.check_btn)
        self.download_btn = make_button('⬇ Завантажити ZIP оновлення', self.download)
        self.download_btn.setEnabled(False)
        layout.addWidget(self.download_btn)
        self.install_btn = make_button('✓ Застосувати ZIP та перезапустити', self.install)
        self.install_btn.setEnabled(False)
        layout.addWidget(self.install_btn)
        self.state = QLabel('Не оновлюйте програму під час стріму: показ в OBS тимчасово зупиниться.')
        self.state.setWordWrap(True)
        self.state.setObjectName('Muted')
        layout.addWidget(self.state)
        self.cancel_btn = make_button('Закрити', self.reject)
        layout.addWidget(self.cancel_btn)

    def _work(self, kind: str):
        self.check_btn.setEnabled(False)
        self.download_btn.setEnabled(False)
        self.install_btn.setEnabled(False)
        self.worker = UpdateThread(kind, self.release)
        self.worker.checked.connect(self.on_checked)
        self.worker.downloaded.connect(self.on_downloaded)
        self.worker.progress.connect(lambda p: self.state.setText(f'Завантаження: {p}%'))
        self.worker.failed.connect(self.on_error)
        self.worker.finished.connect(self.on_finished)
        self.worker.start()

    def check_updates(self):
        self.release = None
        self.staged = None
        self.state.setText('Перевіряю GitHub Releases...')
        self._work('check')

    def on_checked(self, release):
        self.release = release
        if release is None:
            self.info.setText(f'Встановлена актуальна версія: {VERSION}')
            self.state.setText('Нових випусків RG Media Deck немає.')
        else:
            self.info.setText(f'Доступна версія {release["version"]}\n' + release.get('notes', '')[:400])
            self.state.setText('Нова версія доступна. Натисніть «Завантажити».')

    def download(self):
        self.state.setText('Завантаження нової версії...')
        self._work('download')

    def on_downloaded(self, outcome):
        self.staged = outcome  # verified downloaded ZIP, SHA256
        self.state.setText('ZIP перевірено (SHA256). Готово до застосування.')

    def on_error(self, message):
        self._checking_safety = False
        self.state.setText('Оновлення не розпочато: ' + message)

    def on_finished(self):
        self.worker = None
        self.check_btn.setEnabled(True)
        self.download_btn.setEnabled(self.release is not None and self.staged is None)
        self.install_btn.setEnabled(self.staged is not None and not self._checking_safety)

    def install(self):
        if not self.staged or not self.release:
            return
        if QMessageBox.question(self, 'Оновлення',
                'Програма закриється, оновиться та запуститься знову. Показ в OBS перерветься.\n'
                'Запускати оновлення?') != QMessageBox.StandardButton.Yes:
            return
        try:
            self.install_callback(self.staged[0], self.staged[1], self.release['version'])
        except Exception as exc:
            QMessageBox.critical(self, 'ZIP-оновлення заблоковано', str(exc))
        else:
            self.accept()

    def reject(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.requestInterruption()
            self.state.setText('Завершую поточну операцію...')
            return
        super().reject()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.roots = list(dict.fromkeys(self.settings['roots']))
        self.news_folder = self.settings['news_folder']
        self.player_side = self.settings['player_side']
        self._current_library_tab = self.settings['workspace_tab'] if self.settings['workspace_tab'] in (0, 1) else 0
        self._library_queries = list(self.settings['media_queries'])
        self._global_query = self.settings['global_query']
        self.favorites = set(normalize_path(x) for x in self.settings['favorites'])
        self.all_media: list[MediaItem] = []
        self.search_index = IndexedMediaLibrary()
        self.selected: MediaItem | None = None
        self.safe_selection = self.settings['safe_selection']
        self.file_fit_modes = dict(self.settings['file_fit_modes'])
        self.file_manual_crops = dict(self.settings['file_manual_crops'])
        self.file_tags = dict(self.settings['tags'])
        self._pitch_compensation = self.settings['audio_pitch_compensation']
        self.auto_loudness = self.settings['auto_loudness']
        self.audio_file_gains = dict(self.settings['audio_file_gains'])
        self._audio_cache = settings_path().parent / 'audio_cache'
        self._audio_thread: AudioPreparationThread | None = None
        self._audio_pending: list[MediaItem] = []
        self.hover_thumbnails = self.settings['hover_thumbnails']
        self.bookmarks = dict(self.settings['bookmarks'])
        self.collections = dict(self.settings['collections'])
        self.auto_library_updates = self.settings['auto_library_updates']
        self._changed_paths = set()
        self._directory_changed = False
        self._pending_moves = []
        self._file_identities = FileIdentityIndex()
        self._known_root_status = tuple(os.path.isdir(r) for r in self._scan_roots())
        self._root_timer = QTimer(self)
        self._root_timer.setInterval(30000)
        self._root_timer.timeout.connect(self._check_root_availability)
        self._root_timer.start()
        self._library_watcher = RecursiveMediaWatcher()
        self._library_watcher.bridge.changed.connect(self._on_external_file_change)
        self._library_watcher.bridge.moved.connect(self._on_external_file_move)
        self._library_timer = QTimer(self)
        self._library_timer.setSingleShot(True)
        self._library_timer.setInterval(1700)
        self._library_timer.timeout.connect(self._apply_external_file_changes)
        self.deck_bindings = {key: self.settings['streamdeck_bindings'].get(key, '') for key in ACTIONS}
        self.deck_collections = dict(self.settings['deck_collections'])
        self._streamdeck = GlobalMediaHotkeys(self._streamdeck_action, self.deck_bindings)
        self._broadcast_guard = BroadcastGuard()
        self._resource_timer = QTimer(self)
        self._resource_timer.setInterval(5000)
        self._resource_timer.timeout.connect(self._check_broadcast_resources)
        self._resource_timer.start()
        self._hover_item = None
        self._thumbnail_thread = None
        self._thumb_hover_timer = QTimer(self)
        self._thumb_hover_timer.setSingleShot(True)
        self._thumb_hover_timer.setInterval(450)
        self._thumb_hover_timer.timeout.connect(self._show_hover_thumbnail)
        self._thumbnail_failures = set()
        self._hover_popup = MediaHoverPopup(self)
        self._playback_health = PlaybackHealth()
        self._ui_hang_watch = None if '--selftest' in sys.argv else UIHangWatch(settings_path().parent)
        self._ui_heartbeat = QTimer(self)
        self._ui_heartbeat.setInterval(1000)
        if self._ui_hang_watch is not None:
            self._ui_heartbeat.timeout.connect(self._ui_hang_watch.tick)
            self._ui_heartbeat.start()
        self._watchdog_timer = QTimer(self)
        self._watchdog_timer.setInterval(2000)
        self._watchdog_timer.timeout.connect(self._check_playback_health)
        self._watchdog_timer.start()
        self.scanner: ScanThread | None = None
        self._pending_rescan = False
        self._last_switch_accepted_ms = -1_000_000
        self._pending_switch_item = None
        self._news_queue: list[MediaItem] = []
        self._news_active_path: str | None = None
        self._news_photo_timer = QTimer(self)
        self._news_photo_timer.setSingleShot(True)
        self._news_photo_timer.setInterval(8000)
        self._news_photo_paused = False
        self._news_photo_remaining_ms = 8000
        self._news_photo_timer.timeout.connect(self._news_photo_finished)
        self._switch_timer = QTimer(self)
        self._switch_timer.setSingleShot(True)
        self._switch_timer.setInterval(160)
        self._switch_timer.timeout.connect(self._flush_pending_switch)
        self._audio_dispatch_timer = QTimer(self)
        self._audio_dispatch_timer.setSingleShot(True)
        self._audio_dispatch_timer.setInterval(1500)
        self._audio_dispatch_timer.timeout.connect(self._dispatch_audio_preparation)
        # Changing speed must never wait for JSON serialization, file writes,
        # backup rotation or NAS storage while a video is on air.
        self._speed_save_timer = QTimer(self)
        self._speed_save_timer.setSingleShot(True)
        self._speed_save_timer.setInterval(700)
        self._speed_save_timer.timeout.connect(self._save)
        self._speed_apply_timer = QTimer(self)
        self._speed_apply_timer.setSingleShot(True)
        self._speed_apply_timer.setInterval(75)
        self._speed_apply_timer.timeout.connect(self._apply_pending_speed)
        self._volume_save_timer = QTimer(self)
        self._volume_save_timer.setSingleShot(True)
        self._volume_save_timer.setInterval(800)
        self._volume_save_timer.timeout.connect(self._save)
        self.setWindowTitle(f'RG MEDIA DECK {VERSION} | Пульт ефіру')
        self.resize(1460, 850)
        self.setMinimumSize(1050, 620)
        self.setStyleSheet(STYLE)
        self._init_ui()
        self._shortcuts()
        if '--selftest' not in sys.argv:
            QApplication.instance().installNativeEventFilter(self._streamdeck)
            self._streamdeck.register()
        if self._scan_roots():
            QTimer.singleShot(250, self.scan)
        else:
            # No folder yet: let the user configure either tab explicitly.
            QTimer.singleShot(250, lambda: self.status.setText(
                'Оберіть папку для ФАКТАЖУ або окрему папку НОВИН.'))

    def _scan_roots(self) -> list[str]:
        """Keep one recursive scan and one watcher for both distinct libraries."""
        return combined_roots(self.roots, self.news_folder)

    def _refresh_news_folder_ui(self):
        if not hasattr(self, 'news_folder_label'):
            return
        text = self.news_folder if self.news_folder else 'Папку новин не обрано'
        self.news_folder_label.setText(text)
        self.news_folder_label.setToolTip(self.news_folder or
            'Оберіть свою папку з новинами; фото й відео з’являться тут')
        self.news_folder_clear.setEnabled(bool(self.news_folder))

    def choose_news_folder(self):
        """Choose a local or NAS news folder without changing main roots."""
        chosen = QFileDialog.getExistingDirectory(
            self, 'Оберіть окрему папку новин (фото й відео)',
            self.news_folder or str(Path.home()))
        if not chosen:
            return
        if self.news_folder and normalize_path(chosen) == normalize_path(self.news_folder):
            return
        self.news_folder = chosen
        self._refresh_news_folder_ui()
        self._known_root_status = tuple(os.path.isdir(root) for root in self._scan_roots())
        self._save()
        self._setup_library_watcher()
        self.scan()

    def clear_news_folder(self):
        if not self.news_folder:
            return
        if QMessageBox.question(self, 'Від’єднати новини',
            'Від’єднати папку новин від RG Media Deck?\n'
            'Жодне фото чи відео на диску не буде видалено.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.news_folder = ''
        self._refresh_news_folder_ui()
        self._known_root_status = tuple(os.path.isdir(root) for root in self._scan_roots())
        self._save()
        self._setup_library_watcher()
        self.scan()

    def switch_library_tab(self, index: int):
        """Only local FACTAGE and NEWS; playback remains independent."""
        if index not in (0, 1) or index == self._current_library_tab:
            return
        self._switch_timer.stop()
        self._pending_switch_item = None
        self._clear_news_playlist()
        self._library_queries[self._current_library_tab] = self.search.text()
        self._current_library_tab = index
        self._thumb_hover_timer.stop()
        self._hover_item = None
        self._hover_popup.hide()
        self.selected = None
        self.preview._cancel_staged()
        from PySide6.QtCore import QSignalBlocker
        with QSignalBlocker(self.search):
            self.search.setText(self._library_queries[index])
        self.news_folder_bar.setVisible(index == 1)
        self.collection_filter.setVisible(index == 0)
        self.news_autoplay.setVisible(index == 1)
        self.search.setPlaceholderText(
            '🔎 Пошук у НОВИНАХ: фото, відео, теги...' if index == 1
            else '🔎 Пошук у ФАКТАЖІ...')
        self.apply_filter()
        self._save()

    def set_player_side(self, side: str):
        if side not in ('left', 'right'):
            raise ValueError('Player position must be left or right')
        if side == self.player_side:
            return
        splitter = self.main_splitter
        # Reparenting PlayerSurface is forbidden: OBS window remains the same.
        # QSplitter moves its existing child panel without rebuilding media.
        if side == 'left':
            splitter.insertWidget(0, self.player_panel)
            splitter.setSizes([920, 520])
        else:
            splitter.insertWidget(0, self.library_panel)
            splitter.setSizes([520, 920])
        self.player_side = side
        self.status.setText('Плеєр ' + ('ліворуч' if side == 'left' else 'праворуч'))
        self._save()

    def play_media_search_result(self, path: str):
        """A double-click on a local search hit is the only playout action."""
        found = next((item for item in self.all_media
                      if normalize_path(item.path) == normalize_path(path)), None)
        if found is None:
            self.status.setText('Файл більше недоступний; оновіть медіатеку.')
            return
        self.selected = found
        self.play_selected()
        self.preview_stack.setCurrentIndex(0)

    def _refresh_collections(self):
        """Update compact filter in place, preserving the active collection."""
        current = self.collection_filter.currentData() if self.collection_filter.count() else ''
        self.collection_filter.blockSignals(True)
        self.collection_filter.clear()
        self.collection_filter.addItem('Усі добірки', '')
        for name in sorted(self.collections, key=str.casefold):
            self.collection_filter.addItem(name, name)
        idx = self.collection_filter.findData(current)
        self.collection_filter.setCurrentIndex(max(0, idx))
        self.collection_filter.blockSignals(False)

    def add_selected_to_collection(self, items):
        if not items:
            return
        options = ['＋ Нова добірка...'] + sorted(self.collections, key=str.casefold)
        selected, ok = QInputDialog.getItem(self, 'Додати до добірки',
                                             'Тематична добірка:', options, 0, False)
        if not ok:
            return
        if selected == options[0]:
            selected, ok = QInputDialog.getText(self, 'Нова добірка', 'Назва добірки:')
            if not ok or not selected.strip():
                return
        try:
            self.collections = add_files(self.collections, selected,
                                         [item.path for item in items])
        except ValueError as exc:
            QMessageBox.warning(self, 'Некоректна добірка', str(exc))
            return
        self._save()
        self._refresh_collections()
        self.status.setText(f'Додано до добірки «{selected}»: {len(items)} файлів')

    def manage_collections(self):
        if not self.collections:
            QMessageBox.information(self, 'Добірки',
                'Добірок поки немає. Правий клік по файлу → Додати до добірки.')
            return
        names = sorted(self.collections, key=str.casefold)
        name, ok = QInputDialog.getItem(self, 'Тематичні добірки',
            'Оберіть добірку для відкриття або видалення:', names, 0, False)
        if not ok:
            return
        question = QMessageBox(self)
        question.setWindowTitle(f'Добірка: {name}')
        question.setText(f'{len(self.collections[name])} файлів. Оригінали залишаються на диску.')
        open_btn = question.addButton('Показати', QMessageBox.ButtonRole.ActionRole)
        delete_btn = question.addButton('Видалити добірку', QMessageBox.ButtonRole.DestructiveRole)
        question.addButton('Скасувати', QMessageBox.ButtonRole.RejectRole)
        question.exec()
        if question.clickedButton() == open_btn:
            self.collection_filter.setCurrentIndex(self.collection_filter.findData(name))
        elif question.clickedButton() == delete_btn:
            if QMessageBox.question(self, 'Видалити добірку',
                 f'Видалити добірку «{name}»? Відео на диску залишаться.',
                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                 QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                self.collections.pop(name, None)
                self._save()
                self._refresh_collections()
                self.apply_filter()

    def _setup_library_watcher(self):
        self._library_watcher.stop()
        if not self.auto_library_updates or not self._scan_roots():
            return
        try:
            errors = self._library_watcher.start(self._scan_roots())
        except (OSError, RuntimeError) as exc:
            errors = [str(exc)]
        if errors:
            logging.warning('Folder watcher: %s', '; '.join(errors))

    def _on_external_file_change(self, path, directory):
        if not self.auto_library_updates:
            return
        if directory:
            self._directory_changed = True
        elif path:
            self._changed_paths.add(path)
        self._library_timer.start()

    def _apply_external_file_changes(self):
        if self.scanner and self.scanner.isRunning():
            self._library_timer.start(2000)
            return
        paths, full = self._changed_paths, self._directory_changed
        self._changed_paths, self._directory_changed = set(), False
        # Migrate names BEFORE a directory rescan; otherwise old paths vanish
        # before their tags, bookmarks and collections can be rebound.
        for src, dst, is_dir in self._pending_moves:
            if is_dir:
                for media in list(self.all_media):
                    new_path = relocated_path(media.path, src, dst)
                    if new_path and os.path.isfile(new_path):
                        self._migrate_metadata(media.path, new_path)
            elif os.path.isfile(dst):
                self._migrate_metadata(src, dst)
        self._pending_moves.clear()
        if full or len(paths) > 300:
            self.scan()
            return
        if not paths:
            return
        for path in paths:
            prev = self._file_identities.match_new_file(path)
            if prev:
                self._migrate_metadata(prev, path)
        updated = changed_files(self.all_media, paths, self._scan_roots())
        if updated != self.all_media:
            self.all_media = updated
            # Incremental file change must not trigger thousands of UI-thread
            # file stats on the NAS.
            for path in paths:
                if os.path.isfile(path):
                    self._file_identities.update_moved(path, path)
            self.search_index = IndexedMediaLibrary(self.all_media, self.file_tags)
            self.apply_filter()
            self.status.setText(f'Файли оновлено автоматично: {len(paths)} змін')

    def _on_external_file_move(self, source: str, dest: str, directory: bool):
        if not self.auto_library_updates:
            return
        self._pending_moves.append((source, dest, directory))
        if directory:
            self._directory_changed = True
        else:
            self._changed_paths.update((source, dest))
        self._library_timer.start()

    def _migrate_metadata(self, old_path: str, new_path: str):
        old, new = normalize_path(old_path), normalize_path(new_path)
        if old == new:
            return
        if old in self.favorites:
            self.favorites.discard(old)
            self.favorites.add(new)
        for field in ("file_tags", "bookmarks", "file_fit_modes", "file_manual_crops"):
            table = getattr(self, field)
            if old in table and new not in table:
                table[new] = table.pop(old)
            elif old in table:
                table.pop(old, None)
        self.collections = migrate_path(self.collections, old, new)
        self._save()

    def _check_root_availability(self):
        now = tuple(os.path.isdir(root) for root in self._scan_roots())
        if now != self._known_root_status:
            self._known_root_status = now
            self.status.setText("Змінився доступ до дисків. Оновлюю медіатеку, метадані збережені.")
            self.scan()

    def _check_broadcast_resources(self):
        self._broadcast_guard.sample()
        if not self._broadcast_guard.can_preload():
            self.preview._cancel_staged()
        now = time.monotonic()
        if not hasattr(self, "_last_state_written") or now-self._last_state_written > 15:
            self._last_state_written = now
            player = self.preview.player
            current = self.preview.current
            state = ("photo" if current and current.kind == "photo" else
                     "playing" if player and current and
                        player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                     else "paused" if current else "stopped")
            try:
                self._broadcast_guard.write_state(settings_path().parent, state,
                                                   current.path if current else "")
            except OSError:
                pass

    def configure_streamdeck(self):
        """Edit every shortcut in one place. Changes take effect immediately."""
        dialog = HotkeyEditor(self.deck_bindings, self)
        dialog.setStyleSheet(STYLE)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.bindings is None:
            return
        # Explicit blank entries preserve disabled shortcuts across restarts.
        self.deck_bindings = {key: dialog.bindings.get(key, "") for key in ACTIONS}
        self._streamdeck.configure(self.deck_bindings)
        self._save()
        if self._streamdeck.errors:
            QMessageBox.warning(self, "Гарячі клавіші: конфлікти з Windows або OBS",
                                "\n".join(self._streamdeck.errors))
        else:
            self.status.setText("Гарячі клавіші збережені. Кнопки Stream Deck активні.")

    def configure_deck_collections(self):
        for action in ("collection_1", "collection_2"):
            names = sorted(self.collections, key=str.casefold)
            if not names:
                QMessageBox.information(self, "Stream Deck",
                    "Створіть хоча б одну тематичну добірку.")
                return
            selected = self.deck_collections.get(action, names[0])
            index = names.index(selected) if selected in names else 0
            chosen, ok = QInputDialog.getItem(
                self, "Stream Deck — тематична добірка",
                ACTIONS[action], names, index, False)
            if not ok:
                return
            self.deck_collections[action] = chosen
        self._save()
        self.status.setText("Обидві тематичні кнопки Stream Deck налаштовано.")

    def restore_previous_app(self):
        candidate = update_rollback.verified_saved_rollback()
        if not candidate:
            QMessageBox.information(self, "Відкат версії",
                                    "Немає збереженого перевіреного попереднього інсталятора.")
            return
        old_version, old_installer, digest = candidate
        if updater.version_tuple(old_version) >= updater.version_tuple(VERSION):
            QMessageBox.warning(self, "Відкат версії", "Попередня версія не старша за поточну.")
            return
        if self.preview.current or self.scanner and self.scanner.isRunning():
            QMessageBox.warning(self, "Відкат версії",
                                "Зупиніть ефір та дочекайтесь завершення сканування.")
            return
        if QMessageBox.question(
                self, "Відновити версію",
                f"Повернути RG Media Deck {old_version}? Програма закриється. "
                "Медіафайли залишаться на диску.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        if not updater.verify_checksum(old_installer, digest):
            QMessageBox.critical(self, "Відкат заблоковано", "SHA256 не збігається.")
            return
        subprocess.Popen(
            [str(old_installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
             "/CLOSEAPPLICATIONS"],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            close_fds=True)
        QTimer.singleShot(0, self.close)

    def _streamdeck_action(self, action: str):
        """Invoked only from a registered Windows global hotkey."""
        if action == 'start':
            self.start_playback()
        elif action == 'pause':
            self.pause_playback()
        elif action == 'speed_up':
            self.step_speed(1)
        elif action == 'speed_down':
            self.step_speed(-1)
        elif action == 'speed_normal':
            self.reset_speed()
        elif action == 'frame_back':
            self.step_frame(-1)
        elif action == 'frame_forward':
            self.step_frame(1)
        elif action == 'volume_down':
            self.step_volume(-5)
        elif action == 'volume_up':
            self.step_volume(5)
        elif action == 'play_pause':
            self.toggle_preview()
        elif action == 'stop':
            self.stop_playback()
        elif action == 'mute':
            self.toggle_mute()
        elif action == 'play_selected':
            self.play_selected()
        elif action in ('collection_1', 'collection_2'):
            name = self.deck_collections.get(action)
            if name in self.collections:
                self.collection_filter.setCurrentIndex(self.collection_filter.findData(name))
                if self.model.rowCount() > 0:
                    self.table.selectRow(0)
                    if self.safe_selection:
                        self.play_selected()
            else:
                self.status.setText('Виберіть добірку для цієї клавіші через ⚙')
        elif action == 'next_media':
            row = self.table.currentIndex().row()
            next_row = 0 if row < 0 else row + 1
            if next_row < self.model.rowCount():
                self.table.selectRow(next_row)
                if self.safe_selection:
                    self.play_selected()

    def open_settings(self):
        dialog = UpdatesDialog(self, self._install_update)
        dialog.setStyleSheet(STYLE)
        dialog.exec()

    def open_actions_menu(self):
        """All previously top-row controls are now near the favorite button."""
        menu = QMenu(self)
        player_position = menu.addMenu('⇄ Розташування вікна плеєра')
        place_left = player_position.addAction('Плеєр ліворуч')
        place_left.setCheckable(True)
        place_left.setChecked(self.player_side == 'left')
        place_right = player_position.addAction('Плеєр праворуч')
        place_right.setCheckable(True)
        place_right.setChecked(self.player_side == 'right')

        menu.addSeparator()
        news_add = menu.addAction('📰 Вказати папку НОВИН...')
        add = menu.addAction('＋ Додати папку...')
        folders = menu.addAction('▣ Папки медіатеки...')
        refresh = menu.addAction('↻ Оновити медіатеку (F5)')
        collection_editor = menu.addAction('▣ Тематичні добірки...')
        auto_sync = menu.addAction('Автооновлення файлів у папках')
        auto_sync.setCheckable(True)
        auto_sync.setChecked(self.auto_library_updates)
        menu.addSeparator()
        auto = menu.addAction('Автоматично прибирати чорні поля (Z)')
        auto.setCheckable(True)
        auto.setChecked(self.preview.video_view.fit_mode == 'auto')
        mode_menu = menu.addMenu('Масштабування поточного відео')
        mode_actions = {}
        for value, title in [('fit', 'Вписати (не обрізати)'),
                             ('fill', 'Заповнити (може обрізати краї)'),
                             ('auto', 'Авто-контент (основний відеоблок)')]:
            action = mode_menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(self.preview.video_view.fit_mode == value)
            mode_actions[action] = value
        manual_action = menu.addAction('▣ Виділити основний відеокадр мишею...')
        menu.addSeparator()
        thumbs = menu.addAction('Мініатюри при наведенні (диск)')
        thumbs.setCheckable(True)
        thumbs.setChecked(self.hover_thumbnails)
        retry = menu.addAction('↻ Повторити поточне відео після збою')
        retry.setEnabled(bool(self.preview.current and self.preview.current.kind == 'video'))
        safe = menu.addAction('Безпечний вибір: один клік не змінює ефір')
        safe.setCheckable(True)
        safe.setChecked(self.safe_selection)
        menu.addSeparator()
        maintenance_menu = menu.addMenu('Діагностика та відновлення')
        report_action = maintenance_menu.addAction('Зберегти звіт діагностики (ZIP)')
        clear_cache = maintenance_menu.addAction('Очистити старі мініатюри')
        restore_settings = maintenance_menu.addAction('Відновити останню копію налаштувань')
        deck_action = menu.addAction('⌨ Stream Deck: глобальні клавіші')
        deck_setup = menu.addAction('⌨ Гарячі клавіші — додати / змінити...')
        keyboard_test = menu.addAction('⌨ Перевірити mini keyboard (F17, F9, +/-)')
        deck_collections = menu.addAction('⌨ Stream Deck — призначити добірки...')
        rollback_action = maintenance_menu.addAction('Повернути попередню версію програми...')
        rollback_status_action = maintenance_menu.addAction('Стан останнього оновлення')
        help_action = menu.addAction('⌨ Гарячі клавіші (F1)')
        updates = menu.addAction('⚙ Налаштування та оновлення програми...')
        choice = menu.exec(self.settings_btn.mapToGlobal(self.settings_btn.rect().bottomLeft()))
        if choice == place_left:
            self.set_player_side('left')
        elif choice == place_right:
            self.set_player_side('right')
        elif choice == news_add:
            self.choose_news_folder()
        elif choice == add:
            self.add_folder()
        elif choice == folders:
            self.manage_folders()
        elif choice == refresh:
            self.scan()
        elif choice == collection_editor:
            self.manage_collections()
        elif choice == auto_sync:
            self.auto_library_updates = auto_sync.isChecked()
            self._save()
            self._setup_library_watcher()
            self.status.setText('Автооновлення медіатеки увімкнено' if self.auto_library_updates else
                                'Автооновлення медіатеки вимкнено')
        elif choice == auto:
            self.set_auto_crop(auto.isChecked())
        elif choice in mode_actions:
            self.set_fit_mode(mode_actions[choice])
        elif choice == manual_action:
            self.select_manual_crop()
        elif choice == thumbs:
            self.hover_thumbnails = thumbs.isChecked()
            if not self.hover_thumbnails:
                self._thumb_hover_timer.stop()
                self._hover_popup.hide()
            self._save()
            self.status.setText('Мініатюри увімкнено' if self.hover_thumbnails else 'Мініатюри вимкнено для економії диска')
        elif choice == retry:
            self.retry_live_video()
        elif choice == safe:
            self.safe_selection = safe.isChecked()
            self._save()
            self.status.setText('Безпечний вибір увімкнено' if self.safe_selection else
                                'Автозапуск при виборі файлу увімкнено')
        elif choice == report_action:
            try:
                result = write_diagnostics(version=VERSION, file_count=len(self.all_media))
                self.status.setText(f'Звіт створено: {result}')
                if os.name == 'nt':
                    subprocess.Popen(['explorer.exe', '/select,', str(result)])
            except OSError as exc:
                QMessageBox.warning(self, 'Помилка діагностики', str(exc))
        elif choice == clear_cache:
            try:
                deleted, freed = clean_thumbnail_cache(settings_path().parent / 'thumbnails')
                self.status.setText(f'Кеш мініатюр очищено: {deleted} файлів, {freed // 1024 // 1024} МБ')
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, 'Помилка кешу', str(exc))
        elif choice == restore_settings:
            if QMessageBox.question(self, 'Відновити налаштування',
                'Замінити поточні налаштування останньою резервною копією? '
                'Перезапустіть програму після відновлення.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                if restore_latest_backup():
                    self.status.setText('Налаштування відновлено. Перезапустіть RG Media Deck.')
                else:
                    QMessageBox.information(self, 'Резервні копії', 'Збережених копій не знайдено.')
        elif choice == deck_setup:
            self.configure_streamdeck()
        elif choice == keyboard_test:
            dialog = MiniKeyboardDiagnostics(self._streamdeck, self)
            dialog.setStyleSheet(STYLE)
            dialog.exec()
        elif choice == deck_collections:
            self.configure_deck_collections()
        elif choice == rollback_status_action:
            QMessageBox.information(self, 'Перевірка оновлення', update_rollback.rollback_status())
        elif choice == rollback_action:
            self.restore_previous_app()
        elif choice == deck_action:
            QMessageBox.information(self, 'Stream Deck',
                ('У Stream Deck виберіть дію Hotkey:\n' + hotkey_guide(self.deck_bindings)
                 + ('\n\nКонфлікти:\n' + '\n'.join(self._streamdeck.errors)
                    if self._streamdeck.errors else '\n\nКомбінації діють навіть з відкритим OBS.')))
        elif choice == help_action:
            self.shortcuts_help()
        elif choice == updates:
            self.open_settings()

    def _install_update(self, staged: Path, sha256: str, version: str):
        if self.scanner and self.scanner.isRunning():
            raise RuntimeError('Зачекайте завершення сканування')
        if self.preview.current is not None:
            raise RuntimeError('Зупиніть показ відео в OBS перед ZIP-оновленням')
        # Validates SHA256, ZIP entry paths, package version and decompression
        # limits before exiting the app. On-disk directory swap + rollback
        # happens only after current process exits.
        command = zip_updates.prepare_zip_command(Path(staged), sha256, version)
        subprocess.Popen(command, cwd=str(updater.update_folder()),
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                         close_fds=True)
        QTimer.singleShot(0, self.close)

    def _panel(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName('Panel')
        return frame

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 8)
        root.setSpacing(8)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        self.main_splitter = split
        root.addWidget(split, 1)

        left = self._panel()
        self.library_panel = left
        lv = QVBoxLayout(left)
        lv.setContentsMargins(11, 11, 11, 9)
        lv.setSpacing(8)
        heading = QLabel('ФАКТАЖ ПРОЄКТУ РАША ГУДБАЙ')
        heading.setObjectName('SectionTitle')
        lv.addWidget(heading)
        self.library_tabs = QTabBar()
        self.library_tabs.addTab('ФАКТАЖ')
        self.library_tabs.addTab('📰 НОВИНИ')
        self.library_tabs.setExpanding(True)
        self.library_tabs.setCurrentIndex(self._current_library_tab)
        lv.addWidget(self.library_tabs)
        self.left_stack = QStackedWidget()
        self.local_content = QWidget()
        local_v = QVBoxLayout(self.local_content)
        local_v.setContentsMargins(0, 0, 0, 0)
        local_v.setSpacing(7)
        self.left_stack.addWidget(self.local_content)
        lv.addWidget(self.left_stack, 1)
        self.news_folder_bar = QWidget()
        news_row = QHBoxLayout(self.news_folder_bar)
        news_row.setContentsMargins(0, 0, 0, 0)
        news_row.setSpacing(6)
        self.news_folder_btn = make_button('📁 Обрати папку', self.choose_news_folder)
        self.news_folder_btn.setToolTip('Вкажіть окрему папку з фото та відеоновинами')
        news_row.addWidget(self.news_folder_btn)
        self.news_folder_label = ElidedLabel()
        news_row.addWidget(self.news_folder_label, 1)
        self.news_folder_clear = make_button('✕', self.clear_news_folder)
        self.news_folder_clear.setToolTip('Від’єднати папку новин без видалення файлів')
        news_row.addWidget(self.news_folder_clear)
        local_v.addWidget(self.news_folder_bar)
        self._refresh_news_folder_ui()
        self.news_folder_bar.setVisible(self._current_library_tab == 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText('🔎 Пошук у ФАКТАЖІ...')
        self.search.setClearButtonEnabled(True)
        self.search.setText(self._library_queries[self._current_library_tab])
        local_v.addWidget(self.search)
        controls = QHBoxLayout()
        self.kind = QComboBox()
        self.kind.addItem('Усі файли', 'all')
        self.kind.addItem('Відео / аудіо', 'video')
        self.kind.addItem('Фото', 'photo')
        self.kind.setCurrentIndex(max(0, self.kind.findData(self.settings['media_kind'])))
        controls.addWidget(self.kind)
        self.sort_order = QComboBox()
        self.sort_order.setToolTip('Сортування результатів пошуку')
        self.sort_order.addItem('Назва: А–Я', 'name_asc')
        self.sort_order.addItem('Назва: Я–А', 'name_desc')
        self.sort_order.addItem('Додані: нові', 'date_desc')
        self.sort_order.addItem('Додані: старі', 'date_asc')
        self.sort_order.setCurrentIndex(max(0, self.sort_order.findData(self.settings['media_sort'])))
        controls.addWidget(self.sort_order)
        self.news_autoplay = QCheckBox('▶ Автопрогравання')
        self.news_autoplay.setChecked(self.settings['news_autoplay'])
        self.news_autoplay.setToolTip('Тільки НОВИНИ: після завершення перейти до наступного файлу; фото — 8 секунд')
        self.news_autoplay.setVisible(self._current_library_tab == 1)
        controls.addWidget(self.news_autoplay)
        self.only_favorites = QCheckBox('★ Обране')
        self.only_favorites.setChecked(self.settings['media_favorites_only'])
        controls.addWidget(self.only_favorites)
        self.collection_filter = QComboBox()
        self.collection_filter.setMinimumWidth(110)
        self.collection_filter.addItem('Усі добірки', '')
        self._refresh_collections()
        controls.addWidget(self.collection_filter)
        controls.addStretch(1)
        local_v.addLayout(controls)
        audio_row = QHBoxLayout()
        self.audio_auto_check = QCheckBox('АВТОГУЧНІСТЬ')
        self.audio_auto_check.setChecked(self.auto_loudness)
        self.audio_auto_check.setToolTip('Нормалізація до −16 LUFS і лімітер −1.5 dBTP: підготовка файлів заздалегідь')
        audio_row.addWidget(self.audio_auto_check)
        self.pitch_comp_check = QCheckBox('Тон голосу')
        self.pitch_comp_check.setChecked(self._pitch_compensation)
        self.pitch_comp_check.setToolTip(
            'Увімкнено: зберігається висота голосу, але потрібна додаткова обробка. '
            'Вимкнено: менше навантаження; тембр голосу змінюється зі швидкістю.')
        audio_row.addWidget(self.pitch_comp_check)
        audio_row.addWidget(QLabel('Файл:'))
        self.audio_gain = QSpinBox()
        self.audio_gain.setRange(-20, 20)
        self.audio_gain.setSuffix(' dB')
        self.audio_gain.setToolTip('Індивідуальне підсилення після нормалізації. Потрібна повторна підготовка файлу.')
        audio_row.addWidget(self.audio_gain)
        self.audio_prepare = make_button('Підготувати звук', self.prepare_selected_audio)
        self.audio_prepare.setToolTip('Обробити звук у фоні; відео залишиться без перекодування')
        audio_row.addWidget(self.audio_prepare)
        audio_row.addStretch(1)
        local_v.addLayout(audio_row)
        self.model = MediaModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setMouseTracking(True)
        self.table.entered.connect(self._media_row_hovered)
        self.table.viewport().installEventFilter(self)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.horizontalHeader().resizeSection(0, 104)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        local_v.addWidget(self.table, 1)
        self.count = QLabel('Файлів: 0')
        self.count.setStyleSheet('color:#abb0b9; font-size:11px;')
        local_v.addWidget(self.count)
        split.addWidget(left)

        right = self._panel()
        self.player_panel = right
        rv = QVBoxLayout(right)
        rv.setContentsMargins(10, 10, 10, 10)
        rv.setSpacing(6)
        preview_head = QHBoxLayout()
        h = QLabel('ПОПЕРЕДНІЙ ПЕРЕГЛЯД')
        h.setObjectName('SectionTitle')
        preview_head.addWidget(h)
        self.file_title = ElidedLabel('Файл не обрано')
        self.file_title.setObjectName('SelectedFilename')
        preview_head.addWidget(self.file_title, 1)
        self.star = make_button('☆ В обране', self.toggle_favorite)
        preview_head.addWidget(self.star)
        self.settings_btn = make_button('⚙', self.open_actions_menu)
        self.settings_btn.setObjectName('SettingsGear')
        self.settings_btn.setFixedSize(34, 32)
        self.settings_btn.setAccessibleName('Налаштування та керування медіатекою')
        self.settings_btn.setToolTip('Налаштування, папки та оновлення')
        preview_head.addWidget(self.settings_btn)
        rv.addLayout(preview_head)
        self.preview = PlayerSurface()
        self.preview.set_volume(self.settings['volume'] / 100)
        self.preview.set_muted(self.settings['muted'])
        self.preview.set_playback_rate(self.settings['playback_rate'])
        self.preview.set_pitch_compensation(self._pitch_compensation)
        self.preview.video_view.set_fit_mode('auto' if self.settings['auto_crop'] else 'fit')
        self.preview.video_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.preview.black.setText('Оберіть фото або відео з бібліотеки')
        self.preview.black.setStyleSheet('background:#000; color:#999aa0;')
        self.preview.setMinimumHeight(300)
        self.preview_stack = QTabWidget()
        self.preview_stack.setObjectName('PreviewStack')
        self.preview_stack.addTab(self.preview, '▶ МЕДІА')
        rv.addWidget(self.preview_stack, 1)
        timeline = QHBoxLayout()
        timeline.setSpacing(8)
        self.preview_seek = MarkedSlider(Qt.Orientation.Horizontal)
        self.preview_seek.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.preview_seek.customContextMenuRequested.connect(self.timeline_context_menu)
        self.preview_seek.setToolTip('Лівий клік або перетягування: перемотка • B: мітка • правий клік: усі мітки')
        self.preview_seek.setRange(0, 0)
        self.preview_seek.setEnabled(False)
        self.preview_seek.setFixedHeight(20)
        timeline.addWidget(self.preview_seek, 1)
        self.preview_time = QLabel('00:00 / 00:00')
        self.preview_time.setStyleSheet('color:#c4c8d0; font-size:12px; min-width:92px;')
        timeline.addWidget(self.preview_time)
        rv.addLayout(timeline)

        # Exactly one compact transport row: combined play/pause, stop, mute,
        # volume and speed. Reserve the remaining vertical space for OBS capture.
        self.control_row = QWidget()
        self.control_row.setObjectName('TransportRow')
        self.control_row.setStyleSheet('QWidget#TransportRow { background:transparent; border:0; }')
        transport = QHBoxLayout(self.control_row)
        transport.setContentsMargins(0, 0, 0, 0)
        transport.setSpacing(6)
        self.preview_play = make_button('▶', self.toggle_preview, 'PlayButton')
        self.preview_pause = make_button('Ⅱ', self.pause_playback, 'PauseButton')
        self.preview_stop = make_button('■', self.stop_playback, 'StopButton')
        for button, hint in (
            (self.preview_play, 'Відтворення / продовжити / пауза (Пробіл)'),
            (self.preview_pause, 'Пауза фото або відео'),
            (self.preview_stop, 'Зупинити відтворення (S)'),
        ):
            button.setFixedSize(52, 34)
            button.setToolTip(hint)
            transport.addWidget(button)
        self.mute_button = make_button('', self.toggle_mute, 'MuteButton')
        self.mute_button.setCheckable(True)
        self.mute_button.setFixedSize(102, 34)
        transport.addWidget(self.mute_button)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(self.settings['volume'])
        self.volume.setFixedHeight(34)
        self.volume.setMinimumWidth(68)
        transport.addWidget(self.volume, 1)
        self.vol_value = QLabel(f'{self.settings["volume"]}%')
        self.vol_value.setFixedWidth(36)
        self.vol_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vol_value.setStyleSheet('font-size:12px; color:#d1d4db;')
        transport.addWidget(self.vol_value)
        self.speed_slower = make_button('−', lambda: self.step_speed(-1), 'SpeedStep')
        self.speed_slower.setFixedSize(30, 34)
        self.speed_slower.setToolTip('Уповільнити')
        transport.addWidget(self.speed_slower)
        self.speed_selector = QComboBox()
        for speed in SPEED_PRESETS:
            self.speed_selector.addItem(f'{speed:g}×', speed)
        self.speed_selector.setCurrentIndex(SPEED_PRESETS.index(self.settings['playback_rate']))
        self.speed_selector.setFixedSize(74, 34)
        self.speed_selector.setToolTip('Швидкість відтворення')
        transport.addWidget(self.speed_selector)
        self.speed_faster = make_button('+', lambda: self.step_speed(1), 'SpeedStep')
        self.speed_faster.setFixedSize(30, 34)
        self.speed_faster.setToolTip('Прискорити на 10%')
        transport.addWidget(self.speed_faster)
        self.speed_normal = make_button('1×', self.reset_speed, 'SpeedStep')
        self.speed_normal.setFixedSize(40, 34)
        self.speed_normal.setToolTip('Нормальна швидкість 1× (програмована гаряча клавіша у налаштуваннях)')
        transport.addWidget(self.speed_normal)
        rv.addWidget(self.control_row)
        self._refresh_mute_button()
        self._refresh_speed_buttons()
        split.addWidget(right)
        if self.player_side == 'left':
            split.insertWidget(0, right)
            split.setSizes([920, 520])
        else:
            split.setSizes([520, 920])
        self.status = QLabel('Готово до відтворення.')
        self.status.setObjectName('Status')
        root.addWidget(self.status)

        self.filter_timer = QTimer(self)
        self.filter_timer.setSingleShot(True)
        self.filter_timer.setInterval(120)
        self.filter_timer.timeout.connect(self.apply_filter)
        self.search.textChanged.connect(self.filter_timer.start)
        self.library_tabs.currentChanged.connect(self.switch_library_tab)
        self.kind.currentIndexChanged.connect(self.apply_filter)
        self.sort_order.currentIndexChanged.connect(self.apply_filter)
        self.only_favorites.toggled.connect(self.apply_filter)
        self.news_autoplay.toggled.connect(self._news_autoplay_changed)
        self.audio_auto_check.toggled.connect(self._audio_enabled_changed)
        self.pitch_comp_check.toggled.connect(self._pitch_comp_changed)
        self.audio_gain.valueChanged.connect(self._audio_gain_changed)
        self.collection_filter.currentIndexChanged.connect(self.apply_filter)
        self.collection_filter.setVisible(self._current_library_tab == 0)
        self.table.selectionModel().currentRowChanged.connect(self.selection_changed)
        self.table.doubleClicked.connect(lambda _: self.play_selected())
        self.table.customContextMenuRequested.connect(self.show_file_context_menu)
        self.preview.video_view.customContextMenuRequested.connect(self.show_video_context_menu)
        self.preview.positionChanged.connect(self.preview_progress)
        self.preview.durationChanged.connect(self.preview_duration)
        self.preview_seek.sliderMoved.connect(self.preview.set_position)
        self.preview_seek.seekRequested.connect(self.preview.set_position)
        self.preview.errorOccurred.connect(self._preview_error)
        self.preview.mediaStatusChanged.connect(self._preview_media_status)
        self.preview.playbackStateChanged.connect(self._update_play_button)
        self.volume.valueChanged.connect(self.volume_changed)
        self.speed_selector.currentIndexChanged.connect(self.speed_changed)
        self._update_play_button()

    def _shortcuts(self):
        for sequence, callback in [
            ('Ctrl+F', self.search.setFocus),
            ('Ctrl+Return', self.play_selected),
            ('Escape', self.stop_playback),
            ('F5', self.scan),
            ('Ctrl+P', self.toggle_preview),
            ('Ctrl+O', self.add_folder),
            ('F1', self.shortcuts_help),
        ]:
            sc = QShortcut(QKeySequence(sequence), self)
            sc.activated.connect(callback)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched, event):
        if (watched is self.table.viewport() and event.type() == QEvent.Type.Leave):
            self._hover_item = None
            self._thumb_hover_timer.stop()
            self._hover_popup.hide()
        if event.type() != QEvent.Type.KeyPress or QApplication.activeModalWidget():
            return super().eventFilter(watched, event)
        focus = QApplication.focusWidget()
        # Never hijack typing, combo popup selection or slider adjustments.
        if isinstance(focus, (QLineEdit, QComboBox, QSlider, QPushButton)):
            return super().eventFilter(watched, event)
        key, mods = event.key(), event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        on_table = bool(focus is self.table or (focus and self.table.isAncestorOf(focus)))
        if key == Qt.Key.Key_B and not ctrl:
            self.bookmark_now()
        elif key == Qt.Key.Key_BracketLeft and not ctrl:
            self.jump_marker(False)
        elif key == Qt.Key.Key_BracketRight and not ctrl:
            self.jump_marker(True)
        elif key == Qt.Key.Key_T and ctrl:
            items = self.selected_files()
            if items:
                self.edit_tags(items)
        elif key == Qt.Key.Key_Space and not ctrl:
            self.toggle_preview()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not ctrl:
            self.play_selected()
        elif key == Qt.Key.Key_M and not ctrl:
            self.toggle_mute()
        elif key == Qt.Key.Key_S and not ctrl:
            self.stop_playback()
        elif key == Qt.Key.Key_Delete and on_table:
            item = self.model.item_at(self.table.currentIndex().row())
            if item:
                self.confirm_delete_file(item)
            else:
                return False
        elif key == Qt.Key.Key_Z and not ctrl:
            self.set_auto_crop(not self.preview.video_view.auto_crop)
        elif key == Qt.Key.Key_V and not ctrl:
            self.preview.video_view.set_forced_portrait(not self.preview.video_view.forced_portrait)
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal) and not ctrl:
            self.step_speed(1)
        elif key == Qt.Key.Key_Minus and not ctrl:
            self.step_speed(-1)
        elif key == Qt.Key.Key_0 and not ctrl:
            self.reset_speed()
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and (ctrl or not on_table):
            self.seek_relative((1 if key == Qt.Key.Key_Right else -1) * (30000 if shift else 5000))
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not on_table:
            self.volume.setValue(max(0,min(100,self.volume.value() + (5 if key == Qt.Key.Key_Up else -5))))
        elif key == Qt.Key.Key_Home and not on_table:
            self.preview.set_position(0)
        elif key == Qt.Key.Key_End and not on_table and self.preview.player:
            self.preview.set_position(max(0,self.preview.player.duration() - 800))
        else:
            return super().eventFilter(watched, event)
        event.accept()
        return True

    def step_frame(self, direction: int):
        """Pause and show next/previous decoded frame time; keep current OBS pane.

        This uses Qt frame presentation timestamps or the video's FPS,
        with a 25fps fallback for unknown metadata. No other audio decoder,
        separate window, re-encoding or input video modification.
        """
        player = self.preview.player
        media = self.preview.current
        if not media or media.kind != 'video' or not player:
            self.status.setText('Покадрово: спочатку запустіть відео')
            return
        result = self.preview.frame_step_target(direction)
        if result is None:
            return
        target, step_ms = result
        if player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            player.pause()
        def seek_when_paused(source=player, path=media.path, position=target):
            if (self.preview.player is source and
                    self.preview.current is not None and
                    self.preview.current.path == path):
                source.setPosition(position)
        QTimer.singleShot(0, seek_when_paused)
        self._update_play_button()
        self.status.setText(
            f"Кадр {'вперед' if direction > 0 else 'назад'} · "
            f"{timestamp(target)} · крок ≈{step_ms:.1f} мс")

    def seek_relative(self, milliseconds: int):
        if self.preview.current and self.preview.current.kind == 'video' and self.preview.player:
            player = self.preview.player
            self.preview.set_position(max(0,min(player.duration(),player.position() + milliseconds)))

    def _save(self):
        try:
            save_settings({
                'news_autoplay': self.news_autoplay.isChecked(),
                'auto_loudness': self.audio_auto_check.isChecked(),
                'audio_file_gains': self.audio_file_gains,
                'audio_pitch_compensation': self.pitch_comp_check.isChecked(),
                'media_sort': self.sort_order.currentData(),
                'media_kind': self.kind.currentData(),
                'media_favorites_only': self.only_favorites.isChecked(),
                'media_queries': self._library_queries,
                'roots': self.roots,
                'news_folder': self.news_folder,
                'news_tab_active': self._current_library_tab == 1,
                'workspace_tab': self._current_library_tab,
                'player_side': self.player_side,
                'global_query': self._global_query,
                'favorites': sorted(self.favorites),
                'volume': self.volume.value(),
                'muted': self.mute_button.isChecked(),
                'playback_rate': self.speed_selector.currentData(),
                'auto_crop': self.preview.video_view.fit_mode == 'auto',
                'safe_selection': self.safe_selection,
                'file_fit_modes': self.file_fit_modes,
                'file_manual_crops': self.file_manual_crops,
                'tags': self.file_tags,
                'bookmarks': self.bookmarks,
                'hover_thumbnails': self.hover_thumbnails,
                'collections': self.collections,
                'auto_library_updates': self.auto_library_updates,
                'streamdeck_bindings': self.deck_bindings,
                'hotkeys_layout_version': 4,
                'deck_collections': self.deck_collections,
            })
        except OSError as exc:
            self.status.setText(f'Налаштування не збережені: {exc}')

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, 'Оберіть папку з фото та відео')
        if not folder:
            return
        existing = {normalize_path(x) for x in self.roots}
        if normalize_path(folder) not in existing:
            self.roots.append(folder)
            self._save()
        self.scan()

    def manage_folders(self):
        dialog = QMessageBox(self)
        dialog.setWindowTitle('Папки медіатеки')
        dialog.setText('Папки сканування:\n\n' + ('\n'.join(self.roots) if self.roots else '(порожньо)'))
        dialog.setInformativeText('Щоб прибрати папку, виберіть «Вилучити» і введіть її номер у наступному вікні.')
        add_btn = dialog.addButton('Додати папку', QMessageBox.ButtonRole.ActionRole)
        remove_btn = dialog.addButton('Вилучити папку', QMessageBox.ButtonRole.ActionRole)
        dialog.addButton('Закрити', QMessageBox.ButtonRole.RejectRole)
        dialog.exec()
        if dialog.clickedButton() == add_btn:
            self.add_folder()
        elif dialog.clickedButton() == remove_btn and self.roots:
            from PySide6.QtWidgets import QInputDialog
            choice, ok = QInputDialog.getItem(self, 'Вилучити папку', 'Папка:', self.roots, 0, False)
            if ok and choice in self.roots:
                self.roots.remove(choice)
                self._save()
                self.scan()

    def scan(self):
        if self.scanner is not None and self.scanner.isRunning():
            self._pending_rescan = True
            self.scanner.requestInterruption()
            self.status.setText('Зупиняю поточне сканування для нового запуску...')
            return
        self._pending_rescan = False
        self.status.setText('Сканування папок...')
        self.scanner = ScanThread(self._scan_roots(), self._file_identities.by_id)
        self.scanner.counted.connect(lambda n: self.status.setText(f'Знайдено {n} файлів...'))
        self.scanner.scanned.connect(self.scan_complete)
        self.scanner.finished.connect(self.scan_finished)
        self.scanner.start()

    def scan_finished(self):
        if self._pending_rescan:
            self._pending_rescan = False
            QTimer.singleShot(0, self.scan)
        elif self.scanner and self.scanner.isInterruptionRequested():
            self.status.setText('Сканування зупинене')

    def scan_complete(self, items: list[MediaItem]):
        self.all_media = keep_offline_entries(items, self.all_media, self._scan_roots())
        try:
            self.all_media = persist_first_seen(self.all_media)
        except (OSError, ValueError) as exc:
            logging.warning('First-seen database unavailable: %s', exc)
        worker = self.scanner
        for old, new in (worker.moved_files if worker is not None else []):
            self._migrate_metadata(old, new)
        # Swap in the identity index built on the worker, retaining offline
        # identities for folders temporarily unavailable on the NAS.
        previous = self._file_identities.by_id
        catalog = {normalize_path(item.path) for item in self.all_media}
        new = dict(worker.new_file_ids) if worker is not None else {}
        for ident, path in previous.items():
            if ident not in new and normalize_path(path) in catalog:
                new[ident] = path
        self._file_identities.by_id = new
        self.search_index = IndexedMediaLibrary(self.all_media, self.file_tags)
        self.apply_filter()
        self._setup_library_watcher()
        self._schedule_audio_preparation()
        offline = unavailable_roots(self._scan_roots())
        self.status.setText(f'Бібліотека: {len(self.all_media)} файлів. ' +
            (f'Недоступних папок: {len(offline)}. Метадані збережені.' if offline
             else 'Папки доступні, файли не змінено.'))

    def apply_filter(self):
        old_path = self.selected.path if self.selected else None
        filtered = self.search_index.filter(self.search.text(), self.kind.currentData(),
                                           self.favorites, self.only_favorites.isChecked())
        tab = 'news' if self._current_library_tab == 1 else 'main'
        filtered = [item for item in filtered if in_tab(item, self.news_folder, tab)]
        collection = self.collection_filter.currentData() if tab == 'main' else ''
        if collection:
            members = set(self.collections.get(collection, []))
            filtered = [item for item in filtered if normalize_path(item.path) in members]
        order = self.sort_order.currentData()
        if order == 'name_desc':
            filtered.sort(key=media_name_sort_key, reverse=True)
        elif order in ('date_desc', 'date_asc'):
            filtered.sort(key=lambda item: (item.added_at, item.name.casefold()), reverse=(order == 'date_desc'))
        else:
            filtered.sort(key=media_name_sort_key)
        # Block selection signals BEFORE model reset. No user selection should
        # start another video just because the filter changed.
        from PySide6.QtCore import QSignalBlocker
        with QSignalBlocker(self.table.selectionModel()):
            self.model.replace(filtered)
            total = scoped_count(self.all_media, self.news_folder, tab)
            self.count.setText(f'Показано: {len(filtered)}   •   Усього: {total}')
            if old_path:
                for idx, item in enumerate(filtered):
                    if item.path == old_path:
                        self.table.selectRow(idx)
                        break
        # The current audio/video remains untouched until a deliberate click.

    def selection_changed(self, current: QModelIndex, previous: QModelIndex):
        item = self.model.item_at(current.row()) if current.isValid() else None
        if not item:
            return
        self.selected = item
        if self.auto_loudness and item.kind == 'video' and self.preview.current is None:
            self._schedule_audio_preparation([item])
        from PySide6.QtCore import QSignalBlocker
        with QSignalBlocker(self.audio_gain):
            self.audio_gain.setValue(self.audio_file_gains.get(normalize_path(item.path), 0))
        self.audio_gain.setEnabled(item.kind == 'video')
        self.audio_prepare.setEnabled(item.kind == 'video')
        self.star.setText('★ В обраному' if normalize_path(item.path) in self.favorites else '☆ В обране')
        live = display_media_name(self.preview.current.name) if self.preview.current else 'порожньо'
        self.status.setText(f'Обрано: {display_media_name(item.name)} | В ефірі: {live}. Enter / подвійний клік: показати')
        if not self.safe_selection:
            self.play_selected()
        else:
            if self._broadcast_guard.can_preload():
                self.preview.prepare_item(item)
            else:
                self.preview._cancel_staged()

    def toggle_favorite(self):
        if self.selected:
            self.toggle_favorite_item(self.selected)

    def toggle_favorite_item(self, item: MediaItem):
        normalized = normalize_path(item.path)
        if normalized in self.favorites:
            self.favorites.remove(normalized)
        else:
            self.favorites.add(normalized)
        self._save()
        self.apply_filter()
        if self.selected and self.selected.path == item.path:
            self.star.setText('★ В обраному' if normalized in self.favorites else '☆ В обране')

    def selected_files(self, context_item=None) -> list[MediaItem]:
        indices = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        items = [self.model.item_at(i) for i in indices]
        items = [item for item in items if item is not None]
        if context_item and not any(item.path == context_item.path for item in items):
            return [context_item]
        return items or ([context_item] if context_item else [])

    def show_file_context_menu(self, pos):
        index = self.table.indexAt(pos)
        item = self.model.item_at(index.row()) if index.isValid() else None
        if item is None:
            return
        items = self.selected_files(item)
        many = len(items) > 1
        menu = QMenu(self)
        delete_action = menu.addAction(f'Видалити до кошика ({len(items)})' if many else 'Видалити файл до кошика')
        favorite_action = menu.addAction('Додати в обране')
        rename_action = menu.addAction('Перейменувати файл...')
        move_action = menu.addAction('Перемістити до папки...')
        tags_action = menu.addAction('Теги для пошуку...')
        to_collection = menu.addAction('＋ Додати до добірки...')
        reveal_action = menu.addAction('Показати розташування')
        rename_action.setEnabled(not many)
        choice = menu.exec(self.table.viewport().mapToGlobal(pos))
        if choice == delete_action:
            self.confirm_delete_files(items)
        elif choice == favorite_action:
            for target in items:
                self.favorites.add(normalize_path(target.path))
            self._save()
            self.apply_filter()
        elif choice == rename_action:
            self.rename_selected_file(item)
        elif choice == move_action:
            self.move_selected_files(items)
        elif choice == tags_action:
            self.edit_tags(items)
        elif choice == to_collection:
            self.add_selected_to_collection(items)
        elif choice == reveal_action:
            self.reveal_file(item)

    def reveal_file(self, item: MediaItem):
        if os.name == 'nt':
            subprocess.Popen(['explorer.exe', '/select,', os.path.normpath(item.path),], close_fds=True)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(item.path).parent)))

    def confirm_delete_file(self, item: MediaItem):
        self.confirm_delete_files([item])

    def confirm_delete_files(self, items: list[MediaItem]):
        if not items:
            return
        count = len(items)
        message = (f'Перемістити {count} файлів до кошика Windows?\n\n'
                   + ('\n'.join(item.name for item in items[:5]))
                   + ('\n…' if count > 5 else '')
                   + '\n\nОперацію можна скасувати через кошик Windows.')
        if QMessageBox.question(self, 'Підтвердження видалення', message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        live = normalize_path(self.preview.current.path) if self.preview.current else None
        if any(normalize_path(item.path) == live for item in items):
            self.stop_playback()
        self.status.setText('Переміщення файлів до кошика...')
        QTimer.singleShot(350, lambda: self._delete_files_from_disk(items))

    def _delete_files_from_disk(self, items):
        removed, errors = set(), []
        for item in items:
            try:
                trash_file(item.path)
                removed.add(normalize_path(item.path))
            except Exception as exc:
                errors.append(f'{item.name}: {exc}')
        if removed:
            self.favorites.difference_update(removed)
            self.collections = remove_file_references(self.collections, list(removed))
            self.file_fit_modes = {key: value for key, value in self.file_fit_modes.items() if key not in removed}
            self.file_manual_crops = {key: value for key, value in self.file_manual_crops.items() if key not in removed}
            self.file_tags = {key: value for key, value in self.file_tags.items() if key not in removed}
            self.bookmarks = {key: value for key, value in self.bookmarks.items() if key not in removed}
            self.all_media = [f for f in self.all_media if normalize_path(f.path) not in removed]
            if self.selected and normalize_path(self.selected.path) in removed:
                self.selected = None
                self.star.setText('☆ В обране')
            self._save()
            self.search_index = IndexedMediaLibrary(self.all_media, self.file_tags)
            self.apply_filter()
        self.status.setText(f'Переміщено до кошика: {len(removed)}. Помилок: {len(errors)}')
        if errors:
            QMessageBox.warning(self, 'Не всі файли видалені', '\n'.join(errors[:12]))

    def _stop_if_active(self, items):
        live = normalize_path(self.preview.current.path) if self.preview.current else None
        if any(normalize_path(x.path) == live for x in items):
            self.stop_playback()

    def rename_selected_file(self, item: MediaItem):
        value, accepted = QInputDialog.getText(self, 'Перейменувати файл',
                                               'Нова назва (розширення збережеться):',
                                               text=display_media_name(item.name))
        if not accepted:
            return
        self._stop_if_active([item])
        try:
            new_path = rename_file(item.path, value)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Не вдалося перейменувати', str(exc))
            return
        old_key = normalize_path(item.path)
        if old_key in self.favorites:
            self.favorites.discard(old_key)
            self.favorites.add(normalize_path(new_path))
        if old_key in self.file_fit_modes:
            self.file_fit_modes[normalize_path(new_path)] = self.file_fit_modes.pop(old_key)
        if old_key in self.file_manual_crops:
            self.file_manual_crops[normalize_path(new_path)] = self.file_manual_crops.pop(old_key)
        if old_key in self.file_tags:
            self.file_tags[normalize_path(new_path)] = self.file_tags.pop(old_key)
        if old_key in self.bookmarks:
            self.bookmarks[normalize_path(new_path)] = self.bookmarks.pop(old_key)
        self.collections = migrate_path(self.collections, item.path, new_path)
        self.selected = None
        self._save()
        self.scan()
        self.status.setText(f'Перейменовано: {Path(new_path).name}')

    def move_selected_files(self, items: list[MediaItem]):
        folder = QFileDialog.getExistingDirectory(self, 'Куди перемістити файли?')
        if not folder:
            return
        self._stop_if_active(items)
        moved, errors = 0, []
        for item in items:
            try:
                new_path = move_file(item.path, folder)
            except (OSError, ValueError) as exc:
                errors.append(f'{item.name}: {exc}')
                continue
            moved += 1
            self.collections = migrate_path(self.collections, item.path, new_path)
            old_key = normalize_path(item.path)
            if old_key in self.favorites:
                self.favorites.remove(old_key)
                self.favorites.add(normalize_path(new_path))
            if old_key in self.file_fit_modes:
                self.file_fit_modes[normalize_path(new_path)] = self.file_fit_modes.pop(old_key)
            if old_key in self.file_manual_crops:
                self.file_manual_crops[normalize_path(new_path)] = self.file_manual_crops.pop(old_key)
            if old_key in self.file_tags:
                self.file_tags[normalize_path(new_path)] = self.file_tags.pop(old_key)
            if old_key in self.bookmarks:
                self.bookmarks[normalize_path(new_path)] = self.bookmarks.pop(old_key)
        self.selected = None
        self._save()
        self.scan()
        self.status.setText(f'Переміщено: {moved}. Помилок: {len(errors)}')
        if errors:
            QMessageBox.warning(self, 'Не всі файли переміщено', '\n'.join(errors[:12]))

    def edit_tags(self, items):
        if not items:
            return
        common = self.file_tags.get(normalize_path(items[0].path), [])
        value, accepted = QInputDialog.getText(
            self, 'Теги для пошуку',
            f'Теги через кому (файлів: {len(items)}):', text=', '.join(common))
        if not accepted:
            return
        tags = clean_tags(value.split(','))
        for item in items:
            key = normalize_path(item.path)
            if tags:
                self.file_tags[key] = tags
            else:
                self.file_tags.pop(key, None)
        self._save()
        self.search_index = IndexedMediaLibrary(self.all_media, self.file_tags)
        self.apply_filter()
        self.status.setText(f'Збережено теги для {len(items)} файлів')

    def _media_row_hovered(self, index):
        item = self.model.item_at(index.row()) if index.isValid() else None
        self._hover_item = item
        self._hover_popup.hide()
        if item and self.hover_thumbnails:
            self._thumb_hover_timer.start()

    def _show_hover_thumbnail(self):
        item = self._hover_item
        if not self.hover_thumbnails or not item or self._thumbnail_thread is not None or item.path in self._thumbnail_failures:
            return
        from thumbnails import thumbnail_path
        try:
            thumbnail = thumbnail_path(item.path)
            if thumbnail.is_file():
                self._thumbnail_ready(item.path, str(thumbnail))
                return
        except OSError:
            return
        worker = ThumbnailThread(item.path, item.kind, self)
        self._thumbnail_thread = worker
        worker.ready.connect(self._thumbnail_ready)
        worker.finished.connect(self._thumbnail_finished)
        worker.start()

    def _thumbnail_finished(self):
        old = self._thumbnail_thread
        self._thumbnail_thread = None
        if old:
            source = old.source
            old.deleteLater()
            if self._hover_item and self._hover_item.path != source:
                self._thumb_hover_timer.start(500)

    def _thumbnail_ready(self, source: str, image_path: str):
        item = self._hover_item
        if not image_path:
            self._thumbnail_failures.add(source)
            return
        if not item or source != item.path:
            return
        try:
            self._hover_popup.show_media(
                image_path,
                display_media_name(item.name),
                human_size(item.size))
        except (OSError, ValueError):
            self._hover_popup.hide()

    def current_markers(self):
        if self.preview.current and self.preview.current.kind == 'video':
            return self.bookmarks.get(normalize_path(self.preview.current.path), [])
        return []

    def refresh_timeline_markers(self):
        duration = self.preview.player.duration() if self.preview.player else 0
        self.preview_seek.update_markers(self.current_markers(), duration)

    def bookmark_now(self):
        current, player = self.preview.current, self.preview.player
        if not current or current.kind != 'video' or not player:
            self.status.setText('Щоб поставити мітку, спочатку запустіть відео')
            return
        position = max(0, player.position())
        key = normalize_path(current.path)
        self.bookmarks = add_bookmark(self.bookmarks, key, position,
                                      'Мітка ' + timestamp(position))
        self._save()
        self.refresh_timeline_markers()
        self.status.setText(f'Мітка поставлена: {timestamp(position)}')

    def jump_marker(self, forward=True):
        player = self.preview.player
        if not player or not self.preview.current or self.preview.current.kind != 'video':
            return
        position = player.position()
        markers = self.current_markers()
        if forward:
            matches = [m for m in markers if m['ms'] > position + 500]
            target = matches[0] if matches else None
        else:
            matches = [m for m in markers if m['ms'] < position - 500]
            target = matches[-1] if matches else None
        if target:
            player.setPosition(target['ms'])
            self.status.setText(f"Мітка {timestamp(target['ms'])}: {target['note']}")

    def timeline_context_menu(self, pos):
        menu = QMenu(self)
        add = menu.addAction('⚑ Додати мітку (B)')
        markers = self.current_markers()
        if markers:
            menu.addSeparator()
        choices = {}
        for entry in markers:
            action = menu.addAction(f"{timestamp(entry['ms'])}   {entry['note']}")
            choices[action] = entry
        menu.addSeparator()
        delete = menu.addAction('Видалити найближчу мітку')
        delete.setEnabled(bool(markers))
        selected = menu.exec(self.preview_seek.mapToGlobal(pos))
        if selected == add:
            self.bookmark_now()
        elif selected in choices:
            self.preview.set_position(choices[selected]['ms'])
        elif selected == delete and markers:
            position = self.preview.player.position() if self.preview.player else 0
            nearest = min(markers, key=lambda m: abs(m['ms'] - position))
            key = normalize_path(self.preview.current.path)
            self.bookmarks[key] = [m for m in markers if m is not nearest]
            if not self.bookmarks[key]:
                self.bookmarks.pop(key, None)
            self._save()
            self.refresh_timeline_markers()

    def shortcuts_help(self):
        QMessageBox.information(
            self, 'Гарячі клавіші',
            'Enter: запустити вибране • Пробіл: пауза/продовжити\\n'
            'S: стоп • M: звук • Стрілки: перемотка/гучність\\n'
            'B: мітка • [ / ]: попередня/наступна мітка\\n'
            'Ctrl+F: пошук • Ctrl+T: теги • F5: оновити медіатеку\\n'
            'Ctrl+O: додати папку • 0: нормальна швидкість\\n'
            '+ / −: швидкість • Z: автообтинання • V: вертикальний режим')

    def show_video_context_menu(self, pos):
        menu = QMenu(self)
        current = self.preview.current
        options = {}
        for value, title in [('fit', 'Вписати (повний кадр)'),
                             ('fill', 'Заповнити (обрізати краї)'),
                             ('auto', 'Авто-контент (зайві поля й написи)')]:
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(self.preview.video_view.fit_mode == value)
            action.setEnabled(bool(current and current.kind == 'video'))
            options[action] = value
        menu.addSeparator()
        manual = menu.addAction('▣ Виділити основне відео мишею...')
        manual.setEnabled(bool(current and current.kind == 'video'))
        portrait = menu.addAction('Вертикальний кадр 9:16 (V)')
        portrait.setCheckable(True)
        portrait.setChecked(self.preview.video_view.forced_portrait)
        portrait.setEnabled(bool(current and current.kind == 'video'))
        choice = menu.exec(self.preview.video_view.mapToGlobal(pos))
        if choice in options:
            self.set_fit_mode(options[choice])
        elif choice == manual:
            self.select_manual_crop()
        elif choice == portrait:
            self.preview.video_view.set_forced_portrait(portrait.isChecked())
            self.status.setText('Вертикальне кадрування 9:16' if portrait.isChecked() else 'Звичайний кадр')

    def select_manual_crop(self):
        current = self.preview.current
        if not current or current.kind != 'video':
            self.status.setText('Запустіть відео перед вибором кадру')
            return
        image = self.preview.video_view._image
        if image is None or image.isNull():
            self.status.setText('Зачекайте першого кадру відео')
            return
        key = normalize_path(current.path)
        existing = self.file_manual_crops.get(key)
        crop = Crop(*existing) if existing else self.preview.video_view.crop
        dialog = CropSelectionDialog(image, crop, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.crop is None:
            return
        self.preview.video_view.set_manual_crop(dialog.crop)
        self.file_manual_crops[key] = [
            dialog.crop.left, dialog.crop.top, dialog.crop.right, dialog.crop.bottom]
        self.file_fit_modes[key] = 'manual'
        self._save()
        self.status.setText('Ручну область відео збережено для цього файлу')

    def set_fit_mode(self, mode: str):
        current = self.preview.current
        if not current or current.kind != 'video':
            self.status.setText('Спочатку запустіть відео')
            return
        self.preview.video_view.set_fit_mode(mode)
        self.file_fit_modes[normalize_path(current.path)] = mode
        self._save()
        self.status.setText(f'Масштаб відео: {mode}')

    def set_auto_crop(self, enabled: bool):
        self.set_fit_mode('auto' if enabled else 'fit')

    def _news_photo_running(self) -> bool:
        current = self.preview.current
        return bool(current is not None and current.kind == 'photo'
                    and self._current_library_tab == 1
                    and self._news_active_path == current.path
                    and self.news_autoplay.isChecked()
                    and self._news_photo_timer.isActive())

    def _update_play_button(self, *_):
        player = self.preview.player
        video_playing = bool(self.preview.current is not None
                             and self.preview.current.kind == 'video'
                             and player and player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)
        playing = video_playing or self._news_photo_running()
        self.preview_play.setText('Ⅱ' if playing else '▶')
        self.preview_play.setToolTip('Пауза (Пробіл)' if playing else 'Відтворення (Пробіл)')
        self.preview_pause.setEnabled(playing)

    def start_playback(self):
        """Start selected file or resume video/photo without resetting position."""
        player = self.preview.player
        if self.preview.current is None:
            self.play_selected()
        elif self.preview.current.kind == 'photo':
            self._resume_news_photo()
        elif (player is not None and self.preview.current.kind == 'video'
              and player.playbackState() != QMediaPlayer.PlaybackState.PlayingState):
            player.play()
            self._update_play_button()

    def toggle_preview(self):
        # Play/Pause never changes to a newly selected file during the show.
        player = self.preview.player
        if self.preview.current is None:
            self.play_selected()
            return
        if self.preview.current.kind == 'photo':
            if self._news_photo_running():
                self.pause_playback()
            else:
                self._resume_news_photo()
            return
        if player is None:
            return
        if player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.pause_playback()
        else:
            player.play()
            self._update_play_button()

    def pause_playback(self):
        current = self.preview.current
        if current is not None and current.kind == 'photo':
            if self._news_photo_running():
                self._news_photo_remaining_ms = max(1, self._news_photo_timer.remainingTime())
                self._news_photo_timer.stop()
                self._news_photo_paused = True
                self.status.setText('Пауза фото. Автоперехід зупинено.')
                self._update_play_button()
            return
        player = self.preview.player
        if player is not None and current is not None and current.kind == 'video':
            if player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                player.pause()
                self._update_play_button()
                self.status.setText('Пауза')

    def _resume_news_photo(self):
        current = self.preview.current
        if (current is None or current.kind != 'photo'
                or self._current_library_tab != 1
                or not self.news_autoplay.isChecked()
                or self._news_active_path != current.path
                or not self._news_photo_paused):
            return
        self._news_photo_paused = False
        self._news_photo_timer.start(self._news_photo_remaining_ms)
        self.status.setText(f'Продовжено: {display_media_name(current.name)}')
        self._update_play_button()

    def preview_progress(self, position: int):
        if self.preview.current and self.preview.current.kind == 'video':
            self._playback_health.progress(int(time.monotonic() * 1000), position)
        if not self.preview_seek.isSliderDown():
            self.preview_seek.setValue(position)
        duration = self.preview.player.duration() if self.preview.player is not None else 0
        self.preview_time.setText(f'{timestamp(position)} / {timestamp(duration)}')

    def preview_duration(self, duration: int):
        self.preview_seek.setRange(0, max(0, duration))
        self.refresh_timeline_markers()
        position = self.preview.player.position() if self.preview.player is not None else 0
        self.preview_progress(position)

    def play_selected(self):
        """Coalesce bursts of video changes instead of opening each file.

        A mini keyboard or fast mouse may request 5 videos within 200ms.
        Keep the most recent target; no intermediate decoders are opened.
        """
        timer = getattr(self, '_switch_timer', None)
        if timer is not None:
            now = time.monotonic() * 1000
            previous = getattr(self, '_last_switch_accepted_ms', -1_000_000)
            current = self.preview.current
            if (self.selected is not None and current is not None and
                    self.selected.path != current.path and now - previous < 250):
                self._pending_switch_item = self.selected
                timer.start()
                return
            timer.stop()
            self._pending_switch_item = None
        self._play_selected_now()

    def _flush_pending_switch(self):
        selected = self._pending_switch_item
        self._pending_switch_item = None
        if selected is not None:
            self.selected = selected
            self._play_selected_now()

    def _play_selected_now(self):
        if not self.selected:
            self.status.setText('Спочатку оберіть файл у медіатеці.')
            return
        if not os.path.isfile(self.selected.path):
            self.status.setText('Файл не знайдено. Оновіть бібліотеку.')
            return
        # PLAY resumes the currently selected paused file without seeking to zero.
        if (self.preview.current is not None and self.preview.current.path == self.selected.path
                and self.selected.kind == 'video' and self.preview.player is not None):
            self.preview.player.play()
            self._update_play_button()
            self.status.setText(f'Відтворюється: {display_media_name(self.selected.name)}')
            return
        self.preview_seek.setValue(0)
        # Drop the old player's range. New media duration is synchronized below.
        self.preview_seek.setRange(0, 0)
        self.preview_seek.setEnabled(self.selected.kind == 'video')
        coordinates = None
        if self.selected.kind == 'video':
            key = normalize_path(self.selected.path)
            saved = self.file_fit_modes.get(key, 'auto')
            coordinates = self.file_manual_crops.get(key) if saved == 'manual' else None
            self.preview.video_view.set_fit_mode(saved if saved != 'manual' or coordinates
                                                 else 'auto')
        self._clear_news_playlist()
        prepared = None
        if self.auto_loudness and self.selected.kind == 'video':
            prepared = prepared_audio_path(
                self.selected.path,
                self.audio_file_gains.get(normalize_path(self.selected.path), 0),
                self._audio_cache)
        # Heavy background preparation is paused while broadcasting.
        self._audio_dispatch_timer.stop()
        if self._audio_thread and self._audio_thread.isRunning():
            self._audio_thread.requestInterruption()
        if not self.preview.play_item(self.selected, source_path=prepared):
            self._broadcast_guard.decoder_errors += 1
            self.status.setText('Не вдалося відкрити медіафайл.')
            return
        if self._current_library_tab == 1 and self.news_autoplay.isChecked():
            self._news_queue = list(self.model.rows)
            self._news_active_path = self.selected.path
            if self.selected.kind == 'photo':
                self._news_photo_timer.start(self._news_photo_remaining_ms)
        if self.auto_loudness and self.selected.kind == 'video' and not prepared:
            self.status.setText('Оригінальний звук. Підготуйте нормалізований файл для наступного показу.')
        self._broadcast_guard.switch_count += 1
        self._last_switch_accepted_ms = time.monotonic() * 1000
        logging.warning('SWITCH_OK count=%d file=%s decoder_count=1',
                        self._broadcast_guard.switch_count, self.selected.path)
        self._playback_health.reset(int(time.monotonic() * 1000))
        if self.selected.kind == 'video' and self.preview.player is not None:
            # This is essential for a preloaded QMediaPlayer: its
            # durationChanged signal fired before it was made active.
            self.preview_duration(self.preview.player.duration())
        # PlayerSurface.play_item() resets the last frame and current crop.
        # Restore the user's per-file manual rectangle AFTER that reset.
        if coordinates and self.selected.kind == 'video':
            self.preview.video_view.set_manual_crop(Crop(*coordinates))
        self.file_title.setText(display_media_name(self.selected.name))
        self.file_title.setToolTip(self.selected.path)
        self.status.setText(f'Відтворюється: {display_media_name(self.selected.name)}')
        self._update_play_button()

    def stop_playback(self):
        if self.auto_loudness and self._audio_pending:
            self._audio_dispatch_timer.start()
        self._clear_news_playlist()
        if hasattr(self, '_switch_timer'):
            self._switch_timer.stop()
            self._pending_switch_item = None
        self._playback_health = PlaybackHealth()
        self.preview.black_out()
        self.preview.black.setText('')
        self.preview_seek.setValue(0)
        self.preview_seek.setRange(0, 0)
        self.preview_seek.setEnabled(False)
        self.preview_seek.update_markers([], 0)
        self.preview_time.setText('00:00 / 00:00')
        self.status.setText('Відтворення зупинено')
        self.file_title.setText('Нічого не відтворюється')
        self._update_play_button()

    def _refresh_mute_button(self):
        muted = self.preview._muted
        self.mute_button.setChecked(muted)
        self.mute_button.setText('ЗВУК ВИМК.' if muted else 'ГУЧНІСТЬ')
        self.mute_button.setToolTip('Увімкнути звук' if muted else 'Вимкнути звук')
        self.mute_button.setAccessibleName('Перемикач гучності')

    def toggle_mute(self):
        self.preview.set_muted(not self.preview._muted)
        self._refresh_mute_button()
        self._save()

    def step_volume(self, delta: int):
        """Use the existing volume slider, preserving mute state and 0..100 bounds."""
        self.volume.setValue(max(0, min(100, self.volume.value() + delta)))

    def volume_changed(self, value: int):
        self.preview.set_volume(value / 100)
        self.vol_value.setText(f'{value}%')
        # The slider used to write a full JSON settings file on every move.
        # Keep disk I/O off the live playback path.
        self._volume_save_timer.start()

    def reset_speed(self):
        self.speed_selector.setCurrentIndex(SPEED_PRESETS.index(1.0))

    def step_speed(self, direction: int):
        index = max(0, min(len(SPEED_PRESETS) - 1, self.speed_selector.currentIndex() + direction))
        self.speed_selector.setCurrentIndex(index)

    def speed_changed(self, index: int):
        if index < 0:
            return
        if self.speed_selector.itemData(index) is None:
            return
        # One backend reconfiguration after a burst of +/- keystrokes.
        # UI selection changes immediately; codec updates are coalesced.
        self._speed_apply_timer.start()
        self._refresh_speed_buttons()
        self._speed_save_timer.start()

    def _apply_pending_speed(self):
        rate = self.speed_selector.currentData()
        if rate in SPEED_PRESETS:
            self.preview.set_playback_rate(rate)

    def _pitch_comp_changed(self, enabled: bool):
        self._pitch_compensation = bool(enabled)
        self.preview.set_pitch_compensation(enabled)
        self._speed_save_timer.start()

    def _refresh_speed_buttons(self):
        index = self.speed_selector.currentIndex()
        self.speed_slower.setEnabled(index > 0)
        self.speed_faster.setEnabled(index < len(SPEED_PRESETS) - 1)

    def _clear_news_playlist(self):
        self._news_photo_timer.stop()
        self._news_photo_paused = False
        self._news_photo_remaining_ms = 8000
        self._news_queue = []
        self._news_active_path = None

    def _audio_enabled_changed(self, enabled: bool):
        self.auto_loudness = enabled
        if not enabled:
            self._audio_pending.clear()
            self._audio_dispatch_timer.stop()
            if self._audio_thread and self._audio_thread.isRunning():
                self._audio_thread.requestInterruption()
        else:
            self._schedule_audio_preparation()
        self._save()

    def _audio_gain_changed(self, value: int):
        if self.selected is None or self.selected.kind != 'video':
            return
        self.audio_file_gains[normalize_path(self.selected.path)] = normalize_gain(value)
        self.status.setText('Підсилення змінено. Натисніть «Підготувати звук» перед наступним показом.')
        self._volume_save_timer.start()

    def _schedule_audio_preparation(self, items: list[MediaItem] | None = None):
        if not self.auto_loudness or self.preview.current is not None:
            return
        # Prepare a bounded set of recent, reasonably sized media; don't
        # decode an entire NAS library or write gigabytes on app startup.
        if items is None:
            items = sorted(
                (item for item in self.all_media if item.kind == 'video'
                 and item.size <= 400 * 1024 * 1024),
                key=lambda item: item.added_at, reverse=True)[:8]
        present = {item.path for item in self._audio_pending}
        if self._audio_thread and self._audio_thread.isRunning():
            present.add(self._audio_thread.source)
        for item in items:
            if item.kind != 'video' or item.path in present:
                continue
            self._audio_pending.append(item)
            present.add(item.path)
        if self._audio_pending:
            self._audio_dispatch_timer.start()

    def prepare_selected_audio(self):
        item = self.selected
        if item is None or item.kind != 'video':
            return
        if self.preview.current is not None:
            self.status.setText('Спочатку зупиніть показ. Підготовка звуку не виконується під час ефіру.')
            return
        if not self.auto_loudness:
            self.status.setText('Спочатку увімкніть АВТОГУЧНІСТЬ.')
            return
        gain = self.audio_file_gains.get(normalize_path(item.path), 0)
        if prepared_audio_path(item.path, gain, self._audio_cache):
            self.status.setText('Звук вже готовий. Нормалізація активна для наступного показу.')
            return
        self._audio_pending = [item] + [x for x in self._audio_pending if x.path != item.path]
        self._dispatch_audio_preparation()

    def _dispatch_audio_preparation(self):
        if not self.auto_loudness or self.preview.current is not None:
            return
        if self._audio_thread is not None and self._audio_thread.isRunning():
            self._audio_dispatch_timer.start()
            return
        while self._audio_pending:
            item = self._audio_pending.pop(0)
            if not os.path.isfile(item.path):
                continue
            gain = self.audio_file_gains.get(normalize_path(item.path), 0)
            if prepared_audio_path(item.path, gain, self._audio_cache):
                continue
            self._audio_thread = AudioPreparationThread(item.path, gain, self._audio_cache)
            self._audio_thread.prepared.connect(self._audio_prepared)
            self._audio_thread.start()
            self.status.setText(f'Підготовка звуку: {display_media_name(item.name)}.')
            return

    def _audio_prepared(self, source: str, result: str):
        if self.preview.current is None:
            self.status.setText(
                ('АВТОГУЧНІСТЬ готова: ' + Path(source).name)
                if result else ('Не вдалося підготувати звук: ' + Path(source).name))
        if result:
            try:
                purge_cache(self._audio_cache)
            except OSError:
                pass
        if self._audio_pending and self.preview.current is None:
            self._audio_dispatch_timer.start()

    def _news_autoplay_changed(self, enabled: bool):
        if not enabled:
            self._clear_news_playlist()
        self._save()

    def _news_photo_finished(self):
        if (not self._news_photo_paused and self.preview.current is not None
                and self.preview.current.kind == 'photo'):
            self._advance_news_playlist(self.preview.current.path)

    def _advance_news_playlist(self, finished_path: str):
        """Advance only a NEWS item initiated within the active NEWS tab.

        A delayed completion from an earlier video cannot start the next item
        after manual stop, tab switch or an explicit selection change.
        """
        current = self.preview.current
        if (self._current_library_tab != 1 or not self.news_autoplay.isChecked()
                or current is None or current.path != finished_path
                or self._news_active_path != finished_path):
            return
        following = next_news_item(self._news_queue, finished_path, os.path.isfile)
        if following is None:
            self.stop_playback()
            return
        self.selected = following
        from PySide6.QtCore import QSignalBlocker
        with QSignalBlocker(self.table.selectionModel()):
            for row, item in enumerate(self.model.rows):
                if item.path == following.path:
                    self.table.selectRow(row)
                    break
        self._play_selected_now()

    def _preview_media_status(self, status):
        if status != QMediaPlayer.MediaStatus.EndOfMedia:
            return
        current = self.preview.current
        if current is not None and current.kind == 'photo':
            # Stale EndOfMedia from the previous video must not interrupt a
            # timed photo in the NEWS playlist.
            return
        if current is not None and current.kind == 'video' and self._news_active_path == current.path:
            QTimer.singleShot(0, lambda path=current.path: self._advance_news_playlist(path))
        else:
            self.stop_playback()

    def _preview_error(self, error, description):
        if error != QMediaPlayer.Error.NoError:
            self._broadcast_guard.decoder_errors += 1
            self.status.setText(f'ПОМИЛКА відтворення: {description}. ⚙ → Повторити поточне відео')
            logging.error('Preview media error: %s', description)

    def _check_playback_health(self):
        player, item = self.preview.player, self.preview.current
        if player is None or item is None or item.kind != 'video':
            return
        status = player.mediaStatus()
        buffering = status in (
            QMediaPlayer.MediaStatus.BufferingMedia,
            QMediaPlayer.MediaStatus.LoadingMedia,
        )
        if self._playback_health.stalled(
                int(time.monotonic() * 1000),
                playing=player.playbackState() == QMediaPlayer.PlaybackState.PlayingState,
                buffering=buffering):
            self._broadcast_guard.stalled_count += 1
            self.status.setText('ВІДТВОРЕННЯ НЕ ПРОСУВАЄТЬСЯ. ⚙ → Повторити поточне відео')
            logging.warning('Playback stall, position=%s, file=%s', player.position(), item.path)

    def retry_live_video(self):
        """Explicit recovery only, never spontaneously replace on-air content."""
        current, old_player = self.preview.current, self.preview.player
        if current is None or current.kind != 'video' or old_player is None:
            self.status.setText('Немає відео для відновлення')
            return
        position = max(0, old_player.position())
        saved_mode = self.file_fit_modes.get(normalize_path(current.path), 'auto')
        rectangle = self.file_manual_crops.get(normalize_path(current.path))
        self.preview.video_view.set_fit_mode(saved_mode if rectangle or saved_mode != 'manual' else 'auto')
        if not self.preview.play_item(current):
            self.status.setText('Не вдалося відновити відтворення')
            return
        if saved_mode == 'manual' and rectangle:
            self.preview.video_view.set_manual_crop(Crop(*rectangle))
        new_player = self.preview.player
        self._playback_health.reset(int(time.monotonic() * 1000), position)
        def restore_position():
            if self.preview.current is current and self.preview.player is new_player:
                new_player.setPosition(position)
        QTimer.singleShot(650, restore_position)
        self.status.setText(f'Відео перезапущено з {timestamp(position)}')

    def closeEvent(self, event):
        self._audio_dispatch_timer.stop()
        if self._audio_thread and self._audio_thread.isRunning():
            self._audio_thread.requestInterruption()
            if not self._audio_thread.wait(4000):
                self.status.setText('Завершується підготовка звуку. Повторіть закриття.')
                event.ignore()
                return
        self._clear_news_playlist()
        self._speed_apply_timer.stop()
        self._speed_save_timer.stop()
        self._volume_save_timer.stop()
        self._ui_heartbeat.stop()
        if self._ui_hang_watch is not None:
            self._ui_hang_watch.stop()
        self._switch_timer.stop()
        self._pending_switch_item = None
        self._library_timer.stop()
        self._root_timer.stop()
        self._resource_timer.stop()
        self._library_watcher.stop()
        self._streamdeck.close()
        QApplication.instance().removeNativeEventFilter(self._streamdeck)
        self._watchdog_timer.stop()
        self._hover_item = None
        self._thumb_hover_timer.stop()
        self._hover_popup.hide()
        if self._thumbnail_thread and self._thumbnail_thread.isRunning():
            if not self._thumbnail_thread.wait(1500):
                self.status.setText('Зачекайте завершення створення мініатюри')
                event.ignore()
                return
        if self.scanner and self.scanner.isRunning():
            self.scanner.requestInterruption()
            if not self.scanner.wait(1500):
                self.status.setText('Сканування завершується. Спробуйте закрити ще раз.')
                event.ignore()
                return
        self._save()
        QApplication.instance().removeEventFilter(self)
        self.preview.shutdown()
        event.accept()


def main():
    # Health checks must NEVER mutate a real user's volume, speed, folders,
    # bookmarks or hotkey settings. Previous selftests saved speed=1.25, which
    # broke the next health check even though the EXE itself was healthy.
    if '--selftest' in sys.argv:
        import tempfile
        isolated_profile = tempfile.TemporaryDirectory(prefix='rg_deck_selftest_')
        os.environ['LOCALAPPDATA'] = isolated_profile.name
    logging.basicConfig(
        filename=str(settings_path().parent / 'app.log') if settings_path().parent.exists() else None,
        level=logging.WARNING,
        format='%(asctime)s %(levelname)s %(message)s',
    )
    app = QApplication(sys.argv)
    app.setApplicationName('RG Media Deck')
    app.setStyle('Fusion')
    resources_root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    icon_file = resources_root / 'assets' / 'RG_Media_Deck.ico'
    if icon_file.is_file():
        app.setWindowIcon(QIcon(str(icon_file)))
    if '--selftest' in sys.argv:
        surface = PlayerSurface()
        passed = (surface.player is not None and surface.audio is not None
                  and not app.windowIcon().isNull())
        surface.shutdown()
        dialog = UpdatesDialog(None, lambda *args: None)
        passed = passed and dialog.version_info.text().endswith(VERSION)
        # Verify the new UI has just two library columns, one capture surface.
        model = MediaModel()
        passed = passed and model.columnCount() == 2
        # The dedicated broadcast window was removed; the main capture area owns audio.
        passed = passed and not hasattr(surface, 'preview')
        passed = passed and surface.audio is None  # shutdown released audio ownership
        # Verify the bundled encoder actually runs in the FROZEN Windows EXE,
        # not merely in the CI Python environment.
        try:
            from imageio_ffmpeg import get_ffmpeg_exe
            ffmpeg_exe = get_ffmpeg_exe()
            passed = passed and Path(ffmpeg_exe).is_file()
            if passed:
                passed = subprocess.run(
                    [ffmpeg_exe, '-version'], stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=10,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                ).returncode == 0
        except (OSError, RuntimeError, subprocess.SubprocessError):
            passed = False
        dialog.close()
        if passed:
            main_window = MainWindow()
            passed = (main_window.library_tabs.count() == 2
                and main_window.library_tabs.tabText(0).startswith('ФАКТАЖ')
                and 'НОВИНИ' in main_window.library_tabs.tabText(1)
                and main_window.preview_stack.count() == 1
                and not hasattr(main_window, 'telegram_tab')
                and not hasattr(main_window, 'chatgpt_tab')
                and not hasattr(main_window, 'research_hub')
                and main_window.preview_play.height() <= 36
                and main_window.preview_stop.height() <= 36
                and main_window.preview_pause.parentWidget() is main_window.control_row
                and main_window.preview_play.parentWidget() is main_window.control_row
                and main_window.preview_stop.parentWidget() is main_window.control_row
                and main_window.mute_button.parentWidget() is main_window.control_row
                and main_window.speed_selector.parentWidget() is main_window.control_row
                and main_window.speed_normal.parentWidget() is main_window.control_row
                and not hasattr(main_window, 'file_path')
                and main_window.mute_button.isCheckable()
                and main_window.speed_selector.count() == len(SPEED_PRESETS)
                and not hasattr(main_window, 'repeat')
                and not hasattr(main_window, 'file_black_button')
                and main_window.table.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu
                and main_window.table.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection
                and main_window.safe_selection
                and hasattr(main_window, 'file_fit_modes')
                and main_window.preview.video_view.auto_crop
                and main_window.preview.video_sink is not None
                and not hasattr(main_window.preview.video_view, 'video')
                and not hasattr(main_window, 'rescan_button')
                and not hasattr(main_window, 'header_toolbar')
                and main_window.settings_btn.parentWidget() is not None
                and main_window._hover_popup.width() == 306
                and main_window._hover_popup.image.alignment() & Qt.AlignmentFlag.AlignHCenter
                and main_window._hover_popup.parentWidget() is main_window)
            main_window.preview.set_playback_rate(1.5)
            main_window.preview.set_muted(True)
            passed = passed and main_window.preview._playback_rate == 1.5
            passed = passed and main_window.preview._muted
            main_window.toggle_mute()
            passed = passed and not main_window.preview._muted
            main_window.step_speed(1)
            passed = passed and main_window.speed_selector.currentData() == 1.1
            main_window.reset_speed()
            passed = passed and main_window.speed_selector.currentData() == 1.0
            passed = passed and display_media_name('Назва відео.mp4') == 'Назва відео'
            main_window.preview.shutdown()
            main_window.close()
        return 0 if passed else 1
    window = MainWindow()
    window.show()
    if '--post-update-health' in sys.argv:
        index = sys.argv.index('--post-update-health')
        if index + 1 < len(sys.argv):
            marker_path = Path(sys.argv[index + 1])
            QTimer.singleShot(100, lambda: marker_path.write_text(VERSION, encoding='utf-8'))
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
