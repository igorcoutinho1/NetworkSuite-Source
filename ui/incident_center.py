from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from reports.noc import alias
from reports.stability import duration, percent, stamp
from utils.theme import AMBER, MINT, RED, label, prepare_table
from workers.incidents import CATEGORIES, STATUS

PAGE = 50


def table(headers, widths):
    widget = QTableWidget(0, len(headers))
    prepare_table(widget)
    widget.setHorizontalHeaderLabels(headers)
    widget.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    widget.horizontalHeader().setMinimumSectionSize(78)
    for col, width in enumerate(widths, 1):
        widget.setColumnWidth(col, width)
    return widget


def fill(widget, row, values):
    for col, value in enumerate(values):
        item = QTableWidgetItem(str(value))
        item.setToolTip(str(value))
        if col:
            item.setTextAlignment(Qt.AlignCenter)
        widget.setItem(row, col, item)


class IncidentCenter(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        self.period = label("")
        root.addWidget(self.period)
        self.ranking = table(
            (
                "Equipamento",
                "Total",
                "Perda ICMP",
                "Lentidão",
                "Serviço",
                "Repetições",
                "Em aberto",
                "Cobertura",
            ),
            (78, 100, 85, 80, 102, 95, 95),
        )
        self.ranking.setAccessibleName("Equipamentos por número de incidentes")
        self.ranking.currentCellChanged.connect(self.select_device)
        root.addWidget(self.ranking, 4)
        tip = label(
            "Cada novo incidente da mesma categoria no equipamento conta como repetição. Confira a cobertura antes de comparar."
        )
        tip.setWordWrap(True)
        root.addWidget(tip)
        row = QHBoxLayout()
        self.title = label("Linha do tempo", "section")
        self.title.setWordWrap(True)
        row.addWidget(self.title, 1)
        self.prev = QPushButton("Mais recentes")
        self.next = QPushButton("Mais antigos")
        for button, direction in ((self.prev, -1), (self.next, 1)):
            button.setEnabled(False)
            button.clicked.connect(lambda checked=False, step=direction: self.move(step))
            row.addWidget(button)
        root.addLayout(row)
        self.timeline = table(
            ("Início local", "Último registro", "Tipo", "Duração", "Estado"), (167, 123, 103, 164)
        )
        self.timeline.setAccessibleName("Linha do tempo do equipamento")
        root.addWidget(self.timeline, 5)
        self.offset = 0
        self.report = None

    def display(self, report, hidden):
        self.period.setText("Incidentes por equipamento    ·    " + report.period(utc=False))
        current = self.ranking.currentRow() if report is self.report else -1
        self.report = report
        self.hidden = hidden
        self.ranking.blockSignals(True)
        self.ranking.setRowCount(len(report.ranks))
        for row, rank in enumerate(report.ranks):
            device = report.devices[rank.index]
            name = alias(rank.index) if hidden else device.name
            fill(
                self.ranking,
                row,
                (
                    name,
                    len(rank.rows),
                    *rank.categories,
                    rank.repeated,
                    rank.opened,
                    percent(device.coverage),
                ),
            )
            if rank.opened:
                self.ranking.item(row, 6).setForeground(QColor(RED))
        self.ranking.setCurrentCell(max(0, current), 0)
        self.ranking.blockSignals(False)
        if current < 0:
            self.offset = 0
        self.move(0)

    def select_device(self, *args):
        self.offset = 0
        self.move(0)

    def move(self, step):
        self.timeline.setRowCount(0)
        row = self.ranking.currentRow()
        if row < 0:
            self.prev.setEnabled(False)
            self.next.setEnabled(False)
            self.title.setText("Linha do tempo    ·    Sem incidentes")
            return
        rows = self.report.ranks[row].rows
        self.offset = max(0, self.offset + step * PAGE)
        page = rows[self.offset : self.offset + PAGE]
        total = len(rows)
        end = self.offset + len(page)
        self.prev.setEnabled(self.offset > 0)
        self.next.setEnabled(end < total)
        counter = f"{self.offset + 1}–{end} de {total}" if total else "Sem incidentes"
        self.title.setText("Linha do tempo    ·    " + counter)
        self.timeline.setRowCount(len(page))
        for i, index in enumerate(page):
            event = self.report.events[index]
            fill(
                self.timeline,
                i,
                (
                    stamp(event.start),
                    stamp(event.last),
                    CATEGORIES[event.kind],
                    duration(event.seconds),
                    STATUS[event.state],
                ),
            )
            if not self.hidden:
                self.timeline.item(i, 2).setToolTip(event.reason)
            color = {"open": RED, "recovered": MINT, "interrupted": AMBER}[event.state]
            self.timeline.item(i, 4).setForeground(QColor(color))
        self.timeline.scrollToTop()
