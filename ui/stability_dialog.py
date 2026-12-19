"""Histórico por sessão com consulta e exportação fora da thread da interface."""

import sqlite3
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QRectF, Qt, QThread
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QMenu,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from reports.stability import (
    HEADERS,
    duration,
    event_row,
    export_session,
    method,
    metrics,
    paint_timeline,
    stamp,
)
from ui.dashboard import panel
from utils.theme import AMBER, RED, label, prepare_table, tone
from workers.stability_history import Archive


class HistoryTask(QThread):
    """O resultado só é lido depois do sinal finished."""

    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.value = None
        self.failed = False

    def run(self):
        try:
            self.value = self.operation()
        except (OSError, sqlite3.Error, RuntimeError, ValueError, TypeError, OverflowError):
            self.failed = True


class EventRows(QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.session = None

    def show_session(self, session):
        prev = self.session
        if prev and session and prev.key == session.key and len(prev.events) == len(session.events):
            self.session = session
            if prev.events != session.events:
                row = len(session.events) - 1
                self.dataChanged.emit(self.index(row, 0), self.index(row, 4))
            return
        self.beginResetModel()
        self.session = session
        self.endResetModel()

    def rowCount(self, parent):
        return len(self.session.events) if self.session and not parent.isValid() else 0

    def columnCount(self, parent):
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return HEADERS[section]
        return None

    def data(self, index, role):
        if not index.isValid() or not self.session:
            return None
        event = self.session.events[index.row()]
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return event_row(self.session, event)[index.column()]
        if role == Qt.ForegroundRole and index.column() == 3:
            return QColor(RED if event.kind == "down" else AMBER)
        if role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        return None


class Timeline(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(16)
        self.session = None
        self.setAccessibleName("Disponibilidade ao longo da sessão")

    def paintEvent(self, event):
        if not self.session:
            return
        p = QPainter(self)
        paint_timeline(p, self.session, QRectF(0, 3, self.width(), 10))
        p.end()


class HistoryDialog(QDialog):
    def __init__(self, monitor):
        super().__init__(monitor)
        self.monitor = monitor
        self.task = None
        self.close_result = None
        self.session = None
        self.archive = Archive()
        self.setWindowTitle("Histórico de estabilidade")
        self.resize(932, 562)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(label("Histórico de estabilidade", "title"))
        top.addStretch()
        self.format_btn = QPushButton("Exportar")
        self.format_btn.setProperty("primary", True)
        menu = QMenu(self.format_btn)
        for suffix, title in (("pdf", "Relatório PDF"), ("csv", "Planilha CSV"), ("txt", "Texto TXT")):
            menu.addAction(title).triggered.connect(
                lambda checked=False, ext=suffix: self.choose_path(ext)
            )
        self.format_btn.setMenu(menu)
        self.format_btn.setMinimumWidth(112)
        top.addWidget(self.format_btn)
        layout.addLayout(top)
        row = QHBoxLayout()
        row.addWidget(label("Sessão"))
        self.picker = QComboBox()
        self.picker.setAccessibleName("Sessão de monitoramento")
        self.picker.setMinimumWidth(235)
        self.picker.setPlaceholderText("Sem histórico")
        self.picker.currentIndexChanged.connect(self.choose)
        row.addWidget(self.picker)
        row.addStretch()
        self.period = label("", "meta")
        row.addWidget(self.period)
        layout.addLayout(row)
        self.box, body = panel()
        body.setContentsMargins(16, 12, 16, 12)
        self.fields = []
        numbers = QHBoxLayout()
        for _ in range(4):
            col = QVBoxLayout()
            col.setSpacing(3)
            head = label("", "secondary")
            value = label("", "metric")
            self.fields.append((head, value))
            col.addWidget(head)
            col.addWidget(value)
            numbers.addLayout(col, 1)
        body.addLayout(numbers)
        self.line = Timeline()
        body.addWidget(self.line)
        legend = QHBoxLayout()
        for caption, color in (
            ("Disponível", "#47C1B8"),
            ("Queda provável", RED),
            ("Fora do cálculo", "#A5B0BA"),
        ):
            dot = label("■")
            dot.setStyleSheet(f"color:{color}")
            legend.addWidget(dot)
            legend.addWidget(label(caption, "meta"))
            legend.addSpacing(8)
        legend.addStretch()
        self.excluded = label("", "meta")
        legend.addWidget(self.excluded)
        body.addLayout(legend)
        layout.addWidget(self.box)
        self.table = QTableView()
        self.table.setAccessibleName("Ocorrências da sessão")
        self.table.setObjectName("incidents")
        self.rows = EventRows(self.table)
        self.table.setModel(self.rows)
        prepare_table(self.table)
        self.table.verticalHeader().setDefaultSectionSize(29)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for i, width in [(0, 188), (1, 188), (2, 115)]:
            self.table.horizontalHeader().setSectionResizeMode(i, QHeaderView.Fixed)
            self.table.setColumnWidth(i, width)
        self.table.setMinimumHeight(108)
        layout.addWidget(self.table, 1)
        self.empty = label("Carregando sessões…")
        self.empty.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.empty, 1)
        self.note = label("", "meta")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        footer = QHBoxLayout()
        self.status = label("", "meta")
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self.dismiss = QPushButton("Fechar")
        self.dismiss.clicked.connect(self.reject)
        footer.addWidget(self.dismiss)
        layout.addLayout(footer)
        monitor.updated.connect(self.refresh)
        self.box.hide()
        self.table.hide()
        self._run(self.archive.entries, self.list_ready)

    def _run(self, operation, callback):
        self.picker.setEnabled(False)
        self.format_btn.setEnabled(False)
        self.task = HistoryTask(operation)
        self.completed = callback
        self.task.finished.connect(self._done)
        self.task.start()

    def _done(self):
        task, self.task = self.task, None
        if self.close_result is not None:
            self.completed = None
            self.done(self.close_result)
            return
        self.picker.setEnabled(True)
        self.format_btn.setEnabled(self.session is not None)
        callback, self.completed = self.completed, None
        callback(task)

    def done(self, result):
        if self.task:
            self.close_result = result
            self.dismiss.setEnabled(False)
            return
        super().done(result)

    def list_ready(self, task):
        latest = self.monitor.latest
        entries = task.value or []
        if latest:
            entries = [(latest.key, latest.started)] + [(k, t) for k, t in entries if k != latest.key]
        self.picker.blockSignals(True)
        self.picker.clear()
        for k, t in entries:
            try:
                self.picker.addItem(stamp(t), k)
            except (ValueError, TypeError, OverflowError, OSError):
                task.failed = True
        self.picker.setCurrentIndex(0 if self.picker.count() else -1)
        self.picker.blockSignals(False)
        self.choose()
        if task.failed:
            self.message("Não foi possível ler todo o histórico local.", True)

    def choose(self):
        self.message("")
        key = self.picker.currentData()
        if not key:
            self.show_session(None)
        elif self.monitor.latest and self.monitor.latest.key == key:
            self.show_session(self.monitor.latest)
        else:
            self._run(lambda: self.archive.load(key), self.loaded)

    def loaded(self, task):
        self.show_session(task.value)
        if task.failed:
            self.message("Sessão indisponível. Selecione outra data.", True)

    def refresh(self, session):
        if self.picker.findData(session.key) < 0 and not self.task:
            self.picker.insertItem(0, stamp(session.started), session.key)
            self.picker.setCurrentIndex(0)
        if self.picker.currentData() == session.key:
            self.show_session(session)

    def show_session(self, s):
        self.session = s
        self.rows.show_session(s)
        self.format_btn.setEnabled(s is not None and not self.task)
        self.box.setVisible(s is not None)
        self.table.setVisible(bool(s and s.events))
        self.empty.setVisible(not s or not s.events)
        if not s:
            self.empty.setText(
                "Clique em Monitorar na tela de velocidade para registrar a primeira sessão."
            )
            self.period.clear()
            self.note.clear()
            return
        self.empty.setText("Nenhuma ocorrência registrada durante a observação.")
        phase = (
            "Encerrada"
            if s.closed
            else ("Em andamento" if s is self.monitor.latest else "Registro parcial")
        )
        self.period.setText(f"{phase}   ·   Até {stamp(s.started + s.elapsed)}   ·   Hora local")
        for (head, value), (title, text) in zip(self.fields, metrics(s), strict=True):
            head.setText(title)
            value.setText(text)
        self.line.session = s
        self.line.update()
        self.excluded.setText(f"Tempo excluído   {duration(s.unknown)}")
        self.note.setText(method(s))
        self.note.setToolTip(
            "O cálculo exclui pausas e falhas sem confirmação. O fim da observação indica a última amostra disponível, sem presumir reconexão."
        )
        if not self.status.text() or self.status.property("tone") == "secondary":
            self.message(
                f"{s.probes} tentativas ICMP   ·   {s.missed} sem resposta   ·   Relatórios em UTC"
            )

    def message(self, text, error=False):
        self.status.setText(text)
        tone(self.status, "warning" if error else "secondary")

    def choose_path(self, ext):
        if not self.session or self.task:
            return
        session = self.session
        name = datetime.fromtimestamp(session.started).strftime("Estabilidade-%Y%m%d-%H%M%S")
        folder = Path(ConfigManager().get("export_path"))
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.message("Confira a pasta de relatórios e as permissões.", True)
            return
        chooser = QFileDialog(self, "Exportar sessão", str(folder))
        chooser.setAcceptMode(QFileDialog.AcceptSave)
        chooser.setNameFilter(f"{ext.upper()} (*.{ext})")
        chooser.setDefaultSuffix(ext)
        chooser.selectFile(name + "." + ext)
        if chooser.exec():
            target = Path(chooser.selectedFiles()[0])
            if target.suffix.lower() != "." + ext:
                self.message("Use a extensão selecionada no menu Exportar.", True)
            else:
                self.save(target, session)
        chooser.deleteLater()

    def save(self, path, session):
        self.message("Gerando relatório…")
        self._run(lambda: export_session(path, session), self.saved)

    def saved(self, task):
        if task.failed:
            self.message("Não foi possível salvar o relatório. Confira a pasta e as permissões.", True)
        else:
            self.message("Relatório salvo.")
            tone(self.status, "good")
