"""Prévia estática, independente das atualizações do painel NOC."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QMenu,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from reports import comparison
from reports.noc import COLUMNS, TITLE, alias, collect, export_report
from reports.stability import percent
from ui.dashboard import panel
from ui.incident_center import IncidentCenter
from utils.theme import AMBER, MINT, SUB, label, prepare_table, tone


class ReportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.resize(
            min(1060, self.screen().availableGeometry().width() - 40),
            min(650, self.screen().availableGeometry().height() - 64),
        )
        self.task = parent.report_worker
        self.task.finished.connect(self.ready)
        self.report = None
        self.busy = False
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)
        heading = QHBoxLayout()
        heading.addWidget(label(TITLE, "title"), 1)
        self.share = QCheckBox("Ocultar identificadores")
        self.share.setToolTip(
            "Usar nomes e referências temporários e omitir detalhes técnicos nos dois períodos."
        )
        self.share.toggled.connect(self.display)
        heading.addWidget(self.share)
        root.addLayout(heading)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("preferences")
        root.addWidget(self.tabs, 1)
        summary = QWidget()
        self.tabs.addTab(summary, "Resumo")
        body = QVBoxLayout(summary)
        body.setContentsMargins(12, 12, 12, 12)
        body.setSpacing(9)
        self.period = label("")
        self.period.setWordWrap(True)
        body.addWidget(self.period)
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
        body.addWidget(card)
        self.events = label("")
        self.events.setWordWrap(True)
        body.addWidget(self.events)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setAccessibleName("Disponibilidade por equipamento")
        self.table.setHorizontalHeaderLabels(COLUMNS)
        prepare_table(self.table)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setMinimumSectionSize(70)
        body.addWidget(self.table, 1)
        note = label(
            "Os tempos ICMP são somados por equipamento. O MTTR considera só as recuperações confirmadas."
        )
        note.setWordWrap(True)
        body.addWidget(note)
        self.build_comparison()
        self.center = IncidentCenter()
        self.tabs.addTab(self.center, "Incidentes")
        self.privacy = label("")
        self.privacy.setWordWrap(True)
        root.addWidget(self.privacy)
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

    def build_comparison(self):
        page = QWidget()
        self.tabs.addTab(page, "Comparar períodos")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(9)
        self.ranges = label("")
        self.ranges.setWordWrap(True)
        layout.addWidget(self.ranges)
        card, content = panel()
        content.setContentsMargins(14, 10, 14, 10)
        metrics = QHBoxLayout()
        content.addLayout(metrics)
        self.totals = []
        for name, color in (
            ("Com piora", "warning"),
            ("Sem piora", "good"),
            ("Parciais", "secondary"),
            ("Inconclusivos", "secondary"),
        ):
            col = QVBoxLayout()
            col.addWidget(label(name))
            value = label("—", "section")
            tone(value, color)
            col.addWidget(value)
            self.totals.append(value)
            metrics.addLayout(col, 1)
        layout.addWidget(card)
        self.trends = QTableWidget(0, len(comparison.COLUMNS))
        self.trends.setAccessibleName("Período anterior e período atual por equipamento")
        self.trends.setHorizontalHeaderLabels(comparison.COLUMNS)
        prepare_table(self.trends)
        header = self.trends.horizontalHeader()
        header.setMinimumSectionSize(115)
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.trends.currentCellChanged.connect(self.describe)
        layout.addWidget(self.trends, 1)
        self.explanation = label("")
        self.explanation.setWordWrap(True)
        layout.addWidget(self.explanation)
        self.method = label("")
        self.method.setWordWrap(True)
        self.method.setToolTip("\n".join(comparison.NOTES))
        layout.addWidget(self.method)

    def describe(self, *_):
        i = self.trends.currentRow()
        if i < 0 or not self.report:
            return
        device = self.report.devices[self.trend_order[i]]
        parts = []
        for j, m in enumerate(device.comparison.metrics):
            if m:
                delta = comparison.change(m, j)
                parts.append(f"{comparison.LABELS[j]}   {delta}  ({percent(m.coverage)})")
        self.explanation.setText("Variação e cobertura comum    ·    " + "     /     ".join(parts))

    def show_comparison(self):
        report = self.report
        self.ranges.setText(comparison.periods(report, utc=False))
        for widget, value in zip(self.totals, comparison.overview(report), strict=True):
            widget.setText(str(value))
        self.trends.setRowCount(len(report.devices))
        order = sorted(
            range(len(report.devices)), key=lambda i: not report.devices[i].comparison.reasons
        )
        self.trend_order = order
        for row, i in enumerate(order):
            d = report.devices[i]
            comp = d.comparison
            for col, value in enumerate(comparison.cells(d)):
                if col == 0 and self.share.isChecked():
                    value = alias(i)
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if col:
                    item.setTextAlignment(Qt.AlignCenter)
                if 1 <= col <= 3:
                    metric = comp.metrics[col - 1]
                    item.setToolTip(comparison.detail(metric, col - 1))
                    if metric and metric.worse:
                        item.setForeground(QColor(AMBER))
                if col == 4:
                    item.setForeground(
                        QColor(AMBER if comp.reasons else MINT if comp.status == "Sem piora" else SUB)
                    )
                    item.setToolTip(", ".join(comp.reasons) or comp.status)
                self.trends.setItem(row, col, item)
        self.trends.setCurrentCell(max(0, self.trends.currentRow()), 0)
        self.describe()
        hint = comparison.CRITERIA
        if report.hours == 168 and self.parentWidget().monitor.inventory.noc_days < 14:
            hint = "Para comparar semanas, escolha 15 dias em Configurações → Histórico e privacidade. A alteração vale para as próximas coletas."
        self.method.setText(hint)

    def load(self):
        host = self.parentWidget()
        args = (
            host.monitor.inventory,
            host.period.currentData(),
            host.focus.currentData(),
            host.goal.value(),
            host.monitor.active,
        )
        self.run(lambda: collect(*args, compare=True), "Lendo as medições do período…")

    def run(self, operation, message):
        self.busy = True
        self.share.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.close_btn.setEnabled(False)
        self.status.setText(message)
        tone(self.status, "secondary")
        self.task.operation = operation
        self.task.start()

    def ready(self):
        self.busy = False
        self.close_btn.setEnabled(True)
        self.share.setEnabled(True)
        self.task.operation = None
        result, self.task.value = self.task.value, None
        if self.task.error:
            self.status.setText(self.task.error)
            tone(self.status, "error")
        elif result is not None:
            self.report = result
            self.display()
        else:
            self.status.setText(
                "Relatório salvo sem identificadores."
                if self.share.isChecked()
                else "Relatório salvo com nomes."
            )
            tone(self.status, "good")
        self.export_btn.setEnabled(self.report is not None)

    def display(self):
        r = self.report
        if not r:
            return
        self.show_comparison()
        hidden = self.share.isChecked()
        self.center.display(r, hidden)
        self.export_btn.setText("Exportar sem nomes" if hidden else "Exportar")
        self.privacy.setText(
            "Todas as abas usam códigos temporários. A exportação omite os motivos técnicos e mantém as métricas e os horários em UTC."
            if hidden
            else "A exportação inclui resumo, comparativo e incidentes com nomes e horários em UTC. O ranking é apenas para consulta."
        )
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
                if hidden and j == 0:
                    value = alias(i)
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
        prefix = "NOC-externo-" if self.share.isChecked() else "NOC-"
        picker.selectFile(prefix + datetime.now().strftime("%Y%m%d-%H%M%S.") + ext)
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
        hidden = self.share.isChecked()
        self.run(
            lambda: export_report(path, report.masked() if hidden else report), "Gravando relatório…"
        )

    def done(self, result):
        if not self.busy:
            self.task.finished.disconnect(self.ready)
            super().done(result)

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)
