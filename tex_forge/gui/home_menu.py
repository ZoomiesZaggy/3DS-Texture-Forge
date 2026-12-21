"""3DS Texture Forge desktop window.

Dark theme by default (Sky and Coral stay available). The window is a shell
around tex_forge.gui.backend: scan, extract, icons, and banners are unchanged.

House rule: no em dashes anywhere (use commas, colons, semicolons, parentheses).

Run standalone:  python -m tex_forge.gui.home_menu
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
from datetime import datetime
from typing import Dict, List, Optional

from PySide6.QtCore import (
    Qt, QThread, Signal, QTimer, QSize, QRectF,
    QPropertyAnimation, QEasingCurve, QObject,
)
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPixmap, QBrush, QPen, QImage,
    QPainterPath, QLinearGradient, QFontDatabase, QIcon,
    QPalette, QTextCursor, QCursor, QGuiApplication,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QPushButton, QScrollArea, QSplitter, QVBoxLayout,
    QWidget, QFileDialog, QSizePolicy, QGraphicsOpacityEffect,
    QProgressBar, QTextEdit,
)

from tex_forge import __version__
from tex_forge.gui.backend import (
    scan_rom, run_extraction, get_output_previews, get_rom_icon_rgba,
    get_rom_banner_rgba,
)
from tex_forge.gui.config import load_config, save_config
from tex_forge.gui.theme import THEME, THEMES, set_theme, build_qss
from tex_forge.metadata.games import get_game_name
from tex_forge.output.manifest import cropped_display_size


def rgba_to_pixmap(arr) -> Optional[QPixmap]:
    """Convert an (H, W, 4) uint8 RGBA ndarray to a QPixmap, or None."""
    if arr is None:
        return None
    try:
        import numpy as np
        a = np.ascontiguousarray(arr, dtype=np.uint8)
        h, w = a.shape[:2]
        img = QImage(a.data, w, h, 4 * w, QImage.Format.Format_RGBA8888)
        # .copy() detaches from the numpy buffer so the data can be freed
        return QPixmap.fromImage(img.copy())
    except Exception:
        return None


def format_elapsed(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _esc(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def layout_two_lines(text: str, width: int, advance, elide) -> List[str]:
    """Fit a title into two lines.

    Underscores count as spaces, so a ROM filename can use both lines.
    A single token wider than the tile is split across the two lines instead
    of being ellipsized on line 1 with line 2 left empty. `advance(text)` is
    the pixel width. `elide(text, width)` returns the ellipsized string.
    """
    words = text.replace("_", " ").split()
    if not words or width <= 0:
        return []

    def split_wide(token: str) -> List[str]:
        best = 0
        low, high = 1, len(token)
        while low <= high:
            mid = (low + high) // 2
            if advance(token[:mid]) <= width:
                best = mid
                low = mid + 1
            else:
                high = mid - 1
        if best <= 0:
            best = 1
        head, tail = token[:best], token[best:]
        if not tail:
            return [head]
        if advance(tail) > width:
            tail = elide(tail, width)
        return [head, tail]

    if len(words) == 1 and advance(words[0]) > width:
        return split_wide(words[0])

    def pack(start: int):
        current = words[start]
        index = start + 1
        while index < len(words):
            trial = current + " " + words[index]
            if advance(trial) <= width:
                current = trial
                index += 1
            else:
                break
        if advance(current) > width:
            current = elide(current, width)
        return current, index

    first, index = pack(0)
    if index >= len(words):
        return [first]
    rest = " ".join(words[index:])
    if advance(rest) <= width:
        return [first, rest]
    return [first, elide(rest, width)]


# Rounded humanist sans, bundled (OFL). Resolved through _asset so it works both
# from source and from a PyInstaller bundle. Falls back to a rounded stack.
FONT_FAMILY = "Nunito"
_FONT_FILE = "Nunito-VariableFont_wght.ttf"


def _asset(*parts) -> str:
    """Resolve a bundled asset path for both source runs and frozen builds."""
    here = os.path.dirname(os.path.abspath(__file__))
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = [os.path.join(here, *parts)]
    if meipass:
        candidates.append(os.path.join(meipass, "tex_forge", "gui", *parts))
        candidates.append(os.path.join(meipass, *parts))
    for c in candidates:
        if os.path.exists(c):
            return c
    return candidates[0]


def load_app_font() -> str:
    """Register the bundled rounded font; return the resolved family name."""
    global FONT_FAMILY
    try:
        path = _asset("assets", "fonts", _FONT_FILE)
        fid = QFontDatabase.addApplicationFont(path)
        fams = QFontDatabase.applicationFontFamilies(fid)
        if fams:
            FONT_FAMILY = fams[0]
    except Exception:
        pass  # fall back to the platform default; the UI still works
    return FONT_FAMILY


def app_icon() -> QIcon:
    """Multi-resolution mark drawn for this app (see assets/icons)."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        path = _asset("assets", "icons", f"app-{size}.png")
        if os.path.exists(path):
            icon.addFile(path, QSize(size, size))
    if icon.isNull():
        ico = _asset("assets", "icons", "app.ico")
        if os.path.exists(ico):
            return QIcon(ico)
    return icon


def glyph_icon(name: str) -> QIcon:
    """UI glyph toned for the active palette (light strokes on dark, or the reverse)."""
    tone = THEME.get("glyph", "light")
    path = _asset("assets", "icons", f"{name}-{tone}.png")
    if os.path.exists(path):
        return QIcon(path)
    return QIcon()


def _named(widget, name: str):
    widget.setObjectName(name)
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    return widget


def _apply_palette(app: QApplication, theme: dict) -> None:
    pal = app.palette()

    def put(role, hexstr, group=None):
        color = QColor(hexstr)
        if group is None:
            pal.setColor(role, color)
        else:
            pal.setColor(group, role, color)

    put(QPalette.ColorRole.Window, theme["bg"])
    put(QPalette.ColorRole.WindowText, theme["text"])
    put(QPalette.ColorRole.Base, theme["input_bg"])
    put(QPalette.ColorRole.AlternateBase, theme["surface"])
    put(QPalette.ColorRole.Text, theme["text"])
    put(QPalette.ColorRole.Button, theme["surface"])
    put(QPalette.ColorRole.ButtonText, theme["text"])
    put(QPalette.ColorRole.Highlight, theme["accent"])
    put(QPalette.ColorRole.HighlightedText, theme["on_accent"])
    put(QPalette.ColorRole.ToolTipBase, theme["panel"])
    put(QPalette.ColorRole.ToolTipText, theme["text"])
    put(QPalette.ColorRole.PlaceholderText, theme["text_dim"])
    dis = QPalette.ColorGroup.Disabled
    put(QPalette.ColorRole.WindowText, theme["disabled_fg"], dis)
    put(QPalette.ColorRole.Text, theme["disabled_fg"], dis)
    put(QPalette.ColorRole.ButtonText, theme["disabled_fg"], dis)
    app.setPalette(pal)


def apply_app_theme(app: QApplication) -> None:
    """Fusion + palette + the single stylesheet. Safe to call on a theme change."""
    if app is None:
        return
    app.setStyle("Fusion")
    _apply_palette(app, THEME)
    check = _asset("assets", "icons", "check.png")
    chevron = _asset("assets", "icons", f"chevron-{THEME.get('glyph', 'light')}.png")
    app.setStyleSheet(build_qss(
        THEME,
        check_icon=check if os.path.exists(check) else "",
        chevron_icon=chevron if os.path.exists(chevron) else "",
    ))


# Single source of truth for ROM extensions lives in the loader; the CLI
# batch command uses the same constant, so discovery can never drift.
from tex_forge.rom.loader import ROM_EXTENSIONS as ROM_EXTS

# Cap discovery so a huge No-Intro set does not stall the grid. Surfaced in the
# UI when hit (no silent truncation, per house rule).
DISCOVERY_CAP = 600


# ==============================================================
# ROM discovery
# ==============================================================

def discover_roms(paths: List[str], cap: int = DISCOVERY_CAP):
    """Walk the configured library paths and return ROM file paths.

    Returns (rom_paths, truncated_bool). De-dups by normalized path so the same
    file under two overlapping library roots only appears once.
    """
    found: List[str] = []
    seen = set()
    truncated = False
    for base in paths:
        if not base or not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for f in sorted(files):
                if f.lower().endswith(ROM_EXTS):
                    full = os.path.join(root, f)
                    key = os.path.normcase(os.path.abspath(full))
                    if key in seen:
                        continue
                    seen.add(key)
                    found.append(full)
                    if len(found) >= cap:
                        truncated = True
                        return found, truncated
    return found, truncated


# ==============================================================
# Worker threads (keep filesystem walks and RomFS parsing off the UI thread)
# ==============================================================

class DiscoverWorker(QThread):
    done = Signal(list, bool)  # rom_paths, truncated

    def __init__(self, paths: List[str]):
        super().__init__()
        self.paths = list(paths)

    def run(self):
        try:
            roms, truncated = discover_roms(self.paths)
        except Exception:
            roms, truncated = [], False
        self.done.emit(roms, truncated)


class ScanWorker(QThread):
    done = Signal(str, dict)  # filepath, scan_result

    def __init__(self, filepath: str):
        super().__init__()
        self.filepath = filepath

    def run(self):
        result = scan_rom(self.filepath)  # never raises
        self.done.emit(self.filepath, result)


class BannerWorker(QThread):
    """Decode a title's HOME Menu banner image off the UI thread.

    Reads the whole ROM (same trade-off as IconLoader, but only for the one
    selected title, on demand). Emits even on failure (rgba None) so the
    window can stop tracking the request; the stage simply keeps whatever it
    is already showing.
    """

    banner_ready = Signal(str, object)  # filepath, rgba ndarray or None

    def __init__(self, filepath: str):
        super().__init__()
        self.filepath = filepath

    def run(self):
        try:
            rgba = get_rom_banner_rgba(self.filepath)
        except Exception:
            rgba = None
        self.banner_ready.emit(self.filepath, rgba)


class ExtractWorker(QThread):
    """Runs run_extraction off the UI thread, forwarding the 4-arg progress
    callback (current, total, path, decoded_ok) into a Qt signal.

    Cancellation is cooperative: request_cancel() sets an Event the pipeline
    checks between files. The pipeline then drains its PNG writers, writes
    partial outputs with summary["canceled"] = True, and run() returns
    normally, so `done` still fires. QThread.terminate() is never used here:
    it cannot stop the pipeline's internal PNG-writer pool (those threads
    kept writing after a terminate) and can corrupt interpreter state.
    """

    progress = Signal(int, int, str, int)
    done = Signal(dict)

    def __init__(self, filepath: str, output_dir: str, options: dict):
        super().__init__()
        self.filepath = filepath
        self.output_dir = output_dir
        self.options = options
        self._cancel = threading.Event()

    def request_cancel(self):
        self._cancel.set()

    def _cb(self, current: int, total: int, path: str, decoded_ok: int):
        self.progress.emit(current, total, path, decoded_ok)

    def run(self):
        result = run_extraction(
            self.filepath, self.output_dir, self.options,
            progress_callback=self._cb,
            cancel_event=self._cancel,
        )
        result["output_dir"] = self.output_dir
        result["filepath"] = self.filepath
        self.done.emit(result)


