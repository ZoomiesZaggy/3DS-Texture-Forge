"""Desktop GUI palette and stylesheet.

Dark is the default. Sky and Coral reuse the same metrics and only swap
color tokens, so a theme change cannot drift spacing, radius, or states.

The stylesheet is plain text. Callers pass icon paths (home_menu resolves
them for a source checkout and for a frozen build). This module does not
import Qt, so the CLI can stay free of PySide6.
"""

from __future__ import annotations


def _palette(name: str, **overrides: str) -> dict:
    """Start from the dark tokens and overlay a variant."""
    data = {
        "name": name,
        "bg": "#12161C",
        "bg_top": "#12161C",
        "bg_bottom": "#0E1218",
        "surface": "#1A212B",
        "panel": "#222A36",
        "tile_bg": "#1E2733",
        "input_bg": "#141A22",
        "stage_bg": "#10151C",
        "border": "#2C3846",
        "tile_border": "#334152",
        "seam": "#2C3846",
        "text": "#E7EDF4",
        "stage_text": "#F4F8FB",
        "text_dim": "#93A1B2",
        "stage_dim": "#9AABBA",
        "accent": "#3EC6FF",
        "accent_hover": "#6FD4FF",
        "accent_pressed": "#1AACE8",
        "accent_soft": "#163244",
        "on_accent": "#06202C",
        "tile_sel": "#3EC6FF",
        "brand_red": "#FF5C7A",
        "success": "#3DDC97",
        "warning": "#F0B429",
        "error": "#FF5C7A",
        "disabled_bg": "#2A3340",
        "disabled_fg": "#667484",
        "checker_light": "#1C2833",
        "checker_dark": "#141C24",
        "chip": "#1E2733",
        # "light" glyphs are drawn for dark surfaces, "dark" for light ones.
        "glyph": "light",
    }
    data.update(overrides)
    data["name"] = name
    return data


DARK = _palette("Dark")

SKY = _palette(
    "Sky",
    bg="#F3F6FA",
    bg_top="#F3F6FA",
    bg_bottom="#E6EEF5",
    surface="#FFFFFF",
    panel="#F7FAFC",
    tile_bg="#FFFFFF",
    input_bg="#F3F6FA",
    stage_bg="#102833",
    border="#D3DEE8",
    tile_border="#D3DEE8",
    seam="#C5D4E2",
    text="#1C2833",
    stage_text="#F4F8FB",
    text_dim="#5C7080",
    stage_dim="#B7C7D4",
    accent="#0B7CAD",
    accent_hover="#1490C6",
    accent_pressed="#08648C",
    accent_soft="#E5F4FA",
    on_accent="#FFFFFF",
    tile_sel="#0B7CAD",
    brand_red="#C62828",
    success="#157A45",
    warning="#8A5A00",
    error="#C62828",
    disabled_bg="#E4EBF1",
    disabled_fg="#8AA0B0",
    checker_light="#1B3B4B",
    checker_dark="#143240",
    chip="#FFFFFF",
    glyph="dark",
)

CORAL = _palette(
    "Coral",
    bg="#FFF6F3",
    bg_top="#FFF6F3",
    bg_bottom="#FFE8E2",
    surface="#FFFFFF",
    panel="#FFF1EC",
    tile_bg="#FFFFFF",
    input_bg="#FFF6F3",
    stage_bg="#2C1816",
    border="#F0D2C8",
    tile_border="#F0D2C8",
    seam="#E8C4B8",
    text="#3A2420",
    stage_text="#FFEDE6",
    text_dim="#8A655C",
    stage_dim="#E4B8AC",
    accent="#D4483A",
    accent_hover="#E15E50",
    accent_pressed="#B3382C",
    accent_soft="#FFE4DC",
    on_accent="#FFFFFF",
    tile_sel="#D4483A",
    brand_red="#B71C1C",
    success="#157A45",
    warning="#8A5A00",
    error="#B71C1C",
    disabled_bg="#F3E4DE",
    disabled_fg="#B08980",
    checker_light="#3A2422",
    checker_dark="#2A1816",
    chip="#FFFFFF",
    glyph="dark",
)

THEMES = {"dark": DARK, "sky": SKY, "coral": CORAL}

