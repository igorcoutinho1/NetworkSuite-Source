"""Prévia estática, independente das atualizações do painel NOC."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QMenu,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from config import ConfigManager
from reports.noc import COLUMNS, TITLE, collect, export_report
from reports.stability import percent
from ui.dashboard import panel
from utils.theme import AMBER, MINT, SUB, label, prepare_table, tone


class ReportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.resize(
            min(1060, self.screen().availableGeometry().width() - 40),
            min(590, self.screen().availableGeometry().height() - 64),
        )
        self.task = parent.report_worker
        self.task.finished.connect(self.ready)
        self.report = None
        self.busy = False
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)
        root.addWidget(label(TITLE, "title"))
        self.period = label("")
        self.period.setWordWrap(True)
        root.addWidget(self.period)
        card, content = panel()
        metrics = QHBoxLayout()
        content.addLayout(metrics)
        content.setContentsMargins(14, 12, 14, 12)
        self.values = []
        for title in ("Disponibilidade", "Cobertura estimada", "Indisponível", "Incidentes", "MTTR"):
            col = QVBoxLayout()
            col.addWidget(label(title))
            value = label("—", "section")
            col.addWidget(value)
            self.values.append(value)
            metrics.addLayout(col, 1)
        root.addWidget(card)
        self.events = label("")
        self.events.setWordWrap(True)
        root.addWidget(self.events)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setAccessibleName("Disponibilidade por equipamento")
        self.table.setHorizontalHeaderLabels(COLUMNS)
        prepare_table(self.table)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setMinimumSectionSize(70)
        root.addWidget(self.table, 1)
        note = label(
            "O tempo soma as observações ICMP dos equipamentos. O MTTR considera apenas incidentes recuperados. Os arquivos usam UTC e incluem os nomes cadastrados. Revise-os antes de compartilhar."
        )
        note.setWordWrap(True)
        root.addWidget(note)
        bottom = QHBoxLayout()
        self.status = label("")
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        self.close_btn = QPushButton("Fechar")
        self.close_btn.clicked.connect(self.reject)
        bottom.addWidget(self.close_btn)
        self.export_btn = QPushButton("Exportar")
        self.export_btn.setProperty("primary", True)
        menu = QMenu(self)
        for ext, title in (("pdf", "Documento PDF"), ("csv", "Planilha CSV"), ("txt", "Texto TXT")):
            menu.addAction(title, lambda checked=False, fmt=ext: self.choose(fmt))
        self.export_btn.setMenu(menu)
        bottom.addWidget(self.export_btn)
        root.addLayout(bottom)
        self.export_btn.setEnabled(False)

    def load(self):
        host = self.parentWidget()
        args = (
            host.monitor.inventory,
            host.period.currentData(),
            host.focus.currentData(),
            host.goal.value(),
            host.monitor.active,
        )
        self.run(lambda: collect(*args), "Lendo as medições do período…")

    def run(self, operation, message):
        self.busy = True
        self.export_btn.setEnabled(False)
        self.close_btn.setEnabled(False)
        self.status.setText(message)
        tone(self.status, "secondary")
        self.task.operation = operation
        self.task.start()

    def ready(self):
        self.busy = False
        self.close_btn.setEnabled(True)
        self.task.operation = None
        result, self.task.value = self.task.value, None
        if self.task.error:
            self.status.setText(self.task.error)
            tone(self.status, "error")
        elif result is not None:
            self.report = result
            self.display()
        else:
            self.status.setText("Relatório salvo.")
            tone(self.status, "good")
        self.export_btn.setEnabled(self.report is not None)

    def display(self):
        r = self.report
        self.period.setText(
            f"{r.period(utc=False)}    ·    Meta de SLA   {percent(r.goal)}    ·    {r.total.outcome}"
        )
        cells = r.total.cells()
        for widget, i in zip(self.values, (1, 3, 5, 8, 9), strict=True):
            widget.setText(cells[i])
        c = r.total.incidents
        self.events.setText(
            f"Recuperados   {c.recovered}       Em aberto   {c.opened}       Sem confirmação   {c.interrupted}"
        )
        self.table.setRowCount(len(r.devices))
        for i, device in enumerate(r.devices):
            for j, value in enumerate(device.cells()):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if j:
                    item.setTextAlignment(Qt.AlignCenter)
                if j == 2:
                    item.setForeground(QColor({"Atingida": MINT, "Abaixo": AMBER}.get(value, SUB)))
                self.table.setItem(i, j, item)
        if not r.total.stats.observed:
            self.status.setText("Sem tempo observado para avaliar a meta ICMP.")
        else:
            self.status.setText("Para atualizar os dados, reabra o relatório.")

    def choose(self, ext):
        folder = Path(ConfigManager().get("export_path"))
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.status.setText("Confira a pasta de relatórios e as permissões.")
            tone(self.status, "error")
            return
        picker = QFileDialog(self, "Salvar relatório do NOC", str(folder))
        picker.setAcceptMode(QFileDialog.AcceptSave)
        picker.setNameFilter(f"{ext.upper()} (*.{ext})")
        picker.setDefaultSuffix(ext)
        picker.selectFile(datetime.now().strftime("NOC-%Y%m%d-%H%M%S.") + ext)
        if picker.exec():
            path = Path(picker.selectedFiles()[0])
            if path.suffix.lower() == "." + ext:
                self.save(path)
            else:
                self.status.setText("Use a extensão escolhida no menu Exportar.")
                tone(self.status, "error")
        picker.deleteLater()

    def save(self, path):
        report = self.report
        self.run(lambda: export_report(path, report), "Gravando relatório…")

    def done(self, result):
        if not self.busy:
            self.task.finished.disconnect(self.ready)
            super().done(result)

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)
