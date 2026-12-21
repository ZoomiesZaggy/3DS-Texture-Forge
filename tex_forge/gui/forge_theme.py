"""Forge console palette and stylesheet.

Ember is the default. Daylight reuses the same metrics and only swaps
tokens. This module does not import Qt, so the CLI stays free of PySide6.

Oswald (headings) and Nunito (body) are both SIL Open Font License.
Their license texts live next to the font files.
"""

from __future__ import annotations


def _palette(name: str, **overrides: str) -> dict:
    data = {
        "name": name,
        "bg": "#100E0C",
        "sidebar": "#161210",
        "surface": "#1E1814",
        "card": "#2A221C",
        "card_hover": "#342820",
        "input": "#14110E",
        "border": "#3C322A",
        "text": "#F6EDE4",
        "dim": "#B7A79A",
        "faint": "#7C6E64",
        "accent": "#FF7A3C",
        "accent_2": "#FFB15A",
        "accent_deep": "#C44E1A",
        "on_accent": "#1A0E08",
        "success": "#E7C36A",
        "warning": "#FFB15A",
        "error": "#FF5C45",
        "disabled_bg": "#2A2420",
        "disabled_fg": "#7A6C62",
        "glow": "#FF7A3C",
        "track": "#2A221C",
        "drawer": "#1A1512",
    }
    data.update(overrides)
    data["name"] = name
    return data


EMBER = _palette("Ember")

DAYLIGHT = _palette(
    "Daylight",
    bg="#F6F0E8",
    sidebar="#FFF8F1",
    surface="#FFFDF9",
    card="#FFFFFF",
    card_hover="#FFF4EA",
    input="#F3EBE3",
    border="#E4D5C6",
    text="#2A211C",
    dim="#6E5B4E",
    faint="#A08B7C",
    accent="#E25B1A",
    accent_2="#C9842A",
    accent_deep="#B84310",
    on_accent="#FFF8F2",
    success="#8A5A10",
    warning="#A15C12",
    error="#C4332A",
    disabled_bg="#E7DDD3",
    disabled_fg="#A8988C",
    glow="#E25B1A",
    track="#E7DDD3",
    drawer="#FFF8F1",
)

VARIANTS = {"ember": EMBER, "daylight": DAYLIGHT}


def build_qss(theme: dict) -> str:
    """Application stylesheet. Hover, pressed, and disabled are covered."""
    t = theme
    return f"""
QMainWindow, QDialog {{
    background: {t['bg']};
    color: {t['text']};
}}
QWidget#Root, QWidget#Page {{
    background: {t['bg']};
    color: {t['text']};
}}
QWidget#Sidebar {{
    background: {t['sidebar']};
    border-right: 1px solid {t['border']};
}}
QFrame#Drawer {{
    background: {t['drawer']};
    border-left: 1px solid {t['border']};
}}
QFrame#Card {{
    background: {t['card']};
    border: 1px solid {t['border']};
    border-radius: 18px;
}}
QFrame#Card:hover {{
    background: {t['card_hover']};
    border-color: {t['accent']};
}}
QFrame#Card[selected="true"] {{
    border: 2px solid {t['accent']};
    background: {t['card_hover']};
}}
QFrame#Surface {{
    background: {t['surface']};
    border: 1px solid {t['border']};
    border-radius: 16px;
}}
QLabel {{
    color: {t['text']};
    background: transparent;
}}
QLabel#Dim, QLabel#Hint {{
    color: {t['dim']};
}}
QLabel#Kicker {{
    color: {t['accent']};
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#HeroNumber {{
    color: {t['text']};
    font-size: 40px;
    font-weight: 700;
}}
QLabel#HeroCaption {{
    color: {t['dim']};
    font-size: 12px;
}}
QLineEdit, QComboBox {{
    background: {t['input']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 13px;
    selection-background-color: {t['accent']};
    selection-color: {t['on_accent']};
}}
QLineEdit:hover, QLineEdit:focus, QComboBox:hover, QComboBox:focus {{
    border-color: {t['accent']};
}}
QLineEdit:disabled, QComboBox:disabled {{
    background: {t['disabled_bg']};
    color: {t['disabled_fg']};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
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
    font-size: 13px;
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
    background: {t['input']};
}}
QCheckBox::indicator:hover {{
    border-color: {t['accent']};
}}
QCheckBox::indicator:checked {{
    background: {t['accent']};
    border-color: {t['accent']};
}}
QCheckBox::indicator:disabled {{
    background: {t['disabled_bg']};
}}
QPushButton {{
    background: {t['surface']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 10px;
    padding: 8px 14px;
    font-size: 13px;
    font-weight: 700;
}}
QPushButton:hover {{
    border-color: {t['accent']};
    background: {t['card']};
}}
QPushButton:pressed {{
    background: {t['card_hover']};
}}
QPushButton:disabled {{
    background: {t['disabled_bg']};
    color: {t['disabled_fg']};
    border-color: {t['border']};
}}
QPushButton#NavButton {{
    background: transparent;
    border: none;
    border-radius: 14px;
    color: {t['dim']};
    padding: 10px 4px;
    font-size: 11px;
    font-weight: 700;
}}
QPushButton#NavButton:hover {{
    background: {t['surface']};
    color: {t['text']};
}}
QPushButton#NavButton:checked {{
    background: {t['surface']};
    color: {t['accent']};
}}
QPushButton#NavButton:pressed {{
    background: {t['card']};
}}
QPushButton#NavButton:disabled {{
    color: {t['faint']};
    background: transparent;
}}
QPushButton#ForgeButton {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {t['accent']}, stop:1 {t['accent_2']});
    color: {t['on_accent']};
    border: none;
    border-radius: 14px;
    padding: 14px 22px;
    font-size: 16px;
    font-weight: 700;
}}
QPushButton#ForgeButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {t['accent_2']}, stop:1 {t['accent']});
}}
QPushButton#ForgeButton:pressed {{
    background: {t['accent_deep']};
    color: {t['on_accent']};
}}
QPushButton#ForgeButton:disabled {{
    background: {t['disabled_bg']};
    color: {t['disabled_fg']};
}}
QTextEdit#LogView {{
    background: {t['input']};
    color: {t['dim']};
    border: 1px solid {t['border']};
    border-radius: 12px;
    font-family: "DejaVu Sans Mono", "Consolas", monospace;
    font-size: 12px;
    padding: 8px;
}}
QListWidget {{
    background: {t['input']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 12px;
    font-size: 13px;
    outline: none;
}}
QListWidget::item {{
    padding: 8px 10px;
    border-radius: 8px;
}}
QListWidget::item:hover {{
    background: {t['card']};
}}
QListWidget::item:selected {{
    background: {t['card_hover']};
    color: {t['text']};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 4px;
}}
QScrollBar::handle:vertical {{
    background: {t['border']};
    border-radius: 5px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {t['accent']};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 4px;
}}
QScrollBar::handle:horizontal {{
    background: {t['border']};
    border-radius: 5px;
    min-width: 28px;
}}
QScrollBar::add-line, QScrollBar::sub-line,
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
    height: 0;
    width: 0;
}}
QToolTip {{
    background: {t['surface']};
    color: {t['text']};
    border: 1px solid {t['border']};
    padding: 4px 8px;
}}
"""
