from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from utils.theme import BLUE, label
from workers.wifi_worker import WifiWorker


class WifiSignalIcon(QWidget):
    """Componente visual que desenha o ícone do Wi-Fi dinamicamente."""

    def __init__(self) -> None:
        super().__init__()
        self.signal_pct = 0
        self.setFixedSize(120, 120)

    def set_signal(self, percentage: int) -> None:
        self.signal_pct = max(0, min(100, percentage))
        self.update()  # Força o redesenho do componente

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        color = QColor(BLUE)

        pen = QPen(color)
        pen.setWidth(10)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)

        cx, cy = self.width() / 2, self.height() - 20

        if self.signal_pct > 0:
            painter.drawPoint(int(cx), int(cy))

        if self.signal_pct >= 25:
            rect1 = QRectF(cx - 20, cy - 20, 40, 40)
            painter.drawArc(rect1, 45 * 16, 90 * 16)

        if self.signal_pct >= 50:
            rect2 = QRectF(cx - 45, cy - 45, 90, 90)
            painter.drawArc(rect2, 45 * 16, 90 * 16)

        if self.signal_pct >= 75:
            rect3 = QRectF(cx - 70, cy - 70, 140, 140)
            painter.drawArc(rect3, 45 * 16, 90 * 16)
        painter.end()


class WifiWindow(QWidget):
    recorded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.fields = []
        self._setup_ui()
        # A janela mantém uma única tarefa, com as conexões de sinais estáveis.
        self.worker = WifiWorker(self)
        self.worker.result_ready.connect(self.populate_data)
        self.worker.error.connect(self.show_error)
        self.worker.finished.connect(self._ready)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Wi-Fi", "title"))

        header_layout = QHBoxLayout()
        self.btn_refresh = QPushButton("Atualizar")
        self.btn_refresh.clicked.connect(self.run_diagnostic)

        header_layout.addWidget(label("Informações da rede sem fio"))
        header_layout.addStretch()
        header_layout.addWidget(self.btn_refresh)
        layout.addLayout(header_layout)

        content_layout = QHBoxLayout()

        icon_panel = QFrame()
        icon_panel.setObjectName("panel")
        icon_layout = QVBoxLayout(icon_panel)
        self.wifi_icon = WifiSignalIcon()
        self.lbl_signal_text = QLabel("Aguardando...")
        self.lbl_signal_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_signal_text.setObjectName("reading")

        icon_layout.addStretch()
        icon_layout.addWidget(self.wifi_icon, alignment=Qt.AlignmentFlag.AlignCenter)
        icon_layout.addWidget(self.lbl_signal_text)
        icon_layout.addStretch()
        content_layout.addWidget(icon_panel, stretch=1)

        data_panel = QFrame()
        data_panel.setObjectName("panel")
        self.grid_layout = QGridLayout(data_panel)
        self.grid_layout.setSpacing(15)
        content_layout.addWidget(data_panel, stretch=2)

        layout.addLayout(content_layout)
        layout.addStretch()

    def run_diagnostic(self) -> None:
        if self.worker.isRunning():
            return
        self.btn_refresh.setEnabled(False)
        self.lbl_signal_text.setText("Analisando…")
        self.wifi_icon.set_signal(0)
        for pair in self.fields:
            for field in pair:
                field.clear()
                field.hide()
        self.worker.start()

    def _ready(self):
        self.recorded.emit()
        self.btn_refresh.setEnabled(True)

    def populate_data(self, data: dict) -> None:
        signal = data.get("signal_percent", 0)

        self.wifi_icon.set_signal(signal)
        self.lbl_signal_text.setText(f"{signal}%")

        target_keys = [
            "Nome",
            "Descrição",
            "Endereço físico",
            "Estado",
            "SSID",
            "Banda",
            "Canal",
            "Tipo de rádio",
            "Autenticação",
            "Taxa de recepção (Mbps)",
            "Taxa de transmissão (Mbps)",
            "IP Local da Máquina",
        ]

        aliases = {
            "name": "Nome",
            "description": "Descrição",
            "physical address": "Endereço físico",
            "state": "Estado",
            "channel": "Canal",
            "band": "Banda",
            "radio type": "Tipo de rádio",
            "authentication": "Autenticação",
            "receive rate (mbps)": "Taxa de recepção (Mbps)",
            "transmit rate (mbps)": "Taxa de transmissão (Mbps)",
        }
        index = 0
        for key, value in data.items():
            key = aliases.get(key.casefold(), key)
            if (
                any(k.lower() in key.lower() for k in target_keys)
                or "Rate" in key
                or "Authentication" in key
            ):
                if index == len(self.fields):
                    column, row = divmod(index, 8)
                    name = label("")
                    reading = label("", "value")
                    reading.setWordWrap(True)
                    self.grid_layout.addWidget(name, row, 2 * column)
                    self.grid_layout.addWidget(reading, row, 2 * column + 1)
                    self.fields.append((name, reading))
                name, reading = self.fields[index]
                name.setText(str(key))
                reading.setText(str(value))
                name.show()
                reading.show()
                index += 1

    def show_error(self, msg: str) -> None:
        self.lbl_signal_text.setText("—")
        self.wifi_icon.set_signal(0)
        QMessageBox.warning(self, "Aviso de Hardware", msg)
