from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMenu,
    QPushButton,
    QTableView,
    QVBoxLayout,
)

from config import ConfigManager
from reports.devices import SUMMARY, aggregate, incident, summary
from ui.dashboard import panel
from utils.theme import label, prepare_table, tone
from workers.device_history import Device


class Registration(QDialog):
    def __init__(self, devices, parent):
        super().__init__(parent)
        self.devices = devices
        self.setWindowTitle("Cadastrar equipamento")
        self.resize(460, 280)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(10)
        self.alias = QLineEdit()
        self.alias.setMaxLength(48)
        self.alias.setPlaceholderText("Ex. Switch da recepção")
        self.host = QLineEdit()
        self.host.setPlaceholderText("Ex. 192.0.2.10 ou switch.exemplo.local")
        for name, field in [
            ("Nome do equipamento", self.alias),
            ("Endereço IPv4 ou nome DNS", self.host),
        ]:
            field.setAccessibleName(name)
            layout.addWidget(label(name))
            layout.addWidget(field)
        self.note = label(
            "Cadastre somente equipamentos que você tem autorização para monitorar. Os nomes e endereços ficam neste computador."
        )
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        actions = QHBoxLayout()
        actions.addStretch()
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        add = QPushButton("Cadastrar")
        add.setProperty("primary", True)
        add.setDefault(True)
        add.clicked.connect(self.accept)
        actions.addWidget(add)
        layout.addLayout(actions)

    def accept(self):
        try:
            device = Device.create(self.alias.text(), self.host.text())
            if any(d.host == device.host for d in self.devices):
                raise ValueError("Este endereço já está cadastrado.")
        except ValueError as exc:
            self.note.setText(str(exc))
            tone(self.note, "warning")
            return
        super().accept()


class Incidents(QAbstractTableModel):
    columns = ("Equipamento", "Início", "Última amostra", "Duração", "Desfecho")

    def __init__(self, parent):
        super().__init__(parent)
        self.events = []

    def load(self, records):
        self.beginResetModel()
        self.events = sorted(
            ((r.device, e) for r in records for e in r.events),
            key=lambda pair: pair[1].start,
            reverse=True,
        )
        self.endResetModel()

    def rowCount(self, parent):
        return 0 if parent.isValid() else len(self.events)

    def columnCount(self, parent):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.columns[section]
        return None

    def data(self, index, role):
        if not index.isValid():
            return None
        device, event = self.events[index.row()]
        if role == Qt.ToolTipRole:
            return f"{device.name}  ·  {device.host}"
        if role == Qt.DisplayRole:
            return (device.name, *incident(event, utc=False))[index.column()]
        if role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        return None


class DeviceHistory(QDialog):
    """O relatório e a tabela usam o mesmo retrato, mesmo com o monitor ligado."""

    def __init__(self, records, parent):
        super().__init__(parent)
        self.records = records
        self.setWindowTitle("Histórico e relatórios")
        self.resize(960, 530)
        self.setMinimumSize(720, 400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)
        header = QHBoxLayout()
        header.addWidget(label("Histórico de equipamentos", "section"))
        header.addStretch()
        self.select = QComboBox()
        self.select.setFixedWidth(320)
        self.select.setAccessibleName("Filtrar por equipamento")
        self.select.addItem("Todos os equipamentos")
        for r in records:
            self.select.addItem(f"{r.device.name}  ·  {r.device.host}")
        header.addWidget(self.select)
        layout.addLayout(header)
        box, body = panel()
        line = QHBoxLayout()
        self.values = []
        for title in SUMMARY[:4]:
            stack = QVBoxLayout()
            stack.addWidget(label(title))
            value = label("", "reading")
            stack.addWidget(value)
            self.values.append(value)
            line.addLayout(stack, 1)
        body.addLayout(line)
        layout.addWidget(box)
        self.note = label("")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.table = QTableView()
        self.table.setObjectName("incidents")
        self.model = Incidents(self)
        self.table.setModel(self.model)
        prepare_table(self.table)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for i, width in [(1, 186), (2, 186), (3, 104), (4, 175)]:
            self.table.horizontalHeader().setSectionResizeMode(i, QHeaderView.Fixed)
            self.table.setColumnWidth(i, width)
        layout.addWidget(self.table, 1)
        self.empty = label("Nenhuma interrupção confirmada neste histórico.", "section")
        self.empty.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.empty, 1)
        row = QHBoxLayout()
        self.status = label(
            "Os arquivos incluem os nomes e endereços dos equipamentos selecionados. Horários em UTC."
        )
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.export = QPushButton("Exportar   ")
        self.export.setProperty("primary", True)
        menu = QMenu(self.export)
        for kind in ("pdf", "csv", "txt"):
            menu.addAction(kind.upper()).triggered.connect(
                lambda checked=False, ext=kind: self.choose(ext)
            )
        self.export.setMenu(menu)
        row.addWidget(self.export)
        close = QPushButton("Fechar")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        layout.addLayout(row)
        self.select.currentIndexChanged.connect(self.filter)
        self.filter(0)

    def filter(self, index):
        self.subset = self.records[index - 1 : index] if index else self.records
        stats = aggregate(self.subset)
        values = summary(stats)
        for widget, value in zip(self.values, values[:4], strict=True):
            widget.setText(value)
        self.note.setText(
            f"{values[4]} respostas ICMP    ·    Média de latência   {values[5]}    ·    Interrupções em horário local"
        )
        self.model.load(self.subset)
        self.empty.setVisible(not self.model.events)
        self.table.setVisible(bool(self.model.events))
        self.export.setEnabled(any(r.first is not None for r in self.subset))

    def choose(self, ext):
        folder = Path(ConfigManager().get("export_path"))
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.status.setText("Confira a pasta de relatórios e as permissões.")
            return
        dialog = QFileDialog(self, "Salvar relatório", str(folder))
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setNameFilter(f"{ext.upper()} (*.{ext})")
        dialog.setDefaultSuffix(ext)
        dialog.selectFile(datetime.now().strftime("Equipamentos-%Y%m%d-%H%M%S.") + ext)
        if dialog.exec():
            target = Path(dialog.selectedFiles()[0])
            if target.suffix.lower() != "." + ext:
                self.status.setText("Use a extensão escolhida no menu Exportar.")
            else:
                self.parentWidget().save_report(target, self.subset)
        dialog.deleteLater()
