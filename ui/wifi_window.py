# ui/wifi_window.py
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
                               QPushButton, QFrame, QGridLayout, QMessageBox)
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtCore import Qt, QRectF
from workers.wifi_worker import WifiWorker

class WifiSignalIcon(QWidget):
    """Componente visual que desenha o ícone do Wi-Fi dinamicamente."""
    def __init__(self) -> None:
        super().__init__()
        self.signal_pct = 0
        self.setFixedSize(120, 120)

    def set_signal(self, percentage: int) -> None:
        self.signal_pct = max(0, min(100, percentage))
        self.update() # Força o redesenho do componente

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Calcula a cor (Matiz HSL: 0 = Vermelho, 120 = Verde)
        hue = int((self.signal_pct / 100.0) * 120)
        color = QColor.fromHsv(hue, 200, 200) if self.signal_pct > 0 else QColor("#444444")
        
        pen = QPen(color)
        pen.setWidth(10)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)

        cx, cy = self.width() / 2, self.height() - 20
        
        # Ponto central (Sinal > 0%)
        if self.signal_pct > 0:
            painter.drawPoint(cx, cy)
            
        # Arco 1 (Sinal > 25%)
        if self.signal_pct >= 25:
            rect1 = QRectF(cx - 20, cy - 20, 40, 40)
            painter.drawArc(rect1, 45 * 16, 90 * 16)
            
        # Arco 2 (Sinal > 50%)
        if self.signal_pct >= 50:
            rect2 = QRectF(cx - 45, cy - 45, 90, 90)
            painter.drawArc(rect2, 45 * 16, 90 * 16)
            
        # Arco 3 (Sinal > 75%)
        if self.signal_pct >= 75:
            rect3 = QRectF(cx - 70, cy - 70, 140, 140)
            painter.drawArc(rect3, 45 * 16, 90 * 16)

class WifiWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.worker = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)

        # Cabeçalho
        header_layout = QHBoxLayout()
        self.btn_refresh = QPushButton("🔄 Atualizar Diagnóstico")
        self.btn_refresh.setFixedWidth(200)
        self.btn_refresh.clicked.connect(self.run_diagnostic)
        
        header_layout.addWidget(QLabel("<h2>Diagnóstico de Rede Sem Fio</h2>"))
        header_layout.addStretch()
        header_layout.addWidget(self.btn_refresh)
        layout.addLayout(header_layout)

        # Área Principal (Ícone + Dados)
        content_layout = QHBoxLayout()
        
        # Painel Esquerdo (Ícone)
        icon_panel = QFrame()
        icon_panel.setStyleSheet("background-color: #1E1E1E; border-radius: 10px;")
        icon_layout = QVBoxLayout(icon_panel)
        self.wifi_icon = WifiSignalIcon()
        self.lbl_signal_text = QLabel("Aguardando...")
        self.lbl_signal_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_signal_text.setStyleSheet("font-size: 16pt; font-weight: bold;")
        
        icon_layout.addStretch()
        icon_layout.addWidget(self.wifi_icon, alignment=Qt.AlignmentFlag.AlignCenter)
        icon_layout.addWidget(self.lbl_signal_text)
        icon_layout.addStretch()
        content_layout.addWidget(icon_panel, stretch=1)

        # Painel Direito (Dados)
        data_panel = QFrame()
        data_panel.setStyleSheet("background-color: #1E1E1E; border-radius: 10px;")
        self.grid_layout = QGridLayout(data_panel)
        self.grid_layout.setSpacing(15)
        content_layout.addWidget(data_panel, stretch=2)

        layout.addLayout(content_layout)
        layout.addStretch()

    def run_diagnostic(self) -> None:
        self.btn_refresh.setEnabled(False)
        self.lbl_signal_text.setText("Analisando...")
        
        # Limpa os dados antigos
        for i in reversed(range(self.grid_layout.count())): 
            self.grid_layout.itemAt(i).widget().setParent(None)

        self.worker = WifiWorker()
        self.worker.result_ready.connect(self.populate_data)
        self.worker.error.connect(self.show_error)
        self.worker.start()

    def populate_data(self, data: dict) -> None:
        self.btn_refresh.setEnabled(True)
        signal = data.pop("signal_percent", 0)
        
        # Atualiza o Visual
        self.wifi_icon.set_signal(signal)
        self.lbl_signal_text.setText(f"{signal}%")
        
        # Chaves permitidas a serem exibidas na tela (incluindo IP Local e Estado)
        target_keys = [
            "Nome", "Descrição", "Endereço físico", "Estado", "SSID", 
            "Banda", "Canal", "Tipo de rádio", "Autenticação", 
            "Taxa de recepção (Mbps)", "Taxa de transmissão (Mbps)", 
            "IP Local da Máquina"
        ]
        
        row, col = 0, 0
        for key, value in data.items():
            # Filtra para exibir apenas as chaves relevantes
            if any(k.lower() in key.lower() for k in target_keys) or "Rate" in key or "Authentication" in key:
                lbl_k = QLabel(f"{key}:")
                lbl_k.setStyleSheet("color: #888; font-weight: bold;")
                lbl_v = QLabel(value)
                lbl_v.setStyleSheet("color: #FFF;")
                
                self.grid_layout.addWidget(lbl_k, row, col)
                self.grid_layout.addWidget(lbl_v, row, col + 1)
                
                row += 1
                if row > 7: # Quebra para a segunda coluna da grid
                    row = 0
                    col += 2

    def show_error(self, msg: str) -> None:
        self.btn_refresh.setEnabled(True)
        self.lbl_signal_text.setText("0%")
        self.wifi_icon.set_signal(0)
        QMessageBox.warning(self, "Aviso de Hardware", msg)