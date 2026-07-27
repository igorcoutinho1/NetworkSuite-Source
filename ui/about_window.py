# ui/about_window.py
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QFrame, QHBoxLayout)
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from constants import APP_NAME, APP_VERSION
import os

class AboutWindow(QWidget):
    """Tela de informações sobre o aplicativo, versão e créditos."""
    def __init__(self) -> None:
        super().__init__()
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        
        # Painel central centralizado
        panel = QFrame()
        panel.setStyleSheet("""
            QFrame { background-color: #1E1E1E; border-radius: 15px; border: 1px solid #333333; }
        """)
        panel.setFixedSize(500, 400)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setSpacing(15)
        
        # 1. Ícone / Logo do app
        lbl_logo = QLabel()
        icon_path = os.path.join(os.path.dirname(__file__), "..", "assets", "icons", "app_icon.png")
        if os.path.exists(icon_path):
            pixmap = QPixmap(icon_path).scaled(100, 100, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            lbl_logo.setPixmap(pixmap)
        else:
            lbl_logo.setText("🌐")
            lbl_logo.setStyleSheet("font-size: 60pt; border: none; background: transparent;")
        lbl_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_logo.setStyleSheet("border: none; background: transparent;")
        
        # 2. Título e Versão
        lbl_title = QLabel(APP_NAME)
        lbl_title.setStyleSheet("font-size: 24pt; font-weight: bold; color: #FFFFFF; border: none; background: transparent;")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        lbl_version = QLabel(f"Versão {APP_VERSION}")
        lbl_version.setStyleSheet("font-size: 12pt; color: #0078D4; font-weight: bold; border: none; background: transparent;")
        lbl_version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # 3. Descrição
        lbl_desc = QLabel(
            "O Network Diagnostic Suite é uma ferramenta\n"
            "projetada para análise avançada de redes, roteamento,\n"
            "testes de velocidade, escaneamento de portas e diagnósticos Wi-Fi."
        )
        lbl_desc.setStyleSheet("font-size: 11pt; color: #CCCCCC; border: none; background: transparent;")
        lbl_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # 4. Créditos / Direitos
        lbl_credits = QLabel("©  Igor Coutinho. Todos os direitos reservados.")
        lbl_credits.setStyleSheet("font-size: 10pt; color: #666666; border: none; background: transparent;")
        lbl_credits.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Montagem do painel
        panel_layout.addStretch()
        panel_layout.addWidget(lbl_logo)
        panel_layout.addWidget(lbl_title)
        panel_layout.addWidget(lbl_version)
        panel_layout.addSpacing(20)
        panel_layout.addWidget(lbl_desc)
        panel_layout.addStretch()
        panel_layout.addWidget(lbl_credits)
        
        # Centralizando o painel na tela inteira
        main_h_layout = QHBoxLayout()
        main_h_layout.addStretch()
        main_h_layout.addWidget(panel)
        main_h_layout.addStretch()
        
        layout.addStretch()
        layout.addLayout(main_h_layout)
        layout.addStretch()