class IconLoader(QThread):
    """Decode HOME Menu icons off the UI thread, one ROM at a time.

    Sequential on purpose: extract_title_icon reads the whole ROM file, so
    decoding many at once would thrash IO. Emits only successful icons (the tile
    keeps its placeholder otherwise). Skips paths already in the shared cache.
    """

    icon_ready = Signal(str, object)  # filepath, rgba ndarray

    def __init__(self, paths: List[str], have: set):
        super().__init__()
        self._paths = list(paths)
        self._have = set(have)
        self._abort = False

    def stop(self):
        self._abort = True

    def run(self):
        for p in self._paths:
            if self._abort:
                return
            if p in self._have:
                continue
            try:
                rgba = get_rom_icon_rgba(p)
            except Exception:
                rgba = None
            if rgba is not None and not self._abort:
                self.icon_ready.emit(p, rgba)


# ==============================================================
# Queue job model
# ==============================================================

class Job:
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"
    CANCELED = "CANCELED"

    TERMINAL = (COMPLETE, FAILED, CANCELED)

    def __init__(self, path: str):
        self.path = path
        self.state = self.QUEUED
        self.summary: dict = {}
        self.output_dir = ""
        self.error = ""
        self.decoded_ok = 0
        self.progress_text = ""


# ==============================================================
# Status light (idle / busy / milestone / error)
# ==============================================================

class HingeLED(QFrame):
    """Small status light.

    States:
      idle      -> steady cyan (ready)
      busy      -> pulsing green (actively extracting)
      milestone -> brief orange flash (crossing a texture-count threshold)
      error     -> steady red (a job entered FAILED)
    """

    IDLE = QColor("#3EC6FF")
    BUSY = QColor("#3DDC97")
    MILESTONE = QColor("#F0B429")
    ERROR = QColor("#FF5C7A")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self._color = QColor(self.IDLE)
        self._pulsing = False
        self._phase = 0.0
        # Generation counter: set_idle / set_error bump it, which invalidates
        # any pending milestone-flash revert. Without this, a flash landing in
        # the final 700 ms of a run could call set_busy after the queue had
        # already finished, leaving the LED pulsing green while idle.
        self._gen = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._step)

    def set_idle(self):
        self._gen += 1
        self._stop_pulse()
        self._color = QColor(self.IDLE)
        self.update()

    def set_error(self):
        self._gen += 1
        self._stop_pulse()
        self._color = QColor(self.ERROR)
        self.update()

    def set_busy(self):
        self._color = QColor(self.BUSY)
        if not self._pulsing:
            self._pulsing = True
            self._phase = 0.0
            self._timer.start(45)
        self.update()

    def flash_milestone(self, revert_busy: bool = True):
        """Brief orange flash, then return to the busy pulse (or idle)."""
        was_pulsing = self._pulsing
        self._stop_pulse()
        self._color = QColor(self.MILESTONE)
        self.update()
        gen = self._gen
        to_busy = revert_busy and was_pulsing
        QTimer.singleShot(700, lambda: self._revert_flash(gen, to_busy))

    def _revert_flash(self, gen: int, to_busy: bool):
        if gen != self._gen:
            return  # idle/error happened during the flash; do not override it
        if to_busy:
            self.set_busy()
        else:
            self.set_idle()

    def _stop_pulse(self):
        self._pulsing = False
        self._timer.stop()

    def _step(self):
        # phase walks 0..1..0 for a smooth breathing pulse
        self._phase = (self._phase + 0.08) % 2.0
        self.update()

    def _pulse_alpha(self) -> int:
        if not self._pulsing:
            return 255
        tri = self._phase if self._phase <= 1.0 else (2.0 - self._phase)
        return int(150 + 105 * tri)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        core = QColor(self._color)
        core.setAlpha(self._pulse_alpha())
        glow = QColor(self._color)
        glow.setAlpha(int(core.alpha() * 0.28))
        p.setBrush(QBrush(glow))
        p.drawEllipse(0, 0, 14, 14)
        p.setBrush(QBrush(core))
        p.drawEllipse(3, 3, 8, 8)
        p.end()


class ElidedLabel(QLabel):
    """Single-line label that ellipsizes the middle when the pane is narrow."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def set_full_text(self, text: str, tip: str = ""):
        self._full = text
        self.setToolTip(tip or text)
        self._apply()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply()

    def _apply(self):
        width = self.width()
        if width <= 8:
            self.setText(self._full)
            return
        self.setText(self.fontMetrics().elidedText(
            self._full, Qt.TextElideMode.ElideMiddle, max(8, width - 4)))


class DropFrame(QFrame):
    """Visible drop target. Forwards the drop to the main window."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropHint")
        self.setAcceptDrops(True)
        self.setProperty("hot", "false")

    def dragEnterEvent(self, event):
        self.window().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        self.window().dragMoveEvent(event)

    def dragLeaveEvent(self, event):
        pos = self.mapFromGlobal(QCursor.pos())
        if self.rect().contains(pos):
            event.ignore()
            return
        self.window().dragLeaveEvent(event)

    def dropEvent(self, event):
        self.window().dropEvent(event)


# ==============================================================
# Header: name, version, stats, theme, settings, status light
# ==============================================================

