"""Histórico de velocidade, plano contratado e referências manuais do navegador."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLocale, QRectF, Qt, Signal
from PySide6.QtGui import QIntValidator, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMenu,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from reports.speed import (
    HEADER,
    MODES,
    UNITS,
    Reference,
    Report,
    Sample,
    export_speed,
    grouped,
    paint_chart,
)
from ui.dashboard import panel
from ui.stability_dialog import HistoryTask
from utils.theme import label, prepare_table, tone


class MbpsField(QDoubleSpinBox):
    """Aceita também o ponto decimal de resultados copiados do navegador."""

    def validate(self, text, pos):
        return super().validate(text.replace(".", ","), pos)

    def valueFromText(self, text):
        return super().valueFromText(text.replace(".", ","))


class References(QDialog):
    def __init__(self, parent, sample, previous):
        super().__init__(parent)
        self.setWindowTitle("Plano e Speedtest.net")
        self.setMinimumWidth(520)
        self.server_id = sample.server_id
        self.reference = previous
        self.config = ConfigManager()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Velocidades em Mbps", "section"))
        title = label(sample.server)
        title.setWordWrap(True)
        layout.addWidget(title)
        grid = QGridLayout()
        grid.setVerticalSpacing(7)
        grid.addWidget(label("Download"), 0, 1)
        grid.addWidget(label("Upload"), 0, 2)
        self.inputs = []
        for i, name in enumerate(("Plano atual", "Site · teste 1", "Site · teste 2", "Site · teste 3")):
            grid.addWidget(label(name), i + 1, 0)
            pair = []
            for j, key in enumerate(("plan_down", "plan_up")):
                spin = MbpsField() if i else QSpinBox()
                spin.setLocale(QLocale("pt_BR"))
                spin.setRange(0, 100000)
                spin.setSpecialValueText("—")
                spin.setMinimumWidth(134)
                spin.setAccessibleName(name + (" upload" if j else " download"))
                if not i:
                    spin.setValue(self.config.get(key))
                elif i <= len(previous.values):
                    spin.setValue(previous.values[i - 1][j])
                grid.addWidget(spin, i + 1, j + 1)
                pair.append(spin)
            self.inputs.append(pair)
        layout.addLayout(grid)
        note = label(
            "O plano fica nas configurações. Digite um ou três resultados do site. Esses valores ficam apenas nesta sessão e nos relatórios que exportar."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.id_input = QLineEdit(previous.server_id)
        self.id_input.setPlaceholderText("ID do servidor do site, se disponível")
        self.id_input.setAccessibleName("ID do servidor no Speedtest.net")
        self.id_input.setValidator(QIntValidator(1, 999999999, self))
        layout.addWidget(self.id_input)
        self.same = QCheckBox("Sem ID, confirmei a mesma empresa e cidade do servidor")
        self.same.setChecked(bool(previous.values and not previous.server_id))
        self.same.setEnabled(not previous.server_id)
        self.id_input.textChanged.connect(lambda text: self.same.setEnabled(not text))
        layout.addWidget(self.same)
        self.message = label("O ID do resultado no site identifica o teste. Use o ID do servidor.")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Aplicar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        clear = buttons.addButton("Limpar dados do site", QDialogButtonBox.ResetRole)
        clear.clicked.connect(self.clear_reference)
        layout.addWidget(buttons)

    def clear_reference(self):
        for pair in self.inputs[1:]:
            for spin in pair:
                spin.setValue(0)
        self.id_input.clear()
        self.same.setChecked(False)

    def apply(self):
        plan, *values = [(a.value(), b.value()) for a, b in self.inputs]
        site = Reference(
            self.id_input.text().strip(),
            tuple(pair for pair in values if any(pair)),
            self.same.isChecked(),
        )
        try:
            site.validate(self.server_id)
            self.config.update(plan_down=plan[0], plan_up=plan[1])
        except (ValueError, OSError) as exc:
            self.message.setText(str(exc))
            tone(self.message, "warning")
            return
        self.reference = site
        self.accept()


class Trend(QWidget):
    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.report = None
        self.mode = 0
        self.setMinimumHeight(128)
        self.setAccessibleName("Histórico por ordem de medição")
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        if self.report:
            p = QPainter(self)
            paint_chart(
                p,
                QRectF(self.rect()),
                self.report.rows,
                self.mode,
                None if self.report.batch else self.report.selected,
            )
            p.end()

    def hit(self, pos):
        count = len(self.report.rows)
        t = min(1, max(0, (pos.x() - 65) / max(1, self.width() - 81)))
        return round((count - 1) * (1 - t))

    def mouseMoveEvent(self, event):
        if self.report:
            date, down, up, _, jitter, loss, *_ = self.report.rows[self.hit(event.position())].row()
            self.setToolTip(
                f"{date}\n↓ {down} Mbps     ↑ {up} Mbps\nJitter   {jitter} ms     Perda   {loss}%"
            )

    def mousePressEvent(self, event):
        if self.report and event.button() == Qt.LeftButton:
            self.picked.emit(self.hit(event.position()))


class SpeedComparison(QDialog):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.config = ConfigManager()
        self.groups = grouped(view.saved_records, list(view.batch))
        self.batch = tuple(Sample.from_data(d) for d in view.batch)
        self.task = None
        self.close_result = None
        self.requested_id = ""
        self.report = None
        self.rows = ()
        self.setWindowTitle("Análise de velocidade")
        self.resize(970, 620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(9)
        top = QHBoxLayout()
        top.addWidget(label("Análise de velocidade", "title"), 1)
        self.edit = QPushButton("Plano e Speedtest.net")
        self.edit.clicked.connect(self.edit_reference)
        self.export = QPushButton("Exportar")
        self.export.setMinimumWidth(116)
        self.export.setProperty("primary", True)
        menu = QMenu(self.export)
        for ext in ("pdf", "csv", "txt"):
            menu.addAction(ext.upper()).triggered.connect(
                lambda checked=False, e=ext: self.choose_path(e)
            )
        self.export.setMenu(menu)
        top.addWidget(self.edit)
        top.addWidget(self.export)
        layout.addLayout(top)
        bar = QHBoxLayout()
        self.picker = QComboBox()
        self.picker.setAccessibleName("Servidor e método")
        self.picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.picker.setMinimumContentsLength(20)
        for server, _, method in self.groups:
            self.picker.addItem(f"{server}    /    {method}")
        self.picker.setPlaceholderText("Sem medições")
        self.median = QCheckBox("Mediana de 3")
        self.median.setToolTip(
            "Três medições consecutivas nesta sessão, com o mesmo servidor, método e interface."
        )
        self.use_server = QPushButton("Usar este servidor")
        self.use_server.setToolTip("Selecionar o ID no teste de velocidade. Não inicia uma medição.")
        self.use_server.clicked.connect(self.choose_server)
        bar.addWidget(self.picker, 1)
        bar.addWidget(self.use_server)
        bar.addWidget(self.median)
        layout.addLayout(bar)
        self.box, body = panel()
        body.setContentsMargins(14, 10, 14, 10)
        body.setSpacing(6)
        middle = QHBoxLayout()
        middle.setSpacing(24)
        graph = QVBoxLayout()
        head = QHBoxLayout()
        head.setSpacing(12)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Indicador do gráfico")
        self.mode.addItems([f"{k} ({v})" for k, v in zip(MODES, UNITS, strict=True)])
        head.addWidget(self.mode)
        head.addStretch()
        self.legends = [label("↓ Download"), label("↑ Upload")]
        for item, kind in zip(self.legends, ("speed-down", "speed-up"), strict=True):
            tone(item, kind)
            head.addWidget(item)
        graph.addLayout(head)
        self.chart = Trend()
        graph.addWidget(self.chart, 1)
        middle.addLayout(graph, 3)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        self.cells = []
        for i in range(6):
            cells = []
            for j in range(3):
                item = label("", "secondary" if i != 1 else "reading")
                if j:
                    item.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item.setMinimumWidth(85)
                    if i == 1:
                        tone(item, "speed-down" if j == 1 else "speed-up")
                elif i == 1:
                    item.setObjectName("secondary")
                grid.addWidget(item, i, j)
                cells.append(item)
            self.cells.append(cells)
        middle.addLayout(grid, 2)
        body.addLayout(middle, 1)
        self.note = label("", "meta")
        self.note.setWordWrap(True)
        body.addWidget(self.note)
        layout.addWidget(self.box, 4)
        self.table = QTableWidget(0, len(HEADER))
        self.table.setHorizontalHeaderLabels(
            ["Hora local", "↓ Mbps", "↑ Mbps", "Ping ms", "Jitter ms", "Perda %", "↓ ms", "↑ ms"]
        )
        self.table.setAccessibleName("Medições de velocidade")
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        prepare_table(self.table)
        self.table.verticalHeader().setDefaultSectionSize(30)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 180)
        self.table.setMinimumHeight(100)
        self.table.horizontalHeaderItem(6).setToolTip("Mediana ICMP durante o download")
        self.table.horizontalHeaderItem(7).setToolTip("Mediana ICMP durante o upload")
        layout.addWidget(self.table, 4)
        footer = QHBoxLayout()
        self.status = label("")
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self.close_btn = QPushButton("Fechar")
        self.close_btn.clicked.connect(self.reject)
        footer.addWidget(self.close_btn)
        layout.addLayout(footer)
        self.picker.currentIndexChanged.connect(self.filter)
        self.table.currentCellChanged.connect(self.select)
        self.table.cellClicked.connect(self.select)
        self.chart.picked.connect(self.pick_row)
        self.median.toggled.connect(self.refresh)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.filter()

    def choose_server(self):
        if self.task or not self.rows:
            return
        key = self.rows[0].server_id
        if key.isascii() and key.isdecimal():
            self.requested_id = key
            self.accept()

    def filter(self):
        idx = self.picker.currentIndex()
        self.rows = list(self.groups.values())[idx] if idx >= 0 else ()
        active = bool(self.rows)
        key = self.rows[0].server_id if active else ""
        self.use_server.setEnabled(key.isascii() and key.isdecimal())
        for b in (self.edit, self.export, self.box, self.table, self.picker):
            b.setEnabled(active)
        self.median.blockSignals(True)
        can_compare = active and len(self.batch) == 3 and all(s in self.rows for s in self.batch)
        self.median.setEnabled(can_compare)
        self.median.setChecked(can_compare)
        self.median.blockSignals(False)
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.rows))
        for i, sample in enumerate(self.rows):
            for j, text in enumerate(sample.row()):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignVCenter | Qt.AlignHCenter)
                self.table.setItem(i, j, item)
        if active:
            self.table.setCurrentCell(0, 0)
            self.table.scrollToTop()
        self.table.blockSignals(False)
        count = "1 medição" if len(self.rows) == 1 else f"{len(self.rows)} medições"
        self.status.setText(
            f"{count} deste servidor e método. Selecione uma linha ou um ponto no gráfico."
            if active
            else "Conclua um teste para comparar as velocidades."
        )
        self.refresh()

    def pick_row(self, index):
        self.median.setChecked(False)
        self.table.setCurrentCell(index, 0)

    def select(self, *args):
        self.median.setChecked(False)
        self.refresh()

    def refresh(self):
        if not self.rows or self.table.currentRow() < 0:
            return
        current = self.rows[0]
        ref = self.view.references.get((current.server, current.server_id), Reference())
        self.report = Report(
            self.rows,
            self.table.currentRow(),
            (self.config.get("plan_down"), self.config.get("plan_up")),
            ref,
            self.batch if self.median.isChecked() else (),
        )
        self.table.blockSignals(True)
        if self.report.batch:
            self.table.clearSelection()
        else:
            self.table.selectRow(self.report.selected)
        self.table.blockSignals(False)
        self.chart.report = self.report
        self.chart.mode = self.mode.currentIndex()
        for legend in self.legends:
            legend.setVisible(self.chart.mode == 0)
        self.chart.update()
        summary = [("Comparação", "↓ Mbps", "↑ Mbps"), *self.report.summary()]
        if not ref.values:
            summary.extend([("Speedtest.net", "—", "—"), ("Diferença para o site", "—", "—")])
        for line, values in zip(self.cells, summary, strict=True):
            for widget, text in zip(line, values, strict=True):
                widget.setText(text)
        self.note.setText(
            self.report.reference_note()
            + "    /    "
            + ("Série da sessão" if self.report.batch else "Medição selecionada")
            + "    /    Horários locais"
        )

    def edit_reference(self):
        current = self.report.current
        dialog = References(self, current, self.report.reference)
        if dialog.exec() == QDialog.Accepted:
            self.view.references[(current.server, current.server_id)] = dialog.reference
            self.refresh()
        dialog.deleteLater()

    def choose_path(self, ext):
        folder = Path(self.config.get("export_path"))
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.status.setText("Confira a pasta de relatórios e as permissões.")
            return
        chooser = QFileDialog(self, "Exportar análise de velocidade", str(folder))
        chooser.setAcceptMode(QFileDialog.AcceptSave)
        chooser.setDefaultSuffix(ext)
        chooser.setNameFilter(f"{ext.upper()} (*.{ext})")
        chooser.selectFile(f"Velocidade-{datetime.now():%Y%m%d-%H%M%S}.{ext}")
        if chooser.exec():
            path = Path(chooser.selectedFiles()[0])
            if path.suffix.lower() == "." + ext:
                self.save(path)
            else:
                self.status.setText("Confira a extensão do arquivo.")
        chooser.deleteLater()

    def save(self, path):
        if self.task or not self.report:
            return
        report = self.report
        self.status.setText("Salvando a análise deste servidor e método…")
        self.export.setEnabled(False)
        self.picker.setEnabled(False)
        self.edit.setEnabled(False)
        self.task = HistoryTask(lambda: export_speed(path, report))
        self.task.finished.connect(self.finished_export)
        self.task.start()

    def finished_export(self):
        task, self.task = self.task, None
        self.export.setEnabled(True)
        self.picker.setEnabled(True)
        self.edit.setEnabled(True)
        self.status.setText("Falha ao salvar o relatório." if task.failed else "Relatório salvo.")
        tone(self.status, "warning" if task.failed else "good")
        if self.close_result is not None:
            self.done(self.close_result)

    def done(self, result):
        if self.task:
            self.close_result = result
            self.close_btn.setEnabled(False)
            return
        super().done(result)
