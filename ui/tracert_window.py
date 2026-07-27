# ui/tracert_window.py
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, 
                               QLabel, QLineEdit, QPushButton, 
                               QTableWidget, QTableWidgetItem, QHeaderView)
from PySide6.QtCore import Qt
from workers.tracert_worker import TracertWorker
from utils.helpers import setup_export_menu

class TracertWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.worker = None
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
        self.btn_start.clicked.connect(self.start_tracert)
        
        self.btn_stop = QPushButton("⏹ Stop")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_tracert)
        
        self.btn_export = QPushButton("💾 Exportar")
        self.btn_export.setEnabled(False)

        control_layout.addWidget(QLabel("Host/IP:"))
        control_layout.addWidget(self.input_host)
        control_layout.addWidget(self.btn_start)
        control_layout.addWidget(self.btn_stop)
        control_layout.addWidget(self.btn_export)
        control_layout.addStretch()
        
        layout.addLayout(control_layout)

        # --- TABELA DE SALTOS ---
        self.table = QTableWidget(0, 9)
        headers = ["Hop", "Hostname", "IP", "Tempo 1", "Tempo 2", "Tempo 3", "Médio", "Perda", "Status"]
        self.table.setHorizontalHeaderLabels(headers)
        
        # Ajuste responsivo das colunas
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch) # Hostname ocupa mais espaço
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch) # IP ocupa mais espaço
        
        self.table.setStyleSheet("""
            QTableWidget { 
                background-color: #1E1E1E; 
                border: 1px solid #333;
                gridline-color: #333333;
            }
            QHeaderView::section {
                background-color: #2D2D2D;
                padding: 4px;
                border: 1px solid #333;
                font-weight: bold;
            }
        """)
        
        layout.addWidget(self.table)

        setup_export_menu(self.btn_export, self.table, "MTR", self)

    def start_tracert(self) -> None:
        host = self.input_host.text().strip()
        if not host:
            return

        self.table.setRowCount(0)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.input_host.setEnabled(False)

        self.worker = TracertWorker(host)
        self.worker.new_hop.connect(self.add_hop_row)
        self.worker.finished.connect(self.on_tracert_finished)
        self.worker.error.connect(self.on_tracert_finished)
        self.worker.start()

    def stop_tracert(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()

    def add_hop_row(self, data: dict) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        
        # Definição de cores baseado no status da rota
        color = Qt.GlobalColor.white
        if data["status"] == "Drop" or data["status"] == "Timeout":
            color = Qt.GlobalColor.red
        elif data["status"] == "Instável" or int(data["avg"].replace(" ms", "")) > 100:
            color = Qt.GlobalColor.yellow
            
        items = [
            QTableWidgetItem(data["hop"]),
            QTableWidgetItem(data["hostname"]),
            QTableWidgetItem(data["ip"]),
            QTableWidgetItem(data["t1"]),
            QTableWidgetItem(data["t2"]),
            QTableWidgetItem(data["t3"]),
            QTableWidgetItem(data["avg"]),
            QTableWidgetItem(data["loss"]),
            QTableWidgetItem(data["status"])
        ]
        
        for col, item in enumerate(items):
            item.setForeground(color)
            if col not in [1, 2]: # Centraliza tudo, exceto Host e IP
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, col, item)
            
        self.table.scrollToBottom()

    def on_tracert_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.input_host.setEnabled(True)