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

from utils.theme import AMBER, label, prepare_table
from workers.storage_preview import preview


def amount(n):
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024 or unit == "GiB":
            return f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024


class StoragePanel(QWidget):
    def __init__(self, task, folder, choices):
        super().__init__()
        self.folder = folder
        self.choices = choices
        self.task = task
        task.finished.connect(self.show_result)
        box = QVBoxLayout(self)
        row = QHBoxLayout()
        self.summary = label("Armazenamento local", "section")
        self.summary.setWordWrap(True)
        row.addWidget(self.summary, 1)
        self.refresh = QPushButton("Atualizar prévia")
        self.refresh.clicked.connect(self.load)
        row.addWidget(self.refresh)
        box.addLayout(row)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ("Histórico", "Espaço", "Registros", "Retenção", "Fora do prazo")
        )
        prepare_table(self.table)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for i, width in enumerate((110, 104, 162, 123), 1):
            self.table.setColumnWidth(i, width)
        box.addWidget(self.table, 1)
        for line in (
            "A prévia usa os prazos selecionados em Histórico e privacidade. Para aplicá-los, volte àquela aba e salve as configurações.",
            "O NOC inclui medições, sessões e incidentes. Apenas as medições expiram na próxima coleta. O espaço inclui arquivos auxiliares do banco e pode continuar reservado após a limpeza.",
        ):
            note = label(line)
            note.setWordWrap(True)
            box.addWidget(note)

    def load(self):
        if not self.refresh.isEnabled():
            return
        self.refresh.setEnabled(False)
        self.table.setRowCount(0)
        self.summary.setText("Calculando a prévia…")
        self.periods = tuple(widget.currentData() for widget in self.choices)
        self.task.operation = lambda: preview(self.folder, *self.periods)
        self.task.start()

    def show_result(self):
        self.task.operation = None
        self.refresh.setEnabled(True)
        if self.periods != tuple(widget.currentData() for widget in self.choices):
            self.load()
            return
        if self.task.error:
            self.summary.setText(self.task.error)
            return
        rows = self.task.value
        size = amount(sum(row.size for row in rows))
        count = sum(row.expired for row in rows)
        self.summary.setText(f"{size} em disco    ·    Fora do prazo   {count}    ·    Apenas prévia")
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for col, value in enumerate(
                (row.name, amount(row.size), row.total, row.policy, row.expired)
            ):
                item = QTableWidgetItem(str(value))
                if col:
                    item.setTextAlignment(Qt.AlignCenter)
                if col == 4 and value:
                    item.setForeground(QColor(AMBER))
                self.table.setItem(i, col, item)
