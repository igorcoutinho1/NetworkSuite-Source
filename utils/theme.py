import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractItemView, QLabel

from constants import ASSETS_DIR

BLUE = "#60B5FF"
MINT = "#5CD2BA"
TEXT = "#EDF1F5"
SUB = "#A8B1BB"
RED = "#FF948F"
AMBER = "#F4C579"

# Formas vetoriais desenhadas na grade de 24 unidades da navegação.
PATHS = {
    "noc": "M3 4h18v13H3z M8 21h8 M12 17v4 M5 11h3l2-4 3 7 2-4h4",
    "checks": "M3 5v5h5 M3 10a9 9 0 1 1 1 7 M12 7v5l3 2",
    "devices": "M3 3h18v7H3z M3 14h18v7H3z M6 6.5h1 M6 17.5h1 M14 6.5h4 M14 17.5h4",
    "connectivity": "M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4 M6 16v-4h12v4",
    "globe": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M3 12h18 M12 3c-5 5-5 13 0 18 5-5 5-13 0-18",
    "dashboard": "M3 4h7v7H3z M14 4h7v4h-7z M14 12h7v8h-7z M3 15h7v5H3z",
    "ping": "M2 12h5l3-8 4 16 3-8h5",
    "tracert": "M4 8a2.5 2.5 0 1 1 .01 0 M20 21a2.5 2.5 0 1 1 .01 0 M6.5 5.5H15a3.25 3.25 0 0 1 0 6.5H9a3.25 3.25 0 0 0 0 6.5h8.5",
    "nslookup": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6 M3 10h14 M10 3q-6 7 0 14q6-7 0-14",
    "mtr": "M3 3v17h18 M6 15l4-6 4 3 6-8 M17 4h3v3",
    "speedtest": "M3 18a10 10 0 1 1 18 0 M12 14l5-6 M13 15a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0 M4 10l2 1 M12 5v2 M19 12h2",
    "lan": "M3 7h17m-5-5 5 5-5 5M21 17H4m5-5-5 5 5 5",
    "wifi": "M2 8q10-9 20 0 M5 12q7-6 14 0 M8 16q4-3 8 0 M11.5 19h1",
    "ports": "M3 5h18v12h-6v3H9v-3H3z M7 5v5 M10 5v5 M14 5v5 M17 5v5",
    "tcp_path": "M3 4h7v6H3z M14 14h7v6h-7z M6 10v7h8 M10 7h8v7",
    "about": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 11v6 M12 7v.5",
    "settings": "M3 6h4m4 0h10 M3 12h10m4 0h4 M3 18h4m4 0h10 M7 4h4v4H7z M13 10h4v4h-4z M7 16h4v4H7z",
    "toggle": "M3 5h18v14H3z M9 5v14",
    "hide": "M2 12q10-14 20 0-10 14-20 0 M3 3l18 18 M15 12a3 3 0 0 1-3 3",
    "show": "M2 12q10-14 20 0-10 14-20 0 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
}


def icon(name):
    result = QIcon()
    for state, color in [(QIcon.Off, SUB), (QIcon.On, BLUE)]:
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="{PATHS[name]}"/></svg>'
        pixmap = QPixmap(48, 48)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        QSvgRenderer(svg.encode()).render(painter)
        painter.end()
        result.addPixmap(pixmap, QIcon.Normal, state)
    return result


def label(text, role="secondary"):
    widget = QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setText(text)
    widget.setObjectName(role)
    return widget


def tone(widget, value):
    widget.setProperty("tone", value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def apply_theme(app):
    app.setStyle("Fusion")
    checks = app.palette("QCheckBox")
    checks.setColor(QPalette.Base, QColor("#253442"))
    checks.setColor(QPalette.Text, QColor("#EDF1F5"))
    app.setPalette(checks, "QCheckBox")
    app.setStyleSheet((ASSETS_DIR / "style.qss").read_text(encoding="utf-8"))
    pg.setConfigOptions(background="#1B1F24", foreground=SUB, antialias=True)


def prepare_table(table):
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(32)
    table.horizontalHeader().setMinimumSectionSize(64)
    table.horizontalHeader().setMinimumHeight(36)
    table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    table.setWordWrap(False)


def mono(widget):
    widget.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
    return widget
