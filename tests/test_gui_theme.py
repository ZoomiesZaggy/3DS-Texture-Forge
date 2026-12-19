"""Theme stylesheet coverage and an offscreen main-window smoke test.

The stylesheet cases run without Qt. The window case needs PySide6 and the
offscreen platform plugin, and skips when either is missing (CI installs the
dev extra, not the gui extra).
"""

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tex_forge.gui.theme import THEMES, build_qss

_ICON_DIR = Path(__file__).resolve().parents[1] / "tex_forge" / "gui" / "assets" / "icons"
_ICON_FILES = (
    "app.svg",
    "app.ico",
    "app-16.png",
    "app-32.png",
    "app-256.png",
    "folder-light.png",
    "folder-dark.png",
    "rom-light.png",
    "rom-dark.png",
    "gear-light.png",
    "gear-dark.png",
    "check.png",
    "chevron-light.png",
    "chevron-dark.png",
)


def test_bundled_icon_files_exist():
    missing = [name for name in _ICON_FILES if not (_ICON_DIR / name).is_file()]
    assert not missing, missing


@pytest.mark.parametrize("name", ["dark", "sky", "coral"])
def test_theme_qss_covers_interaction_states(name):
    pal = THEMES[name]
    assert set(pal) == set(THEMES["dark"])
    css = build_qss(pal, check_icon="", chevron_icon="")
    assert "QPushButton:hover" in css
    assert "QPushButton:pressed" in css
    assert "QPushButton:disabled" in css
    assert "QPushButton#ExtractButton:hover" in css
    assert "QPushButton#ExtractButton:pressed" in css
    assert "QPushButton#ExtractButton:disabled" in css
    assert "QLineEdit:disabled" in css
    assert "QProgressBar" in css
    assert pal["accent"] in css


def test_tile_title_keeps_whole_words_then_ellipsizes():
    pytest.importorskip("PySide6")
    from tex_forge.gui.home_menu import layout_two_lines

    def advance(value: str) -> int:
        return len(value)

    def elide(value: str, width: int) -> str:
        if len(value) <= width:
            return value
        if width <= 3:
            return value[:width]
        return value[:width - 3] + "..."

    source = "The Legend of Zelda - Ocarina of Time 3D"
    lines = layout_two_lines(source, 18, advance, elide)
    assert lines[0] == "The Legend of"
    assert all(word in source.split() for word in lines[0].split())
    assert lines[1].endswith("...")
    assert lines[1].startswith("Zelda")

    underscored = layout_two_lines(
        "Pokemon_Ultra_Sun_Special_Demo", 18, advance, elide)
    assert len(underscored) == 2
    assert underscored[0].startswith("Pokemon")
    assert "Sun" in underscored[1] or "Special" in underscored[1]

    wide = layout_two_lines("A" * 40, 10, advance, elide)
    assert wide[0] == "A" * 10
    assert len(wide) == 2
    assert wide[1].startswith("A")


def test_thumb_strip_reloads_when_png_is_rewritten(tmp_path):
    pytest.importorskip("PySide6")
    pytest.importorskip("PIL")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PIL import Image
    from PySide6.QtWidgets import QApplication

    from tex_forge.gui.home_menu import ThumbGrid

    path = tmp_path / "tex.png"
    Image.new("RGB", (8, 8), (255, 0, 0)).save(path)
    app = QApplication.instance() or QApplication([])
    grid = ThumbGrid()
    grid.show_paths([str(path)])
    first = grid._cache[str(path)][0]
    # Same path list, newer bytes. A coarse clock still moves if we set mtime.
    Image.new("RGB", (8, 8), (0, 255, 0)).save(path)
    os.utime(path, (first + 5, first + 5))
    grid.show_paths([str(path)])
    assert grid._cache[str(path)][0] != first
    # Same mtime, different byte size: the pixmap must still be replaced.
    held = grid._cache[str(path)][0]
    Image.new("RGB", (24, 24), (0, 0, 255)).save(path)
    os.utime(path, (held, held))
    grid.show_paths([str(path)])
    assert grid._cache[str(path)][1] != 0
    assert grid._cache[str(path)][0] == held
    assert grid._cache[str(path)][1] == path.stat().st_size
    app.processEvents()


def test_main_window_offscreen_theme(monkeypatch, tmp_path):
    pytest.importorskip("PySide6")
    try:
        from PySide6.QtWidgets import (
            QApplication, QLabel, QProgressBar, QPushButton, QTextEdit,
        )
    except Exception as exc:  # pragma: no cover - importorskip already gated this
        pytest.skip(f"PySide6 widgets unavailable: {exc}")

    from tex_forge.gui import config as cfg

    monkeypatch.setattr(cfg, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg, "CONFIG_FILE", tmp_path / "config.json")

    try:
        app = QApplication.instance() or QApplication([])
    except Exception as exc:
        pytest.skip(f"Qt offscreen platform unavailable: {exc}")

    from tex_forge.gui.home_menu import HomeMenuWindow
    from tex_forge.gui.theme import DARK

    win = HomeMenuWindow()
    try:
        win.resize(1100, 800)
        win.show()
        app.processEvents()

        qss = app.styleSheet()
        assert DARK["accent"] in qss
        assert "QPushButton:hover" in qss
        assert "QPushButton:disabled" in qss
        assert win.minimumWidth() == 900
        assert win.minimumHeight() == 680
        assert win.windowTitle() == "3DS Texture Forge"
        assert not win.windowIcon().isNull()

        version = win.findChild(QLabel, "VersionPill")
        assert version is not None and version.text().startswith("v")
        assert win.findChild(QProgressBar, "ExtractProgress") is not None
        assert win.findChild(QTextEdit, "LogView") is not None
        extract = win.findChild(QPushButton, "ExtractButton")
        assert extract is not None and extract.text() == "Extract"
    finally:
        win.close()
        worker = getattr(win, "_discover_worker", None)
        if worker is not None and worker.isRunning():
            worker.wait(3000)
        loader = getattr(win, "_icon_loader", None)
        if loader is not None and loader.isRunning():
            loader.wait(2000)
        app.processEvents()