# Active palette. set_theme() updates this dict in place so every THEME[...]
# lookup, including values read later inside paintEvent, sees the new colors.
THEME = dict(DARK)


def set_theme(name: str) -> None:
    """Swap the active palette in place (keeps the THEME identity stable)."""
    palette = THEMES.get(name, DARK)
    THEME.clear()
    THEME.update(palette)


def _css_url(path: str) -> str:
    """Qt stylesheet url() path. Empty when the caller has no icon yet."""
    if not path:
        return ""
    return path.replace("\\", "/").replace(" ", "%20")


def build_qss(theme: dict, check_icon: str = "", chevron_icon: str = "") -> str:
    """Full application stylesheet for one palette.

    Covers hover, pressed, and disabled on the shared controls. Widget-specific
    colors use object names set by the window.
    """
    t = theme
    check = _css_url(check_icon)
    chevron = _css_url(chevron_icon)
    check_image = f"image: url({check});" if check else ""
    chevron_image = f"image: url({chevron});" if chevron else ""
    return f"""
QMainWindow, QDialog {{
    background: {t['bg']};
    color: {t['text']};
}}
QWidget#Central, QWidget#Workbench, QWidget#Header {{
    background: {t['bg']};
    color: {t['text']};
}}
QWidget#Header {{
    border-bottom: 1px solid {t['border']};
}}
QWidget#Stage {{
    background: {t['stage_bg']};
    color: {t['stage_text']};
}}
QLabel {{
    color: {t['text']};
    background: transparent;
}}
QLabel#AppTitle {{
    color: {t['text']};
    font-size: 16px;
    font-weight: 700;
}}
QLabel#VersionPill {{
    color: {t['accent']};
    background: {t['accent_soft']};
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}}
QLabel#SectionLabel {{
    color: {t['text']};
    font-size: 13px;
    font-weight: 700;
}}
QLabel#Hint, QLabel#StatusLine, QLabel#MetricCaption, QLabel#StatCaption {{
    color: {t['text_dim']};
    font-size: 11px;
}}
QLabel#MetricCaption, QLabel#StatCaption {{
    font-size: 10px;
}}
QLabel#MetricValue {{
    color: {t['text']};
    font-size: 18px;
    font-weight: 700;
}}
QLabel#FileName {{
    color: {t['text']};
    font-size: 13px;
    font-weight: 600;
}}
QLabel#StatValue {{
    color: {t['accent']};
    font-size: 14px;
    font-weight: 700;
}}
QWidget#Stage QLabel#StageTitle {{
    color: {t['stage_text']};
    font-size: 16px;
    font-weight: 700;
}}
QWidget#Stage QLabel#StageFields {{
    color: {t['stage_dim']};
    font-size: 12px;
}}
QFrame#StatChip {{
    background: {t['chip']};
    border: 1px solid {t['border']};
    border-radius: 10px;
}}
QFrame#DropHint {{
    background: {t['input_bg']};
    border: 1px dashed {t['border']};
    border-radius: 10px;
}}
QFrame#DropHint QLabel {{
    color: {t['text_dim']};
    font-size: 12px;
}}
QFrame#DropHint[hot="true"] {{
    background: {t['accent_soft']};
    border: 1px solid {t['accent']};
}}
QFrame#DropHint[hot="true"] QLabel {{
    color: {t['accent']};
}}
QFrame[tile="true"] {{
    background: {t['tile_bg']};
    border: 1px solid {t['tile_border']};
    border-radius: 12px;
}}
QFrame[tile="true"]:hover {{
    border-color: {t['accent']};
}}
QFrame[tile="true"][selected="true"] {{
    background: {t['accent_soft']};
    border: 2px solid {t['tile_sel']};
}}
QFrame[tile="true"] QLabel {{
    color: {t['text']};
    font-size: 10px;
    border: none;
}}
QGroupBox {{
    background: {t['surface']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 12px;
    margin-top: 12px;
    padding: 8px 10px 8px 10px;
    font-size: 13px;
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    color: {t['text']};
    background: {t['bg']};
}}
QLineEdit {{
    background: {t['input_bg']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
    selection-background-color: {t['accent']};
    selection-color: {t['on_accent']};
}}
QLineEdit:hover, QLineEdit:focus {{
    border-color: {t['accent']};
}}
QLineEdit:disabled {{
    background: {t['disabled_bg']};
    color: {t['disabled_fg']};
}}
QComboBox {{
    background: {t['input_bg']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 12px;
    min-height: 20px;
}}
QComboBox:hover, QComboBox:focus {{
    border-color: {t['accent']};
}}
QComboBox:disabled {{
    background: {t['disabled_bg']};
    color: {t['disabled_fg']};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox::down-arrow {{
    {chevron_image}
    width: 10px;
    height: 10px;
}}
QComboBox QAbstractItemView {{
    background: {t['surface']};
    color: {t['text']};
    border: 1px solid {t['border']};
    selection-background-color: {t['accent']};
    selection-color: {t['on_accent']};
    outline: none;
}}
QCheckBox {{
    color: {t['text']};
    spacing: 8px;
    font-size: 12px;
    background: transparent;
}}
QCheckBox:disabled {{
    color: {t['disabled_fg']};
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {t['border']};
    border-radius: 4px;
    background: {t['input_bg']};
}}
QCheckBox::indicator:hover {{
    border-color: {t['accent']};
}}
QCheckBox::indicator:checked {{
    background: {t['accent']};
    border-color: {t['accent']};
    {check_image}
}}
QCheckBox::indicator:disabled {{
    background: {t['disabled_bg']};
    border-color: {t['border']};
}}
QPushButton {{
    background: {t['surface']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 700;
}}
QPushButton:hover {{
    background: {t['panel']};
    border-color: {t['accent']};
}}
QPushButton:pressed {{
    background: {t['accent_soft']};
}}
QPushButton:disabled {{
    background: {t['disabled_bg']};
    color: {t['disabled_fg']};
    border-color: {t['border']};
}}
QPushButton#Primary, QPushButton#ExtractButton {{
    background: {t['accent']};
    color: {t['on_accent']};
    border: none;
    border-radius: 10px;
    padding: 8px 16px;
    font-weight: 700;
}}
QPushButton#Primary:hover, QPushButton#ExtractButton:hover {{
    background: {t['accent_hover']};
}}
QPushButton#Primary:pressed, QPushButton#ExtractButton:pressed {{
    background: {t['accent_pressed']};
}}
QPushButton#Primary:disabled, QPushButton#ExtractButton:disabled {{
    background: {t['disabled_bg']};
    color: {t['disabled_fg']};
}}
QPushButton#ExtractButton {{
    font-size: 15px;
    padding: 12px 20px;
    border-radius: 12px;
}}
QProgressBar {{
    background: {t['input_bg']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 7px;
    text-align: center;
    font-size: 11px;
    min-height: 16px;
    max-height: 18px;
}}
QProgressBar::chunk {{
    background: {t['accent']};
    border-radius: 6px;
}}
QTextEdit#LogView {{
    background: {t['input_bg']};
    color: {t['text_dim']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    font-family: "DejaVu Sans Mono", "Consolas", monospace;
    font-size: 11px;
    padding: 6px;
}}
QListWidget {{
    background: {t['input_bg']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    font-size: 12px;
    outline: none;
}}
QListWidget::item {{
    padding: 5px 8px;
    border-radius: 4px;
}}
QListWidget::item:hover {{
    background: {t['accent_soft']};
}}
QListWidget::item:selected {{
    background: {t['accent_soft']};
    color: {t['text']};
}}
QLabel#Thumb {{
    background: {t['input_bg']};
    border: 1px solid {t['border']};
    border-radius: 8px;
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {t['border']};
    border-radius: 5px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {t['text_dim']};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {t['border']};
    border-radius: 5px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {t['text_dim']};
}}
QScrollBar::add-line, QScrollBar::sub-line,
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
    height: 0;
    width: 0;
}}
QSplitter::handle {{
    background: {t['seam']};
}}
QSplitter::handle:hover {{
    background: {t['accent']};
}}
QMenu {{
    background: {t['surface']};
    color: {t['text']};
    border: 1px solid {t['border']};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 16px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background: {t['accent_soft']};
    color: {t['text']};
}}
QToolTip {{
    background: {t['panel']};
    color: {t['text']};
    border: 1px solid {t['border']};
    padding: 4px 8px;
}}
"""
