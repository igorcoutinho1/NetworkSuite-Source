from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from utils.theme import AMBER, MINT, RED, label, tone
from workers.native_tools import WINDOWS
from workers.tcp_path_worker import TCPPathWorker


class TCPPathWindow(QWidget):
    recorded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Caminho TCP", "title"))

        desc = QLabel("O tempo de espera esgotado em um salto não confirma bloqueio de firewall.")
        desc.setObjectName("secondary")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        form_layout = QHBoxLayout()
        self.input_ip = QLineEdit()
        self.input_ip.setPlaceholderText("IP ou Domínio (Ex: google.com)")
        form_layout.addWidget(self.input_ip, stretch=2)

        self.input_port = QLineEdit()
        self.input_port.setPlaceholderText("Porta (Ex: 443)")
        form_layout.addWidget(self.input_port, stretch=1)
        layout.addLayout(form_layout)

        btn_layout = QHBoxLayout()
        self.btn_start = QPushButton("Iniciar")
        self.btn_start.clicked.connect(self.start_trace)

        self.btn_stop = QPushButton("Parar")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_trace)

        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        layout.addLayout(btn_layout)

        self.lbl_status = label("Pronto para mapear o caminho.")
        tone(self.lbl_status, "secondary")
        layout.addWidget(self.lbl_status)

        self.table = QTableWidget(0, 3)
        if not WINDOWS:
            self.btn_start.setEnabled(False)
            self.input_ip.setEnabled(False)
            self.input_port.setEnabled(False)
            self.lbl_status.setText(
                "Caminho TCP disponível apenas no Windows. Para consultar os saltos no Linux, use Traceroute."
            )
            self.lbl_status.setWordWrap(True)
        self.table.setHorizontalHeaderLabels(["Salto (TTL)", "IP do Roteador", "Status da Porta"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)

    def start_trace(self) -> None:
        target_ip = self.input_ip.text().strip()
        target_port_str = self.input_port.text().strip()

        if not target_ip:
            self.lbl_status.setText("Erro: Preencha o IP ou Domínio de destino.")
            tone(self.lbl_status, "error")
            return

        if not target_port_str:
            target_port_str = "443"  # Assume HTTPS como teste de rota padrão
            self.input_port.setText(target_port_str)

        try:
            target_port = int(target_port_str)
            if not 1 <= target_port <= 65535:
                raise ValueError
        except ValueError:
            self.lbl_status.setText("Informe uma porta entre 1 e 65535.")
            tone(self.lbl_status, "error")
            return

        if not WINDOWS:
            return
        self.table.setRowCount(0)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.lbl_status.setText(f"Rastreando rota TCP para {target_ip} na porta {target_port}...")
        tone(self.lbl_status, "warning")

        self.worker = TCPPathWorker(target_ip, target_port)
        self.worker.progress.connect(self.add_hop_result)
        self.worker.error.connect(self.show_error)
        self.worker.finished.connect(self.on_trace_finished)
        self.worker.start()

    def stop_trace(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.lbl_status.setText("Rastreamento cancelado pelo usuário.")
            tone(self.lbl_status, "warning")

    def add_hop_result(self, ttl: int, ip: str, status: str) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)

        self.table.setItem(row, 0, QTableWidgetItem(f"Salto {ttl}"))
        self.table.setItem(row, 1, QTableWidgetItem(ip))

        item_status = QTableWidgetItem(status)
        if "Aberta" in status:
            item_status.setForeground(QColor(MINT))
        elif "Fechada" in status or "Erro" in status or "Bloqueio" in status:
            item_status.setForeground(QColor(RED))
        else:
            item_status.setForeground(QColor(AMBER))

        self.table.setItem(row, 2, item_status)
        self.table.scrollToBottom()

    def show_error(self, message: str) -> None:
        QMessageBox.critical(self, "Erro de Execução", message)
        self.lbl_status.setText("Erro de permissão ou conexão.")
        tone(self.lbl_status, "error")

    def on_trace_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        if "Rastreando" in self.lbl_status.text():
            self.lbl_status.setText("Rastreamento concluído.")
            tone(self.lbl_status, "good")
        self.recorded.emit()