class Header(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        _named(self, "Header")
        self.setMinimumHeight(64)
        self.setMaximumHeight(80)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(10)

        self.mark = QLabel()
        self.mark.setFixedSize(32, 32)
        lay.addWidget(self.mark)

        self.title = QLabel("3DS Texture Forge")
        self.title.setObjectName("AppTitle")
        lay.addWidget(self.title)

        self.version = QLabel(f"v{__version__}")
        self.version.setObjectName("VersionPill")
        lay.addWidget(self.version)

        lay.addStretch(1)
        self.led = HingeLED()
        lay.addWidget(self.led)
        self._refresh_mark()

    def place_shelf(self, shelf: QWidget):
        lay = self.layout()
        lay.insertWidget(lay.count() - 1, shelf)

    def _refresh_mark(self):
        pix = app_icon().pixmap(QSize(32, 32))
        if not pix.isNull():
            self.mark.setPixmap(pix)

    def apply_theme(self):
        self._refresh_mark()
        self.led.update()


# ==============================================================
# Checkerboard texture preview
# ==============================================================

class CheckerPreview(QLabel):
    """Paints an alpha checkerboard, then a centered pixmap when one is set."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pix: Optional[QPixmap] = None
        self.setMinimumSize(140, 48)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder = "Select a game to load it onto the stage"
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(1.0)
        self.setGraphicsEffect(self._opacity)
        self._fade = None

    def set_pixmap(self, pix: Optional[QPixmap]):
        self._pix = pix
        self.update()
        self._fade_in()

    def _fade_in(self):
        anim = QPropertyAnimation(self._opacity, b"opacity", self)
        anim.setDuration(180)
        anim.setStartValue(0.35)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        self._fade = anim

    def set_placeholder(self, text: str):
        self._placeholder = text
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        rect = self.rect()
        cell = 12
        light = QColor(THEME["checker_light"])
        dark = QColor(THEME["checker_dark"])
        for y in range(rect.top(), rect.bottom() + cell, cell):
            for x in range(rect.left(), rect.right() + cell, cell):
                c = light if ((x // cell + y // cell) % 2 == 0) else dark
                p.fillRect(x, y, cell, cell, c)
        if self._pix is not None and not self._pix.isNull():
            scaled = self._pix.scaled(
                rect.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = rect.left() + (rect.width() - scaled.width()) // 2
            y = rect.top() + (rect.height() - scaled.height()) // 2
            p.drawPixmap(x, y, scaled)
        else:
            p.setPen(QColor(THEME["stage_dim"]))
            p.setFont(QFont(FONT_FAMILY, 10))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._placeholder)
        p.end()


# ==============================================================
# Stage: selected game, banner, and the latest texture sample
# ==============================================================

class Stage(QWidget):
    """Selected-game band. Compact until a ROM is loaded, then tall enough
    for the metadata rows."""

    density_changed = Signal(bool)  # True when the band is compact

    def __init__(self, parent=None):
        super().__init__(parent)
        _named(self, "Stage")
        self._compact = True
        self._meta = None  # ("dim"|"err"|"rows", title, payload)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(16)

        self.preview = CheckerPreview()
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding,
                                   QSizePolicy.Policy.Expanding)
        lay.addWidget(self.preview, 3)

        meta = QVBoxLayout()
        meta.setSpacing(6)
        self.title = QLabel("No game loaded")
        self.title.setObjectName("StageTitle")
        self.title.setWordWrap(True)
        meta.addWidget(self.title)

        self.fields = QLabel("")
        self.fields.setObjectName("StageFields")
        self.fields.setWordWrap(True)
        self.fields.setTextFormat(Qt.TextFormat.RichText)
        self.fields.setAlignment(Qt.AlignmentFlag.AlignTop)
        meta.addWidget(self.fields)
        meta.addStretch()

        meta_box = QWidget()
        meta_box.setLayout(meta)
        lay.addWidget(meta_box, 2)
        self._apply_density(True)

    def is_compact(self) -> bool:
        return self._compact

    def _apply_density(self, compact: bool):
        """Short band while idle. Taller once a game or a run is on screen."""
        if getattr(self, "_density_ready", False) and self._compact == compact:
            return
        self._density_ready = True
        self._compact = compact
        if compact:
            self.setMinimumHeight(72)
            self.setMaximumHeight(92)
            self.preview.setMinimumHeight(48)
            self.preview.setMaximumHeight(68)
        else:
            self.setMinimumHeight(140)
            self.setMaximumHeight(168)
            self.preview.setMinimumHeight(96)
            self.preview.setMaximumHeight(16777215)
        self.updateGeometry()
        self.density_changed.emit(compact)

    def _paint_meta(self):
        if not self._meta:
            return
        kind, title, payload = self._meta
        self.title.setText(title)
        if kind == "err":
            self.fields.setText(
                f"<span style='color:{THEME['error']}'>{_esc(payload)}</span>"
            )
        elif kind == "dim":
            self.fields.setText(
                f"<span style='color:{THEME['stage_dim']}'>{_esc(payload)}</span>"
            )
        elif kind == "rows":
            # Two columns so six fields fit in the short band without clipping
            # the last row (Chain) or stealing height from the game grid.
            cells = [
                f"<td style='padding:0 14px 2px 0'>"
                f"<b style='color:{THEME['stage_text']}'>{_esc(k)}:</b> "
                f"{_esc(v)}</td>"
                for k, v in payload
            ]
            rows = [
                "<tr>" + "".join(cells[i:i + 2]) + "</tr>"
                for i in range(0, len(cells), 2)
            ]
            self.fields.setText(
                "<table style='border-collapse:collapse'>"
                + "".join(rows) + "</table>"
            )
        else:
            self.fields.setText("")

    def show_loading(self, filepath: str):
        self._apply_density(False)
        self._meta = ("dim", "Loading...", f"Reading {os.path.basename(filepath)}")
        self._paint_meta()
        self.preview.set_pixmap(None)
        self.preview.set_placeholder("Reading ROM...")

    def show_metadata(self, filepath: str, result: Dict):
        self._apply_density(False)
        if not result.get("success"):
            if result.get("is_encrypted"):
                self._meta = ("err", "ROM is encrypted",
                              "Decrypt with GodMode9 first.")
            else:
                self._meta = ("err", "Cannot read ROM",
                              result.get("error_message", "Unknown error"))
            self._paint_meta()
            self.preview.set_pixmap(None)
            self.preview.set_placeholder("No preview")
            return

        name = get_game_name(result.get("title_id", ""),
                             result.get("product_code", ""))
        try:
            size_mb = os.path.getsize(filepath) / (1024 * 1024)
        except OSError:
            size_mb = 0
        rows = [
            ("Title ID", result.get("title_id", "N/A")),
            ("Product", result.get("product_code", "N/A")),
            ("Files", f"{result.get('file_count', 0):,}"),
            ("Contents", str(result.get("content_count", 1))),
            ("ROM size", f"{size_mb:.0f} MB"),
            ("Chain", result.get("chain", "")),
        ]
        self._meta = ("rows", name, rows)
        self._paint_meta()
        self.preview.set_pixmap(None)
        self.preview.set_placeholder("Queue this game and press Extract")

    def show_extracting(self, game_name: str, current: int, total: int,
                        decoded_ok: int):
        self._apply_density(False)
        pct = (current / total * 100) if total else 0
        rows = [
            ("Progress", f"{current}/{total} files ({pct:.0f}%)"),
            ("Textures decoded", f"{decoded_ok:,}"),
        ]
        self._meta = ("rows", f"Extracting: {game_name}", rows)
        self._paint_meta()
        self.preview.set_placeholder("Decoding textures...")

    def show_texture(self, game_name: str, png_path: str, rec: dict,
                    summary: dict):
        """Show one decoded texture as the stage sample, with real metadata."""
        self._apply_density(False)
        pix = QPixmap(png_path) if png_path else None
        self.preview.set_pixmap(pix)
        if pix is None or pix.isNull():
            self.preview.set_placeholder("No previewable texture")

        w = rec.get("width", 0)
        h = rec.get("height", 0)
        fmt = rec.get("detected_format", "?")
        azhash = rec.get("azahar_hash_cityhash64", "")
        decoded = summary.get("textures_decoded_ok", 0)
        unique = summary.get("textures_unique", decoded)
        # width / height are storage dimensions. When the preview shows
        # a cropped visible region inside that surface, name both sizes
        # instead of letting the storage size pose as the image size.
        display = cropped_display_size(rec)
        if display:
            dimensions = (
                f"{w} x {h} storage; {display[0]} x {display[1]} displayed"
            )
        else:
            dimensions = f"{w} x {h}" if w and h else "?"
        # PICA200 textures are always Morton (Z-order) tiled in the ROM; the
        # decoder de-tiles them. There is no per-texture swizzle flag because
        # it is universal (see core/types.Texture).
        rows = [
            ("Sample", os.path.basename(png_path) if png_path else "(none)"),
            ("Dimensions", dimensions),
            ("Pica200 format", str(fmt)),
            ("Swizzle", "Morton (Z-order), de-tiled"),
            ("Azahar hash", azhash if azhash
             else "(normal mode; use Azahar mode for hashes)"),
            ("Decoded", f"{decoded:,} ok / {unique:,} unique"),
        ]
        self._meta = ("rows", game_name, rows)
        self._paint_meta()

    def apply_theme(self):
        self._paint_meta()
        self.preview.update()


# ==============================================================
# Game tile
# ==============================================================

class IconPlate(QWidget):
    """Rounded icon well: gradient base plus the icon (or initials)."""

    RADIUS = 10

    def __init__(self, initials: str, parent=None):
        super().__init__(parent)
        self._initials = initials
        self._pix: Optional[QPixmap] = None
        self.setFixedHeight(62)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_icon(self, pix: Optional[QPixmap]):
        self._pix = pix
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, self.RADIUS, self.RADIUS)
        p.setClipPath(path)

        grad = QLinearGradient(0, r.top(), 0, r.bottom())
        grad.setColorAt(0.0, QColor(THEME["tile_bg"]).lighter(118))
        grad.setColorAt(1.0, QColor(THEME["panel"]))
        p.fillPath(path, QBrush(grad))

        if self._pix is not None and not self._pix.isNull():
            side = int(min(r.width(), r.height())) - 12
            scaled = self._pix.scaled(
                side, side, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = r.left() + (r.width() - scaled.width()) / 2
            y = r.top() + (r.height() - scaled.height()) / 2
            p.drawPixmap(int(x), int(y), scaled)
        else:
            p.setPen(QColor(THEME["accent"]))
            p.setFont(QFont(FONT_FAMILY, 18, QFont.Weight.Bold))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._initials)

        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(THEME["tile_border"]), 1))
        p.drawRoundedRect(r, self.RADIUS, self.RADIUS)
        p.end()


class TwoLineTitle(QWidget):
    """Two centered lines. Extra words end on line 2 with an ellipsis."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._full = text
        font = QFont(FONT_FAMILY)
        font.setPixelSize(11)
        self.setFont(font)
        self.setFixedHeight(self.fontMetrics().lineSpacing() * 2 + 2)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setToolTip(text)

    def set_text(self, text: str):
        self._full = text
        self.setToolTip(text)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setPen(QColor(THEME["text"]))
        painter.setFont(self.font())
        metrics = painter.fontMetrics()
        width = max(1, self.width())

        def advance(value: str) -> int:
            return metrics.horizontalAdvance(value)

        def elide(value: str, limit: int) -> str:
            return metrics.elidedText(value, Qt.TextElideMode.ElideRight, limit)

        lines = layout_two_lines(self._full, width, advance, elide)
        line_h = metrics.lineSpacing()
        for index, line in enumerate(lines):
            painter.drawText(
                QRectF(0, index * line_h, self.width(), line_h),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                line,
            )
        painter.end()


class GameTile(QFrame):
    clicked = Signal(str)

    TILE_W = 120
    TILE_H = 116

    def __init__(self, filepath: str, parent=None):
        super().__init__(parent)
        self.filepath = filepath
        self._selected = False
        self.setFixedSize(self.TILE_W, self.TILE_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("tile", "true")
        self.setProperty("selected", "false")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 4)
        lay.setSpacing(2)

        self.plate = IconPlate(self._initials(filepath))
        lay.addWidget(self.plate)

        visible = os.path.splitext(os.path.basename(filepath))[0]
        self.name_label = TwoLineTitle(visible)
        lay.addWidget(self.name_label)

        self.setToolTip(filepath)
        self._apply_style()

    def set_icon(self, pixmap: QPixmap):
        """Swap the placeholder plate for the real HOME Menu icon."""
        if pixmap is None or pixmap.isNull():
            return
        self.plate.set_icon(pixmap)

    @staticmethod
    def _initials(filepath: str) -> str:
        base = os.path.splitext(os.path.basename(filepath))[0]
        words = [w for w in base.replace("_", " ").split() if w[:1].isalnum()]
        if not words:
            return "3DS"
        return "".join(w[0] for w in words[:2]).upper()

    def set_selected(self, on: bool):
        self._selected = on
        self._apply_style()

    def _apply_style(self):
        self.setProperty("selected", "true" if self._selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event):
        self.clicked.emit(self.filepath)
        super().mousePressEvent(event)


# ==============================================================
# Settings dialog (same keys the main output section edits)
# ==============================================================

class SettingsDialog(QDialog):
    """Edit the extract options that run_extraction reads from config.

    The dialog edits the shared config dict and only writes it on Save.
    """

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Extraction Settings")
        self.setModal(True)
        self.setMinimumWidth(480)
        self.setWindowIcon(app_icon())

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)

        out_label = QLabel("Output base folder (a per-game subfolder is "
                           "created inside it):")
        lay.addWidget(out_label)
        out_row = QHBoxLayout()
        self.out_edit = QLineEdit(cfg.get("last_output_path", "")
                                  or os.path.abspath("output"))
        out_row.addWidget(self.out_edit, 1)
        btn_browse = QPushButton("Browse")
        btn_browse.setIcon(glyph_icon("folder"))
        btn_browse.setIconSize(QSize(16, 16))
        btn_browse.clicked.connect(self._browse)
        out_row.addWidget(btn_browse)
        lay.addLayout(out_row)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Output mode:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Normal (browsable folders)", "normal")
        self.mode_combo.addItem("Azahar (drop-in texture pack names)", "azahar")
        self.mode_combo.setCurrentIndex(
            1 if cfg.get("output_mode") == "azahar" else 0)
        mode_row.addWidget(self.mode_combo, 1)
        lay.addLayout(mode_row)

        hint = QLabel("Azahar mode names files tex1_<W>x<H>_<CityHash64>_"
                      "<code>_mip0.png so the folder drops straight into "
                      "load/textures/<title_id>/.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(hint)

        self.chk_dedup = QCheckBox("Dedup (skip writing duplicate textures)")
        self.chk_dedup.setChecked(bool(cfg.get("dedup", False)))
        self.chk_scan_all = QCheckBox("Scan all files (ignore extension filter; slower)")
        self.chk_scan_all.setChecked(bool(cfg.get("scan_all_files", False)))
        self.chk_dump_raw = QCheckBox("Dump raw texture bytes (raw/*.bin beside PNGs)")
        self.chk_dump_raw.setChecked(bool(cfg.get("dump_raw", False)))
        self.chk_new_folder = QCheckBox("New folder per run (normal mode only; "
                                        "Azahar packs keep one stable folder)")
        self.chk_new_folder.setChecked(bool(cfg.get("new_folder_per_run", True)))
        self.chk_verbose = QCheckBox("Verbose logging")
        self.chk_verbose.setChecked(bool(cfg.get("verbose_logging", False)))
        for chk in (self.chk_dedup, self.chk_scan_all, self.chk_dump_raw,
                    self.chk_new_folder, self.chk_verbose):
            lay.addWidget(chk)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)
        btn_save = QPushButton("Save")
        btn_save.setObjectName("Primary")
        btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_save)
        lay.addLayout(btn_row)

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, "Output base folder",
                                                self.out_edit.text() or "")
        if path:
            self.out_edit.setText(path)

    def _save(self):
        self.cfg["last_output_path"] = self.out_edit.text().strip()
        self.cfg["output_mode"] = self.mode_combo.currentData()
        self.cfg["dedup"] = self.chk_dedup.isChecked()
        self.cfg["scan_all_files"] = self.chk_scan_all.isChecked()
        self.cfg["dump_raw"] = self.chk_dump_raw.isChecked()
        self.cfg["new_folder_per_run"] = self.chk_new_folder.isChecked()
        self.cfg["verbose_logging"] = self.chk_verbose.isChecked()
        save_config(self.cfg)
        self.accept()


