"""Consulta local dos avisos incluídos no pacote, sem conteúdo HTML ativo."""

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from constants import ASSETS_DIR, BASE_DIR
from utils.theme import label


def load_notices(path=None):
    if path is None:
        path = ASSETS_DIR / "avisos.json"
        if not path.exists():
            path = BASE_DIR / "build" / "avisos.json"
    path = Path(path)
    if not 0 < path.stat().st_size <= 4 * 1024 * 1024:
        raise ValueError("Arquivo de avisos inválido.")
    data = json.loads(path.read_bytes())
    if (
        not isinstance(data, dict)
        or "Qt · licenças" not in data
        or not all(isinstance(text, str) and text.strip() for text in data.values())
    ):
        raise ValueError("Inventário incompleto.")
    return data


class NoticesDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Licenças e avisos")
        self.resize(700, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)
        layout.addWidget(label("Componentes e ferramentas de compilação", "section"))
        try:
            self.notices = load_notices()
        except (OSError, ValueError, RecursionError):
            self.notices = {
                "Inventário indisponível": "Esta cópia não contém o inventário da compilação. Consulte a documentação do projeto."
            }
        self.selector = QComboBox()
        self.selector.addItems(list(self.notices))
        self.selector.setAccessibleName("Componente")
        layout.addWidget(self.selector)
        self.body = QPlainTextEdit()
        self.body.setObjectName("checkDetails")
        self.body.setAccessibleName("Avisos do componente selecionado")
        self.body.setReadOnly(True)
        self.body.setTabChangesFocus(True)
        layout.addWidget(self.body, 1)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar no texto")
        self.search.setAccessibleName("Buscar no texto")
        self.search.setClearButtonEnabled(True)
        self.search.setMaxLength(200)
        bar.addWidget(self.search, 1)
        self.find_button = QPushButton("Localizar")
        self.find_button.setAutoDefault(False)
        self.find_button.setEnabled(False)
        bar.addWidget(self.find_button)
        close = QPushButton("Fechar")
        close.setAutoDefault(False)
        bar.addWidget(close)
        layout.addLayout(bar)
        close.clicked.connect(self.accept)
        self.selector.currentTextChanged.connect(self.show_item)
        self.find_button.clicked.connect(self.find_next)
        self.search.returnPressed.connect(self.find_next)
        self.search.textChanged.connect(self.query_changed)
        self.show_item(self.selector.currentText())
        self.setWindowModality(Qt.WindowModal)

    def show_item(self, name):
        self.body.setPlainText(self.notices[name])
        self.search.clear()
        self.query_changed("")

    def query_changed(self, text):
        self.find_button.setText("Localizar")
        self.find_button.setEnabled(bool(text.strip()))

    def find_next(self):
        term = self.search.text()
        if term.strip() and not self.body.find(term):
            self.body.moveCursor(self.body.textCursor().MoveOperation.Start)
            if not self.body.find(term):
                self.find_button.setText("Sem resultado")
                self.find_button.setEnabled(False)
