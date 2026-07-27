# ui/speedtest_window.py
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, 
                               QLabel, QPushButton, QProgressBar, QFrame, QGridLayout)
from PySide6.QtCore import Qt
from workers.speedtest_worker import SpeedtestWorker


class SpeedtestCard(QFrame):
    """Componente visual customizado para exibir os resultados (Download, Upload, Ping)."""
    def __init__(self, title: str, color_hex: str) -> None:
        super().__init__()
        self.setStyleSheet(f"""
            QFrame {{
                background-color: #1E1E1E;
                border-radius: 12px;
                border: 2px solid {color_hex};
            }}
        """)
        layout = QVBoxLayout(self)
        
        self.lbl_title = QLabel(title)
        self.lbl_title.setStyleSheet("color: #AAAAAA; font-size: 14pt; font-weight: bold; border: none;")
        self.lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.lbl_value = QLabel("-")
        self.lbl_value.setStyleSheet("color: #FFFFFF; font-size: 24pt; font-weight: bold; border: none;")
        self.lbl_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        layout.addWidget(self.lbl_title)
        layout.addWidget(self.lbl_value)
        self.setMinimumHeight(150)

    def set_value(self, value: str) -> None:
        self.lbl_value.setText(value)

class SpeedtestWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(20)

        # Cabeçalho
        title = QLabel("Teste de Velocidade de Internet")
        title.setStyleSheet("font-size: 20pt; font-weight: bold; color: #FFFFFF;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        # Informações do Provedor e Servidor
        self.lbl_info = QLabel("Provedor: -  |  Servidor: -  |  Local: -")
        self.lbl_info.setStyleSheet("font-size: 12pt; color: #888888;")
        self.lbl_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_info)

        # Cartões de Resultado
        cards_layout = QHBoxLayout()
        self.card_ping = SpeedtestCard("Ping", "#FFBB33")
        self.card_download = SpeedtestCard("Download", "#00C851")
        self.card_upload = SpeedtestCard("Upload", "#0078D4")
        
        cards_layout.addWidget(self.card_ping)
        cards_layout.addWidget(self.card_download)
        cards_layout.addWidget(self.card_upload)
        layout.addLayout(cards_layout)

        # Barra de Progresso e Status
        self.lbl_status = QLabel("Pronto para iniciar o teste.")
        self.lbl_status.setStyleSheet("font-size: 12pt; color: #E0E0E0;")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_status)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(15)
        self.progress_bar.setStyleSheet("""
            QProgressBar { background-color: #2D2D2D; border: none; border-radius: 7px; color: transparent; }
            QProgressBar::chunk { background-color: #0078D4; border-radius: 7px; }
        """)
        layout.addWidget(self.progress_bar)

        # --- BOTÕES DE CONTROLE ---
        btn_layout = QHBoxLayout()
        
        self.btn_start = QPushButton("▶ Iniciar Teste")
        self.btn_start.setFixedSize(180, 45)
        self.btn_start.clicked.connect(self.start_test)  # <-- Conexão restaurada
        
        self.btn_stop = QPushButton("⏹ Cancelar")  # <-- Corrigido de btn_cancel para btn_stop
        self.btn_stop.setFixedSize(140, 45)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_test)  # <-- Conexão restaurada
        
        # O SEGREDO DO ALINHAMENTO: Um stretch antes e um depois!
        btn_layout.addStretch() 
        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        btn_layout.addStretch()
        
        layout.addLayout(btn_layout)

        # --- MENSAGEM DE AVISO (NOVA) ---
        self.lbl_warning = QLabel("Aviso: Testes de velocidade via software de terceiros podem sofrer limitações da linguagem e apresentar diferenças em relação a testes via navegador (browser).")
        self.lbl_warning.setStyleSheet("color: #888888; font-size: 10pt; font-style: italic;")
        self.lbl_warning.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_warning.setWordWrap(True)
        
        layout.addWidget(self.lbl_warning)


    def start_test(self) -> None:
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress_bar.setValue(0)
        
        # Reseta os Cards
        self.card_ping.set_value("-")
        self.card_download.set_value("-")
        self.card_upload.set_value("-")
        self.lbl_info.setText("Buscando informações do servidor...")
        self.lbl_status.setStyleSheet("color: #E0E0E0;")

        self.worker = SpeedtestWorker()
        self.worker.progress_msg.connect(self.update_status_msg)
        self.worker.progress_val.connect(self.progress_bar.setValue)
        self.worker.result.connect(self.populate_results)
        self.worker.error.connect(self.show_error)
        self.worker.finished.connect(self.on_test_finished)
        self.worker.start()

    def stop_test(self) -> None:
        if self.worker and self.worker.isRunning():
            # Solicita interrupção educada e aguarda o Worker limpar a memória
            self.worker.requestInterruption() 
            self.worker.wait()
            
            self.lbl_status.setText("Teste cancelado pelo usuário.")
            self.lbl_status.setStyleSheet("color: #FFBB33; font-weight: bold;")
            self.btn_start.setEnabled(True)
            self.btn_stop.setEnabled(False)
            self.progress_bar.setValue(0)

    def update_status_msg(self, msg: str) -> None:
        self.lbl_status.setText(msg)

    def populate_results(self, data: dict) -> None:
        self.card_ping.set_value(data["ping"])
        self.card_download.set_value(data["download"])
        self.card_upload.set_value(data["upload"])
        
        info_text = f"Provedor: {data['isp']} ({data['ip']})  |  Servidor: {data['server']}  |  Local: {data['location']} ({data['distance']})"
        self.lbl_info.setText(info_text)
        
        self.lbl_status.setText("Teste concluído com sucesso!")
        self.lbl_status.setStyleSheet("color: #00C851; font-weight: bold;")

    def show_error(self, msg: str) -> None:
        self.lbl_status.setText(msg)
        self.lbl_status.setStyleSheet("color: #FF4444; font-weight: bold;")

    def on_test_finished(self) -> None:
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)