# ==============================================================
# Activity shelf: lifetime + session stats, theme, settings
# ==============================================================

class ActivityShelf(QWidget):
    """Lifetime textures and games processed, plus this session's count."""

    theme_changed = Signal(str)
    settings_requested = Signal()

    def __init__(self, current_theme: str = "dark", parent=None):
        super().__init__(parent)
        self._cards: Dict[str, QFrame] = {}
        self._values: Dict[str, QLabel] = {}
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        lay.addWidget(self._make_card("lifetime", "Lifetime", "0"))
        lay.addWidget(self._make_card("games", "Games", "0"))
        lay.addWidget(self._make_card("session", "Session", "0"))

        self.theme_combo = QComboBox()
        for key in ("dark", "sky", "coral"):
            self.theme_combo.addItem(THEMES[key]["name"], key)
        idx = max(0, self.theme_combo.findData(current_theme))
        self.theme_combo.setCurrentIndex(idx)
        self.theme_combo.currentIndexChanged.connect(
            lambda _i: self.theme_changed.emit(self.theme_combo.currentData())
        )
        lay.addWidget(self.theme_combo)

        self.btn_settings = QPushButton("Settings")
        self.btn_settings.clicked.connect(self.settings_requested.emit)
        lay.addWidget(self.btn_settings)
        self.apply_theme()

    def _make_card(self, key: str, label: str, value: str) -> QFrame:
        card = QFrame()
        card.setObjectName("StatChip")
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 4, 10, 4)
        v.setSpacing(0)
        val = QLabel(value)
        val.setObjectName("StatValue")
        val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lab = QLabel(label)
        lab.setObjectName("StatCaption")
        lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(val)
        v.addWidget(lab)
        self._cards[key] = card
        self._values[key] = val
        return card

    def set_stats(self, lifetime_tex: int, games: int, session_tex: int):
        self._values["lifetime"].setText(f"{lifetime_tex:,}")
        self._values["games"].setText(f"{games:,}")
        self._values["session"].setText(f"{session_tex:,}")

    def apply_theme(self):
        self.btn_settings.setIcon(glyph_icon("gear"))
        self.btn_settings.setIconSize(QSize(16, 16))


# ==============================================================
# Progress, log, thumbnail strip
# ==============================================================

class LogView(QWidget):
    """Read-only log. Warnings and errors use the palette's status colors."""

    MAX_BLOCKS = 400

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = QTextEdit()
        self.view.setObjectName("LogView")
        self.view.setReadOnly(True)
        self.view.setAcceptRichText(False)
        self.view.setUndoRedoEnabled(False)
        self.view.setMinimumHeight(36)
        lay.addWidget(self.view)

    def append_line(self, text: str, kind: str = "info"):
        color = {
            "ok": THEME["success"],
            "warn": THEME["warning"],
            "error": THEME["error"],
        }.get(kind, THEME["text_dim"])
        stamp = datetime.now().strftime("%H:%M:%S")
        safe = _esc(text)
        self.view.append(
            f"<span style='color:{color}'>{stamp}  {safe}</span>"
        )
        extra = self.view.document().blockCount() - self.MAX_BLOCKS
        if extra > 0:
            cursor = self.view.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            for _ in range(extra):
                cursor.select(QTextCursor.SelectionType.BlockUnderCursor)
                cursor.removeSelectedText()
                cursor.deleteChar()
            self.view.moveCursor(QTextCursor.MoveOperation.End)


