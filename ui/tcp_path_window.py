# ui/tcp_path_window.py
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, 
                               QLabel, QLineEdit, QPushButton, 
                               QTableWidget, QTableWidgetItem, QHeaderView, QMessageBox)
from PySide6.QtCore import Qt
from workers.tcp_path_worker import TCPPathWorker

class TCPPathWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(15)

        title = QLabel("🛣️ Analisador de Rota TCP (Telnet Trace)")
        title.setStyleSheet("font-size: 18pt; font-weight: bold; color: #FFFFFF;")
        layout.addWidget(title)
        
        desc = QLabel("Descubra exatamente em qual salto (roteador/firewall) uma porta específica está sendo bloqueada no caminho.")
        desc.setStyleSheet("color: #AAAAAA; font-size: 10pt;")
        layout.addWidget(desc)

        form_layout = QHBoxLayout()
        self.input_ip = QLineEdit()
        self.input_ip.setPlaceholderText("IP ou Domínio (Ex: google.com)")
        self.input_ip.setFixedHeight(40)
        form_layout.addWidget(self.input_ip, stretch=2)

        self.input_port = QLineEdit()
        self.input_port.setPlaceholderText("Porta (Ex: 443)")
        self.input_port.setFixedHeight(40)
        form_layout.addWidget(self.input_port, stretch=1)
        layout.addLayout(form_layout)

        btn_layout = QHBoxLayout()
        self.btn_start = QPushButton("▶ Iniciar Rastreamento TCP")
        self.btn_start.setFixedHeight(45)
        self.btn_start.clicked.connect(self.start_trace)
        
        self.btn_stop = QPushButton("⏹ Parar")
        self.btn_stop.setFixedHeight(45)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_trace)
        
        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        layout.addLayout(btn_layout)

        self.lbl_status = QLabel("Pronto para mapear o caminho.")
        self.lbl_status.setStyleSheet("color: #E0E0E0;")
        layout.addWidget(self.lbl_status)

        self.table = QTableWidget(0, 3)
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
            self.lbl_status.setStyleSheet("color: #FF4444; font-weight: bold;")
            return
            
        # --- REABILITADO: AUTO-PORTA NO TELNET ---
        if not target_port_str:
            target_port_str = "443"  # Assume HTTPS como teste de rota padrão
            self.input_port.setText(target_port_str)
        # -----------------------------------------
            
        try:
            target_port = int(target_port_str)
        except ValueError:
            self.lbl_status.setText("Erro: A porta deve ser um número inteiro.")
            self.lbl_status.setStyleSheet("color: #FF4444; font-weight: bold;")
            return

        self.table.setRowCount(0)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.lbl_status.setText(f"Rastreando rota TCP para {target_ip} na porta {target_port}...")
        self.lbl_status.setStyleSheet("color: #FFBB33;")

        self.worker = TCPPathWorker(target_ip, target_port)
        self.worker.progress.connect(self.add_hop_result)
        self.worker.error.connect(self.show_error)
        self.worker.finished.connect(self.on_trace_finished)
        self.worker.start()

    def stop_trace(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.lbl_status.setText("Rastreamento cancelado pelo usuário.")
            self.lbl_status.setStyleSheet("color: #FFBB33;")

    def add_hop_result(self, ttl: int, ip: str, status: str) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        
        self.table.setItem(row, 0, QTableWidgetItem(f"Salto {ttl}"))
        self.table.setItem(row, 1, QTableWidgetItem(ip))
        
        item_status = QTableWidgetItem(status)
        if "Aberta" in status:
            item_status.setForeground(Qt.GlobalColor.green)
        elif "Fechada" in status or "Erro" in status or "Bloqueio" in status:
            item_status.setForeground(Qt.GlobalColor.red)
        else:
            item_status.setForeground(Qt.GlobalColor.yellow)
            
        self.table.setItem(row, 2, item_status)
        self.table.scrollToBottom()

    def show_error(self, message: str) -> None:
        QMessageBox.critical(self, "Erro de Execução", message)
        self.lbl_status.setText("Erro de permissão ou conexão.")
        self.lbl_status.setStyleSheet("color: #FF4444;")

    def on_trace_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        if "Rastreando" in self.lbl_status.text():
            self.lbl_status.setText("Rastreamento concluído.")
            self.lbl_status.setStyleSheet("color: #00C851; font-weight: bold;")