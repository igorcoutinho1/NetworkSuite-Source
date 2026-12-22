"""Consulta unificada das últimas verificações, separada dos relatórios exportados."""

import time
from datetime import datetime

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from constants import DATA_DIR
from utils.theme import label, prepare_table, tone
from workers.check_history import CONNECT, SPEED, Entry, JournalWorker, round_entry
from workers.check_history import TOOL_NAMES as NAMES


def capture(key, page, summary_only=False):
    if key == "lan":
        from reports.lan import history as lan_history
        from reports.lan import summary as lan_summary

        text = lan_summary(page.result)
        return Entry(
            page.result.started, NAMES[key], text, text if summary_only else lan_history(page.result)
        )
    if key == "wifi":
        if getattr(page, "result", None):
            from reports.wifi import history
            from reports.wifi import summary as wifi_summary

            text = wifi_summary(page.result)
            return Entry(time.time(), NAMES[key], text, text if summary_only else history(page.result))
        summary = "Sinal   " + page.lbl_signal_text.text()
        fields = [
            a.text() + "    " + b.text()
            for a, b in page.fields
            if a.text().casefold() in ("banda", "canal", "tipo de rádio", "autenticação")
        ]
        return Entry(time.time(), NAMES[key], summary, "\n".join([summary, *fields]))
    table = page.table
    total = table.rowCount()
    if key == "ports":
        summary = f"{total} resultados   ·   " + page.lbl_status.text()
        return Entry(time.time(), NAMES[key], summary, "Somente o total da verificação foi salvo.")
    if summary_only:
        text = f"{total} registros"
        if key == "ping" and total:
            text = "   ·   ".join(m.text() for m in (page.lbl_sent, page.lbl_lost, page.lbl_avg))
        return Entry(
            time.time(),
            NAMES[key],
            text,
            "Modo resumido. O destino e as linhas do teste foram omitidos.",
        )
    field = getattr(page, "input_host", None) or getattr(page, "input_target", None)
    host = field.text().strip()[:253] if field else ""
    if "/" in host or "@" in host or " " in host:
        host = ""
    status = getattr(page, "lbl_status", None) or getattr(page, "error_message", None)
    summary = f"{total} registros"
    if key == "ping" and total:
        summary = "   ·   ".join(m.text() for m in (page.lbl_sent, page.lbl_lost, page.lbl_avg))
    if not total:
        summary = status.text() if status and status.text() else "Sem resultados"
    if host:
        summary = host + "   ·   " + summary
    notes = [summary]
    if total > 50:
        notes.append("Últimas 50 linhas da coleta")
    if total:
        notes.append(
            "   |   ".join(table.horizontalHeaderItem(i).text() for i in range(table.columnCount()))
        )
        for row in range(max(0, total - 50), total):
            notes.append(
                "   |   ".join(
                    table.item(row, i).text()[:350] if table.item(row, i) else ""
                    for i in range(table.columnCount())
                )
            )
    return Entry(time.time(), NAMES[key], summary, "\n".join(notes))