class ThumbGrid(QWidget):
    """Bounded thumbnail strip. At most MAX images, scaled once and cached."""

    MAX = 16
    CELL = 56

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cache: Dict[str, tuple] = {}
        self._shown: List[str] = []
        self._signature: List[tuple] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.empty = QLabel("Decoded textures show up here.")
        self.empty.setObjectName("Hint")
        lay.addWidget(self.empty)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFixedHeight(self.CELL + 10)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        self.row = QHBoxLayout(host)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(8)
        self.cells: List[QLabel] = []
        for _ in range(self.MAX):
            lab = QLabel()
            lab.setObjectName("Thumb")
            lab.setFixedSize(self.CELL, self.CELL)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.hide()
            self.row.addWidget(lab)
            self.cells.append(lab)
        self.row.addStretch(1)
        self.scroll.setWidget(host)
        self.scroll.hide()
        lay.addWidget(self.scroll)

    def _file_stamp(self, path: str):
        """mtime plus size, so an in-place rewrite is not treated as unchanged."""
        try:
            return (path, os.path.getmtime(path), os.path.getsize(path))
        except OSError:
            return (path, None, None)

    def show_paths(self, paths: List[str]):
        paths = [p for p in paths if p][:self.MAX]
        signature = [self._file_stamp(path) for path in paths]
        # Same paths are not enough: a PNG can be rewritten in place, or the
        # first read can land on a partial file. Reload when the stamp
        # changes, or when a previous read never produced a pixmap.
        unchanged = signature == self._signature and all(
            path in self._cache for path in paths)
        if unchanged:
            return
        self._shown = list(paths)
        self._signature = signature
        any_pix = False
        for i, lab in enumerate(self.cells):
            if i >= len(paths):
                lab.hide()
                lab.clear()
                continue
            pix = self._load(paths[i])
            if pix is None:
                lab.hide()
                lab.clear()
                continue
            lab.setPixmap(pix)
            lab.setToolTip(paths[i])
            lab.show()
            any_pix = True
        self.empty.setVisible(not any_pix)
        self.scroll.setVisible(any_pix)

    def _load(self, path: str):
        try:
            mtime = os.path.getmtime(path)
            size = os.path.getsize(path)
        except OSError:
            return None
        hit = self._cache.get(path)
        if hit and hit[0] == mtime and hit[1] == size:
            return hit[2]
        pix = QPixmap(path)
        if pix.isNull():
            return None
        scaled = pix.scaled(
            self.CELL - 8, self.CELL - 8,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._cache[path] = (mtime, size, scaled)
        if len(self._cache) > 48:
            for key in list(self._cache):
                if key not in self._shown:
                    self._cache.pop(key, None)
                if len(self._cache) <= 32:
                    break
        return scaled


class ThumbListWorker(QThread):
    """Directory walk for the thumbnail strip. Pixmaps stay on the GUI thread."""

    listed = Signal(str, list)  # output_dir, paths

    def __init__(self, output_dir: str, extra: str, cap: int):
        super().__init__()
        self.output_dir = output_dir
        self.extra = extra
        self.cap = cap

    def run(self):
        paths = get_output_previews(self.output_dir, max_count=self.cap)
        if self.extra and self.extra not in paths:
            paths = [self.extra, *paths][:self.cap]
        self.listed.emit(self.output_dir, paths)


class ProgressPanel(QWidget):
    """Bar, current file, and decoded / failed / elapsed readouts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._failed_pending = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        self.bar = QProgressBar()
        self.bar.setObjectName("ExtractProgress")
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFormat("%p%")
        self.bar.setTextVisible(True)
        lay.addWidget(self.bar)

        file_cap = QLabel("Current file")
        file_cap.setObjectName("MetricCaption")
        lay.addWidget(file_cap)
        self.file_label = ElidedLabel("Idle")
        self.file_label.setObjectName("FileName")
        lay.addWidget(self.file_label)

        row = QHBoxLayout()
        row.setSpacing(18)
        self.decoded = self._metric(row, "Decoded", "0")
        self.failed = self._metric(row, "Failed", "0")
        self.elapsed = self._metric(row, "Elapsed", "00:00")
        row.addStretch(1)
        lay.addLayout(row)

    def _metric(self, row: QHBoxLayout, caption: str, value: str) -> QLabel:
        col = QVBoxLayout()
        col.setSpacing(0)
        lab = QLabel(value)
        lab.setObjectName("MetricValue")
        cap = QLabel(caption)
        cap.setObjectName("MetricCaption")
        col.addWidget(lab)
        col.addWidget(cap)
        row.addLayout(col)
        return lab

    def begin_job(self):
        self._failed_pending = True
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFormat("%p%")
        self.file_label.set_full_text("Starting")
        self.decoded.setText("0")
        self.failed.setText("pending")
        self.elapsed.setText("00:00")

    def update_progress(self, current: int, total: int, path: str, decoded_ok: int):
        if total > 0:
            self.bar.setRange(0, total)
            self.bar.setValue(min(current, total))
            self.bar.setFormat(f"%p%  {current}/{total}")
        else:
            self.bar.setRange(0, 0)
        name = os.path.basename(path) if path else "Scanning"
        self.file_label.set_full_text(name, path or name)
        self.decoded.setText(f"{decoded_ok:,}")
        if self._failed_pending:
            self.failed.setText("pending")

    def set_elapsed(self, seconds: float):
        self.elapsed.setText(format_elapsed(seconds))

    def finish_job(self, decoded: int, failed: int, elapsed_s: float, complete: bool):
        self._failed_pending = False
        self.decoded.setText(f"{int(decoded):,}")
        self.failed.setText(f"{int(failed):,}")
        self.elapsed.setText(format_elapsed(elapsed_s))
        if complete:
            self.bar.setRange(0, 100)
            self.bar.setValue(100)
            self.bar.setFormat("%p%")


class _LogBridge(QObject):
    """Queued hop from a worker thread's logging call onto the GUI thread."""

    line = Signal(str, str)  # kind, message


class _GuiLogHandler(logging.Handler):
    """Forward tex_forge warnings and errors into the log panel.

    Info records are shown only when verbose logging is on. Debug stays in
    the rotating file log. The handler never raises into the pipeline.
    """

    def __init__(self, bridge: _LogBridge, verbose_getter):
        super().__init__(level=logging.INFO)
        self._bridge = bridge
        self._verbose_getter = verbose_getter

    def detach(self):
        self._bridge = None

    def emit(self, record: logging.LogRecord):
        bridge = self._bridge
        if bridge is None:
            return
        try:
            if record.levelno < logging.WARNING:
                if record.levelno < logging.INFO or not self._verbose_getter():
                    return
                kind = "info"
            elif record.levelno >= logging.ERROR:
                kind = "error"
            else:
                kind = "warn"
            bridge.line.emit(kind, record.getMessage())
        except Exception:
            return


# ==============================================================
# Workbench: input, queue, output options, extract, progress
# ==============================================================

class Workbench(QWidget):
    tile_selected = Signal(str)
    queue_requested = Signal(str)
    start_requested = Signal()
    stop_requested = Signal()
    jobs_changed = Signal()

    GRID_COLS = 5

    # Mid-tone status colors so the queue reads on both dark and light lists.
    STATE_BADGE = {
        Job.QUEUED:   ("•", "#5C7080"),
        Job.RUNNING:  ("▶", "#0B7CAD"),
        Job.COMPLETE: ("✓", "#157A45"),
        Job.FAILED:   ("✗", "#C62828"),
        Job.CANCELED: ("⊘", "#8A5A00"),
    }

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        _named(self, "Workbench")
        self.cfg = cfg
        self._tiles: List[GameTile] = []
        self._selected_tile: Optional[GameTile] = None
        self.jobs: List[Job] = []
        self._scrolls: List[QScrollArea] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(0)

        self.shelf = ActivityShelf(cfg.get("theme", "dark"))

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        body.setHandleWidth(8)
        self.body_split = body

        left = self._build_input()
        right = self._build_side()
        body.addWidget(left)
        body.addWidget(right)
        body.setStretchFactor(0, 3)
        body.setStretchFactor(1, 2)
        body.setSizes([700, 400])
        root.addWidget(body, 1)

        log_box = QGroupBox("Log")
        log_lay = QVBoxLayout(log_box)
        log_lay.setContentsMargins(8, 6, 8, 6)
        self.log = LogView()
        self.log.view.setMinimumHeight(36)
        self.log.view.setMaximumHeight(52)
        log_lay.addWidget(self.log)
        root.addWidget(log_box)

        self.log.append_line(
            "Ready. Drop a decrypted .3ds or .cia file, or add a library folder.",
            "info",
        )
        self.apply_theme()

    # ---- left: input ROM ----

    def _build_input(self) -> QWidget:
        host = QWidget()
        outer = QVBoxLayout(host)
        outer.setContentsMargins(0, 0, 4, 0)
        outer.setSpacing(0)

        group = QGroupBox("Input ROM")
        lay = QVBoxLayout(group)
        lay.setSpacing(8)

        self.drop_frame = DropFrame()
        drop_row = QHBoxLayout(self.drop_frame)
        drop_row.setContentsMargins(12, 8, 12, 8)
        drop_row.setSpacing(8)
        self.drop_icon = QLabel()
        self.drop_icon.setFixedSize(20, 20)
        drop_row.addWidget(self.drop_icon)
        self.drop_text = QLabel(
            "Drop a decrypted .3ds or .cia here, or add a library folder.")
        self.drop_text.setWordWrap(True)
        drop_row.addWidget(self.drop_text, 1)
        lay.addWidget(self.drop_frame)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.path_input = QLineEdit("; ".join(self.cfg.get("library_paths", [])))
        self.path_input.setToolTip(
            "Library folders, separated by ';'. Edit and press Rescan."
        )
        path_row.addWidget(self.path_input, 1)
        self.btn_add = QPushButton("Add folder")
        self.btn_add.clicked.connect(self._add_folder)
        path_row.addWidget(self.btn_add)
        self.btn_rescan = QPushButton("Rescan")
        self.btn_rescan.clicked.connect(self._rescan_clicked)
        path_row.addWidget(self.btn_rescan)
        lay.addLayout(path_row)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText(
            "Filter games (type part of a filename)...")
        self.filter_input.setClearButtonEnabled(True)
        self.filter_input.textChanged.connect(self._apply_filter)
        filter_row.addWidget(self.filter_input, 1)
        self.btn_queue_all = QPushButton("Queue All")
        self.btn_queue_all.setToolTip(
            "Queue every visible game (respects the filter).")
        self.btn_queue_all.clicked.connect(self._queue_all_visible)
        filter_row.addWidget(self.btn_queue_all)
        lay.addLayout(filter_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(2, 2, 2, 2)
        self.grid.setSpacing(10)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.scroll.setWidget(self.grid_host)
        lay.addWidget(self.scroll, 1)
        self._scrolls.append(self.scroll)

        qhead = QHBoxLayout()
        self.queue_label = QLabel("Queue")
        self.queue_label.setObjectName("SectionLabel")
        qhead.addWidget(self.queue_label)
        qhead.addStretch(1)
        self.btn_queue_fold = QPushButton("Hide")
        self.btn_queue_fold.setToolTip("Collapse or expand the queue list.")
        self.btn_queue_fold.clicked.connect(self._toggle_queue)
        qhead.addWidget(self.btn_queue_fold)
        self.btn_clear = QPushButton("Clear Queue")
        self.btn_clear.clicked.connect(self._clear_queue)
        qhead.addWidget(self.btn_clear)
        lay.addLayout(qhead)

        self.queue_list = QListWidget()
        self.queue_list.setFixedHeight(64)
        self.queue_list.setToolTip("Double-click a completed job to open its "
                                   "output folder. Right-click to remove an "
                                   "item.")
        self.queue_list.itemDoubleClicked.connect(self._open_job_output)
        self.queue_list.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue_list.customContextMenuRequested.connect(
            self._queue_context_menu)
        lay.addWidget(self.queue_list)

        self.status = QLabel("")
        self.status.setObjectName("StatusLine")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        outer.addWidget(group)
        host.setMinimumWidth(420)
        return host

    # ---- right: output, extract, progress, log, thumbs ----

    def _build_side(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scrolls.append(scroll)
        self.side_scroll = scroll

        host = QWidget()
        host.setSizePolicy(QSizePolicy.Policy.Preferred,
                           QSizePolicy.Policy.Expanding)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(4, 0, 8, 0)
        lay.setSpacing(10)

        out = QGroupBox("Output and Azahar pack")
        form = QVBoxLayout(out)
        form.setSpacing(8)
        out_row = QHBoxLayout()
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("Output folder")
        self.out_edit.setToolTip(
            "A per-game subfolder is created inside this folder.")
        out_row.addWidget(self.out_edit, 1)
        self.btn_browse_out = QPushButton("Browse")
        self.btn_browse_out.clicked.connect(self._browse_output)
        out_row.addWidget(self.btn_browse_out)
        form.addLayout(out_row)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Mode"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Normal (browsable folders)", "normal")
        self.mode_combo.addItem("Azahar (drop-in texture pack names)", "azahar")
        self.mode_combo.setToolTip(
            "Azahar mode names files tex1_<W>x<H>_<CityHash64>_<code>_mip0.png "
            "so the folder drops straight into load/textures/<title_id>/.")
        mode_row.addWidget(self.mode_combo, 1)
        form.addLayout(mode_row)

        checks = QGridLayout()
        checks.setHorizontalSpacing(12)
        checks.setVerticalSpacing(4)
        self.chk_dedup = QCheckBox("Dedup duplicates")
        self.chk_dedup.setToolTip("Skip writing duplicate textures.")
        self.chk_scan_all = QCheckBox("Scan all files")
        self.chk_scan_all.setToolTip("Ignore the extension filter. Slower.")
        self.chk_dump_raw = QCheckBox("Dump raw bytes")
        self.chk_dump_raw.setToolTip("Write raw/*.bin beside the PNGs.")
        self.chk_new_folder = QCheckBox("New folder per run")
        self.chk_new_folder.setToolTip(
            "Normal mode only. Azahar packs keep one stable folder.")
        self.chk_verbose = QCheckBox("Verbose log")
        self.chk_verbose.setToolTip("Also show info lines from the extractor.")
        for i, chk in enumerate((self.chk_dedup, self.chk_scan_all,
                                 self.chk_dump_raw, self.chk_new_folder,
                                 self.chk_verbose)):
            checks.addWidget(chk, i // 2, i % 2)
        form.addLayout(checks)
        lay.addWidget(out)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.btn_start = QPushButton("Extract")
        self.btn_start.setObjectName("ExtractButton")
        self.btn_start.setToolTip("Extract every ROM currently queued.")
        self.btn_start.setEnabled(False)
        self.btn_start.clicked.connect(self.start_requested.emit)
        actions.addWidget(self.btn_start, 1)
        self.btn_stop = QPushButton("Stop")
        self.btn_stop.setEnabled(False)
        self.btn_stop.setToolTip("Stop after the current file. Partial output is kept.")
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        actions.addWidget(self.btn_stop)
        lay.addLayout(actions)

        progress_box = QGroupBox("Progress")
        progress_lay = QVBoxLayout(progress_box)
        self.progress = ProgressPanel()
        progress_lay.addWidget(self.progress)
        lay.addWidget(progress_box)

        results = QGroupBox("Results")
        results_lay = QVBoxLayout(results)
        self.thumbs = ThumbGrid()
        results_lay.addWidget(self.thumbs)
        lay.addWidget(results)
        self._scrolls.append(self.thumbs.scroll)

        self._load_output_form(connect=False)
        self.out_edit.editingFinished.connect(self.commit_output)
        self.mode_combo.currentIndexChanged.connect(self.commit_output)
        for chk in (self.chk_dedup, self.chk_scan_all, self.chk_dump_raw,
                    self.chk_new_folder, self.chk_verbose):
            chk.toggled.connect(self.commit_output)

        scroll.setWidget(host)
        scroll.setMinimumWidth(320)
        return scroll

    def _load_output_form(self, connect: bool = True):
        widgets = (self.out_edit, self.mode_combo, self.chk_dedup,
                   self.chk_scan_all, self.chk_dump_raw, self.chk_new_folder,
                   self.chk_verbose)
        for w in widgets:
            w.blockSignals(True)
        self.out_edit.setText(self.cfg.get("last_output_path", "")
                              or os.path.abspath("output"))
        self.mode_combo.setCurrentIndex(
            1 if self.cfg.get("output_mode") == "azahar" else 0)
        self.chk_dedup.setChecked(bool(self.cfg.get("dedup", False)))
        self.chk_scan_all.setChecked(bool(self.cfg.get("scan_all_files", False)))
        self.chk_dump_raw.setChecked(bool(self.cfg.get("dump_raw", False)))
        self.chk_new_folder.setChecked(bool(self.cfg.get("new_folder_per_run", True)))
        self.chk_verbose.setChecked(bool(self.cfg.get("verbose_logging", False)))
        for w in widgets:
            w.blockSignals(False)
        if not connect:
            return

    def load_output_form(self):
        """Reload widgets from cfg (after the settings dialog saves)."""
        self._load_output_form()

    def commit_output(self, *_args):
        """Write the output section back to the same config keys extract uses."""
        self.cfg["last_output_path"] = self.out_edit.text().strip()
        self.cfg["output_mode"] = self.mode_combo.currentData()
        self.cfg["dedup"] = self.chk_dedup.isChecked()
        self.cfg["scan_all_files"] = self.chk_scan_all.isChecked()
        self.cfg["dump_raw"] = self.chk_dump_raw.isChecked()
        self.cfg["new_folder_per_run"] = self.chk_new_folder.isChecked()
        self.cfg["verbose_logging"] = self.chk_verbose.isChecked()
        save_config(self.cfg)

    def _browse_output(self):
        path = QFileDialog.getExistingDirectory(
            self, "Output base folder", self.out_edit.text() or "")
        if path:
            self.out_edit.setText(path)
            self.commit_output()

    def set_drop_hot(self, hot: bool):
        self.drop_frame.setProperty("hot", "true" if hot else "false")
        self.drop_frame.style().unpolish(self.drop_frame)
        self.drop_frame.style().polish(self.drop_frame)
        self.drop_frame.update()

    def _refresh_drop_icon(self):
        icon = glyph_icon("rom")
        pix = icon.pixmap(QSize(20, 20))
        if not pix.isNull():
            self.drop_icon.setPixmap(pix)

    def _fill_scroll_viewports(self):
        color = QColor(THEME["bg"])
        for scroll in self._scrolls:
            pal = scroll.viewport().palette()
            pal.setColor(QPalette.ColorRole.Window, color)
            scroll.viewport().setPalette(pal)
            scroll.viewport().setAutoFillBackground(True)

    def apply_theme(self):
        self._fill_scroll_viewports()
        self._refresh_drop_icon()
        self.btn_add.setIcon(glyph_icon("folder"))
        self.btn_add.setIconSize(QSize(16, 16))
        self.btn_browse_out.setIcon(glyph_icon("folder"))
        self.btn_browse_out.setIconSize(QSize(16, 16))
        self.shelf.apply_theme()
        for tile in self._tiles:
            tile._apply_style()
            tile.plate.update()
            tile.name_label.update()

    # ---- grid population ----

    def populate(self, rom_paths: List[str], truncated: bool):
        for t in self._tiles:
            t.setParent(None)
            t.deleteLater()
        self._tiles = []
        self._selected_tile = None

        if not rom_paths:
            self.status.setText(
                "No ROMs found. Add a folder of decrypted .3ds/.cia files, "
                "then press Rescan."
            )
            return

        for i, path in enumerate(rom_paths):
            tile = GameTile(path)
            tile.clicked.connect(self._on_tile_clicked)
            r, c = divmod(i, self.GRID_COLS)
            self.grid.addWidget(tile, r, c)
            self._tiles.append(tile)

        msg = f"{len(rom_paths)} ROMs"
        if truncated:
            msg += f" (showing first {DISCOVERY_CAP}; narrow the library paths to see the rest)"
        self.status.setText(msg)
        # A rescan must not silently clear an active filter.
        if self.filter_input.text().strip():
            self._apply_filter()

    def _on_tile_clicked(self, path: str):
        for t in self._tiles:
            t.set_selected(t.filepath == path)
            if t.filepath == path:
                self._selected_tile = t
        self.tile_selected.emit(path)
        # Selecting a tile queues it, same as before.
        self.queue_requested.emit(path)

    # ---- filter + batch queueing ----

    def _apply_filter(self, _text: str = ""):
        """Show only tiles whose filename contains the filter text, and
        re-pack the grid so visible tiles fill rows without gaps."""
        needle = self.filter_input.text().strip().lower()
        visible = []
        for tile in self._tiles:
            hit = (not needle) or (needle in
                                   os.path.basename(tile.filepath).lower())
            # setHidden + isHidden track the tile's OWN flag, which stays
            # correct even while the window itself is not yet shown
            # (isVisible() is false for every child of an unshown window).
            tile.setHidden(not hit)
            if hit:
                visible.append(tile)
        for tile in self._tiles:
            self.grid.removeWidget(tile)
        for i, tile in enumerate(visible):
            r, c = divmod(i, self.GRID_COLS)
            self.grid.addWidget(tile, r, c)
        if needle:
            self.status.setText(
                f"{len(visible)} of {len(self._tiles)} ROMs match "
                f"'{self.filter_input.text().strip()}'")
        elif self._tiles:
            self.status.setText(f"{len(self._tiles)} ROMs")

    def _queue_all_visible(self):
        added = 0
        for tile in self._tiles:
            if not tile.isHidden():
                before = len(self.queued_jobs())
                self.add_to_queue(tile.filepath)
                if len(self.queued_jobs()) > before:
                    added += 1
        if added:
            self.status.setText(f"Queued {added} game(s). Press Extract.")
        elif self._tiles:
            self.status.setText("Everything visible is already queued "
                                "or running.")

    def add_to_queue(self, path: str):
        existing = self.job_for(path)
        base = os.path.basename(path)
        if existing is not None:
            # Clicking a finished (or failed/canceled) game re-queues it for
            # another run; a QUEUED or RUNNING job is left alone.
            if existing.state in Job.TERMINAL:
                existing.state = Job.QUEUED
                existing.summary = {}
                existing.error = ""
                existing.decoded_ok = 0
                existing.progress_text = ""
                self._render_queue()
                self.jobs_changed.emit()
                self.log.append_line(f"Re-queued {base}", "info")
            return
        self.jobs.append(Job(path))
        self._render_queue()
        self.jobs_changed.emit()
        self.log.append_line(f"Queued {base}", "info")

    def job_for(self, path: str) -> Optional[Job]:
        for j in self.jobs:
            if j.path == path:
                return j
        return None

    def queued_jobs(self) -> List[Job]:
        return [j for j in self.jobs if j.state == Job.QUEUED]

    def set_job_state(self, path: str, state: str):
        j = self.job_for(path)
        if j:
            j.state = state
            self._render_queue()
            self.jobs_changed.emit()

    def _render_queue(self):
        self.queue_list.clear()
        for j in self.jobs:
            badge, color = self.STATE_BADGE.get(j.state, ("•", THEME["text_dim"]))
            label = f"{badge}  {os.path.basename(j.path)}"
            if j.state == Job.RUNNING and j.progress_text:
                label += f"   {j.progress_text}"
            elif j.state == Job.COMPLETE and j.decoded_ok:
                label += f"   {j.decoded_ok:,} tex"
            item = QListWidgetItem(label)
            item.setToolTip(j.path)
            item.setForeground(QColor(color))
            self.queue_list.addItem(item)

    def update_controls(self, running: bool):
        self.btn_start.setEnabled(bool(self.queued_jobs()) and not running)
        self.btn_stop.setEnabled(running)

    def _toggle_queue(self):
        show = not self.queue_list.isVisible()
        self.queue_list.setVisible(show)
        self.btn_queue_fold.setText("Hide" if show else "Show")

    def _clear_queue(self):
        # Remove everything not currently RUNNING. QUEUED jobs are exactly
        # what someone pressing "Clear Queue" wants gone.
        self.jobs = [j for j in self.jobs if j.state == Job.RUNNING]
        self._render_queue()
        self.jobs_changed.emit()

    def _queue_context_menu(self, pos):
        """Right-click on a queue item: remove it, or open its output."""
        item = self.queue_list.itemAt(pos)
        if item is None:
            return
        row = self.queue_list.row(item)
        if not (0 <= row < len(self.jobs)):
            return
        job = self.jobs[row]
        menu = QMenu(self)
        act_remove = None
        if job.state != Job.RUNNING:
            act_remove = menu.addAction("Remove from queue")
        act_open = None
        if job.output_dir and os.path.isdir(job.output_dir):
            act_open = menu.addAction("Open output folder")
        if menu.isEmpty():
            return
        chosen = menu.exec(self.queue_list.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_remove:
            self.jobs.remove(job)
            self._render_queue()
            self.jobs_changed.emit()
        elif chosen is act_open:
            self._open_job_output(item)

    def _open_job_output(self, item: QListWidgetItem):
        """Open a finished job's output folder in the system file manager."""
        row = self.queue_list.row(item)
        if not (0 <= row < len(self.jobs)):
            return
        job = self.jobs[row]
        if not job.output_dir or not os.path.isdir(job.output_dir):
            return
        try:
            if sys.platform == "win32":
                os.startfile(job.output_dir)  # noqa: S606 (user-initiated)
            elif sys.platform == "darwin":
                import subprocess
                subprocess.Popen(["open", job.output_dir])
            else:
                import subprocess
                subprocess.Popen(["xdg-open", job.output_dir])
        except OSError:
            pass

    # ---- path bar actions ----

    def current_paths(self) -> List[str]:
        return [p.strip() for p in self.path_input.text().split(";") if p.strip()]

    def _add_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Add ROM folder")
        if path:
            paths = self.current_paths()
            if path not in paths:
                paths.append(path)
            self.path_input.setText("; ".join(paths))
            self._rescan_clicked()

    def _rescan_clicked(self):
        paths = self.current_paths()
        self.cfg["library_paths"] = paths
        save_config(self.cfg)
        self.status.setText("Scanning library...")
        self.rescan(paths)

    # set by the window so the workbench can kick off discovery
    rescan_callback = None

    def rescan(self, paths: List[str]):
        if callable(self.rescan_callback):
            self.rescan_callback(paths)


# ==============================================================
# Main window
# ==============================================================

class HomeMenuWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        # Scan workers are never terminated (QThread.terminate can corrupt
        # interpreter state mid-parse). Instead every launched worker is kept
        # alive in this list until its own finished signal fires, and
        # _on_scan_done drops results for anything that is no longer the
        # selected tile. Rapid tile-clicking therefore just races harmlessly.
        self._scan_workers: List[ScanWorker] = []
        self._selected_path: str = ""
        self._discover_worker: Optional[DiscoverWorker] = None
        self._pending_paths: List[str] = []
        self._launched_paths: List[str] = []
        self._scan_cache: Dict[str, dict] = {}
        self._extract_worker: Optional[ExtractWorker] = None
        self._current_job: Optional[Job] = None
        self._queue_running = False
        self._stop_requested = False
        self._milestone_step = 5000   # orange flash every N decoded textures
        self._milestone_bucket = 0
        self._icon_cache: Dict[str, QPixmap] = {}
        self._icon_loader: Optional[IconLoader] = None
        # Banner art for the stage: decoded on demand for the selected title,
        # cached by path. None is cached too, so a title with no usable
        # banner is not re-read on every click.
        self._banner_cache: Dict[str, Optional[QPixmap]] = {}
        self._banner_workers: List[BannerWorker] = []
        self._session_textures = 0
        self._session_games = 0
        self._elapsed_origin: Optional[float] = None
        self._last_thumb_refresh = 0.0
        self._thumb_worker: Optional[ThumbListWorker] = None
        self._thumb_pending: Optional[tuple] = None
        self._thumb_request: Optional[tuple] = None
        self._log_handler: Optional[_GuiLogHandler] = None
        self._log_bridge = _LogBridge(self)
        self._log_bridge.line.connect(self._on_log_line)
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(500)
        self._elapsed_timer.timeout.connect(self._tick_elapsed)

        self._seed_lifetime_if_needed()
        set_theme(self.cfg.get("theme", "dark"))

        self.setWindowTitle("3DS Texture Forge")
        self.setWindowIcon(app_icon())
        # Keep the floor the layout was designed against. Content below this
        # scrolls instead of collapsing the primary controls.
        self.setMinimumSize(900, 680)
        self.resize(self.cfg.get("window_width", 1120),
                    self.cfg.get("window_height", 920))

        central = _named(QWidget(), "Central")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = Header()
        root.addWidget(self.header)

        self.split = QSplitter(Qt.Orientation.Vertical)
        self.split.setHandleWidth(8)
        self.split.setChildrenCollapsible(False)
        self.stage = Stage()
        self.workbench = Workbench(self.cfg)
        self.header.place_shelf(self.workbench.shelf)
        self.workbench.rescan_callback = self._start_discovery
        self.split.addWidget(self.stage)
        self.split.addWidget(self.workbench)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.stage.density_changed.connect(self._on_stage_density)
        self._on_stage_density(self.stage.is_compact())
        root.addWidget(self.split, 1)

        self.workbench.tile_selected.connect(self._on_tile_selected)
        self.workbench.queue_requested.connect(self.workbench.add_to_queue)
        self.workbench.start_requested.connect(self._start_queue)
        self.workbench.stop_requested.connect(self._stop_queue)
        self.workbench.jobs_changed.connect(
            lambda: self.workbench.update_controls(self._queue_running)
        )
        self.workbench.shelf.theme_changed.connect(self._on_theme_changed)
        self.workbench.shelf.settings_requested.connect(self._open_settings)
        self._refresh_shelf()

        self._install_log_handler()
        # Apply the saved theme once so startup matches it.
        self.apply_theme()

        # Drag a ROM (or a handful) anywhere onto the window to queue it, even
        # if it lives outside the library paths.
        self.setAcceptDrops(True)

        # initial discovery from configured paths
        self._start_discovery(self.cfg.get("library_paths", []))

    # ---- log panel ----

    def _install_log_handler(self):
        self._log_handler = _GuiLogHandler(
            self._log_bridge, lambda: bool(self.cfg.get("verbose_logging", False)))
        logging.getLogger("tex_forge").addHandler(self._log_handler)

    def _detach_log_handler(self):
        handler = self._log_handler
        if handler is None:
            return
        handler.detach()
        logging.getLogger("tex_forge").removeHandler(handler)
        self._log_handler = None

    def _on_log_line(self, kind: str, message: str):
        self.workbench.log.append_line(message, kind)

    def _log(self, text: str, kind: str = "info"):
        self.workbench.log.append_line(text, kind)

    def _tick_elapsed(self):
        if self._elapsed_origin is None:
            return
        self.workbench.progress.set_elapsed(time.monotonic() - self._elapsed_origin)

    def _on_stage_density(self, compact: bool):
        if compact:
            self.split.setSizes([88, 820])
        else:
            self.split.setSizes([152, 760])

    def _refresh_thumbs_for(self, output_dir: str, extra: str = ""):
        """List PNGs off the UI thread. The strip still caps at ThumbGrid.MAX."""
        if not output_dir:
            return
        self._thumb_pending = (output_dir, extra)
        if self._thumb_worker is not None and self._thumb_worker.isRunning():
            return
        self._start_thumb_list()

    def _start_thumb_list(self):
        if not self._thumb_pending:
            return
        output_dir, extra = self._thumb_pending
        self._thumb_pending = None
        self._thumb_request = (output_dir, extra)
        worker = ThumbListWorker(output_dir, extra, ThumbGrid.MAX)
        self._thumb_worker = worker
        worker.listed.connect(self._on_thumbs_listed)
        worker.finished.connect(lambda w=worker: self._reap_thumb_worker(w))
        worker.start()

    def _on_thumbs_listed(self, output_dir: str, paths: list):
        if self._thumb_request and self._thumb_request[0] != output_dir:
            return
        self.workbench.thumbs.show_paths(paths)

    def _reap_thumb_worker(self, worker: "ThumbListWorker"):
        if self._thumb_worker is worker:
            self._thumb_worker = None
        worker.deleteLater()
        if self._thumb_pending:
            self._start_thumb_list()

    def _release_thumb_worker(self):
        """Finish or detach the listing thread before the window is destroyed.

        QThread aborts the process if its object is destroyed while running.
        A walk that outlasts the short wait is unparented and deletes itself
        when it finishes, so close does not kill it.
        """
        self._thumb_pending = None
        worker = self._thumb_worker
        self._thumb_worker = None
        if worker is None:
            return
        worker.blockSignals(True)
        still_running = worker.isRunning() and not worker.wait(5000)
        if not still_running:
            worker.deleteLater()
            return
        worker.setParent(None)
        worker.blockSignals(False)
        if worker.isRunning():
            worker.finished.connect(worker.deleteLater)
        else:
            worker.deleteLater()

    # ---- drag and drop ----

    def dragEnterEvent(self, event):
        if any(u.isLocalFile()
               and u.toLocalFile().lower().endswith(ROM_EXTS)
               for u in event.mimeData().urls()):
            event.acceptProposedAction()
            self.workbench.set_drop_hot(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dragLeaveEvent(self, event):
        self.workbench.set_drop_hot(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self.workbench.set_drop_hot(False)
        paths = [u.toLocalFile() for u in event.mimeData().urls()
                 if u.isLocalFile()
                 and u.toLocalFile().lower().endswith(ROM_EXTS)]
        self._ingest_dropped_paths(paths)
        event.acceptProposedAction()

    def _ingest_dropped_paths(self, paths: List[str]):
        """Queue dropped ROM files and stage-scan the first one.

        Queueing works by path alone, so a dropped ROM outside the library
        folders still extracts fine; it simply has no grid tile.
        """
        valid = [p for p in paths if os.path.isfile(p)]
        if not valid:
            return
        for p in valid:
            self.workbench.add_to_queue(p)
        self._on_tile_selected(valid[0])
        self.workbench.status.setText(
            f"Queued {len(valid)} dropped ROM(s). Press Extract.")

    # ---- discovery ----

    def _start_discovery(self, paths: List[str]):
        # Record the latest request. If a walk is already in flight, it will be
        # relaunched with these paths when it finishes, so rapid Rescans are
        # never silently dropped.
        self._pending_paths = list(paths)
        if self._discover_worker and self._discover_worker.isRunning():
            return
        self._launch_discovery()

    def _launch_discovery(self):
        self._launched_paths = list(self._pending_paths)
        self._discover_worker = DiscoverWorker(self._launched_paths)
        self._discover_worker.done.connect(self._on_discovery_done)
        self._discover_worker.start()

    def _on_discovery_done(self, roms: list, truncated: bool):
        self.workbench.populate(roms, truncated)
        self._apply_cached_icons()
        self._start_icon_loading(roms)
        if self._pending_paths != self._launched_paths:
            self._launch_discovery()

    # ---- HOME Menu icons (read-only accessor, cached in memory) ----

    def _apply_cached_icons(self):
        for tile in self.workbench._tiles:
            pix = self._icon_cache.get(tile.filepath)
            if pix is not None:
                tile.set_icon(pix)

    def _start_icon_loading(self, paths: list):
        if self._icon_loader and self._icon_loader.isRunning():
            self._icon_loader.stop()  # let it exit; a fresh loader takes over
        self._icon_loader = IconLoader(paths, set(self._icon_cache.keys()))
        self._icon_loader.icon_ready.connect(self._on_icon_ready)
        self._icon_loader.start()

    def _on_icon_ready(self, path: str, rgba: object):
        pix = rgba_to_pixmap(rgba)
        if pix is None:
            return
        self._icon_cache[path] = pix
        for tile in self.workbench._tiles:
            if tile.filepath == path:
                tile.set_icon(pix)
                break

    # ---- lifetime stats ----

    SEED_LIFETIME_TEXTURES = 1_000_000  # placeholder baseline: the project's
    SEED_LIFETIME_GAMES = 35            # claimed ~1M textures across 35+ games

    def _seed_lifetime_if_needed(self):
        # Seed the lifetime counters once so the shelf is not empty before
        # real run history accrues. THIS IS A PLACEHOLDER; real successful runs
        # add on top of this baseline.
        if not self.cfg.get("lifetime_seeded"):
            self.cfg["lifetime_textures"] = self.SEED_LIFETIME_TEXTURES
            self.cfg["lifetime_games"] = self.SEED_LIFETIME_GAMES
            self.cfg["lifetime_seeded"] = True
            save_config(self.cfg)

    def _refresh_shelf(self):
        self.workbench.shelf.set_stats(
            self.cfg.get("lifetime_textures", 0),
            self.cfg.get("lifetime_games", 0),
            self._session_textures,
        )

    def _record_run(self, decoded: int):
        self._session_textures += decoded
        self._session_games += 1
        self.cfg["lifetime_textures"] = self.cfg.get("lifetime_textures", 0) + decoded
        self.cfg["lifetime_games"] = self.cfg.get("lifetime_games", 0) + 1
        save_config(self.cfg)
        self._refresh_shelf()

    # ---- theme ----

    def _on_theme_changed(self, name: str):
        set_theme(name)
        self.cfg["theme"] = name
        save_config(self.cfg)
        self.apply_theme()

    # ---- settings ----

    def _open_settings(self):
        self.workbench.commit_output()
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec():
            self.workbench.load_output_form()
            mode = self.cfg.get("output_mode", "normal")
            self.workbench.status.setText(
                f"Settings saved (output mode: {mode}).")

    def apply_theme(self):
        app = QApplication.instance()
        apply_app_theme(app)
        self.header.apply_theme()
        self.stage.apply_theme()
        self.workbench.apply_theme()

    # ---- selection -> scan -> stage ----

    def _on_tile_selected(self, path: str):
        self._selected_path = path
        # Do not interrupt the stage or LED while an extraction is running.
        if not self._queue_running:
            self.stage.show_loading(path)
        worker = ScanWorker(path)
        worker.done.connect(self._on_scan_done)
        worker.finished.connect(lambda w=worker: self._reap_scan_worker(w))
        self._scan_workers.append(worker)
        worker.start()

    def _reap_scan_worker(self, worker: "ScanWorker"):
        if worker in self._scan_workers:
            self._scan_workers.remove(worker)
        worker.deleteLater()

    def _on_scan_done(self, filepath: str, result: dict):
        self._scan_cache[filepath] = result
        if filepath != self._selected_path:
            return  # stale: the user has clicked another tile since
        # Do not stomp the stage if an extraction is mid-flight.
        if not self._queue_running:
            self.stage.show_metadata(filepath, result)
            if result.get("success"):
                self._stage_banner_for(filepath)
        if not result.get("success") and not self._queue_running:
            self.header.led.set_error()
            if result.get("is_encrypted"):
                self._log("ROM is encrypted. Decrypt with GodMode9 first.", "error")
            else:
                self._log(result.get("error_message", "Cannot read ROM"), "error")
        elif not self._queue_running:
            self.header.led.set_idle()

    # ---- stage banner ----

    def _stage_banner_for(self, path: str):
        """Show the title's banner on the stage, with the crisp-scaled SMDH
        icon as instant fallback while (or if) the banner decode runs."""
        if path in self._banner_cache:
            pix = self._banner_cache[path]
            if pix is not None:
                self.stage.preview.set_pixmap(pix)
            else:
                self._stage_icon_fallback(path)
            return
        self._stage_icon_fallback(path)
        if any(w.filepath == path and w.isRunning()
               for w in self._banner_workers):
            return
        worker = BannerWorker(path)
        worker.banner_ready.connect(self._on_banner_ready)
        worker.finished.connect(lambda w=worker: self._reap_banner_worker(w))
        self._banner_workers.append(worker)
        worker.start()

    def _stage_icon_fallback(self, path: str):
        icon = self._icon_cache.get(path)
        if icon is None or icon.isNull():
            return
        # 48x48 source: pre-scale 4x nearest-neighbour so the stage shows
        # crisp pixel art instead of a smooth-scaled blur.
        crisp = icon.scaled(icon.width() * 4, icon.height() * 4,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.FastTransformation)
        self.stage.preview.set_pixmap(crisp)

    def _reap_banner_worker(self, worker: "BannerWorker"):
        if worker in self._banner_workers:
            self._banner_workers.remove(worker)
        worker.deleteLater()

    def _on_banner_ready(self, path: str, rgba: object):
        pix = rgba_to_pixmap(rgba)
        self._banner_cache[path] = pix  # None cached too: no re-reads
        if pix is None:
            return
        if path == self._selected_path and not self._queue_running:
            self.stage.preview.set_pixmap(pix)

    # ---- output dir + options ----

    def _game_name_for(self, path: str) -> str:
        res = self._scan_cache.get(path)
        if res and res.get("success"):
            return get_game_name(res.get("title_id", ""),
                                res.get("product_code", ""))
        return os.path.splitext(os.path.basename(path))[0]

    # Windows refuses these as file/folder names regardless of extension.
    _WIN_RESERVED = frozenset(
        {"CON", "PRN", "AUX", "NUL"}
        | {f"COM{i}" for i in range(1, 10)}
        | {f"LPT{i}" for i in range(1, 10)}
    )

    def _output_dir_for(self, path: str) -> str:
        base = self.cfg.get("last_output_path", "") or os.path.abspath("output")
        name = self._game_name_for(path)
        safe = re.sub(r'[<>:"/\\|?*]', "", name)
        # Windows also rejects trailing dots/spaces and reserved device names
        # (CON, NUL, COM1...). "Output" suffix keeps those usable.
        safe = safe.strip().rstrip(". ")
        if not safe or safe.upper() in self._WIN_RESERVED:
            safe = (safe + " Output").strip() or "output"
        out = os.path.join(base, safe)
        # new_folder_per_run (config default True, previously ignored by this
        # UI): timestamp normal-mode runs so a re-run cannot overwrite the
        # previous manifest and PNGs. Azahar mode intentionally keeps ONE
        # stable folder; its hash filenames are idempotent and the folder is
        # the drop-in pack, so fragmenting it per run would break the
        # workflow.
        if (self.cfg.get("new_folder_per_run", True)
                and self.cfg.get("output_mode") != "azahar"):
            out = os.path.join(out, datetime.now().strftime("run_%Y%m%d-%H%M%S"))
        return out

    def _extract_options(self) -> dict:
        return {
            "output_mode": "azahar"
            if self.cfg.get("output_mode") == "azahar" else "normal",
            "scan_all": bool(self.cfg.get("scan_all_files", False)),
            "dedup": bool(self.cfg.get("dedup", False)),
            "dump_raw": bool(self.cfg.get("dump_raw", False)),
            "verbose": bool(self.cfg.get("verbose_logging", False)),
        }

    # ---- queue run ----

    def _start_queue(self):
        if self._queue_running:
            return
        self.workbench.commit_output()
        if not self.workbench.queued_jobs():
            return
        self._queue_running = True
        self._stop_requested = False
        self.header.led.set_busy()
        self.workbench.update_controls(True)
        self._run_next()

    def _run_next(self):
        if self._stop_requested:
            return self._finish_queue()
        pending = self.workbench.queued_jobs()
        if not pending:
            return self._finish_queue()
        job = pending[0]
        self._current_job = job
        self._milestone_bucket = 0
        out_dir = self._output_dir_for(job.path)
        job.output_dir = out_dir
        self.workbench.set_job_state(job.path, Job.RUNNING)
        self.stage.show_extracting(self._game_name_for(job.path), 0, 0, 0)
        self.workbench.progress.begin_job()
        self._elapsed_origin = time.monotonic()
        self._last_thumb_refresh = 0.0
        if not self._elapsed_timer.isActive():
            self._elapsed_timer.start()
        self._log(f"Extracting {self._game_name_for(job.path)}", "info")

        self._extract_worker = ExtractWorker(job.path, out_dir,
                                            self._extract_options())
        self._extract_worker.progress.connect(self._on_extract_progress)
        self._extract_worker.done.connect(self._on_extract_done)
        self._extract_worker.start()

    def _on_extract_progress(self, current: int, total: int, path: str,
                            decoded_ok: int):
        job = self._current_job
        if not job:
            return
        job.decoded_ok = decoded_ok
        job.progress_text = f"{current}/{total}"
        self.workbench._render_queue()
        self.stage.show_extracting(self._game_name_for(job.path),
                                  current, total, decoded_ok)
        self.workbench.progress.update_progress(current, total, path, decoded_ok)
        now = time.monotonic()
        if now - self._last_thumb_refresh >= 2.5:
            self._last_thumb_refresh = now
            self._refresh_thumbs_for(job.output_dir)
        # milestone flash on crossing each decoded-texture threshold
        bucket = decoded_ok // self._milestone_step
        if bucket > self._milestone_bucket:
            self._milestone_bucket = bucket
            self.header.led.flash_milestone()
            self._log(f"{decoded_ok:,} textures decoded", "info")

    def _on_extract_done(self, result: dict):
        self._extract_worker = None
        job = self._current_job
        canceled = bool(result.get("canceled")) or self._stop_requested
        summary = result.get("summary") or {}
        decoded = summary.get("textures_decoded_ok",
                              job.decoded_ok if job else 0)
        failed = summary.get("textures_failed", result.get("failure_count", 0))
        elapsed = result.get("elapsed", 0.0)
        if job:
            job.summary = summary
            job.decoded_ok = summary.get("textures_decoded_ok", job.decoded_ok)
            job.progress_text = ""
            name = self._game_name_for(job.path)
            if canceled:
                # Partial outputs were still written; do not bump lifetime
                # stats for an aborted run, and leave the stage alone.
                job.state = Job.CANCELED
                job.error = ""
                self.workbench.progress.finish_job(decoded, failed, elapsed, False)
                self._log(f"Canceled {name} after {format_elapsed(elapsed)}. "
                          "Partial output was kept.", "warn")
                self._refresh_thumbs_for(job.output_dir)
            elif result.get("success"):
                job.state = Job.COMPLETE
                job.error = ""
                self.workbench.progress.finish_job(decoded, failed, elapsed, True)
                self._log(f"Finished {name}: {decoded:,} decoded, "
                          f"{failed:,} failed, {elapsed}s", "ok")
                self._record_run(job.decoded_ok)
                self._show_sample_texture(job)
            else:
                job.state = Job.FAILED
                job.error = result.get("error_message", "Unknown error")
                self.header.led.set_error()
                self.workbench.progress.finish_job(decoded, failed, elapsed, False)
                self._log(f"{name}: {job.error}", "error")
                self._refresh_thumbs_for(job.output_dir)
            self.workbench._render_queue()
            self.workbench.jobs_changed.emit()
        self._current_job = None
        if not self._stop_requested:
            self._run_next()
        else:
            self._finish_queue()

    def _show_sample_texture(self, job: Job):
        """Pick a real decoded texture from the manifest and show it on stage."""
        out_dir = job.output_dir
        png = ""
        rec = {}
        manifest_path = os.path.join(out_dir, "manifest.json")
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
            for r in manifest.get("textures", []):
                if r.get("duplicate_of"):
                    continue
                p = r.get("decoded_png_path", "")
                if not p:
                    continue
                cand = p if os.path.isabs(p) else os.path.join(out_dir, p)
                if os.path.isfile(cand):
                    png, rec = cand, r
                    break
        except (OSError, ValueError):
            pass
        if not png:
            previews = get_output_previews(out_dir, max_count=1)
            png = previews[0] if previews else ""
        self.stage.show_texture(self._game_name_for(job.path), png, rec,
                               job.summary)
        self._refresh_thumbs_for(out_dir, png)

    def _stop_queue(self):
        self._stop_requested = True
        if self._extract_worker and self._extract_worker.isRunning():
            # Cooperative: the pipeline checks the cancel event between files,
            # drains its PNG writers, writes partial outputs, and returns;
            # _on_extract_done then marks the job CANCELED and finishes the
            # queue. terminate() is gone: it left the pipeline's PNG-writer
            # pool running and could corrupt interpreter state.
            self._extract_worker.request_cancel()
            self.workbench.btn_stop.setEnabled(False)
            self.workbench.status.setText(
                "Stopping after the current file (partial output is kept)...")
        else:
            if self._current_job:
                self.workbench.set_job_state(self._current_job.path,
                                             Job.CANCELED)
                self._current_job = None
            self._finish_queue()

    def _finish_queue(self):
        self._queue_running = False
        self._stop_requested = False
        self._current_job = None
        self._elapsed_timer.stop()
        self._elapsed_origin = None
        if self.header.led._color != HingeLED.ERROR:
            self.header.led.set_idle()
        self.workbench.update_controls(False)

    # ---- lifecycle ----

    def closeEvent(self, event):
        self._elapsed_timer.stop()
        self._release_thumb_worker()
        self._detach_log_handler()
        if self._icon_loader and self._icon_loader.isRunning():
            self._icon_loader.stop()
            self._icon_loader.wait(2000)
        for w in list(self._scan_workers):
            w.wait(1000)
        for w in list(self._banner_workers):
            w.wait(1000)
        if self._extract_worker and self._extract_worker.isRunning():
            # Ask nicely first; the pipeline exits between files. terminate()
            # remains only as a last resort on app exit, where the process is
            # going away regardless.
            self._extract_worker.request_cancel()
            if not self._extract_worker.wait(8000):
                self._extract_worker.terminate()
                self._extract_worker.wait(2000)
        self.cfg["window_width"] = self.width()
        self.cfg["window_height"] = self.height()
        self.cfg["library_paths"] = self.workbench.current_paths()
        save_config(self.cfg)
        super().closeEvent(event)


def _setup_file_logging(verbose: bool) -> None:
    """Rotating log at ~/.3ds-texture-forge/forge.log plus an excepthook.

    The packaged exe is windowed (no console), so until now a crash or a
    misbehaving extraction left nothing to inspect. Best-effort: a logging
    failure must never block launch.
    """
    try:
        import logging
        from logging.handlers import RotatingFileHandler
        from tex_forge.gui.config import CONFIG_DIR

        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            CONFIG_DIR / "forge.log", maxBytes=1_000_000, backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root = logging.getLogger()
        root.addHandler(handler)
        root.setLevel(logging.DEBUG if verbose else logging.INFO)
        logging.getLogger(__name__).info(
            "Texture Forge GUI starting (verbose=%s)", verbose)

        prev_hook = sys.excepthook

        def _log_uncaught(exc_type, exc, tb):
            try:
                logging.getLogger("tex_forge.gui").critical(
                    "Uncaught exception", exc_info=(exc_type, exc, tb))
            finally:
                prev_hook(exc_type, exc, tb)

        sys.excepthook = _log_uncaught
    except Exception:
        pass


def main() -> int:
    # Qt 6 already enables high-DPI pixmaps. PassThrough keeps fractional
    # scales from rounding to a blurrier integer factor. Must run before the
    # QApplication exists.
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    _setup_file_logging(bool(load_config().get("verbose_logging", False)))
    family = load_app_font()
    app.setFont(QFont(family, 10))
    icon = app_icon()
    app.setWindowIcon(icon)
    w = HomeMenuWindow()
    w.setWindowIcon(icon)
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
