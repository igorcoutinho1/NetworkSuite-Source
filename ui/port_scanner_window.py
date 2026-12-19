from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from utils.theme import MINT, RED, label, tone
from workers.port_scanner_worker import PortScannerWorker


class PortScannerWindow(QWidget):
    recorded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self.cancelled = False
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Portas TCP", "title"))

        desc = QLabel("Verifique a conectividade em equipamentos sob sua administração.")
        desc.setObjectName("secondary")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        preset_group = QGroupBox("Perfis")
        preset_layout = QHBoxLayout(preset_group)
        preset_layout.setContentsMargins(15, 20, 15, 15)

        self.btn_preset_db = QPushButton("Bancos de dados")
        self.btn_preset_db.clicked.connect(
            lambda: self.input_ports.setText("1433, 3306, 5432, 1521, 27017, 6379")
        )

        self.btn_preset_infra = QPushButton("Infraestrutura")
        self.btn_preset_infra.clicked.connect(
            lambda: self.input_ports.setText("21, 22, 23, 139, 445, 3389, 5900")
        )

        self.btn_preset_web = QPushButton("Web e proxy")
        self.btn_preset_web.clicked.connect(lambda: self.input_ports.setText("80, 443, 8080"))

        for btn in [self.btn_preset_db, self.btn_preset_infra, self.btn_preset_web]:
            btn.setFixedHeight(36)
            preset_layout.addWidget(btn)

        layout.addWidget(preset_group)

        form_layout = QHBoxLayout()

        self.input_ip = QLineEdit()
        self.input_ip.setPlaceholderText("Destino (padrão 127.0.0.1)")
        form_layout.addWidget(self.input_ip, stretch=2)

        self.input_ports = QLineEdit()
        self.input_ports.setPlaceholderText("Ex: 80, 443, 8080")
        form_layout.addWidget(self.input_ports, stretch=1)

        layout.addLayout(form_layout)

        btn_layout = QHBoxLayout()
        self.btn_start = QPushButton("Iniciar")
        self.btn_start.clicked.connect(self.start_scan)

        self.btn_stop = QPushButton("Parar")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_scan)

        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        layout.addLayout(btn_layout)

        self.lbl_status = label("Pronto.")
        tone(self.lbl_status, "secondary")
        layout.addWidget(self.lbl_status)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(6)
        layout.addWidget(self.progress_bar)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Porta", "Serviço", "Status"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)

    def start_scan(self) -> None:
        target_ip = self.input_ip.text().strip()
        ports_text = self.input_ports.text().strip()

        if not target_ip:
            target_ip = "127.0.0.1"
            self.input_ip.setText(target_ip)

        if not ports_text:
            ports_text = "21, 22, 23, 53, 80, 139, 443, 445, 1433, 1521, 3306, 3389, 5432, 5900, 8080"
            self.input_ports.setText(ports_text)

        self.cancelled = False
        self.table.setRowCount(0)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress_bar.setValue(0)
        self.lbl_status.setText(f"Iniciando varredura em {target_ip}...")
        tone(self.lbl_status, "warning")

        self.worker = PortScannerWorker(target_ip, ports_text)
        self.worker.progress.connect(self.update_progress)
        self.worker.result.connect(self.add_result_row)
        self.worker.finished.connect(self.on_scan_finished)
        self.worker.start()

    def stop_scan(self) -> None:
        if self.worker and self.worker.isRunning():
            self.cancelled = True
            self.worker.stop()
            self.lbl_status.setText("Varredura cancelada pelo usuário.")
            tone(self.lbl_status, "warning")

    def update_progress(self, current: int, total: int) -> None:
        if self.cancelled:
            return
        perc = int((current / total) * 100)
        self.progress_bar.setValue(perc)
        self.lbl_status.setText(f"Escaneando... ({current}/{total} portas verificadas)")

    def add_result_row(self, port: int, status: str, service_name: str) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)

        self.table.setItem(row, 0, QTableWidgetItem(str(port)))
        self.table.setItem(row, 1, QTableWidgetItem(service_name))

        item_status = QTableWidgetItem(status)
        if status == "Aberta":
            item_status.setForeground(QColor(MINT))
        else:
            item_status.setForeground(QColor(RED))

        self.table.setItem(row, 2, item_status)

    def on_scan_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)

        if not self.cancelled:
            self.progress_bar.setValue(100)
            self.lbl_status.setText("Verificação concluída")
            tone(self.lbl_status, "good")
        self.recorded.emit()
