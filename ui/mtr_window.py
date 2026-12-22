import pyqtgraph as pg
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

from constants import ROUTE_TITLE
from utils.helpers import setup_export_menu
from utils.theme import AMBER, BLUE, RED, TEXT, label
from workers.mtr_worker import MTRWorker


class MTRWindow(QWidget):
    recorded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self.target_latency_history = []
        self.target_loss_history = []
        self.max_hop = 0
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label(ROUTE_TITLE, "title"))
        layout.addWidget(
            label("Acompanhe a latência, a perda de pacotes e o jitter em cada salto da rota.")
        )

        control_layout = QHBoxLayout()

        self.input_host = QLineEdit()
        self.input_host.setPlaceholderText("Domínio ou IP")

        self.btn_start = QPushButton("Iniciar")
        self.btn_start.clicked.connect(self.start_mtr)

        self.btn_stop = QPushButton("Parar")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_mtr)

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

        content_layout = QVBoxLayout()

        self.table = QTableWidget(0, 11)
        headers = [
            "Salto",
            "Host / IP",
            "Perda %",
            "Env",
            "Rec",
            "Melhor",
            "Médio",
            "Pior",
            "Último",
            "Jitter",
            "Status",
        ]
        self.table.setHorizontalHeaderLabels(headers)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)  # Apenas IP estica

        graphs_layout = QHBoxLayout()
        self.graph_lat = pg.PlotWidget(title="Latência do destino (ms)")
        self.graph_lat.showGrid(x=True, y=True, alpha=0.15)
        self.plot_lat = self.graph_lat.plot(pen=pg.mkPen(color=BLUE, width=2))

        self.graph_loss = pg.PlotWidget(title="Perda de pacotes (%)")
        self.graph_loss.showGrid(x=True, y=True, alpha=0.15)
        self.graph_loss.setYRange(0, 100)
        self.plot_loss = self.graph_loss.plot(pen=pg.mkPen(color=RED, width=2))

        graphs_layout.addWidget(self.graph_lat)
        graphs_layout.addWidget(self.graph_loss)

        content_layout.addWidget(self.table, stretch=65)
        content_layout.addLayout(graphs_layout, stretch=35)

        layout.addLayout(content_layout)

        setup_export_menu(self.btn_export, self.table, ROUTE_TITLE, self)

    def start_mtr(self) -> None:
        host = self.input_host.text().strip()
        if not host:
            return

        self.error_message.hide()
        self.table.setRowCount(0)
        self.target_latency_history.clear()
        self.target_loss_history.clear()
        self.plot_lat.setData([])
        self.plot_loss.setData([])
        self.max_hop = 0

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.input_host.setEnabled(False)

        self.worker = MTRWorker(host)
        self.worker.hop_discovered.connect(self.add_hop_row)
        self.worker.stats_updated.connect(self.update_hop_row)
        self.worker.finished.connect(self.on_mtr_finished)
        self.worker.error.connect(self._show_error)
        self.worker.start()

    def _show_error(self, message):
        self.error_message.setText(message)
        self.error_message.show()

    def stop_mtr(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()

    def add_hop_row(self, data: dict) -> None:
        row = data["hop"] - 1  # Hop 1 = Linha 0
        self.table.insertRow(row)

        self.max_hop = max(self.max_hop, data["hop"])

        self._set_row_data(row, data)

    def update_hop_row(self, data: dict) -> None:
        row = data["hop"] - 1
        if row < self.table.rowCount():
            self._set_row_data(row, data)

            if data["hop"] == self.max_hop and data["ip"] != "Timeout":
                self._update_graphs(data)

    def _set_row_data(self, row: int, data: dict) -> None:
        color = QColor(TEXT)
        if data["loss"] > 0:
            color = QColor(AMBER)
        if data["loss"] == 100 or data["status"] == "Falha":
            color = QColor(RED)

        items = [
            str(data["hop"]),
            data.get("display_name", data["ip"]),  # Mostra o Hostname [IP] se disponível
            f"{data['loss']}%" if data["sent"] else "—",
            str(data["sent"]),
            str(data["recv"]),
            f"{data['best']} ms" if data["recv"] else "-",
            f"{data['avg']} ms" if data["recv"] else "-",
            f"{data['worst']} ms" if data["recv"] else "-",
            f"{data['last']} ms" if data["recv"] and data["last"] != "-" else "—",
            f"{data['jitter']} ms" if data["recv"] >= 2 else "-",
            "Sem resposta" if data["ip"] == "Timeout" else data["status"],
        ]

        for col, val in enumerate(items):
            item = QTableWidgetItem(val)
            item.setForeground(color)
            if col != 1:
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, col, item)

    def _update_graphs(self, data: dict) -> None:
        if data["recv"] and data["last"] != "-":
            self.target_latency_history.append(data["last"])
        self.target_loss_history.append(data["loss"])

        if len(self.target_latency_history) > 60:
            self.target_latency_history.pop(0)
        if len(self.target_loss_history) > 60:
            self.target_loss_history.pop(0)

        self.plot_lat.setData(self.target_latency_history)
        self.plot_loss.setData(self.target_loss_history)

        if self.target_latency_history:
            self.graph_lat.setYRange(0, max(100, max(self.target_latency_history) + 20))

    def on_mtr_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.input_host.setEnabled(True)
        self.recorded.emit()
