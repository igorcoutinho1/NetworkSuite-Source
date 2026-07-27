# ui/mtr_window.py
import pyqtgraph as pg
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, 
                               QLabel, QLineEdit, QPushButton, 
                               QTableWidget, QTableWidgetItem, QHeaderView)
from PySide6.QtCore import Qt
from workers.mtr_worker import MTRWorker
from utils.helpers import setup_export_menu  #[cite: 3]

class MTRWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self.target_latency_history = []
        self.target_loss_history = []
        self.max_hop = 0
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        # --- BARRA DE CONTROLE ---
        control_layout = QHBoxLayout()
        
        self.input_host = QLineEdit()
        self.input_host.setPlaceholderText("Ex: google.com ou 8.8.8.8")
        self.input_host.setFixedWidth(250)
        self.input_host.setStyleSheet("padding: 5px; border-radius: 4px;")
        
        self.btn_start = QPushButton("▶ Start")
        self.btn_start.clicked.connect(self.start_mtr)
        
        self.btn_stop = QPushButton("⏹ Stop")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_mtr)
        
        self.btn_export = QPushButton("💾 Exportar")
        self.btn_export.setEnabled(False)

        control_layout.addWidget(QLabel("Destino:"))
        control_layout.addWidget(self.input_host)
        control_layout.addWidget(self.btn_start)
        control_layout.addWidget(self.btn_stop)
        control_layout.addWidget(self.btn_export)
        control_layout.addStretch()
        
        layout.addLayout(control_layout)

        # --- ÁREA CENTRAL ÚNICA ---
        content_layout = QHBoxLayout()
        
        # Tabela MTR - Ajustada para não precisar de barra de rolagem
        self.table = QTableWidget(0, 11)
        headers = ["Hop", "Host / IP", "Perda %", "Env", "Rec", "Melhor", "Médio", "Pior", "Último", "Jitter", "Status"]
        self.table.setHorizontalHeaderLabels(headers)
        
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch) # Apenas IP estica
        
        self.table.setStyleSheet("""
            QTableWidget { background-color: #1E1E1E; border: 1px solid #333; gridline-color: #333; }
            QHeaderView::section { background-color: #2D2D2D; padding: 4px; font-weight: bold; border: 1px solid #333;}
        """)
        
        # Área de Gráficos (Empilhados)
        graphs_layout = QVBoxLayout()
        self.graph_lat = pg.PlotWidget(title="Latência do Destino (ms)")
        self.graph_lat.showGrid(x=True, y=True, alpha=0.3)
        self.plot_lat = self.graph_lat.plot(pen=pg.mkPen(color='#0078D4', width=2))
        
        self.graph_loss = pg.PlotWidget(title="Perda de Pacotes (%)")
        self.graph_loss.showGrid(x=True, y=True, alpha=0.3)
        self.graph_loss.setYRange(0, 100)
        self.plot_loss = self.graph_loss.plot(pen=pg.mkPen(color='#FF4444', width=2))
        
        graphs_layout.addWidget(self.graph_lat)
        graphs_layout.addWidget(self.graph_loss)
        
        # Proporção 65% tabela, 35% gráficos
        content_layout.addWidget(self.table, stretch=65)
        content_layout.addLayout(graphs_layout, stretch=35)
        
        layout.addLayout(content_layout)

        setup_export_menu(self.btn_export, self.table, "MTR", self)  #[cite: 3]

    def start_mtr(self) -> None:
        host = self.input_host.text().strip()
        if not host: return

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
        self.worker.start()

    def stop_mtr(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()

    def add_hop_row(self, data: dict) -> None:
        row = data["hop"] - 1 # Hop 1 = Linha 0
        self.table.insertRow(row)
        
        # Rastrea qual é o último salto para plotar o gráfico
        if data["hop"] > self.max_hop:
            self.max_hop = data["hop"]
        
        self._set_row_data(row, data)

    def update_hop_row(self, data: dict) -> None:
        row = data["hop"] - 1
        if row < self.table.rowCount():
            self._set_row_data(row, data)
            
            # Se for o último salto descoberto, atualiza os gráficos laterais
            if data["hop"] == self.max_hop and data["ip"] != "Timeout":
                self._update_graphs(data)

    def _set_row_data(self, row: int, data: dict) -> None:
        color = Qt.GlobalColor.white
        if data["loss"] > 0: color = Qt.GlobalColor.yellow
        if data["loss"] == 100 or data["status"] == "Falha": color = Qt.GlobalColor.red
        
        items = [
            str(data["hop"]),
            data.get("display_name", data["ip"]),  # Mostra o Hostname [IP] se disponível
            f"{data['loss']}%",
            str(data["sent"]),
            str(data["recv"]),
            f"{data['best']} ms" if data["best"] else "-",
            f"{data['avg']} ms" if data["avg"] else "-",
            f"{data['worst']} ms" if data["worst"] else "-",
            f"{data['last']} ms" if data["last"] != "-" else "-",
            f"{data['jitter']} ms" if data["jitter"] else "-",
            data["status"]
        ]
        
        for col, val in enumerate(items):
            item = QTableWidgetItem(val)
            item.setForeground(color)
            if col != 1: item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, col, item)

    def _update_graphs(self, data: dict) -> None:
        if data["last"] != "-":
            self.target_latency_history.append(data["last"])
        self.target_loss_history.append(data["loss"])
        
        if len(self.target_latency_history) > 60: self.target_latency_history.pop(0)
        if len(self.target_loss_history) > 60: self.target_loss_history.pop(0)
            
        self.plot_lat.setData(self.target_latency_history)
        self.plot_loss.setData(self.target_loss_history)
        
        if self.target_latency_history:
            self.graph_lat.setYRange(0, max(100, max(self.target_latency_history) + 20))

    def on_mtr_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.input_host.setEnabled(True)