# ui/port_scanner_window.py
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, 
                               QLabel, QLineEdit, QPushButton, QProgressBar, 
                               QTableWidget, QTableWidgetItem, QHeaderView, QGroupBox)
from PySide6.QtCore import Qt
from workers.port_scanner_worker import PortScannerWorker

class PortScannerWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(15)

        # Cabeçalho
        title = QLabel("Scanner Inteligente de Portas TCP")
        title.setStyleSheet("font-size: 18pt; font-weight: bold; color: #FFFFFF;")
        layout.addWidget(title)
        
        desc = QLabel("Verifique portas abertas e regras de firewall em servidores remotos ou na rede local.")
        desc.setStyleSheet("color: #AAAAAA; font-size: 10pt;")
        layout.addWidget(desc)

        # --- NOVO: PERFIS DE VARREDURA RÁPIDOS ---
        preset_group = QGroupBox("Perfis de Varredura (Preenchimento Automático)")
        preset_group.setStyleSheet("QGroupBox { color: #888888; font-weight: bold; border: 1px solid #333333; border-radius: 8px; margin-top: 10px; } QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; }")
        preset_layout = QHBoxLayout(preset_group)
        preset_layout.setContentsMargins(15, 20, 15, 15)
        
        self.btn_preset_db = QPushButton("🗄️ Bancos de Dados")
        self.btn_preset_db.clicked.connect(lambda: self.input_ports.setText("1433, 3306, 5432, 1521, 27017, 6379"))
        
        self.btn_preset_infra = QPushButton("🖥️ Infra & Remoto")
        self.btn_preset_infra.clicked.connect(lambda: self.input_ports.setText("21, 22, 23, 139, 445, 3389, 5900"))
        
        self.btn_preset_web = QPushButton("🌐 Web & Proxy")
        self.btn_preset_web.clicked.connect(lambda: self.input_ports.setText("80, 443, 8080"))
        
        for btn in [self.btn_preset_db, self.btn_preset_infra, self.btn_preset_web]:
            btn.setFixedHeight(35)
            preset_layout.addWidget(btn)
            
        layout.addWidget(preset_group)
        # -----------------------------------------

        # Formulário de Entradas
        form_layout = QHBoxLayout()
        
        self.input_ip = QLineEdit()
        self.input_ip.setPlaceholderText("IP Alvo (Deixe em branco para escanear a própria máquina)")
        self.input_ip.setFixedHeight(40)
        form_layout.addWidget(self.input_ip, stretch=2)

        self.input_ports = QLineEdit()
        self.input_ports.setPlaceholderText("Ex: 80, 443, 8080")
        self.input_ports.setFixedHeight(40)
        form_layout.addWidget(self.input_ports, stretch=1)

        layout.addLayout(form_layout)

        # Botões de Controle
        btn_layout = QHBoxLayout()
        self.btn_start = QPushButton("▶ Iniciar Varredura")
        self.btn_start.setFixedHeight(45)
        self.btn_start.clicked.connect(self.start_scan)
        
        self.btn_stop = QPushButton("⏹ Parar")
        self.btn_stop.setFixedHeight(45)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_scan)
        
        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        layout.addLayout(btn_layout)

        # Progresso e Status
        self.lbl_status = QLabel("Pronto.")
        self.lbl_status.setStyleSheet("color: #E0E0E0;")
        layout.addWidget(self.lbl_status)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(10)
        layout.addWidget(self.progress_bar)

        # Tabela de Resultados
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Porta", "Serviço", "Status"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)

    def start_scan(self) -> None:
        target_ip = self.input_ip.text().strip()
        ports_text = self.input_ports.text().strip()

        # --- NOVIDADE: AUTO-LOCALHOST ---
        if not target_ip:
            target_ip = "127.0.0.1"
            self.input_ip.setText(target_ip)
        # --------------------------------

        if not ports_text:
            self.lbl_status.setText("Erro: Insira ao menos uma porta ou escolha um perfil acima.")
            self.lbl_status.setStyleSheet("color: #FF4444; font-weight: bold;")
            return

        # Preparar UI para início
        self.table.setRowCount(0)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress_bar.setValue(0)
        self.lbl_status.setText(f"Iniciando varredura em {target_ip}...")
        self.lbl_status.setStyleSheet("color: #FFBB33;")

        # Iniciar Worker
        self.worker = PortScannerWorker(target_ip, ports_text)
        self.worker.progress.connect(self.update_progress)
        self.worker.result.connect(self.add_result_row)
        self.worker.finished.connect(self.on_scan_finished)
        self.worker.start()

    def stop_scan(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.lbl_status.setText("Varredura cancelada pelo usuário.")
            self.lbl_status.setStyleSheet("color: #FFBB33;")

    def update_progress(self, current: int, total: int) -> None:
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
            item_status.setForeground(Qt.GlobalColor.green)
        else:
            item_status.setForeground(Qt.GlobalColor.red)
            
        self.table.setItem(row, 2, item_status)

    def on_scan_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.progress_bar.setValue(100)
        
        # Só muda a mensagem se não tiver sido cancelado manualmente
        if "cancelada" not in self.lbl_status.text():
            self.lbl_status.setText("Varredura concluída com sucesso!")
            self.lbl_status.setStyleSheet("color: #00C851; font-weight: bold;")