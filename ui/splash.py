# ui/splash.py
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QProgressBar, QGraphicsDropShadowEffect, QFrame
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from constants import APP_NAME, APP_VERSION

class SplashScreen(QWidget):
    """
    Tela de carregamento inicial (Splash Screen).
    Exibe o progresso de inicialização do sistema em uma janela Frameless.
    """
    # Sinal emitido quando o carregamento atinge 100%
    finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._setup_window()
        self._setup_ui()
        self._setup_shadow()
        
        # Variáveis de controle de carregamento
        self.progress = 0
        self.loading_messages = [
            "Inicializando ambiente virtual...",
            "Carregando configurações de rede...",
            "Estabelecendo workers de diagnóstico...",
            "Construindo interface de usuário...",
            "Finalizando inicialização..."
        ]

        # Timer para atualizar a barra de progresso
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_progress)

    def _setup_window(self) -> None:
        """Configura as propriedades da janela."""
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(500, 300)

    def _setup_ui(self) -> None:
        """Configura os elementos da interface da Splash Screen."""
        # Layout principal e Frame (necessário para bordas e sombra funcionarem no QSS)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)

        self.frame = QFrame(self)
        self.frame.setObjectName("SplashFrame")
        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(30, 40, 30, 30)

        # Título e Versão
        self.lbl_title = QLabel(APP_NAME, self.frame)
        self.lbl_title.setObjectName("SplashTitle")
        self.lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_version = QLabel(f"Versão {APP_VERSION}", self.frame)
        self.lbl_version.setObjectName("SplashSubtitle")
        self.lbl_version.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Status e Progresso
        self.lbl_status = QLabel("Iniciando...", self.frame)
        self.lbl_status.setObjectName("SplashLoadingText")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.progress_bar = QProgressBar(self.frame)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(8)

        # Adicionando widgets ao frame com espaçamento adequado
        frame_layout.addWidget(self.lbl_title)
        frame_layout.addWidget(self.lbl_version)
        frame_layout.addStretch()
        frame_layout.addWidget(self.lbl_status)
        frame_layout.addWidget(self.progress_bar)

        layout.addWidget(self.frame)

    def _setup_shadow(self) -> None:
        """Adiciona um efeito de sombra suave para profundidade."""
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(20)
        shadow.setXOffset(0)
        shadow.setYOffset(5)
        shadow.setColor(QColor(0, 0, 0, 160))
        self.frame.setGraphicsEffect(shadow)

    def start_loading(self) -> None:
        """Inicia a animação de carregamento."""
        self.show()
        self.timer.start(35) # Define a velocidade do carregamento

    def _update_progress(self) -> None:
        """Atualiza a barra de progresso e as mensagens de status."""
        self.progress += 1
        self.progress_bar.setValue(self.progress)

        # Atualiza a mensagem baseado na porcentagem
        idx = min(self.progress // 20, len(self.loading_messages) - 1)
        self.lbl_status.setText(self.loading_messages[idx])

        if self.progress >= 100:
            self.timer.stop()
            self.finished.emit()
            self.close()