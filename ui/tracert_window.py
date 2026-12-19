from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from utils.helpers import setup_export_menu
from utils.theme import AMBER, RED, TEXT, label
from workers.tracert_worker import TracertWorker


class TracertWindow(QWidget):
    recorded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Traceroute", "title"))

        control_layout = QHBoxLayout()

        self.input_host = QLineEdit()
        self.input_host.setPlaceholderText("Domínio ou IP")

        self.btn_start = QPushButton("Iniciar")
        self.btn_start.clicked.connect(self.start_tracert)

        self.btn_stop = QPushButton("Parar")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_tracert)

        self.btn_export = QPushButton("Exportar")
        self.btn_export.setEnabled(False)

        control_layout.addWidget(QLabel("Destino"))
        control_layout.addWidget(self.input_host, 1)
        control_layout.addWidget(self.btn_start)
        control_layout.addWidget(self.btn_stop)
        control_layout.addWidget(self.btn_export)

        layout.addLayout(control_layout)
        self.error_message = label("")
        self.error_message.setWordWrap(True)
        self.error_message.hide()
        layout.addWidget(self.error_message)

        self.table = QTableWidget(0, 9)
        headers = ["Hop", "Hostname", "IP", "Tempo 1", "Tempo 2", "Tempo 3", "Médio", "Perda", "Status"]
        self.table.setHorizontalHeaderLabels(headers)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)  # Hostname ocupa mais espaço
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)  # IP ocupa mais espaço

        layout.addWidget(self.table)

        setup_export_menu(self.btn_export, self.table, "Traceroute", self)

    def start_tracert(self) -> None:
        host = self.input_host.text().strip()
        if not host:
            return

        self.error_message.hide()
        self.table.setRowCount(0)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.input_host.setEnabled(False)

        self.worker = TracertWorker(host)
        self.worker.new_hop.connect(self.add_hop_row)
        self.worker.finished.connect(self.on_tracert_finished)
        self.worker.error.connect(self._show_error)
        self.worker.start()

    def _show_error(self, message):
        self.error_message.setText(message)
        self.error_message.show()

    def stop_tracert(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()

    def add_hop_row(self, data: dict) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)

        color = QColor(TEXT)
        if data["status"] == "Drop" or data["status"] == "Timeout":
            color = QColor(RED)
        elif data["status"] == "Instável" or (
            data["avg"] != "-" and float(data["avg"].replace(" ms", "")) > 100
        ):
            color = QColor(AMBER)

        items = [
            QTableWidgetItem(data["hop"]),
            QTableWidgetItem(data["hostname"]),
            QTableWidgetItem(data["ip"]),
            QTableWidgetItem(data["t1"]),
            QTableWidgetItem(data["t2"]),
            QTableWidgetItem(data["t3"]),
            QTableWidgetItem(data["avg"]),
            QTableWidgetItem(data["loss"]),
            QTableWidgetItem(data["status"]),
        ]

        for col, item in enumerate(items):
            item.setForeground(color)
            if col not in [1, 2]:  # Centraliza tudo, exceto Host e IP
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, col, item)

        self.table.scrollToBottom()

    def on_tracert_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.input_host.setEnabled(True)
        self.recorded.emit()
