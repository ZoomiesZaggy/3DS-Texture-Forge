"""Offscreen smoke tests for the Forge console pages."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_layout_two_lines_uses_underscores_and_both_lines():
    pytest.importorskip("PySide6")
    from tex_forge.gui.forge_window import layout_two_lines

    def advance(value: str) -> int:
        return len(value)

    def elide(value: str, width: int) -> str:
        if len(value) <= width:
            return value
        if width <= 3:
            return value[:width]
        return value[:width - 3] + "..."

    spaced = layout_two_lines(
        "The Legend of Zelda - Ocarina of Time 3D", 18, advance, elide)
    assert spaced[0] == "The Legend of"
    assert spaced[1].startswith("Zelda")

    underscored = layout_two_lines(
        "Pokemon_Ultra_Sun_Special_Demo", 16, advance, elide)
    assert len(underscored) == 2
    assert underscored[0].startswith("Pokemon")

    wide = layout_two_lines("A" * 30, 10, advance, elide)
    assert wide[0] == "A" * 10
    assert len(wide) == 2
    assert wide[1].startswith("A")


def test_find_packs_reads_use_new_hash(tmp_path):
    pytest.importorskip("PySide6")
    import json
    from tex_forge.gui.forge_window import find_packs

    folder = tmp_path / "load" / "textures" / "0004000000033500"
    folder.mkdir(parents=True)
    (folder / "pack.json").write_text(json.dumps({
        "options": {"use_new_hash": False},
        "textures": {},
    }), encoding="utf-8")
    (folder / "forge_pack_meta.json").write_text(json.dumps({
        "title_id": "0004000000033500",
        "texture_count": 12,
    }), encoding="utf-8")
    rows = find_packs(str(tmp_path))
    assert len(rows) == 1
    assert rows[0]["title_id"] == "0004000000033500"
    assert rows[0]["texture_count"] == 12
    assert rows[0]["use_new_hash"] == "false"


def test_forge_pages_offscreen(monkeypatch, tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from tex_forge.gui import config as cfg

    monkeypatch.setattr(cfg, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg, "CONFIG_FILE", tmp_path / "config.json")

    try:
        app = QApplication.instance() or QApplication([])
    except Exception as exc:
        pytest.skip(f"Qt offscreen platform unavailable: {exc}")

    from tex_forge.gui.forge_theme import EMBER
    from tex_forge.gui.forge_window import ForgeWindow

    win = ForgeWindow()
    try:
        win.resize(1280, 800)
        win.show()
        app.processEvents()
        assert EMBER["accent"] in app.styleSheet()
        assert "QPushButton:hover" in app.styleSheet()
        assert "QPushButton:disabled" in app.styleSheet()
        for name in ("library", "extract", "packs", "logs", "settings"):
            win.show_page(name)
            app.processEvents()
            assert win.stack.currentWidget() is not None
        win.show_page("library")
        win.set_variant("daylight")
        app.processEvents()
        assert win.cfg.get("forge_variant") == "daylight"
        win.set_variant("ember")
        app.processEvents()
    finally:
        win.close()
        if win._discover is not None and win._discover.isRunning():
            win._discover.wait(2000)
        app.processEvents()
