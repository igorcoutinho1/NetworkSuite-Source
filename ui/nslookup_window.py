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
from utils.theme import TEXT, label, tone
from workers.nslookup_worker import NSLookupWorker


class NSLookupWindow(QWidget):
    recorded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Consulta DNS", "title"))

        control_layout = QHBoxLayout()

        self.input_target = QLineEdit()
        self.input_target.setPlaceholderText("Ex: google.com")

        self.input_dns = QLineEdit()
        self.input_dns.setPlaceholderText("Automático")

        self.btn_start = QPushButton("Consultar")
        self.btn_start.clicked.connect(self.start_nslookup)

        self.btn_stop = QPushButton("Parar")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_nslookup)

        self.btn_export = QPushButton("Exportar")
        self.btn_export.setEnabled(False)

        control_layout.addWidget(QLabel("Destino"))
        control_layout.addWidget(self.input_target, 1)
        control_layout.addWidget(QLabel("DNS"))
        control_layout.addWidget(self.input_dns, 1)
        control_layout.addWidget(self.btn_start)
        control_layout.addWidget(self.btn_stop)
        control_layout.addWidget(self.btn_export)

        layout.addLayout(control_layout)

        self.lbl_status = label("")
        tone(self.lbl_status, "warning")
        layout.addWidget(self.lbl_status)

        self.table = QTableWidget(0, 7)
        headers = [
            "Tipo do Registro",
            "Alvo",
            "Destino / Valor (IP)",
            "TTL",
            "Tempo",
            "Servidor DNS",
            "Status",
        ]
        self.table.setHorizontalHeaderLabels(headers)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)  # Ajusta Tipo ao texto
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)  # Ajusta Alvo ao texto
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)  # Estica a coluna de Valor

        layout.addWidget(self.table)

        setup_export_menu(self.btn_export, self.table, "NSLookup", self)

    def start_nslookup(self) -> None:
        target = self.input_target.text().strip()
        if not target:
            return

        dns_server = self.input_dns.text().strip()

        self.table.setRowCount(0)
        self.lbl_status.setText("Consultando...")
        tone(self.lbl_status, "info")

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.input_target.setEnabled(False)
        self.input_dns.setEnabled(False)

        self.worker = NSLookupWorker(target, dns_server)
        self.worker.new_record.connect(self.add_record_row)
        self.worker.error.connect(self.show_error)
        self.worker.finished.connect(self.on_nslookup_finished)
        self.worker.start()

    def stop_nslookup(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.lbl_status.setText("Consulta interrompida pelo usuário.")
            tone(self.lbl_status, "warning")

    def add_record_row(self, data: dict) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)

        items = [
            QTableWidgetItem(data["type"]),
            QTableWidgetItem(data["target"]),
            QTableWidgetItem(data["value"]),
            QTableWidgetItem(data["ttl"]),
            QTableWidgetItem(data["time"]),
            QTableWidgetItem(data["server"]),
            QTableWidgetItem(data["status"]),
        ]

        for col, item in enumerate(items):
            item.setForeground(QColor(TEXT))
            if col != 2:  # Centraliza tudo exceto a coluna do Valor, que fica alinhada à esquerda
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, col, item)

        self.table.scrollToBottom()

    def show_error(self, message: str) -> None:
        self.lbl_status.setText(message)
        tone(self.lbl_status, "error")

    def on_nslookup_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.input_target.setEnabled(True)
        self.input_dns.setEnabled(True)

        if self.lbl_status.text() == "Consultando...":
            if self.table.rowCount() > 0:
                self.lbl_status.setText(
                    f"Consulta concluída. {self.table.rowCount()} registros encontrados."
                )
                tone(self.lbl_status, "good")
            else:
                self.lbl_status.setText("Nenhum registro encontrado para este domínio.")
                tone(self.lbl_status, "warning")
        self.recorded.emit()
