"""Forge console UI.

A handheld-style launcher: sidebar pages, a library of title cards, a
focused extract view, and an Azahar pack shelf. Extraction still goes
through tex_forge.gui.backend. The CLI is not involved.

Oswald (OFL) is the display face. Nunito (OFL) is the body face.
License texts sit beside the font files.

House rule: no em dashes.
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
    Qt, QThread, Signal, QTimer, QSize, QRectF, QPoint,
    QPropertyAnimation, QEasingCurve, QObject,
)
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPixmap, QPen, QBrush, QIcon,
    QFontDatabase, QPalette, QTextCursor, QConicalGradient,
    QGuiApplication, QFontMetrics,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame,
    QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
    QTextEdit, QVBoxLayout, QWidget,
)

from tex_forge import __version__
from tex_forge.gui.backend import (
    get_output_previews, get_rom_banner_rgba, get_rom_icon_rgba,
    run_extraction, scan_rom,
)
from tex_forge.gui.config import load_config, save_config
from tex_forge.gui.forge_theme import EMBER, VARIANTS, build_qss
from tex_forge.metadata.games import get_game_name
from tex_forge.rom.loader import ROM_EXTENSIONS as ROM_EXTS

DISCOVERY_CAP = 600
MOSAIC_CAP = 24
BODY_FAMILY = "Nunito"
DISPLAY_FAMILY = "Oswald"


def _asset(*parts) -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = [os.path.join(here, *parts)]
    if meipass:
        candidates.append(os.path.join(meipass, "tex_forge", "gui", *parts))
        candidates.append(os.path.join(meipass, *parts))
    for path in candidates:
        if os.path.exists(path):
            return path
    return candidates[0]


def load_fonts() -> tuple:
    """Register Nunito and Oswald. Returns (body family, display family)."""
    global BODY_FAMILY, DISPLAY_FAMILY
    pairs = (
        ("assets", "fonts", "Nunito-VariableFont_wght.ttf", "BODY_FAMILY"),
        ("assets", "fonts", "Oswald-Variable.ttf", "DISPLAY_FAMILY"),
    )
    for *parts, which in pairs:
        try:
            fid = QFontDatabase.addApplicationFont(_asset(*parts))
            fams = QFontDatabase.applicationFontFamilies(fid)
            if fams:
                if which == "BODY_FAMILY":
                    BODY_FAMILY = fams[0]
                else:
                    DISPLAY_FAMILY = fams[0]
        except Exception:
            pass
    return BODY_FAMILY, DISPLAY_FAMILY


def display_font(px: int, weight: int = 700) -> QFont:
    font = QFont(DISPLAY_FAMILY)
    font.setPixelSize(px)
    font.setWeight(QFont.Weight(weight) if weight >= 700 else QFont.Weight.Medium)
    return font


def _esc(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def format_elapsed(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def emblem_color(key: str) -> QColor:
    """Warm enamel color derived from the title, so cards stay distinct."""
    digest = 2166136261
    for ch in key:
        digest ^= ord(ch)
        digest = (digest * 16777619) & 0xFFFFFFFF
    hue = 6 + (digest % 48)  # red through gold
    sat = 150 + ((digest >> 8) % 70)
    val = 150 + ((digest >> 16) % 70)
    return QColor.fromHsv(hue, sat, val)


def initials_for(name: str) -> str:
    words = [w for w in name.replace("_", " ").replace("-", " ").split()
             if w[:1].isalnum()]
    if not words:
        return "3DS"
    return "".join(w[0] for w in words[:2]).upper()


def layout_two_lines(text: str, width: int, advance, elide) -> List[str]:
    """Two lines. Underscores wrap like spaces. A single wide token uses both."""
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

    current = words[0]
    index = 1
    while index < len(words):
        trial = current + " " + words[index]
        if advance(trial) <= width:
            current = trial
            index += 1
        else:
            break
    if advance(current) > width:
        current = elide(current, width)
    if index >= len(words):
        return [current]
    rest = " ".join(words[index:])
    if advance(rest) <= width:
        return [current, rest]
    return [current, elide(rest, width)]


def discover_roms(paths: List[str], cap: int = DISCOVERY_CAP):
    found: List[str] = []
    seen = set()
    for base in paths:
        if not base or not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for name in sorted(files):
                if name.lower().endswith(ROM_EXTS):
                    full = os.path.join(root, name)
                    key = os.path.normcase(os.path.abspath(full))
                    if key in seen:
                        continue
                    seen.add(key)
                    found.append(full)
                    if len(found) >= cap:
                        return found, True
    return found, False


def find_packs(root: str, cap: int = 80) -> List[dict]:
    """Read-only scan for Azahar pack.json files and hash-named extract folders."""
    if not root or not os.path.isdir(root):
        return []
    found: List[dict] = []
    seen = set()
    for dirpath, _dirs, files in os.walk(root):
        if len(found) >= cap:
            break
        lower = {f.lower(): f for f in files}
        pack_name = lower.get("pack.json")
        if pack_name:
            record = _pack_from_json(dirpath, os.path.join(dirpath, pack_name))
            key = os.path.normcase(os.path.abspath(dirpath))
            if key not in seen:
                seen.add(key)
                found.append(record)
            continue
        hashed = [f for f in files if f.lower().startswith("tex1_")
                  and f.lower().endswith("_mip0.png")]
        if hashed:
            key = os.path.normcase(os.path.abspath(dirpath))
            if key in seen:
                continue
            seen.add(key)
            found.append({
                "folder": dirpath,
                "title_id": os.path.basename(dirpath),
                "texture_count": len(hashed),
                "use_new_hash": "no pack.json",
            })
    return found


def _pack_from_json(folder: str, pack_path: str) -> dict:
    title_id = os.path.basename(folder)
    count = 0
    use_new = "unknown"
    meta_path = os.path.join(folder, "forge_pack_meta.json")
    try:
        with open(pack_path, "r", encoding="utf-8") as handle:
            pack = json.load(handle)
        options = pack.get("options") if isinstance(pack, dict) else None
        if isinstance(options, dict) and "use_new_hash" in options:
            use_new = "true" if options.get("use_new_hash") else "false"
    except (OSError, ValueError):
        pass
    try:
        with open(meta_path, "r", encoding="utf-8") as handle:
            meta = json.load(handle)
        if isinstance(meta, dict):
            title_id = str(meta.get("title_id") or title_id)
            count = int(meta.get("texture_count") or 0)
    except (OSError, ValueError, TypeError):
        count = 0
    if not count:
        try:
            count = sum(1 for name in os.listdir(folder)
                        if name.lower().endswith(".png"))
        except OSError:
            count = 0
    return {
        "folder": folder,
        "title_id": title_id,
        "texture_count": count,
        "use_new_hash": use_new,
    }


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


class DiscoverWorker(QThread):
    done = Signal(list, bool)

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
    done = Signal(str, dict)

    def __init__(self, filepath: str):
        super().__init__()
        self.filepath = filepath

    def run(self):
        self.done.emit(self.filepath, scan_rom(self.filepath))


class ExtractWorker(QThread):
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

    def run(self):
        result = run_extraction(
            self.filepath, self.output_dir, self.options,
            progress_callback=lambda c, t, p, d: self.progress.emit(c, t, p, d),
            cancel_event=self._cancel,
        )
        result["output_dir"] = self.output_dir
        result["filepath"] = self.filepath
        self.done.emit(result)


class PackScanWorker(QThread):
    done = Signal(list)

    def __init__(self, root: str):
        super().__init__()
        self.root = root

    def run(self):
        try:
            rows = find_packs(self.root)
        except Exception:
            rows = []
        self.done.emit(rows)


class MosaicWorker(QThread):
    """List result PNGs off the UI thread. Pixmaps are built on the GUI thread."""

    listed = Signal(list)

    def __init__(self, folder: str):
        super().__init__()
        self.folder = folder

    def run(self):
        try:
            paths = get_output_previews(self.folder, max_count=MOSAIC_CAP)
        except Exception:
            paths = []
        self.listed.emit(paths)


def _named(widget, name: str):
    widget.setObjectName(name)
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    return widget


def _apply_palette(app: QApplication, theme: dict) -> None:
    pal = app.palette()
    roles = {
        QPalette.ColorRole.Window: theme["bg"],
        QPalette.ColorRole.WindowText: theme["text"],
        QPalette.ColorRole.Base: theme["input"],
        QPalette.ColorRole.Text: theme["text"],
        QPalette.ColorRole.Button: theme["surface"],
        QPalette.ColorRole.ButtonText: theme["text"],
        QPalette.ColorRole.Highlight: theme["accent"],
        QPalette.ColorRole.HighlightedText: theme["on_accent"],
        QPalette.ColorRole.PlaceholderText: theme["faint"],
    }
    for role, hexstr in roles.items():
        pal.setColor(role, QColor(hexstr))
    app.setPalette(pal)


class CardTitle(QWidget):
    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._full = text
        self.setFont(display_font(15, 600))
        self.setFixedHeight(self.fontMetrics().lineSpacing() * 2 + 4)

    def set_text(self, text: str):
        self._full = text
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setFont(self.font())
        painter.setPen(QColor(_ACTIVE["text"]))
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


# Active palette, updated in place so painters see theme swaps.
_ACTIVE: dict = dict(EMBER)


def set_active(theme: dict) -> None:
    _ACTIVE.clear()
    _ACTIVE.update(theme)


class Emblem(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._color = QColor("#FF7A3C")
        self._initials = "3DS"
        self._icon: Optional[QPixmap] = None
        self.setFixedSize(132, 132)

    def set_mark(self, color: QColor, initials: str, icon: Optional[QPixmap] = None):
        self._color = color
        self._initials = initials
        self._icon = icon
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(6, 6, self.width() - 12, self.height() - 12)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawRoundedRect(rect, 28, 28)
        shine = QColor(255, 255, 255, 40)
        painter.setBrush(shine)
        painter.drawRoundedRect(QRectF(rect.left(), rect.top(), rect.width(),
                                       rect.height() * 0.45), 28, 28)
        if self._icon is not None and not self._icon.isNull():
            side = int(rect.width()) - 36
            scaled = self._icon.scaled(
                side, side, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(
                int(rect.center().x() - scaled.width() / 2),
                int(rect.center().y() - scaled.height() / 2),
                scaled,
            )
        else:
            painter.setPen(QColor("#1A0E08"))
            painter.setFont(display_font(36))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._initials)
        painter.end()


class GameCard(QFrame):
    clicked = Signal(str)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path
        self.setObjectName("Card")
        self.setFixedSize(200, 268)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("selected", "false")
        name = os.path.splitext(os.path.basename(path))[0]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 18, 16, 14)
        lay.setSpacing(10)
        self.emblem = Emblem()
        self.emblem.set_mark(emblem_color(name), initials_for(name))
        lay.addWidget(self.emblem, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title = CardTitle(name)
        lay.addWidget(self.title)
        self.hover = QLabel(os.path.basename(path) + "\nClick to open")
        self.hover.setObjectName("Hint")
        self.hover.setWordWrap(True)
        self.hover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hover.hide()
        lay.addWidget(self.hover)
        self.setToolTip(path)

    def set_selected(self, on: bool):
        self.setProperty("selected", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_icon(self, pix: QPixmap):
        name = os.path.splitext(os.path.basename(self.path))[0]
        self.emblem.set_mark(emblem_color(name), initials_for(name), pix)

    def enterEvent(self, event):
        self.title.hide()
        self.hover.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hover.hide()
        self.title.show()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        self.clicked.emit(self.path)
        super().mousePressEvent(event)


class ArcGauge(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pct = 0.0
        self._label = "0%"
        self.setFixedSize(240, 240)

    def set_percent(self, pct: float, label: str):
        self._pct = max(0.0, min(1.0, pct))
        self._label = label
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(18, 18, 204, 204)
        track = QPen(QColor(_ACTIVE["track"]), 16)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track)
        painter.drawArc(rect, 225 * 16, -270 * 16)
        accent = QColor(_ACTIVE["accent"])
        pen = QPen(accent, 16)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, 225 * 16, int(-270 * 16 * self._pct))
        painter.setPen(QColor(_ACTIVE["text"]))
        painter.setFont(display_font(42))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._label)
        painter.end()


class LogView(QTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("LogView")
        self.setReadOnly(True)
        self.setUndoRedoEnabled(False)

    def append_line(self, text: str, kind: str = "info"):
        color = {
            "ok": _ACTIVE["success"],
            "warn": _ACTIVE["warning"],
            "error": _ACTIVE["error"],
        }.get(kind, _ACTIVE["dim"])
        stamp = datetime.now().strftime("%H:%M:%S")
        self.append(f"<span style='color:{color}'>{stamp}  {_esc(text)}</span>")


class LibraryPage(QWidget):
    open_requested = Signal(str)
    queue_requested = Signal(str)
    extract_requested = Signal(str)
    rescan_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        _named(self, "Page")
        self._cards: List[GameCard] = []
        self._paths: List[str] = []
        self._selected = ""
        root = QHBoxLayout(self)
        root.setContentsMargins(28, 22, 0, 22)
        root.setSpacing(0)

        left = QVBoxLayout()
        left.setSpacing(16)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the shelf")
        self.search.textChanged.connect(lambda _t: self._rebuild())
        bar.addWidget(self.search, 1)
        self.sort = QComboBox()
        self.sort.addItem("Shelf order", "shelf")
        self.sort.addItem("Name", "name")
        self.sort.addItem("Path", "path")
        self.sort.currentIndexChanged.connect(lambda _i: self._rebuild())
        bar.addWidget(self.sort)
        self.btn_add = QPushButton("Add folder")
        self.btn_add.clicked.connect(self._add_folder)
        bar.addWidget(self.btn_add)
        self.btn_rescan = QPushButton("Rescan")
        self.btn_rescan.clicked.connect(self.rescan_requested.emit)
        bar.addWidget(self.btn_rescan)
        left.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.host = QWidget()
        self.grid = QGridLayout(self.host)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.grid.setSpacing(18)
        self.empty = QLabel("No ROMs on the shelf.\nAdd a folder, or drop a "
                            "decrypted .3ds or .cia file.")
        self.empty.setObjectName("Dim")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setFont(display_font(22))
        self.grid.addWidget(self.empty, 0, 0)
        self.scroll.setWidget(self.host)
        left.addWidget(self.scroll, 1)
        self.status = QLabel("")
        self.status.setObjectName("Hint")
        left.addWidget(self.status)
        root.addLayout(left, 1)

        self.drawer = QFrame()
        self.drawer.setObjectName("Drawer")
        self.drawer.setMaximumWidth(0)
        dlay = QVBoxLayout(self.drawer)
        dlay.setContentsMargins(22, 22, 22, 22)
        dlay.setSpacing(12)
        self.d_emblem = Emblem()
        dlay.addWidget(self.d_emblem, 0, Qt.AlignmentFlag.AlignHCenter)
        self.d_title = QLabel("No game")
        self.d_title.setWordWrap(True)
        self.d_title.setFont(display_font(26))
        dlay.addWidget(self.d_title)
        self.d_meta = QLabel("")
        self.d_meta.setObjectName("Dim")
        self.d_meta.setWordWrap(True)
        self.d_meta.setTextFormat(Qt.TextFormat.RichText)
        dlay.addWidget(self.d_meta)
        dlay.addStretch(1)
        self.btn_queue = QPushButton("Add to queue")
        self.btn_queue.clicked.connect(self._emit_queue)
        dlay.addWidget(self.btn_queue)
        self.btn_extract = QPushButton("Extract")
        self.btn_extract.setObjectName("ForgeButton")
        self.btn_extract.clicked.connect(self._emit_extract)
        dlay.addWidget(self.btn_extract)
        root.addWidget(self.drawer)
        self._drawer_anim = None
        self._folder_callback = None

    def set_paths(self, paths: List[str], note: str = ""):
        self._paths = list(paths)
        self._rebuild()
        self.status.setText(note)

    def _visible_paths(self) -> List[str]:
        needle = self.search.text().strip().lower()
        items = list(self._paths)
        mode = self.sort.currentData()
        if mode == "name":
            items.sort(key=lambda p: os.path.basename(p).lower())
        elif mode == "path":
            items.sort()
        if needle:
            items = [p for p in items if needle in os.path.basename(p).lower()]
        return items

    def _rebuild(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self.empty:
                widget.setParent(None)
                widget.deleteLater()
        self._cards = []
        paths = self._visible_paths()
        self.empty.setVisible(not paths)
        if not paths:
            self.grid.addWidget(self.empty, 0, 0)
            return
        width = max(self.scroll.viewport().width(), 640)
        cols = max(2, width // 220)
        for index, path in enumerate(paths):
            card = GameCard(path)
            card.set_selected(path == self._selected)
            card.clicked.connect(self.open_requested.emit)
            row, col = divmod(index, cols)
            self.grid.addWidget(card, row, col)
            self._cards.append(card)

    def card_for(self, path: str) -> Optional[GameCard]:
        for card in self._cards:
            if card.path == path:
                return card
        return None

    def show_drawer(self, path: str, title: str, meta_html: str, color: QColor,
                    initials: str):
        self._selected = path
        for card in self._cards:
            card.set_selected(card.path == path)
        self.d_title.setText(title)
        self.d_meta.setText(meta_html)
        self.d_emblem.set_mark(color, initials)
        self._slide(380)

    def _slide(self, width: int):
        anim = QPropertyAnimation(self.drawer, b"maximumWidth", self)
        anim.setDuration(220)
        anim.setStartValue(self.drawer.maximumWidth())
        anim.setEndValue(width)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        self._drawer_anim = anim

    def _emit_queue(self):
        if self._selected:
            self.queue_requested.emit(self._selected)

    def _emit_extract(self):
        if self._selected:
            self.extract_requested.emit(self._selected)

    def _add_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Add ROM folder")
        if path and self._folder_callback:
            self._folder_callback(path)


class ExtractPage(QWidget):
    start_requested = Signal()
    stop_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        _named(self, "Page")
        root = QHBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(22)

        side = QVBoxLayout()
        kicker = QLabel("QUEUE")
        kicker.setObjectName("Kicker")
        kicker.setFont(display_font(13))
        side.addWidget(kicker)
        self.queue = QListWidget()
        side.addWidget(self.queue, 1)
        self.btn_start = QPushButton("Forge queue")
        self.btn_start.setObjectName("ForgeButton")
        self.btn_start.clicked.connect(self.start_requested.emit)
        side.addWidget(self.btn_start)
        self.btn_stop = QPushButton("Stop")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        side.addWidget(self.btn_stop)
        root.addLayout(side, 1)

        main = QVBoxLayout()
        main.setSpacing(12)
        self.kicker = QLabel("NOW FORGING")
        self.kicker.setObjectName("Kicker")
        self.kicker.setFont(display_font(13))
        main.addWidget(self.kicker)
        self.headline = QLabel("The forge is idle")
        self.headline.setFont(display_font(32))
        self.headline.setWordWrap(True)
        main.addWidget(self.headline)

        row = QHBoxLayout()
        self.arc = ArcGauge()
        row.addWidget(self.arc, 0, Qt.AlignmentFlag.AlignTop)
        numbers = QHBoxLayout()
        self.decoded = self._hero(numbers, "Decoded")
        self.failed = self._hero(numbers, "Failed")
        self.elapsed = self._hero(numbers, "Elapsed")
        wrap = QWidget()
        wrap.setLayout(numbers)
        row.addWidget(wrap, 1)
        main.addLayout(row)

        self.current = QLabel("Current file: idle")
        self.current.setObjectName("Dim")
        self.current.setWordWrap(True)
        main.addWidget(self.current)

        self.mosaic_host = QWidget()
        self.mosaic = QGridLayout(self.mosaic_host)
        self.mosaic.setSpacing(8)
        self._cells: List[QLabel] = []
        for index in range(MOSAIC_CAP):
            cell = QLabel()
            cell.setFixedSize(72, 72)
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.setStyleSheet(
                f"background: {_ACTIVE['input']}; border-radius: 8px;")
            self.mosaic.addWidget(cell, index // 8, index % 8)
            self._cells.append(cell)
        main.addWidget(self.mosaic_host)

        self.btn_log = QPushButton("Show log")
        self.btn_log.setCheckable(True)
        self.btn_log.toggled.connect(self._toggle_log)
        main.addWidget(self.btn_log, 0, Qt.AlignmentFlag.AlignLeft)
        self.log = LogView()
        self.log.setMaximumHeight(140)
        self.log.hide()
        main.addWidget(self.log)
        root.addLayout(main, 2)
        self.set_idle()

    def _hero(self, row: QHBoxLayout, caption: str) -> QLabel:
        col = QVBoxLayout()
        value = QLabel("0")
        value.setObjectName("HeroNumber")
        value.setFont(display_font(40))
        cap = QLabel(caption)
        cap.setObjectName("HeroCaption")
        col.addWidget(value)
        col.addWidget(cap)
        row.addLayout(col)
        return value

    def _toggle_log(self, on: bool):
        self.log.setVisible(on)
        self.btn_log.setText("Hide log" if on else "Show log")

    def set_idle(self):
        self.headline.setText("The forge is idle")
        self.arc.set_percent(0, "0%")
        self.decoded.setText("0")
        self.failed.setText("0")
        self.elapsed.setText("00:00")
        self.current.setText("Current file: idle")

    def begin_job(self, name: str):
        self.headline.setText(name)
        self.arc.set_percent(0, "0%")
        self.decoded.setText("0")
        self.failed.setText("pending")
        self.elapsed.setText("00:00")
        self.current.setText("Current file: starting")

    def update_progress(self, current: int, total: int, path: str, decoded: int):
        pct = (current / total) if total else 0
        label = f"{int(pct * 100)}%"
        self.arc.set_percent(pct, label)
        self.decoded.setText(f"{decoded:,}")
        name = os.path.basename(path) if path else "scanning"
        self.current.setText(f"Current file: {name}")

    def set_elapsed(self, seconds: float):
        self.elapsed.setText(format_elapsed(seconds))

    def finish_job(self, decoded: int, failed: int, elapsed_s: float, ok: bool):
        self.decoded.setText(f"{int(decoded):,}")
        self.failed.setText(f"{int(failed):,}")
        self.elapsed.setText(format_elapsed(elapsed_s))
        if ok:
            self.arc.set_percent(1, "100%")
            self.headline.setText("Forge complete")
        else:
            self.headline.setText("Forge stopped")

    def set_mosaic(self, paths: List[str]):
        for index, cell in enumerate(self._cells):
            if index >= len(paths):
                cell.clear()
                continue
            pix = QPixmap(paths[index])
            if pix.isNull():
                cell.clear()
                continue
            cell.setPixmap(pix.scaled(
                64, 64, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
            cell.setToolTip(paths[index])

    def set_queue_rows(self, rows: List[tuple]):
        self.queue.clear()
        for text, color in rows:
            item = QListWidgetItem(text)
            item.setForeground(QColor(color))
            self.queue.addItem(item)


class PacksPage(QWidget):
    refresh_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        _named(self, "Page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 22)
        lay.setSpacing(14)
        title = QLabel("Azahar packs")
        title.setFont(display_font(32))
        lay.addWidget(title)
        hint = QLabel("Packs found under the output folder. "
                      "use_new_hash is read from pack.json.")
        hint.setObjectName("Dim")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        self.btn = QPushButton("Refresh")
        self.btn.clicked.connect(self.refresh_requested.emit)
        lay.addWidget(self.btn, 0, Qt.AlignmentFlag.AlignLeft)
        self._rows: List[dict] = []

    def set_rows(self, rows: List[dict]):
        self._rows = list(rows)
        self.list.clear()
        if not rows:
            self.list.addItem("No packs in the output folder yet.")
            return
        for row in rows:
            text = (f"{row.get('title_id', '?')}    "
                    f"{int(row.get('texture_count', 0)):,} textures    "
                    f"use_new_hash {row.get('use_new_hash', '?')}")
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, row.get("folder", ""))
            item.setSizeHint(QSize(640, 52))
            item.setToolTip(text)
            self.list.addItem(item)
            open_btn = QPushButton("Open folder")
            open_btn.clicked.connect(lambda _c=False, folder=row.get("folder", ""):
                                     _open_folder(folder))
            self.list.setItemWidget(item, _pack_row_widget(text, open_btn))


def _pack_row_widget(text: str, button: QPushButton) -> QWidget:
    host = QWidget()
    host.setAutoFillBackground(True)
    lay = QHBoxLayout(host)
    lay.setContentsMargins(12, 4, 12, 4)
    label = QLabel(text)
    lay.addWidget(label, 1)
    lay.addWidget(button)
    return host


def _open_folder(folder: str) -> None:
    if not folder or not os.path.isdir(folder):
        return
    try:
        if sys.platform == "win32":
            os.startfile(folder)  # noqa: S606
        elif sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", folder])
        else:
            import subprocess
            subprocess.Popen(["xdg-open", folder])
    except OSError:
        pass


class LogsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        _named(self, "Page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 22)
        title = QLabel("Logs")
        title.setFont(display_font(32))
        lay.addWidget(title)
        self.log = LogView()
        lay.addWidget(self.log, 1)


class SettingsPage(QWidget):
    variant_changed = Signal(str)
    save_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        _named(self, "Page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 22)
        lay.setSpacing(12)
        title = QLabel("Settings")
        title.setFont(display_font(32))
        lay.addWidget(title)

        lay.addWidget(QLabel("Output folder"))
        row = QHBoxLayout()
        self.out_edit = QLineEdit()
        row.addWidget(self.out_edit, 1)
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        lay.addLayout(row)

        lay.addWidget(QLabel("Output mode"))
        self.mode = QComboBox()
        self.mode.addItem("Normal (browsable folders)", "normal")
        self.mode.addItem("Azahar (drop-in texture pack names)", "azahar")
        lay.addWidget(self.mode)

        self.chk_dedup = QCheckBox("Dedup (skip writing duplicate textures)")
        self.chk_scan = QCheckBox("Scan all files (ignore extension filter; slower)")
        self.chk_raw = QCheckBox("Dump raw texture bytes (raw/*.bin beside PNGs)")
        self.chk_new = QCheckBox("New folder per run (normal mode only)")
        self.chk_verbose = QCheckBox("Verbose logging")
        for box in (self.chk_dedup, self.chk_scan, self.chk_raw,
                    self.chk_new, self.chk_verbose):
            lay.addWidget(box)

        lay.addWidget(QLabel("Library folders, separated by ';'"))
        self.paths = QLineEdit()
        lay.addWidget(self.paths)

        lay.addWidget(QLabel("Appearance"))
        self.variant = QComboBox()
        self.variant.addItem("Ember", "ember")
        self.variant.addItem("Daylight", "daylight")
        self.variant.currentIndexChanged.connect(
            lambda _i: self.variant_changed.emit(self.variant.currentData()))
        lay.addWidget(self.variant)
        lay.addStretch(1)

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, "Output folder",
                                                self.out_edit.text() or "")
        if path:
            self.out_edit.setText(path)

    def load(self, cfg: dict):
        widgets = (self.out_edit, self.mode, self.chk_dedup, self.chk_scan,
                   self.chk_raw, self.chk_new, self.chk_verbose, self.paths,
                   self.variant)
        for widget in widgets:
            widget.blockSignals(True)
        self.out_edit.setText(cfg.get("last_output_path", "")
                              or os.path.abspath("output"))
        self.mode.setCurrentIndex(1 if cfg.get("output_mode") == "azahar" else 0)
        self.chk_dedup.setChecked(bool(cfg.get("dedup", False)))
        self.chk_scan.setChecked(bool(cfg.get("scan_all_files", False)))
        self.chk_raw.setChecked(bool(cfg.get("dump_raw", False)))
        self.chk_new.setChecked(bool(cfg.get("new_folder_per_run", True)))
        self.chk_verbose.setChecked(bool(cfg.get("verbose_logging", False)))
        self.paths.setText("; ".join(cfg.get("library_paths", [])))
        variant = cfg.get("forge_variant", "ember")
        index = max(0, self.variant.findData(variant))
        self.variant.setCurrentIndex(index)
        for widget in widgets:
            widget.blockSignals(False)

    def commit(self, cfg: dict):
        cfg["last_output_path"] = self.out_edit.text().strip()
        cfg["output_mode"] = self.mode.currentData()
        cfg["dedup"] = self.chk_dedup.isChecked()
        cfg["scan_all_files"] = self.chk_scan.isChecked()
        cfg["dump_raw"] = self.chk_raw.isChecked()
        cfg["new_folder_per_run"] = self.chk_new.isChecked()
        cfg["verbose_logging"] = self.chk_verbose.isChecked()
        cfg["library_paths"] = [p.strip() for p in self.paths.text().split(";")
                                if p.strip()]
        cfg["forge_variant"] = self.variant.currentData()
        save_config(cfg)


def _nav_icon(kind: str, color: QColor) -> QIcon:
    pix = QPixmap(28, 28)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 2)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "library":
        for row in range(2):
            for col in range(2):
                painter.drawRoundedRect(3 + col * 12, 3 + row * 12, 9, 9, 2, 2)
    elif kind == "extract":
        painter.drawArc(4, 6, 20, 16, 20 * 16, 140 * 16)
        painter.drawLine(14, 4, 14, 16)
    elif kind == "packs":
        painter.drawRoundedRect(5, 14, 18, 8, 2, 2)
        painter.drawRoundedRect(7, 8, 14, 7, 2, 2)
        painter.drawRoundedRect(9, 3, 10, 6, 2, 2)
    elif kind == "logs":
        for y in (6, 12, 18):
            painter.drawLine(5, y, 23, y)
    else:
        painter.drawEllipse(8, 8, 12, 12)
        for angle in range(0, 360, 45):
            painter.save()
            painter.translate(14, 14)
            painter.rotate(angle)
            painter.drawRect(-2, -13, 4, 5)
            painter.restore()
    painter.end()
    return QIcon(pix)


class ForgeWindow(QMainWindow):
    log_line = Signal(str, str)

    PAGES = ("library", "extract", "packs", "logs", "settings")
    _WIN_RESERVED = frozenset(
        {"CON", "PRN", "AUX", "NUL"}
        | {f"COM{i}" for i in range(1, 10)}
        | {f"LPT{i}" for i in range(1, 10)}
    )

    def __init__(self):
        super().__init__()
        load_fonts()
        self.cfg = load_config()
        self.jobs: List[Job] = []
        self._scan_cache: Dict[str, dict] = {}
        self._selected = ""
        self._discover: Optional[DiscoverWorker] = None
        self._scan_workers: List[ScanWorker] = []
        self._extract: Optional[ExtractWorker] = None
        self._current: Optional[Job] = None
        self._running = False
        self._stop = False
        self._pack_worker: Optional[PackScanWorker] = None
        self._mosaic_worker: Optional[MosaicWorker] = None
        self._elapsed_origin: Optional[float] = None
        self._last_mosaic = 0.0
        self._icon_cache: Dict[str, QPixmap] = {}
        self._session_textures = 0
        set_active(VARIANTS.get(self.cfg.get("forge_variant", "ember"), EMBER))

        self.setWindowTitle("Forge")
        self.setMinimumSize(1100, 680)
        self.resize(int(self.cfg.get("forge_window_width") or 1280),
                    int(self.cfg.get("forge_window_height") or 800))

        central = _named(QWidget(), "Root")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = _named(QWidget(), "Sidebar")
        self.sidebar.setFixedWidth(92)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(8, 16, 8, 16)
        side.setSpacing(6)
        word = QLabel("FORGE")
        word.setFont(display_font(14))
        word.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side.addWidget(word)
        ver = QLabel(f"v{__version__}")
        ver.setObjectName("Hint")
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side.addWidget(ver)
        side.addSpacing(8)
        self._nav: Dict[str, QPushButton] = {}
        for key, label in (("library", "Library"), ("extract", "Extract"),
                           ("packs", "Packs"), ("logs", "Logs"),
                           ("settings", "Settings")):
            button = QPushButton(label)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setIconSize(QSize(28, 28))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _c=False, name=key: self.show_page(name))
            side.addWidget(button)
            self._nav[key] = button
        side.addStretch(1)
        self.stat = QLabel("")
        self.stat.setObjectName("Hint")
        self.stat.setWordWrap(True)
        self.stat.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side.addWidget(self.stat)
        root.addWidget(self.sidebar)

        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.stack = QStackedWidget()
        self.library = LibraryPage()
        self.extract_page = ExtractPage()
        self.packs = PacksPage()
        self.logs = LogsPage()
        self.settings = SettingsPage()
        for page in (self.library, self.extract_page, self.packs,
                     self.logs, self.settings):
            self.stack.addWidget(page)
        column.addWidget(self.stack, 1)
        root.addLayout(column, 1)

        self.library.open_requested.connect(self._open_card)
        self.library.queue_requested.connect(self._queue_path)
        self.library.extract_requested.connect(self._extract_now)
        self.library.rescan_requested.connect(self._rescan)
        self.library._folder_callback = self._add_library_folder
        self.extract_page.start_requested.connect(self._start_queue)
        self.extract_page.stop_requested.connect(self._stop_queue)
        self.packs.refresh_requested.connect(self._scan_packs)
        self.settings.variant_changed.connect(self.set_variant)
        self.settings.save_requested.connect(self._save_settings)
        self.log_line.connect(self.logs.log.append_line)
        self.log_line.connect(self.extract_page.log.append_line)

        self._elapsed = QTimer(self)
        self._elapsed.setInterval(500)
        self._elapsed.timeout.connect(self._tick)
        self._wire_settings_autosave()
        self.settings.load(self.cfg)
        self._seed_lifetime()
        self._refresh_stat()
        self.apply_theme()
        self.show_page("library")
        self.setAcceptDrops(True)
        self._glow_primary()
        self._log("Forge ready.", "info")
        self._start_discovery(self.cfg.get("library_paths", []))

    def _wire_settings_autosave(self):
        self.settings.out_edit.editingFinished.connect(self._save_settings)
        self.settings.mode.currentIndexChanged.connect(self._save_settings)
        self.settings.paths.editingFinished.connect(self._save_settings)
        for box in (self.settings.chk_dedup, self.settings.chk_scan,
                    self.settings.chk_raw, self.settings.chk_new,
                    self.settings.chk_verbose):
            box.toggled.connect(self._save_settings)

    def _save_settings(self, *_args):
        self.settings.commit(self.cfg)

    def _seed_lifetime(self):
        if not self.cfg.get("lifetime_seeded"):
            self.cfg["lifetime_textures"] = 1_000_000
            self.cfg["lifetime_games"] = 35
            self.cfg["lifetime_seeded"] = True
            save_config(self.cfg)

    def _refresh_stat(self):
        total = int(self.cfg.get("lifetime_textures", 0))
        self.stat.setText(f"{total:,}\nforged")

    def show_page(self, name: str):
        index = self.PAGES.index(name)
        for key, button in self._nav.items():
            button.setChecked(key == name)
        self._refresh_nav_icons()
        if self.stack.currentIndex() == index:
            return
        # Drop any in-flight fade so a stacked page cannot paint through
        # the page that just became current.
        if getattr(self, "_fade", None) is not None:
            self._fade.stop()
            self._fade = None
        for i in range(self.stack.count()):
            page = self.stack.widget(i)
            if page.graphicsEffect() is not None:
                page.setGraphicsEffect(None)
        self.stack.setCurrentIndex(index)
        widget = self.stack.currentWidget()
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.15)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(180)
        anim.setStartValue(0.15)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda w=widget: w.setGraphicsEffect(None))
        anim.start()
        self._fade = anim
        if name == "packs":
            self._scan_packs()

    def set_variant(self, name: str):
        theme = VARIANTS.get(name, EMBER)
        set_active(theme)
        self.cfg["forge_variant"] = name if name in VARIANTS else "ember"
        save_config(self.cfg)
        self.apply_theme()

    def apply_theme(self):
        app = QApplication.instance()
        if app is not None:
            app.setStyle("Fusion")
            _apply_palette(app, _ACTIVE)
            app.setStyleSheet(build_qss(_ACTIVE))
        self._refresh_nav_icons()
        self._glow_primary()
        for card in self.library._cards:
            card.title.update()
            card.emblem.update()
        self.extract_page.arc.update()

    def _refresh_nav_icons(self):
        for key, button in self._nav.items():
            color = QColor(_ACTIVE["accent"] if button.isChecked() else _ACTIVE["dim"])
            button.setIcon(_nav_icon(key, color))

    def _glow_primary(self):
        for button in (self.library.btn_extract, self.extract_page.btn_start):
            glow = QGraphicsDropShadowEffect(button)
            glow.setBlurRadius(28)
            glow.setOffset(0, 0)
            glow.setColor(QColor(_ACTIVE["glow"]))
            button.setGraphicsEffect(glow)

    def _log(self, text: str, kind: str = "info"):
        self.log_line.emit(text, kind)

    # ---- library ----

    def _start_discovery(self, paths: List[str]):
        self._discover = DiscoverWorker(paths)
        self._discover.done.connect(self._on_discovered)
        self._discover.start()

    def _on_discovered(self, roms: list, truncated: bool):
        note = f"{len(roms)} ROMs"
        if truncated:
            note += f" (first {DISCOVERY_CAP})"
        if not roms:
            note = "No ROMs found. Add a folder of decrypted .3ds or .cia files."
        self.library.set_paths(roms, note)

    def _rescan(self):
        self._save_settings()
        self.library.status.setText("Scanning library...")
        self._start_discovery(self.cfg.get("library_paths", []))

    def _add_library_folder(self, path: str):
        paths = list(self.cfg.get("library_paths", []))
        if path not in paths:
            paths.append(path)
        self.cfg["library_paths"] = paths
        self.settings.paths.setText("; ".join(paths))
        save_config(self.cfg)
        self._start_discovery(paths)

    def _open_card(self, path: str):
        self._selected = path
        name = os.path.splitext(os.path.basename(path))[0]
        self.library.show_drawer(
            path, name,
            "<span>Reading ROM...</span>",
            emblem_color(name), initials_for(name),
        )
        worker = ScanWorker(path)
        worker.done.connect(self._on_scanned)
        worker.finished.connect(lambda w=worker: self._drop_scan(w))
        self._scan_workers.append(worker)
        worker.start()

    def _drop_scan(self, worker: ScanWorker):
        if worker in self._scan_workers:
            self._scan_workers.remove(worker)
        worker.deleteLater()

    def _on_scanned(self, path: str, result: dict):
        self._scan_cache[path] = result
        if path != self._selected:
            return
        name = os.path.splitext(os.path.basename(path))[0]
        if result.get("success"):
            title = get_game_name(result.get("title_id", ""),
                                  result.get("product_code", ""))
            try:
                size_mb = os.path.getsize(path) / (1024 * 1024)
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
            html = "<br>".join(
                f"<b>{_esc(k)}:</b> {_esc(v)}" for k, v in rows)
            self.library.show_drawer(path, title, html,
                                     emblem_color(title), initials_for(title))
        else:
            message = ("ROM is encrypted. Decrypt with GodMode9 first."
                       if result.get("is_encrypted")
                       else result.get("error_message", "Cannot read ROM"))
            self.library.show_drawer(
                path, name, f"<span>{_esc(message)}</span>",
                emblem_color(name), initials_for(name))
            self._log(message, "error")

    def _queue_path(self, path: str):
        self._add_job(path)
        self._render_queue()
        self._log(f"Queued {os.path.basename(path)}", "info")

    def _extract_now(self, path: str):
        self._add_job(path)
        self.show_page("extract")
        self._start_queue()

    def _add_job(self, path: str):
        for job in self.jobs:
            if job.path == path:
                if job.state in Job.TERMINAL:
                    job.state = Job.QUEUED
                    job.summary = {}
                    job.error = ""
                    job.decoded_ok = 0
                return
        self.jobs.append(Job(path))

    def _render_queue(self):
        colors = {
            Job.QUEUED: _ACTIVE["dim"],
            Job.RUNNING: _ACTIVE["accent"],
            Job.COMPLETE: _ACTIVE["success"],
            Job.FAILED: _ACTIVE["error"],
            Job.CANCELED: _ACTIVE["warning"],
        }
        rows = []
        for job in self.jobs:
            rows.append((f"{job.state}  {os.path.basename(job.path)}",
                         colors.get(job.state, _ACTIVE["text"])))
        self.extract_page.set_queue_rows(rows)
        queued = any(job.state == Job.QUEUED for job in self.jobs)
        self.extract_page.btn_start.setEnabled(queued and not self._running)
        self.extract_page.btn_stop.setEnabled(self._running)

    # ---- extract ----

    def _game_name(self, path: str) -> str:
        res = self._scan_cache.get(path)
        if res and res.get("success"):
            return get_game_name(res.get("title_id", ""),
                                 res.get("product_code", ""))
        return os.path.splitext(os.path.basename(path))[0]

    def _output_dir_for(self, path: str) -> str:
        base = self.cfg.get("last_output_path", "") or os.path.abspath("output")
        name = self._game_name(path)
        safe = re.sub(r'[<>:"/\\|?*]', "", name).strip().rstrip(". ")
        if not safe or safe.upper() in self._WIN_RESERVED:
            safe = (safe + " Output").strip() or "output"
        out = os.path.join(base, safe)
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

    def _start_queue(self):
        if self._running:
            return
        self._save_settings()
        if not any(job.state == Job.QUEUED for job in self.jobs):
            return
        self._running = True
        self._stop = False
        self._render_queue()
        self._run_next()

    def _run_next(self):
        if self._stop:
            return self._finish_queue()
        pending = [job for job in self.jobs if job.state == Job.QUEUED]
        if not pending:
            return self._finish_queue()
        job = pending[0]
        self._current = job
        job.output_dir = self._output_dir_for(job.path)
        job.state = Job.RUNNING
        self._render_queue()
        name = self._game_name(job.path)
        self.extract_page.begin_job(name)
        self._elapsed_origin = time.monotonic()
        self._last_mosaic = 0.0
        if not self._elapsed.isActive():
            self._elapsed.start()
        self._log(f"Extracting {name}", "info")
        self._extract = ExtractWorker(job.path, job.output_dir,
                                      self._extract_options())
        self._extract.progress.connect(self._on_progress)
        self._extract.done.connect(self._on_done)
        self._extract.start()

    def _tick(self):
        if self._elapsed_origin is None:
            return
        self.extract_page.set_elapsed(time.monotonic() - self._elapsed_origin)

    def _on_progress(self, current: int, total: int, path: str, decoded: int):
        job = self._current
        if not job:
            return
        job.decoded_ok = decoded
        self.extract_page.update_progress(current, total, path, decoded)
        now = time.monotonic()
        if job.output_dir and now - self._last_mosaic >= 2.5:
            self._last_mosaic = now
            self._refresh_mosaic(job.output_dir)

    def _on_done(self, result: dict):
        self._extract = None
        job = self._current
        summary = result.get("summary") or {}
        decoded = summary.get("textures_decoded_ok",
                              job.decoded_ok if job else 0)
        failed = summary.get("textures_failed", result.get("failure_count", 0))
        elapsed = result.get("elapsed", 0.0)
        canceled = bool(result.get("canceled")) or self._stop
        if job:
            job.summary = summary
            job.decoded_ok = summary.get("textures_decoded_ok", job.decoded_ok)
            name = self._game_name(job.path)
            if canceled:
                job.state = Job.CANCELED
                self.extract_page.finish_job(decoded, failed, elapsed, False)
                self._log(f"Canceled {name}", "warn")
            elif result.get("success"):
                job.state = Job.COMPLETE
                self.extract_page.finish_job(decoded, failed, elapsed, True)
                self._log(f"Finished {name}: {decoded:,} decoded, "
                          f"{failed:,} failed", "ok")
                self.cfg["lifetime_textures"] = (
                    int(self.cfg.get("lifetime_textures", 0)) + int(decoded))
                self.cfg["lifetime_games"] = int(self.cfg.get("lifetime_games", 0)) + 1
                save_config(self.cfg)
                self._refresh_stat()
            else:
                job.state = Job.FAILED
                job.error = result.get("error_message", "Unknown error")
                self.extract_page.finish_job(decoded, failed, elapsed, False)
                self._log(f"{name}: {job.error}", "error")
            if job.output_dir:
                self._refresh_mosaic(job.output_dir)
        self._current = None
        self._render_queue()
        if self._stop:
            self._finish_queue()
        else:
            self._run_next()

    def _stop_queue(self):
        self._stop = True
        if self._extract and self._extract.isRunning():
            self._extract.request_cancel()
            self.extract_page.btn_stop.setEnabled(False)
            self._log("Stopping after the current file.", "warn")
        else:
            self._finish_queue()

    def _finish_queue(self):
        self._running = False
        self._stop = False
        self._current = None
        self._elapsed.stop()
        self._elapsed_origin = None
        self._render_queue()

    def _refresh_mosaic(self, folder: str):
        if self._still_running(self._mosaic_worker):
            return
        worker = MosaicWorker(folder)
        self._mosaic_worker = worker
        worker.listed.connect(self.extract_page.set_mosaic)
        worker.finished.connect(lambda w=worker: self._forget("_mosaic_worker", w))
        worker.start()

    def _scan_packs(self):
        root = self.cfg.get("last_output_path", "") or os.path.abspath("output")
        if self._still_running(self._pack_worker):
            return
        worker = PackScanWorker(root)
        self._pack_worker = worker
        worker.done.connect(self.packs.set_rows)
        worker.finished.connect(lambda w=worker: self._forget("_pack_worker", w))
        worker.start()

    # ---- drag and drop ----

    def dragEnterEvent(self, event):
        if any(url.isLocalFile() and url.toLocalFile().lower().endswith(ROM_EXTS)
               for url in event.mimeData().urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls()
                 if url.isLocalFile()
                 and url.toLocalFile().lower().endswith(ROM_EXTS)
                 and os.path.isfile(url.toLocalFile())]
        if not paths:
            return
        known = set(self.library._paths)
        extra = [path for path in paths if path not in known]
        if extra:
            self.library.set_paths(extra + self.library._paths,
                                   self.library.status.text())
        for path in paths:
            self._add_job(path)
        self._render_queue()
        self._open_card(paths[0])
        self._log(f"Queued {len(paths)} dropped ROM(s).", "info")
        event.acceptProposedAction()

    def _forget(self, attr: str, worker: QThread):
        if getattr(self, attr, None) is worker:
            setattr(self, attr, None)
        worker.deleteLater()

    def _still_running(self, worker) -> bool:
        if worker is None:
            return False
        try:
            return worker.isRunning()
        except RuntimeError:
            return False

    def closeEvent(self, event):
        self._elapsed.stop()
        for worker in (self._mosaic_worker, self._pack_worker, self._discover):
            if self._still_running(worker):
                worker.wait(2000)
        for worker in list(self._scan_workers):
            worker.wait(1000)
        if self._extract and self._extract.isRunning():
            self._extract.request_cancel()
            if not self._extract.wait(8000):
                self._extract.terminate()
                self._extract.wait(2000)
        self.cfg["forge_window_width"] = self.width()
        self.cfg["forge_window_height"] = self.height()
        save_config(self.cfg)
        super().closeEvent(event)


def main() -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    body, _display = load_fonts()
    app.setFont(QFont(body, 11))
    window = ForgeWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
