"""Preferências de alertas e histórico de incidentes do painel NOC."""

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from reports.stability import duration
from utils.theme import AMBER, MINT, RED, SUB, label, prepare_table, tone

CATEGORIES = {"icmp": "Perda ICMP", "slow": "Latência alta", "service": "Serviço"}
STATUS = {"open": "Em aberto", "recovered": "Recuperado", "interrupted": "Sem confirmação"}


class AlertDialog(QDialog):
    def __init__(self, panel):
        super().__init__(panel)
        self.setWindowTitle("Alertas do painel NOC")
        self.setMinimumWidth(480)
        self.panel = panel
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)
        root.addWidget(label("Confirmação de incidentes", "section"))
        running = panel.monitor.running
        hint = label(
            "Pare o monitor para alterar os limites."
            if running
            else "Estes limites valem para todos os equipamentos na próxima coleta."
        )
        hint.setWordWrap(True)
        root.addWidget(hint)
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(8)
        self.fields = {}
        for index, (key, title, unit) in enumerate(
            (
                ("noc_losses", "Perdas ICMP consecutivas", ""),
                ("noc_latency_ms", "Latência ICMP acima de", " ms"),
                ("noc_slow_samples", "Respostas lentas consecutivas", ""),
                ("noc_failures", "Falhas consecutivas no serviço", ""),
            )
        ):
            spin = QSpinBox()
            spin.setAccessibleName(title)
            spin.setMinimumWidth(112)
            spin.setRange(*((5, 5000) if unit else (2, 10)))
            spin.setSuffix(unit)
            spin.setValue(panel.config.get(key))
            spin.setEnabled(not running)
            self.fields[key] = spin
            grid.addWidget(label(title), index, 0)
            grid.addWidget(spin, index, 1)
        grid.setColumnStretch(0, 1)
        root.addLayout(grid)
        root.addWidget(label("Notificações", "section"))
        original = panel.monitor.notifications
        self.notify = QCheckBox("Mostrar alertas do sistema nesta sessão")
        self.notify.setEnabled(original.isEnabled())
        self.notify.setChecked(original.isChecked())
        root.addWidget(self.notify)
        detail = label(
            "Os avisos usam o nome cadastrado e aparecem na confirmação e na recuperação."
            if original.isEnabled()
            else "Bandeja indisponível. Acompanhe os incidentes no painel."
        )
        detail.setWordWrap(True)
        root.addWidget(detail)
        self.error = label("")
        self.error.setWordWrap(True)
        tone(self.error, "error")
        self.error.hide()
        root.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Salvar")
        buttons.button(QDialogButtonBox.Save).setProperty("primary", True)
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.commit)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def commit(self):
        monitor = self.panel.monitor
        if not monitor.running:
            try:
                self.panel.config.update(**{key: spin.value() for key, spin in self.fields.items()})
            except OSError:
                self.error.setText("Não foi possível salvar os limites. Confira a pasta do perfil.")
                self.error.show()
                return
            monitor.apply_rules()
        monitor.notifications.setChecked(self.notify.isChecked() and self.notify.isEnabled())
        self.accept()


def when(stamp):
    return datetime.fromtimestamp(stamp).strftime("%d/%m %H:%M:%S")


def reference(item):
    return item.key[:10].upper() + (f"-{item.key.split('-')[-1]}" if item.kind == "icmp" else "")


class IncidentDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Incidentes do painel NOC")
        self.resize(880, 470)
        body = QVBoxLayout(self)
        body.setContentsMargins(20, 16, 20, 16)
        body.setSpacing(10)
        self.data = None
        self.visible_events = []
        header = QHBoxLayout()
        self.title = label("Incidentes", "section")
        header.addWidget(self.title, 1)
        self.kind = QComboBox()
        self.state = QComboBox()
        for widget, title, items in (
            (self.kind, "Todos os tipos", CATEGORIES),
            (self.state, "Todos os estados", STATUS),
        ):
            widget.setAccessibleName(title)
            widget.addItem(title, None)
            for key, value in items.items():
                widget.addItem(value, key)
            widget.currentIndexChanged.connect(self.render)
            header.addWidget(widget)
        body.addLayout(header)
        self.caption = label("")
        self.caption.setWordWrap(True)
        body.addWidget(self.caption)
        self.table = QTableWidget(0, 6)
        self.table.setAccessibleName("Incidentes no período")
        self.table.setHorizontalHeaderLabels(
            ["Equipamento", "Tipo", "Início", "Última amostra", "Duração", "Estado"]
        )
        prepare_table(self.table)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        for i, width in enumerate((113, 132, 132, 91, 148), 1):
            head.setSectionResizeMode(i, QHeaderView.Fixed)
            self.table.setColumnWidth(i, width)
        self.table.itemSelectionChanged.connect(self.details)
        body.addWidget(self.table, 1)
        self.description = label("")
        self.description.setWordWrap(True)
        self.description.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body.addWidget(self.description)
        row = QHBoxLayout()
        self.copy = QPushButton("Copiar incidente")
        self.copy.setToolTip("Inclui o nome de cadastro, sem o campo de endereço do equipamento.")
        self.copy.clicked.connect(self.copy_event)
        row.addWidget(self.copy)
        row.addStretch()
        close = QPushButton("Fechar")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        body.addLayout(row)

    def current(self):
        row = self.table.currentRow()
        return self.visible_events[row] if 0 <= row < len(self.visible_events) else None

    def update_data(self, snapshot):
        self.data = snapshot
        self.render()

    def render(self):
        if not self.data:
            return
        old = self.current()
        selected = next(
            (r.device.name for r in self.data.lines if r.device.key == self.data.selected),
            "Todos os equipamentos",
        )
        self.visible_events = [
            e
            for e in self.data.events
            if self.kind.currentData() in (None, e.kind) and self.state.currentData() in (None, e.state)
        ]
        self.title.setText(f"Incidentes   ·   {len(self.visible_events)}")
        cap = f"{selected}    /    {when(self.data.start)} a {when(self.data.now)}"
        if self.data.event_count > len(self.data.events):
            cap += f"    ·    Filtros nos {len(self.data.events)} de {self.data.event_count} registros exibidos, com prioridade aos abertos."
        self.caption.setText(cap)
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.visible_events))
        row = 0
        for i, e in enumerate(self.visible_events):
            if old and old.key == e.key:
                row = i
            values = (
                e.name,
                CATEGORIES[e.kind],
                when(e.start),
                when(e.last),
                duration(e.seconds),
                STATUS[e.state],
            )
            for j, text in enumerate(values):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                if j:
                    cell.setTextAlignment(Qt.AlignCenter)
                if j == 5:
                    color = (
                        MINT
                        if e.state == "recovered"
                        else SUB
                        if e.state == "interrupted"
                        else AMBER
                        if e.kind == "slow"
                        else RED
                    )
                    cell.setForeground(QColor(color))
                self.table.setItem(i, j, cell)
        if self.visible_events:
            self.table.setCurrentCell(row, 0)
        self.table.blockSignals(False)
        self.details()

    def details(self):
        e = self.current()
        self.copy.setEnabled(e is not None)
        self.copy.setText("Copiar incidente")
        if not e:
            self.description.setText("Nenhum incidente para os filtros selecionados.")
            return
        detail = f"ID {reference(e)}    ·    {e.reason}"
        if e.state == "interrupted":
            detail += "    ·    Faltaram amostras para confirmar a recuperação."
        self.description.setText(detail)

    def copy_event(self):
        e = self.current()
        if e:
            QApplication.clipboard().setText(
                f"Incidente {reference(e)} · {e.name} · {STATUS[e.state]}\n{e.reason}\n"
                f"Início {datetime.fromtimestamp(e.start):%d/%m/%Y %H:%M:%S} · "
                f"Última amostra {datetime.fromtimestamp(e.last):%d/%m/%Y %H:%M:%S} · Duração {duration(e.seconds)}"
            )
            self.copy.setText("Copiado")
