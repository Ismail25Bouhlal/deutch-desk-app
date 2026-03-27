"""Global styling utilities for the PySide6 UI."""

from __future__ import annotations

from PySide6.QtGui import QPalette, QColor
from PySide6.QtWidgets import QApplication

ACCENT = "#2563eb"
BG_CANVAS = "#f5f7fb"
BG_CARD = "#ffffff"
TEXT_PRIMARY = "#0f172a"
TEXT_MUTED = "#64748b"
BORDER = "#d5d9e2"


_BASE_QSS = f"""
QWidget {{
    background-color: {BG_CANVAS};
    color: {TEXT_PRIMARY};
    font-family: 'Segoe UI';
    font-size: 14px;
}}

QLabel[role="muted"] {{
    color: {TEXT_MUTED};
}}

QFrame[card="true"] {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 16px;
}}

QLineEdit, QTextEdit, QComboBox {{
    background-color: #fff;
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px 12px;
}}

QPushButton {{
    background-color: {ACCENT};
    border: none;
    color: #fff;
    padding: 10px 18px;
    border-radius: 10px;
    font-weight: 600;
}}

QPushButton:disabled {{
    background-color: #cbd5f5;
    color: #94a3b8;
}}

QPushButton:hover:!disabled {{
    background-color: #3b82f6;
}}

QTabWidget::pane {{
    border: none;
}}

QTabBar::tab {{
    background: transparent;
    padding: 10px 18px;
    margin-bottom: 8px;
}}

QTabBar::tab:selected {{
    color: {ACCENT};
    border-bottom: 2px solid {ACCENT};
}}

QTableWidget {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 16px;
    gridline-color: {BORDER};
}}

QHeaderView::section {{
    background-color: {BG_CANVAS};
    color: {TEXT_PRIMARY};
    border: none;
    padding: 10px;
}}
"""


def apply_theme(app: QApplication) -> None:
    """Apply the light palette and stylesheet to the QApplication."""
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(BG_CANVAS))
    palette.setColor(QPalette.Base, QColor("#ffffff"))
    palette.setColor(QPalette.AlternateBase, QColor(BG_CARD))
    palette.setColor(QPalette.Text, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.Button, QColor(ACCENT))
    palette.setColor(QPalette.ButtonText, QColor("#ffffff"))
    palette.setColor(QPalette.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    app.setPalette(palette)
    app.setStyleSheet(_BASE_QSS)
