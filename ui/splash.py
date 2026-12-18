from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from constants import APP_NAME, APP_VERSION, ASSETS_DIR
from utils.theme import label


class SplashScreen(QWidget):
    def __init__(self):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        frame = QFrame()
        frame.setObjectName("SplashFrame")
        root = QVBoxLayout(self)
        root.addWidget(frame)
        row = QHBoxLayout(frame)
        row.setContentsMargins(24, 24, 32, 24)
        row.setSpacing(20)
        logo = label("")
        logo.setPixmap(
            QPixmap(str(ASSETS_DIR / "icons/app_icon.png")).scaled(
                52, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        )
        row.addWidget(logo)
        texts = QVBoxLayout()
        texts.addWidget(label(APP_NAME, "section"))
        self.lbl_version = label(f"Versão {APP_VERSION}")
        texts.addWidget(self.lbl_version)
        row.addLayout(texts)
