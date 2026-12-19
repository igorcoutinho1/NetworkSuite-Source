import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from utils.helpers import setup_export_menu
from utils.theme import BLUE, RED, TEXT, label, tone
from workers.ping_worker import PingWorker


class PingWindow(QWidget):
    recorded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self.latency_data = []
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Ping", "title"))

        control_layout = QHBoxLayout()

        self.input_host = QLineEdit()
        self.input_host.setPlaceholderText("Domínio ou IP")

        self.input_size = QSpinBox()
        self.input_size.setRange(32, 65500)
        self.input_size.setValue(32)
        self.input_size.setPrefix("")
        self.input_size.setSuffix(" bytes")

        self.combo_duration = QComboBox()
        self.combo_duration.addItems(["Contínuo", "30 segundos", "90 segundos", "120 segundos"])

        self.btn_start = QPushButton("Iniciar")
        self.btn_start.clicked.connect(self.start_ping)

        self.btn_stop = QPushButton("Parar")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_ping)

        self.btn_export = QPushButton("Exportar")
        self.btn_export.setEnabled(False)  # Será gerenciado pelo setup_export_menu

        control_layout.addWidget(QLabel("Destino"))
        control_layout.addWidget(self.input_host, 1)
        control_layout.addWidget(self.input_size)
        control_layout.addWidget(self.combo_duration)
        control_layout.addWidget(self.btn_start)
        control_layout.addWidget(self.btn_stop)
        control_layout.addWidget(self.btn_export)

        layout.addLayout(control_layout)

        content_layout = QVBoxLayout()

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Horário", "Host", "IP", "Tempo (ms)", "TTL", "Status"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        self.graph = pg.PlotWidget(title="Latência (ms)")
        self.graph.showGrid(x=True, y=True, alpha=0.15)
        self.graph.setYRange(0, 100)
        self.plot_curve = self.graph.plot(pen=pg.mkPen(color=BLUE, width=2))

        content_layout.addWidget(self.table, stretch=1)
        content_layout.addWidget(self.graph, stretch=1)

        layout.addLayout(content_layout)

        stats_layout = QGridLayout()

        self.lbl_sent = QLabel("Enviados: 0")
        self.lbl_recv = QLabel("Recebidos: 0")
        self.lbl_lost = QLabel("Perdidos: 0 (0%)")
        self.lbl_min = QLabel("Mínimo: 0ms")
        self.lbl_avg = QLabel("Médio: 0ms")
        self.lbl_max = QLabel("Máximo: 0ms")

        self.lbl_indicator = label("Aguardando teste…")
        self.lbl_indicator.setWordWrap(True)
        tone(self.lbl_indicator, "secondary")

        stats_layout.addWidget(self.lbl_sent, 0, 0)
        stats_layout.addWidget(self.lbl_recv, 0, 1)
        stats_layout.addWidget(self.lbl_lost, 0, 2)
        stats_layout.addWidget(self.lbl_min, 1, 0)
        stats_layout.addWidget(self.lbl_avg, 1, 1)
        stats_layout.addWidget(self.lbl_max, 1, 2)
        stats_layout.addWidget(self.lbl_indicator, 0, 3, 2, 1, Qt.AlignmentFlag.AlignRight)

        layout.addLayout(stats_layout)

        setup_export_menu(self.btn_export, self.table, "Ping", self)

    def start_ping(self) -> None:
        host = self.input_host.text().strip()
        if not host:
            return

        self.table.setRowCount(0)
        self.lbl_indicator.setText("Aguardando resposta…")
        tone(self.lbl_indicator, "secondary")
        self.latency_data.clear()
        self.plot_curve.setData(self.latency_data)

        durations = {"Contínuo": 0, "30 segundos": 30, "90 segundos": 90, "120 segundos": 120}
        dur_val = durations.get(self.combo_duration.currentText(), 0)

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.input_host.setEnabled(False)

        self.worker = PingWorker(host, self.input_size.value(), dur_val)
        self.worker.new_result.connect(self.add_table_row)
        self.worker.stats_updated.connect(self.update_stats)
        self.worker.finished.connect(self.on_ping_finished)
        self.worker.error.connect(self.lbl_indicator.setText)
        self.worker.start()

    def stop_ping(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()

    def add_table_row(self, data: dict) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)

        color = QColor(TEXT) if data["status"] == "Sucesso" else QColor(RED)

        items = [
            QTableWidgetItem(data["time_str"]),
            QTableWidgetItem(data["host"]),
            QTableWidgetItem(data["ip"]),
            QTableWidgetItem(str(data["ms"])),
            QTableWidgetItem(str(data["ttl"])),
            QTableWidgetItem(data["status"]),
        ]

        for col, item in enumerate(items):
            item.setForeground(color)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, col, item)

        self.table.scrollToBottom()

        if data["ms"] != "-":
            self.latency_data.append(data["ms"])
            if len(self.latency_data) > 50:
                self.latency_data.pop(0)
            self.plot_curve.setData(self.latency_data)

            max_val = max(self.latency_data)
            self.graph.setYRange(0, max(100, max_val + 20))

    def update_stats(self, stats: dict) -> None:
        self.lbl_sent.setText(f"Enviados: {stats['sent']}")
        self.lbl_recv.setText(f"Recebidos: {stats['received']}")
        self.lbl_lost.setText(f"Perdidos: {stats['lost']} ({stats['loss_pct']:.1f}%)")
        self.lbl_min.setText(f"Mínimo: {stats['min']}ms")
        self.lbl_avg.setText(f"Médio: {stats['avg']:.1f}ms")
        self.lbl_max.setText(f"Máximo: {stats['max']}ms")

        if not stats["received"]:
            for field in (self.lbl_min, self.lbl_avg, self.lbl_max):
                field.setText(field.text().split(":")[0] + ": —")
        if stats["loss_pct"] > 10 or stats["avg"] > 150:
            self.lbl_indicator.setText("Ruim")
            tone(self.lbl_indicator, "error")
        elif stats["loss_pct"] > 0 or stats["avg"] > 80:
            self.lbl_indicator.setText("Médio")
            tone(self.lbl_indicator, "warning")
        else:
            self.lbl_indicator.setText("Excelente")
            tone(self.lbl_indicator, "good")

    def on_ping_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.input_host.setEnabled(True)
        self.recorded.emit()