class ChecksWindow(QWidget):
    devices_requested = Signal()
    stability_requested = Signal()

    def __init__(self):
        super().__init__()
        self.worker = JournalWorker(self)
        self.worker.changed.connect(self.received)
        self.entries = []
        self.current = []
        self.config = ConfigManager()
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)
        row = QHBoxLayout()
        row.addWidget(label("Histórico", "title"), 1)
        for title, action in (
            ("Equipamentos", self.devices_requested.emit),
            ("Estabilidade", self.stability_requested.emit),
            ("Pasta de dados", self.folder),
        ):
            btn = QPushButton(title)
            btn.clicked.connect(action)
            row.addWidget(btn)
        root.addLayout(row)
        self.note = label(
            "Os dados ficam no perfil do usuário. Os relatórios usam a pasta escolhida em Configurações."
        )
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        row = QHBoxLayout()
        self.picker = QComboBox()
        self.picker.setAccessibleName("Ferramenta")
        self.picker.addItems(["Todas as ferramentas", SPEED, CONNECT, *NAMES.values()])
        self.picker.currentIndexChanged.connect(self.render)
        row.addWidget(self.picker)
        self.count = label("")
        row.addWidget(self.count, 1)
        self.clear_btn = QPushButton("Limpar verificações")
        self.clear_btn.clicked.connect(self.clear)
        row.addWidget(self.clear_btn)
        root.addLayout(row)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Horário local", "Ferramenta", "Resultado"])
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setAccessibleName("Resultados guardados")
        prepare_table(self.table)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for col, width in [(0, 190), (1, 180)]:
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.Fixed)
            self.table.setColumnWidth(col, width)
        for i in range(3):
            self.table.horizontalHeaderItem(i).setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        self.table.currentCellChanged.connect(self.show_detail)
        root.addWidget(self.table, 3)
        self.detail = QPlainTextEdit()
        self.detail.setObjectName("checkDetails")
        self.detail.setAccessibleName("Detalhes do resultado selecionado")
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("As verificações salvas aparecerão aqui.")
        root.addWidget(self.detail, 2)
        self.status = label("")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.render()

    def attach(self, main):
        self.network = main.connectivity_view
        self.speed = main.speedtest_view
        self.network.recorded.connect(self.add_round)
        self.network.cleared.connect(lambda: self.worker.submit(CONNECT))
        self.speed.recorded.connect(lambda: self.worker.submit("speed"))
        for key in NAMES:
            page = getattr(main, ("port_scanner" if key == "ports" else key) + "_view")
            page.recorded.connect(lambda k=key, p=page: self.record(k, p))
        self.worker.speed_removed.connect(self.speed.discard_history)
        self.worker.rounds_removed.connect(self.clear_rounds)
        self.worker.submit("startup", self.policy())
        self.worker.start()

    def clear_rounds(self):
        self.network.clear(notify=False)

    def policy(self):
        return self.config.get("journal_days"), self.config.get("speed_days")

    def record(self, key, page):
        if self.config.get("remember_checks"):
            self.worker.submit("save", capture(key, page, self.config.get("summary_only")))

    def add_round(self, row):
        if self.config.get("remember_checks"):
            self.worker.submit("save", round_entry(row))

    def received(self, entries, startup, error):
        self.entries = entries
        self.speed.saved_records = [r.data for r in entries if r.name == SPEED]
        if startup:
            recent = next((r for r in entries if r.name == SPEED), None)
            if (
                recent
                and self.config.get("save_speed")
                and not self.speed.previous
                and not self.speed.worker
            ):
                self.speed.populate_results(recent.data, restore=True)
            if (
                self.config.get("remember_checks")
                and not self.network.history
                and not self.network.worker
            ):
                self.network.restore([r.data for r in reversed(entries) if r.name == CONNECT])
        else:
            self.network.reconcile_history({r.data.stamp for r in entries if r.name == CONNECT})
            previous = self.speed.previous
            if (
                previous
                and previous.get("historical")
                and not any(
                    r.name == SPEED and r.data["timestamp"] == previous["timestamp"] for r in entries
                )
            ):
                self.speed.discard_history()
        days = self.config.get("journal_days")
        period = "1 dia" if days == 1 else f"{days} dias"
        self.status.setText(
            error or f"Horários locais. O diário guarda até 200 testes e 60 rodadas por até {period}."
        )
        tone(self.status, "warning" if error else "secondary")
        if self.isVisible():
            self.render()

    def showEvent(self, event):
        super().showEvent(event)
        self.render()

    def render(self):
        previous = self.table.currentRow()
        keep = self.current[previous] if 0 <= previous < len(self.current) else None
        self.current = [
            e
            for e in self.entries
            if not self.picker.currentIndex() or e.name == self.picker.currentText()
        ]
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.current))
        for i, entry in enumerate(self.current):
            for j, text in enumerate(
                (
                    datetime.fromtimestamp(entry.at).strftime("%d/%m/%Y   %H:%M:%S"),
                    entry.name,
                    entry.summary,
                )
            ):
                self.table.setItem(i, j, QTableWidgetItem(text))
        total = len(self.current)
        self.count.setText("   1 resultado" if total == 1 else f"   {total} resultados")
        if self.picker.currentIndex():
            name = self.picker.currentText()
            self.clear_btn.setText("Limpar velocidade" if name == SPEED else f"Limpar {name}")
            self.clear_btn.setEnabled(bool(self.current))
        else:
            self.clear_btn.setText("Limpar verificações")
            self.clear_btn.setEnabled(any(r.name != SPEED for r in self.entries))
        if self.current:
            self.table.setCurrentCell(self.current.index(keep) if keep in self.current else 0, 0)
        else:
            self.detail.clear()

    def show_detail(self, row, *args):
        self.detail.setPlainText(self.current[row].detail if 0 <= row < len(self.current) else "")

    def clear(self):
        if not self.clear_btn.isEnabled():
            return
        scope = self.picker.currentText() if self.picker.currentIndex() else "all"
        if scope == SPEED:
            if self.speed.worker:
                self.status.setText("Aguarde a conclusão do teste de velocidade.")
                return
            if (
                QMessageBox.question(
                    self,
                    "Limpar velocidade",
                    "Apagar todas as medições de velocidade, inclusive as anteriores às 200 exibidas? A limpeza preserva o diário, as sessões de estabilidade e os relatórios.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                == QMessageBox.Yes
            ):
                self.worker.submit("clear_speed")
            return
        if scope in (CONNECT, "all") and self.network.worker:
            self.status.setText("Pare a verificação de conectividade antes de limpar o diário.")
            return
        prompt = (
            "Excluir os testes do diário e as rodadas de conectividade de todas as ferramentas? "
            "Velocidade, estabilidade, equipamentos e relatórios serão preservados."
            if scope == "all"
            else f"Excluir apenas os registros de {scope} do diário? Os demais históricos e relatórios serão preservados."
        )
        if (
            QMessageBox.question(
                self,
                self.clear_btn.text(),
                prompt,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.worker.submit("clear", scope)

    def folder(self):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA_DIR))):
            self.status.setText(str(DATA_DIR))
