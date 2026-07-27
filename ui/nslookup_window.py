# ui/nslookup_window.py
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, 
                               QLabel, QLineEdit, QPushButton, 
                               QTableWidget, QTableWidgetItem, QHeaderView)
from PySide6.QtCore import Qt
from workers.nslookup_worker import NSLookupWorker
from utils.helpers import setup_export_menu

class NSLookupWindow(QWidget):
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
        
        self.input_target = QLineEdit()
        self.input_target.setPlaceholderText("Ex: google.com")
        self.input_target.setFixedWidth(200)
        self.input_target.setStyleSheet("padding: 5px; border-radius: 4px;")

        self.input_dns = QLineEdit()
        self.input_dns.setPlaceholderText("DNS (Opcional, Ex: 8.8.8.8)")
        self.input_dns.setFixedWidth(180)
        self.input_dns.setStyleSheet("padding: 5px; border-radius: 4px;")
        
        self.btn_start = QPushButton("▶ Consultar")
        self.btn_start.clicked.connect(self.start_nslookup)
        
        self.btn_stop = QPushButton("⏹ Stop")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_nslookup)
        
        self.btn_export = QPushButton("💾 Exportar")
        self.btn_export.setEnabled(False)

        control_layout.addWidget(QLabel("Alvo:"))
        control_layout.addWidget(self.input_target)
        control_layout.addWidget(QLabel("Servidor DNS:"))
        control_layout.addWidget(self.input_dns)
        control_layout.addWidget(self.btn_start)
        control_layout.addWidget(self.btn_stop)
        control_layout.addWidget(self.btn_export)
        control_layout.addStretch()
        
        layout.addLayout(control_layout)

        # --- LABEL DE STATUS/ERRO ---
        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("color: #FFBB33; font-weight: bold;")
        layout.addWidget(self.lbl_status)

        # --- TABELA DE REGISTROS ---
        self.table = QTableWidget(0, 7)
        headers = ["Tipo do Registro", "Alvo", "Destino / Valor (IP)", "TTL", "Tempo", "Servidor DNS", "Status"]
        self.table.setHorizontalHeaderLabels(headers)
        
        # Ajuste responsivo das colunas para os novos textos longos
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents) # Ajusta Tipo ao texto
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents) # Ajusta Alvo ao texto
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)          # Estica a coluna de Valor
        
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

        setup_export_menu(self.btn_export, self.table, "NSLookup", self)

    def start_nslookup(self) -> None:
        target = self.input_target.text().strip()
        if not target:
            return

        dns_server = self.input_dns.text().strip()

        # Limpa execuções anteriores
        self.table.setRowCount(0)
        self.lbl_status.setText("Consultando...")
        self.lbl_status.setStyleSheet("color: #0078D4;")
        
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.input_target.setEnabled(False)
        self.input_dns.setEnabled(False)

        # Inicia a Thread
        self.worker = NSLookupWorker(target, dns_server)
        self.worker.new_record.connect(self.add_record_row)
        self.worker.error.connect(self.show_error)
        self.worker.finished.connect(self.on_nslookup_finished)
        self.worker.start()

    def stop_nslookup(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.lbl_status.setText("Consulta interrompida pelo usuário.")
            self.lbl_status.setStyleSheet("color: #FFBB33;")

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
            QTableWidgetItem(data["status"])
        ]
        
        for col, item in enumerate(items):
            item.setForeground(Qt.GlobalColor.white)
            if col != 2: # Centraliza tudo exceto a coluna do Valor, que fica alinhada à esquerda
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, col, item)
            
        self.table.scrollToBottom()

    def show_error(self, message: str) -> None:
        self.lbl_status.setText(message)
        self.lbl_status.setStyleSheet("color: #FF4444;")

    def on_nslookup_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.input_target.setEnabled(True)
        self.input_dns.setEnabled(True)
        
        if self.lbl_status.text() == "Consultando...":
            if self.table.rowCount() > 0:
                self.lbl_status.setText(f"Consulta concluída. {self.table.rowCount()} registros encontrados.")
                self.lbl_status.setStyleSheet("color: #00C851;")
            else:
                self.lbl_status.setText("Nenhum registro encontrado para este domínio.")
                self.lbl_status.setStyleSheet("color: #FFBB33;")