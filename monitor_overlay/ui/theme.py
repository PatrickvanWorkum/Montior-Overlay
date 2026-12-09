"""Colours and stylesheets for both windows."""

from __future__ import annotations

from PySide6.QtGui import QColor

# --- Overlay bar, sampled from the Steam performance monitor ------------------
OVERLAY_BG = QColor(0, 0, 0)
LABEL_FPS = QColor(255, 123, 138)
LABEL_CPU = QColor(237, 233, 123)
LABEL_GPU = QColor(76, 219, 106)
LABEL_RAM = QColor(192, 140, 255)
LABEL_DISK = QColor(92, 200, 219)
LABEL_NET = QColor(255, 176, 92)
LABEL_APP = QColor(170, 180, 195)
VALUE = QColor(255, 255, 255)
VALUE_DIM = QColor(200, 204, 212)
SEPARATOR = QColor(110, 118, 129)
GRAPH_LINE = QColor(92, 219, 92)
GRAPH_LABEL = QColor(92, 219, 92)
GRAPH_SPIKE = QColor(224, 64, 64)
GRAPH_BG = QColor(0, 0, 0, 110)
VRAM_USED = QColor(255, 123, 107)
CORE_LOW = QColor(92, 219, 92)
CORE_MID = QColor(232, 232, 92)
CORE_HIGH = QColor(224, 92, 92)

# --- Control window ----------------------------------------------------------
WINDOW_BG = "#101114"
ROW_BG = "#1e2024"
ROW_BG_HOVER = "#23262b"
CONTROL_BG = "#2b2e33"
CONTROL_BG_HOVER = "#343841"
TEXT = "#ffffff"
TEXT_MUTED = "#9099a6"
ACCENT = "#1a9fff"
GROOVE = "#3d4049"
BORDER = "#2a2d33"


def adjust(color: QColor, contrast: float) -> QColor:
    """Apply the text contrast/saturation slider.

    At 0 every colour is the same mid grey. At 1 the colour is unchanged.
    """
    hue, saturation, value, alpha = color.getHsvF()
    amount = min(1.0, max(0.0, contrast))
    grey = 0.58
    out = QColor()
    out.setHsvF(
        max(hue, 0.0),
        min(1.0, max(0.0, saturation) * amount),
        min(1.0, max(0.0, grey + (value - grey) * amount)),
        alpha,
    )
    return out


def core_color(load: float) -> QColor:
    if load < 50:
        return CORE_LOW
    if load < 80:
        return CORE_MID
    return CORE_HIGH


CONTROL_QSS = f"""
QWidget#page, QDialog {{
    background: {WINDOW_BG};
}}
QWidget, QLabel {{
    color: {TEXT};
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}}
QLabel#pageTitle {{
    font-size: 23px;
    font-weight: 700;
}}
QLabel#sectionTitle {{
    font-size: 15px;
    font-weight: 700;
    padding: 0;
    margin: 0;
}}
QLabel#description {{
    color: {TEXT_MUTED};
    font-size: 12px;
}}
QLabel#rowLabel {{
    font-size: 13px;
}}
QLabel#rowHint {{
    color: {TEXT_MUTED};
    font-size: 11px;
}}
QLabel#statusValue {{
    color: {TEXT_MUTED};
    font-size: 12px;
}}
QFrame#row {{
    background: {ROW_BG};
    border-radius: 3px;
}}
QComboBox {{
    background: {CONTROL_BG};
    border: none;
    border-radius: 3px;
    padding: 4px 10px;
    min-width: 150px;
    color: {TEXT};
}}
QComboBox:hover {{
    background: {CONTROL_BG_HOVER};
}}
QComboBox::drop-down {{
    border: none;
    width: 26px;
}}
QComboBox QAbstractItemView {{
    background: {CONTROL_BG};
    border: 1px solid {BORDER};
    outline: none;
    padding: 6px;
    selection-background-color: {CONTROL_BG_HOVER};
    color: {TEXT};
}}
QComboBox QAbstractItemView::item {{
    padding: 9px 12px;
    border-radius: 3px;
}}
QPushButton {{
    background: {CONTROL_BG};
    border: none;
    border-radius: 3px;
    padding: 4px 12px;
    color: {TEXT};
}}
QPushButton:hover {{
    background: {CONTROL_BG_HOVER};
}}
QPushButton#linkButton {{
    background: transparent;
    color: {TEXT};
    text-decoration: underline;
    padding: 0;
    text-align: left;
}}
QSlider::groove:horizontal {{
    height: 6px;
    background: {GROOVE};
    border-radius: 3px;
}}
QSlider::sub-page:horizontal {{
    height: 6px;
    background: {ACCENT};
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
    background: #ffffff;
}}
QSlider::handle:horizontal:hover {{
    background: #e4e7ec;
}}
QSpinBox {{
    background: {CONTROL_BG};
    border: none;
    border-radius: 3px;
    padding: 3px 8px;
    color: {TEXT};
    min-width: 90px;
}}
QCheckBox {{
    color: {TEXT};
    spacing: 8px;
    background: transparent;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid #5c6370;
    border-radius: 3px;
    background: {CONTROL_BG};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
}}
QFontComboBox {{
    background: {CONTROL_BG};
    border: none;
    border-radius: 3px;
    padding: 3px 8px;
    color: {TEXT};
    min-width: 180px;
}}
QTextBrowser {{
    background: {ROW_BG};
    color: {TEXT};
    border: none;
}}
QScrollArea {{
    background: {WINDOW_BG};
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: #40444d;
    border-radius: 5px;
    min-height: 40px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
"""
