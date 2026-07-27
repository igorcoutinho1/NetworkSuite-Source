# ui/port_scanner_window.py
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, 
                               QLabel, QLineEdit, QPushButton, QTableWidget, 
                               QTableWidgetItem, QHeaderView, QProgressBar, QMessageBox, QFrame)
from PySide6.QtCore import Qt
from workers.port_scanner_worker import PortScannerWorker
from utils.helpers import setup_export_menu

class PortScannerWindow(QWidget):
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
        self.input_host.setPlaceholderText("Vazio = IP da sua máquina")
        self.input_host.setFixedWidth(220)
        self.input_host.setStyleSheet("padding: 5px; border-radius: 4px;")
        
        self.input_port = QLineEdit()
        self.input_port.setPlaceholderText("Nº Porta (Ex: 80)")
        self.input_port.setFixedWidth(130)
        self.input_port.setStyleSheet("padding: 5px; border-radius: 4px;")
        
        self.btn_single = QPushButton("🔍 Testar Porta Única")
        self.btn_single.clicked.connect(self.scan_single)
        
        self.btn_mass = QPushButton("🚀 Listar Portas Liberadas")
        self.btn_mass.clicked.connect(self.scan_mass)

        self.btn_stop = QPushButton("⏹ Cancelar")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_scan)
        
        self.btn_export = QPushButton("💾 Exportar")
        self.btn_export.setEnabled(False)

        control_layout.addWidget(QLabel("IP / Host:"))
        control_layout.addWidget(self.input_host)
        control_layout.addWidget(QLabel("Porta:"))
        control_layout.addWidget(self.input_port)
        control_layout.addWidget(self.btn_single)
        control_layout.addWidget(self.btn_mass)
        control_layout.addWidget(self.btn_stop)
        control_layout.addWidget(self.btn_export)
        control_layout.addStretch()
        
        layout.addLayout(control_layout)

        # --- BARRA DE PROGRESSO ---
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)

        # --- PAINEL RESULTADO ÚNICO ---
        self.single_result_panel = QFrame()
        self.single_result_panel.setStyleSheet("background-color: #1E1E1E; border-radius: 8px; border: 1px solid #333;")
        single_layout = QVBoxLayout(self.single_result_panel)
        
        self.lbl_target_info = QLabel("Alvo: -")
        self.lbl_target_info.setStyleSheet("font-size: 11pt; color: #888;")
        self.lbl_target_info.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_single_status = QLabel("Aguardando teste...")
        self.lbl_single_status.setStyleSheet("font-size: 16pt; font-weight: bold; color: #FFF;")
        self.lbl_single_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.lbl_single_details = QLabel("-")
        self.lbl_single_details.setStyleSheet("font-size: 11pt; color: #AAA;")
        self.lbl_single_details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_single_details.setWordWrap(True)
        
        single_layout.addWidget(self.lbl_target_info)
        single_layout.addWidget(self.lbl_single_status)
        single_layout.addWidget(self.lbl_single_details)
        layout.addWidget(self.single_result_panel)
        self.single_result_panel.hide()

        # --- TABELA DE VARREDURA EM MASSA ---
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Porta", "Serviço", "Status"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setStyleSheet("QTableWidget { background-color: #1E1E1E; border: 1px solid #333; }")
        layout.addWidget(self.table)
        
        setup_export_menu(self.btn_export, self.table, "PortScan", self)

    def scan_single(self) -> None:
        port_txt = self.input_port.text().strip()
        if not port_txt.isdigit():
            QMessageBox.warning(self, "Aviso", "Por favor, digite um número de porta válido para o teste.")
            return

        self._prepare_ui(mass_mode=False)
        self.worker = PortScannerWorker(self.input_host.text(), target_port=int(port_txt), scan_all=False)
        self.worker.single_result.connect(self._handle_single_result)
        self._start_worker()

    def scan_mass(self) -> None:
        self._prepare_ui(mass_mode=True)
        self.worker = PortScannerWorker(self.input_host.text(), scan_all=True)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.scan_result.connect(self._handle_mass_result)
        self._start_worker()

    def _prepare_ui(self, mass_mode: bool) -> None:
        self.btn_single.setEnabled(False)
        self.btn_mass.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.input_host.setEnabled(False)
        self.input_port.setEnabled(False)
        self.table.setRowCount(0)
        self.progress_bar.setValue(0)
        
        if mass_mode:
            self.single_result_panel.hide()
            self.table.show()
            self.progress_bar.show()
        else:
            self.table.hide()
            self.progress_bar.hide()
            self.lbl_target_info.setText("Testando conexão...")
            self.lbl_single_status.setText("Analisando porta...")
            self.lbl_single_details.setText("Aguarde...")
            self.single_result_panel.show()

    def _start_worker(self) -> None:
        self.worker.error.connect(self._show_error)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()

    def stop_scan(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()

    def _handle_single_result(self, data: dict) -> None:
        status = data["status"]
        if status == "Liberada":
            color = "#00C851"
        elif status == "Fechada":
            color = "#FFBB33"
        else:
            color = "#FF4444"

        self.lbl_target_info.setText(f"Alvo IP Analisado: {data.get('resolved_ip', '-')}")
        self.lbl_single_status.setText(f"Porta {data['port']} ({data['service']}) - {status}")
        self.lbl_single_status.setStyleSheet(f"font-size: 18pt; font-weight: bold; color: {color};")
        self.lbl_single_details.setText(data["details"])

    def _handle_mass_result(self, open_ports: list) -> None:
        for data in open_ports:
            row = self.table.rowCount()
            self.table.insertRow(row)
            
            item_port = QTableWidgetItem(str(data["port"]))
            item_service = QTableWidgetItem(data["service"])
            item_status = QTableWidgetItem(data["status"])
            
            for item in [item_port, item_service, item_status]:
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setForeground(Qt.GlobalColor.green)
                
            self.table.setItem(row, 0, item_port)
            self.table.setItem(row, 1, item_service)
            self.table.setItem(row, 2, item_status)

        if not open_ports:
            QMessageBox.information(self, "Resultado", "Nenhuma porta liberada foi encontrada no intervalo varrido.")

    def _show_error(self, msg: str) -> None:
        QMessageBox.critical(self, "Erro", msg)

    def _on_finished(self) -> None:
        self.btn_single.setEnabled(True)
        self.btn_mass.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.input_host.setEnabled(True)
        self.input_port.setEnabled(True)
        self.progress_bar.hide()