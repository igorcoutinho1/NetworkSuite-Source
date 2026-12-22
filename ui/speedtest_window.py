import unicodedata
from collections import deque
from datetime import datetime
from math import isfinite
from statistics import median

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from constants import APP_VERSION
from ui.dashboard import panel
from ui.latency_panel import LatencyPanel
from ui.speed_charts import Gauge
from ui.speed_comparison import SpeedComparison
from ui.speed_monitor import MeasurementSettings, MonitorPanel, method_selector
from utils.theme import label, tone
from workers.speedtest_engine.diagnostics import suggestion
from workers.speedtest_worker import SpeedtestWorker, metric

AUTO = "Automático · latência e download HTTPS"
AUTO_INFO = (
    "Se nenhum servidor regional aceitar as amostras, o teste tentará a Cloudflare pela porta 443."
)


def search_key(text):
    return " ".join(
        "".join(
            c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
        ).split()
    )


class ServerCompleter(QCompleter):
    """Filtra sem acentos e preserva a grafia original na seleção."""

    role = Qt.UserRole + 1

    def splitPath(self, text):
        return [search_key(text)]

    def pathFromIndex(self, index):
        return index.data(Qt.DisplayRole) or ""


class SpeedtestWindow(QWidget):
    recorded = Signal()

    def __init__(self):
        super().__init__()
        self.worker = self.monitor_worker = None
        self.lan_busy = lambda: False
        self.cancelling = False
        self.previous = None
        self.saved_records = []
        self.references = {}
        self.pending_server = None
        self.want_id = ""
        self.attempts = ()
        self.attempt_time = ""
        self.region_note = ""
        self.was_check = False
        self.network = None
        self.batch = deque(maxlen=3)
        self.batch_key = None
        self.network_changed = False
        self.config = ConfigManager()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 14, 24, 12)
        layout.setSpacing(9)
        top = QHBoxLayout()
        top.addWidget(label("Teste de velocidade", "title"))
        top.addStretch()
        self.method = method_selector(self.config, compact=True)
        self.method.activated.connect(self.apply_method)
        self.method.hide()
        top.addWidget(self.method)
        self.details_btn = QPushButton("Detalhes")
        self.details_btn.setEnabled(False)
        self.details_btn.clicked.connect(self.show_details)
        self.copy = QPushButton("Copiar medições")
        self.copy.setToolTip(
            "Copia até três medições do mesmo servidor, modo e interface. O IP do usuário fica de fora."
        )
        self.copy.setEnabled(False)
        self.copy.clicked.connect(self.copy_batch)
        self.settings_btn = QPushButton("Ajustes")
        self.settings_btn.clicked.connect(self.settings)
        self.compare = QPushButton("Comparar")
        self.compare.setToolTip("Histórico de velocidade, plano, Speedtest.net e relatórios")
        self.compare.clicked.connect(self.show_comparison)
        for widget in (self.compare, self.details_btn, self.copy, self.settings_btn):
            top.addWidget(widget)
        layout.addLayout(top)

        row = QHBoxLayout()
        self.auto_label = label(
            "Automático   ·   Servidor regional e conexões em paralelo   ·   Até 2 GB"
        )
        self.auto_label.setWordWrap(True)
        row.addWidget(self.auto_label, 1)
        self.manual = QPushButton("Personalizar")
        self.manual.setCheckable(True)
        self.manual.setToolTip("Escolher o método e o servidor só quando necessário.")
        self.options = QWidget()
        controls = QHBoxLayout(self.options)
        controls.setContentsMargins(0, 0, 0, 0)
        self.options.hide()
        row.addWidget(self.options, 1)
        self.server = QComboBox()
        self.server.setAccessibleName("Servidor do teste")
        self.server.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.server.setMinimumContentsLength(12)
        self.suggestions = ServerCompleter(self.server.model(), self.server)
        self.suggestions.setCompletionRole(ServerCompleter.role)
        self.suggestions.setFilterMode(Qt.MatchContains)
        self.suggestions.setCompletionMode(QCompleter.PopupCompletion)
        self.server.addItem(AUTO, None)
        self.btn_servers = QPushButton("Buscar servidores")
        self.btn_servers.clicked.connect(lambda: self.start_test(True))
        self.btn_start = QPushButton("Iniciar teste")
        self.btn_start.clicked.connect(lambda: self.start_test(False))
        self.btn_stop = QPushButton("Cancelar")
        self.btn_stop.clicked.connect(self.stop_test)
        self.btn_stop.hide()
        controls.addWidget(self.server, 1)
        self.pin = QPushButton("Fixar servidor")
        self.pin.setToolTip("Selecionar o ID da última medição válida. Não inicia o teste.")
        self.pin.hide()
        self.pin.clicked.connect(self.pin_server)
        self.server.currentIndexChanged.connect(
            lambda: self.offer_last_id() if not self.worker else self.pin.hide()
        )
        controls.addWidget(self.pin)
        controls.addWidget(self.btn_servers)
        self.probe_btn = QPushButton("Verificar HTTPS")
        self.probe_btn.setToolTip(
            "Lê 1 KiB e envia 32 KiB de dados de teste pelo HTTPS. Não gera medição de velocidade."
        )
        self.probe_btn.clicked.connect(lambda: self.start_test(check_only=True))
        controls.addWidget(self.probe_btn)
        self.manual.toggled.connect(self.set_manual)
        row.addWidget(self.manual)
        row.addWidget(self.btn_start)
        row.addWidget(self.btn_stop)
        layout.addLayout(row)
        self.lbl_info = label(AUTO_INFO)
        self.lbl_info.setWordWrap(True)
        layout.addWidget(self.lbl_info)

        box, body = panel()
        body.setContentsMargins(14, 8, 14, 8)
        body.setSpacing(5)
        strip = QHBoxLayout()
        strip.setSpacing(6)
        self.cards = {}
        for key, caption, unit in (
            ("download", "Download", "Mbps"),
            ("upload", "Upload", "Mbps"),
            ("jitter", "Jitter", "ms"),
            ("loss", "Perda", "%"),
        ):
            item = Gauge(key, caption, unit)
            self.cards[key] = item
            strip.addWidget(item, 1)
        body.addLayout(strip, 1)
        summary = QHBoxLayout()
        self.latency_text = label("Ping ICMP   —     ·     Download   —     ·     Upload   —")
        summary.addWidget(self.latency_text)
        summary.addStretch()
        self.series = label("", "meta")
        summary.addWidget(self.series)
        body.addLayout(summary)
        layout.addWidget(box, 5)

        self.lbl_status = label(self.ready_text())
        self.lbl_status.setWordWrap(True)
        status = QHBoxLayout()
        status.addWidget(self.lbl_status, 1)
        self.diagnose = QPushButton("Diagnóstico")
        self.diagnose.clicked.connect(self.show_diagnostic)
        self.diagnose.hide()
        status.addWidget(self.diagnose)
        layout.addLayout(status)
        holder, body = panel()
        body.setContentsMargins(14, 7, 14, 10)
        self.monitor = MonitorPanel()
        self.monitor.toggle.clicked.connect(self.toggle_monitor)
        body.addWidget(self.monitor)
        layout.addWidget(holder, 6)

    def set_manual(self, active):
        self.options.setVisible(active)
        self.method.setVisible(active)
        self.auto_label.setVisible(not active)
        self.manual.setText("Automático" if active else "Personalizar")
        if not active:
            self.server.setCurrentIndex(0)
            if self.server.isEditable():
                self.server.setEditText(AUTO)
        if not self.worker:
            if not self.previous:
                self.lbl_info.setText(
                    "Busque por cidade, provedor ou ID. O servidor escolhido fica fixo."
                    if active
                    else AUTO_INFO
                )
            self.lbl_status.setText(self.ready_text())
            tone(self.lbl_status, "secondary")

    def ready_text(self):
        if not self.manual.isChecked():
            return "Clique em Iniciar teste. A verificação de conexão é automática."
        streams = self.config.get("speed_streams")
        if streams:
            return f"HTTPS paralelo · {streams}    /    Até 2 GB de dados por teste."
        return "Modo clássico   ·   Selecione o mesmo servidor nas duas ferramentas para comparar."

    def apply_method(self, index):
        streams = self.method.itemData(index)
        if self.worker or streams is None:
            self.method.setCurrentIndex(self.method.findData(self.config.get("speed_streams")))
            return
        self.manual.setChecked(True)
        try:
            self.config.set("speed_streams", streams)
        except OSError:
            self.method.setCurrentIndex(self.method.findData(self.config.get("speed_streams")))
            self.lbl_status.setText("Não foi possível salvar o método. Mantida a escolha anterior.")
            tone(self.lbl_status, "error")
            return
        self.lbl_status.setText("Próximo teste   ·   " + self.ready_text())
        tone(self.lbl_status, "secondary")

    def show_comparison(self):
        dialog = SpeedComparison(self)
        if dialog.exec() == QDialog.Accepted and dialog.requested_id:
            self.pin_id(dialog.requested_id)
        dialog.deleteLater()

    def last_id(self):
        key = str((self.previous or {}).get("server_id", ""))
        return key if key.isascii() and key.isdecimal() else ""

    def offer_last_id(self):
        key = self.last_id()
        visible = bool(key and self.server.currentIndex() == 0 and not self.network_changed)
        self.pin.setText("Fixar ID " + key)
        self.pin.setVisible(visible)

    def pin_server(self):
        self.pin_id(self.last_id())

    def pin_id(self, key):
        if self.worker is not None or not key.isascii() or not key.isdecimal():
            return
        self.manual.setChecked(True)
        if self.pending_server and self.pending_server.server_id == key:
            self.select_target(self.pending_server)
        elif not self.select_id(key):
            self.start_test(discovery=True, want_id=key)

    def select_id(self, key):
        for i in range(1, self.server.count()):
            if self.server.itemData(i).server_id == key:
                self.server.setCurrentIndex(i)
                self.lbl_status.setText(f"Servidor {key} selecionado. {self.ready_text()}")
                tone(self.lbl_status, "secondary")
                return True
        return False

    def select_target(self, item):
        if item is not None and self.worker is None:
            self.manual.setChecked(True)
            if not self.server.isEditable():
                self.load_servers([item])
            idx = next(
                (
                    i
                    for i in range(1, self.server.count())
                    if self.server.itemData(i).server_id == item.server_id
                ),
                None,
            )
            if idx is None:
                self.server.addItem(f"{item.name} · {item.sponsor} · ID {item.server_id}", item)
                idx = self.server.count() - 1
                self.server.setItemData(idx, search_key(self.server.itemText(idx)), ServerCompleter.role)
            self.server.setCurrentIndex(idx)
            self.lbl_status.setText(f"Servidor {item.server_id} selecionado. {self.ready_text()}")
            tone(self.lbl_status, "secondary")
            self.pin.hide()

    def set_diagnostic(self, attempts):
        self.attempts = attempts
        self.attempt_time = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        self.diagnose.setVisible(bool(attempts))

    def diagnostic_note(self):
        last = self.attempts[-1]
        if last.phase == "Resultado":
            if last.server_id == "CF":
                return "A medição usou a Cloudflare em TCP 443. A rota é diferente da rota do provedor regional."
            if any(not a.success for a in self.attempts):
                return "A medição usou um servidor compatível. Uma falha isolada não identifica bloqueio do roteador ou da operadora."
            return "A porta indicada respondeu ao teste HTTPS de download e upload."
        if last.phase == "Seleção automática":
            return "Verifique as etapas acima. Um tempo esgotado não determina onde ocorreu a falha."
        if last.success:
            return (
                "O servidor aceitou as duas amostras. Um teste completo pode ter um resultado diferente."
            )
        return suggestion(last.reason)

    def diagnostic_text(self):
        if not self.attempts:
            return ""
        lines = [f"Network Diagnostic Suite {APP_VERSION}    /    {self.attempt_time}"]
        lines.extend(a.detail() for a in self.attempts)
        lines.append(self.diagnostic_note())
        if self.attempts[-1].phase == "Resultado" and self.previous:
            lines.extend(self.transfer_summary(self.previous))
        if self.last_id() and self.attempts[-1].phase != "Resultado":
            lines.append(f"Os mostradores preservam o resultado anterior do ID {self.last_id()}.")
        return "\n\n".join(lines)

    def diagnostic_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Diagnóstico de velocidade")
        dialog.setMinimumWidth(640)
        body = QVBoxLayout(dialog)
        body.setContentsMargins(22, 18, 22, 18)
        body.setSpacing(10)
        body.addWidget(label("Diagnóstico da última tentativa", "section"))
        body.addWidget(label(f"{self.attempt_time}    /    {self.attempts[-1].mode}"))
        if self.region_note:
            region = label(self.region_note)
            region.setWordWrap(True)
            body.addWidget(region)
        box, rows = panel()
        rows.setContentsMargins(14, 12, 14, 12)
        for attempt in self.attempts:
            line = label(attempt.line())
            line.setWordWrap(True)
            line.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
            tone(line, "good" if attempt.success else "warning")
            rows.addWidget(line)
            if attempt.count:
                rows.addWidget(label(attempt.detail().splitlines()[-1], "meta"))
        if len(self.attempts) > 4:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setMaximumHeight(250)
            scroll.setWidget(box)
            body.addWidget(scroll)
        else:
            body.addWidget(box)
        note = label(self.diagnostic_note())
        note.setWordWrap(True)
        body.addWidget(note)
        if self.last_id() and self.attempts[-1].phase != "Resultado":
            body.addWidget(
                label(f"Última medição válida nos mostradores    ·    ID {self.last_id()}", "meta")
            )
        controls = QHBoxLayout()
        copy = QPushButton("Copiar diagnóstico")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.diagnostic_text()))
        copy.clicked.connect(lambda: copy.setText("Copiado"))
        controls.addWidget(copy)
        controls.addStretch()
        if (
            self.pending_server
            and self.pending_server.server_id.isdecimal()
            and self.pending_server.server_id == self.attempts[-1].server_id
        ):
            if self.server.currentData() != self.pending_server:
                use = QPushButton(f"Fixar ID {self.pending_server.server_id}")
                use.clicked.connect(dialog.accept)
                controls.addWidget(use)
            if not self.attempts[-1].success:
                again = QPushButton("Repetir verificação" if self.was_check else "Repetir teste")
                again.setProperty("primary", True)
                again.setToolTip(f"Usar o ID {self.pending_server.server_id} nesta tentativa.")
                again.clicked.connect(lambda: dialog.done(2))
                controls.addWidget(again)
        close = QPushButton("Fechar")
        close.setDefault(True)
        close.clicked.connect(dialog.reject)
        controls.addWidget(close)
        body.addLayout(controls)
        return dialog

    def show_diagnostic(self):
        if not self.attempts or self.worker:
            return
        dialog = self.diagnostic_dialog()
        result = dialog.exec()
        dialog.deleteLater()
        if result in (QDialog.Accepted, 2) and self.pending_server:
            item = self.pending_server
            self.select_target(item)
            if result == 2 and self.server.currentData() == item:
                self.start_test(check_only=self.was_check)

    def checked_server(self, item):
        if self.cancelling:
            return
        self._restore_previous()
        if not self.previous:
            self.lbl_info.setText(f"{item.sponsor} · {item.name} · ID {item.server_id}")
        hint = " Abra Diagnóstico para fixar o ID." if self.server.currentIndex() == 0 else ""
        self.lbl_status.setText(
            f"ID {item.server_id}   ·   Amostras de download e upload HTTPS confirmadas." + hint
        )
        tone(self.lbl_status, "good")

    def settings(self):
        dialog = MeasurementSettings(self)
        if dialog.exec() == QDialog.Accepted:
            self.monitor.describe()
            self.method.setCurrentIndex(self.method.findData(self.config.get("speed_streams")))
            self.lbl_status.setText(self.ready_text())
            tone(self.lbl_status, "secondary")
        dialog.deleteLater()

    def toggle_monitor(self):
        if self.monitor_worker is not None:
            self.monitor.toggle.setEnabled(False)
            self.monitor_worker.stop()
            return
        worker = self.monitor.start()
        self.settings_btn.setEnabled(False)
        self.monitor_worker = worker
        worker.finished.connect(self._monitor_done)
        worker.start()

    def _monitor_done(self):
        self.monitor.finish()
        self.monitor_worker = None
        self.settings_btn.setEnabled(not (self.worker and self.worker.isRunning()))

    def show_details(self):
        data = self.previous
        if not data:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Última medição válida")
        dialog.setMinimumWidth(620)
        cols = QVBoxLayout(dialog)
        cols.setContentsMargins(22, 18, 22, 18)
        cols.setSpacing(14)
        cols.addWidget(
            label(
                data["server"]
                if data.get("historical")
                else f"{data['server']} · {data['location']} · ID {data['server_id']}",
                "section",
            )
        )
        date = data["timestamp"].replace("T", " ")
        cols.addWidget(
            label(
                f"{date}    /    Histórico    /    {data.get('transport', '—')}"
                if data.get("historical")
                else f"{date}    /    {data.get('transport', 'HTTPS')}    /    {data.get('interface') or '—'}"
            )
        )
        graph = LatencyPanel()
        graph.show_report(data.get("latency"))
        cols.addWidget(graph)
        for text in [
            data.get("diagnosis", ""),
            data.get("region_note", ""),
            *self.transfer_summary(data),
            "Jitter e perda dos mostradores são medidos em repouso. O gráfico inferior usa um destino independente.",
        ]:
            paragraph = label(text)
            paragraph.setWordWrap(True)
            cols.addWidget(paragraph)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Fechar")
        buttons.rejected.connect(dialog.reject)
        cols.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()

    def set_interface(self, name, address):
        identity = (name, address)
        if self.network and identity != self.network:
            self.references.clear()
            self.batch.clear()
            self.batch_key = None
            self.series.clear()
            self.copy.setEnabled(False)
            if self.worker and self.worker.isRunning() and not self.worker.discovery:
                self.network_changed = True
                self.stop_test()
        self.network = identity

    def _remember(self, data):
        key = (data["server_id"], data["server"], data["location"], data.get("transport"), self.network)
        if self.batch_key != key or not self.network or not self.network[0]:
            self.batch.clear()
        self.batch_key = key
        self.batch.append(data)
        self.copy.setEnabled(True)
        if len(self.batch) < 3:
            self.series.setText(
                f"{len(self.batch)} de 3 testes para a mediana"
                if self.network and self.network[0]
                else "Interface indisponível"
            )
        else:
            values = [
                metric(median(d[k] for d in self.batch), "Mbps", 2) for k in ("down_mbps", "up_mbps")
            ]
            self.series.setText(f"Mediana de 3   ↓ {values[0]}    ↑ {values[1]}")

    @staticmethod
    def transfer_summary(data):
        lines = []
        if data.get("skipped_ids"):
            lines.append(
                "Falha na verificação HTTPS   ·   "
                + ", ".join("ID " + key for key in data["skipped_ids"])
            )
        if data.get("details"):
            lines.append(data["details"])
        return lines

    def copy_batch(self):
        if not self.batch:
            return
        lines = []
        for entry in self.batch:
            r = entry["latency"]
            lines.append(
                f"{entry['timestamp']}  ·  Servidor {entry['server_id']}  ·  {entry.get('transport', 'HTTPS')}  ·  Download {entry['download']}  ·  Upload {entry['upload']}"
            )
            lines.append(
                "ICMP (repouso / download / upload)  "
                + " / ".join(
                    f"{metric(p.ms)} ({p.count} respostas)" for p in (r.idle, r.download, r.upload)
                )
            )
            lines.append(f"Jitter {entry['jitter']}  ·  Perda ICMP {entry['loss']}")
            lines.extend(self.transfer_summary(entry))
        if len(self.batch) == 3:
            lines.append(self.series.text())
        QApplication.clipboard().setText("\n".join(lines))
        self.lbl_status.setText("Medições copiadas")
        tone(self.lbl_status, "good")

    def _reset_values(self):
        for g in self.cards.values():
            g.set_value(None)
        self.latency_text.setText("Ping ICMP   —     ·     Download   —     ·     Upload   —")

    def _reading(self, key, value):
        if not self.cancelling:
            self.cards[key].set_value(value)

    def _server_decided(self, item):
        if not self.cancelling:
            self.pending_server = item
            self.lbl_info.setText(f"Servidor   {item.sponsor} · {item.name} · ID {item.server_id}")

    def start_test(self, discovery=False, *, check_only=False, want_id=""):
        if self.worker is not None:
            return
        if self.lan_busy():
            self.lbl_status.setText("Aguarde o fim da medição em Rede local.")
            tone(self.lbl_status, "warning")
            return
        if discovery or check_only or self.server.currentIndex() != 0:
            self.manual.setChecked(True)
        if not discovery and self.server.isEditable():
            query = search_key(self.server.currentText())
            index = self.server.findText(self.server.currentText())
            if index < 0:
                matches = [
                    i
                    for i in range(1, self.server.count())
                    if query and query in search_key(self.server.itemText(i))
                ]
                exact = [i for i in matches if self.server.itemData(i).server_id == query]
                choice = exact if query.isdecimal() else matches
                if len(choice) != 1:
                    self.show_error("Selecione um servidor da lista ou escolha Automático.")
                    return
                index = choice[0]
            self.server.setCurrentIndex(index)
        self.cancelling = False
        self.network_changed = False
        self.was_check = check_only
        if discovery and not want_id:
            query = self.server.currentText().strip()
            if query.isascii() and query.isdecimal():
                want_id = query
            elif self.server.currentData():
                want_id = self.server.currentData().server_id
        self.want_id = want_id
        self.set_diagnostic(())
        self.region_note = ""
        self.diagnose.setEnabled(False)
        self.probe_btn.setEnabled(False)
        self.pending_server = None
        self.pin.hide()
        self.compare.setEnabled(False)
        self.method.setEnabled(False)
        self.manual.setEnabled(False)
        self.btn_start.hide()
        self.btn_stop.show()
        self.btn_stop.setEnabled(True)
        for widget in (self.server, self.btn_servers, self.copy, self.settings_btn, self.details_btn):
            widget.setEnabled(False)
        if not discovery and not check_only:
            self.series.hide()
            self._reset_values()
        self.lbl_info.setToolTip("")
        self.lbl_info.setText(
            "Consulta de servidores"
            if discovery
            else (
                self.server.currentText()
                if self.manual.isChecked()
                else "Buscando a melhor opção regional…"
            )
        )
        self.lbl_status.setText("Preparando…")
        tone(self.lbl_status, "secondary")
        worker = SpeedtestWorker(None if discovery else self.server.currentData(), discovery)
        worker.check_only = check_only
        worker.diagnostics.connect(self.set_diagnostic)
        worker.checked.connect(self.checked_server)
        worker.save_history = self.config.get("save_speed")
        worker.automatic = not self.manual.isChecked()
        worker.streams = 8 if worker.automatic else self.config.get("speed_streams")
        if worker.automatic and self.config.get("save_speed"):
            # O ID é comparado apenas com o catálogo. Nenhum endereço do histórico é reutilizado.
            known = [
                r
                for r in self.saved_records[:20]
                if str(r.get("server_id", "")).isdecimal()
                and isinstance(r.get("ping_ms"), (int, float))
                and 0 <= r["ping_ms"] < 1000
            ]
            if known:
                worker.recent_id = str(min(known, key=lambda r: r["ping_ms"])["server_id"])
        worker.transfer_service.persistent = self.config.get("persistent_https")
        self.worker = worker
        worker.progress_msg.connect(self.update_status_msg)
        worker.selected_server.connect(self._server_decided)
        worker.reading.connect(self._reading)
        worker.result.connect(self.populate_results)
        worker.servers_found.connect(self.load_servers)
        worker.error.connect(self.show_error)
        worker.finished.connect(self.on_test_finished)
        worker.start()

    def load_servers(self, servers):
        if self.cancelling:
            return
        self.manual.setChecked(True)
        self.server.setEditable(True)
        self.server.setInsertPolicy(QComboBox.NoInsert)
        self.server.clear()
        self.server.addItem(AUTO, None)
        for item in servers:
            suffix = f" · ≈ {item.distance:.0f} km" if isfinite(item.distance) else ""
            self.server.addItem(f"{item.name} · {item.sponsor} · ID {item.server_id}{suffix}", item)
        for i in range(self.server.count()):
            self.server.setItemData(i, search_key(self.server.itemText(i)), ServerCompleter.role)
        self.server.setCompleter(self.suggestions)
        self.server.setCurrentIndex(0)
        self.server.lineEdit().selectAll()
        if self.previous:
            self._restore_previous()
        else:
            self.lbl_info.setText(
                "Digite a cidade, o provedor ou o ID do servidor. A distância é uma estimativa por IP."
            )
        if self.want_id:
            if not self.select_id(self.want_id):
                self.server.setCurrentIndex(-1)
                self.server.setEditText(self.want_id)
                self.lbl_status.setText(
                    f"ID {self.want_id} ausente do catálogo atual. Nenhum teste foi iniciado."
                )
                tone(self.lbl_status, "warning")
            return
        self.lbl_status.setText(
            f"{len(servers)} servidores encontrados. Busque por cidade, provedor ou ID."
        )
        tone(self.lbl_status, "secondary")

    def stop_test(self):
        if self.worker and self.worker.isRunning():
            self.cancelling = True
            self.btn_stop.setEnabled(False)
            self.lbl_status.setText("Cancelando…")
            self.worker.stop()

    def update_status_msg(self, text):
        if not self.cancelling:
            self.lbl_status.setText(text)

    def populate_results(self, data, *, restore=False):
        if self.cancelling:
            return
        if not restore and data.get("latency"):
            data = dict(data, interface=self.network[0] if self.network else "")
            self._remember(data)
        self.previous = data
        self.series.setVisible(bool(self.batch))
        self.details_btn.setEnabled(True)
        for key, gauge in self.cards.items():
            gauge.set_value(
                data.get(
                    {
                        "download": "down_mbps",
                        "upload": "up_mbps",
                        "jitter": "jitter_ms",
                        "loss": "loss_pct",
                    }[key]
                )
            )
        r = data.get("latency")
        if data.get("historical"):
            if self.worker is None:
                self.offer_last_id()
            self.lbl_info.setText("Histórico   ·   " + data["server"])
            self.lbl_info.setToolTip("")
            self.lbl_status.setText("Último teste salvo   ·   " + data["saved_date"])
            tone(self.lbl_status, "secondary")
            self.latency_text.setText("Ping médio   " + metric(data.get("ping_ms")))
            if r:
                self.latency_text.setText(
                    f"Ping ICMP   {metric(r.idle.ms)}     ·     Download   {metric(r.download.ms)}     ·     Upload   {metric(r.upload.ms)}"
                )
            return
        if not restore and data.get("saved"):
            self.recorded.emit()
        if r:
            self.latency_text.setText(
                f"Ping ICMP   {metric(r.idle.ms)}     ·     Download   {metric(r.download.ms)}     ·     Upload   {metric(r.upload.ms)}"
            )
        self.lbl_info.setText(
            f"{data.get('interface') or '—'}    /    {data['server']} · {data['location']} · ID {data.get('server_id', '—')}    /    {data.get('transport', 'HTTPS')}"
        )
        if data.get("port"):
            self.lbl_info.setText(self.lbl_info.text() + f" · TCP {data['port']}")
        self.lbl_info.setToolTip(
            f"Provedor   {data.get('isp', '—')}\nDistância estimada   {data.get('distance', '—')}\n{data.get('region_note', '')}"
        )
        saved = data.get("saved", True)
        self.lbl_status.setText(
            (
                "Teste concluído. "
                if saved
                else "Somente nesta sessão. "
                if saved is None
                else "Histórico indisponível. "
            )
            + data.get("diagnosis", "")
        )
        if data.get("server_id") == "CF" and not restore:
            self.lbl_status.setText(
                "Cloudflare · TCP 443. Sem servidor regional compatível. " + self.lbl_status.text()
            )
        elif data.get("skipped_ids") and not restore:
            ids = " e ".join("ID " + key for key in data["skipped_ids"])
            message = f"Falha HTTPS ({ids}). Teste concluído no ID {data['server_id']}."
            if saved is not True or data.get("alert"):
                message += " " + self.lbl_status.text().removeprefix("Teste concluído. ")
            self.lbl_status.setText(message)
        tone(
            self.lbl_status,
            "good"
            if saved is not False and not data.get("alert") and not data.get("skipped_ids")
            else "warning",
        )

    def discard_history(self):
        if self.worker:
            return
        self.batch.clear()
        self.batch_key = None
        self.references.clear()
        self.saved_records.clear()
        self.set_diagnostic(())
        self.pin.hide()
        self.pending_server = None
        self.region_note = ""
        self.previous = None
        self.copy.setEnabled(False)
        self.details_btn.setEnabled(False)
        self.series.hide()
        self._reset_values()
        self.lbl_info.setText(
            "Selecione um servidor ou use o modo automático." if self.manual.isChecked() else AUTO_INFO
        )
        self.lbl_info.setToolTip("")
        self.lbl_status.setText("Histórico de velocidade limpo.")
        tone(self.lbl_status, "secondary")

    def _restore_previous(self):
        if not self.previous:
            self._reset_values()
            return
        self.populate_results(self.previous, restore=True)
        date = self.previous.get("saved_date", "")
        if date:
            self.lbl_info.setText(f"Último teste válido   ·   {date}   ·   {self.previous['server']}")
        else:
            self.lbl_info.setText("Último teste válido   ·   " + self.lbl_info.text())

    def show_error(self, msg):
        if not self.cancelling:
            self._restore_previous()
            self.lbl_status.setText(msg)
            tone(self.lbl_status, "error")

    def on_test_finished(self):
        if self.cancelling:
            self.cancelling = False
            self._restore_previous()
            tone(self.lbl_status, "secondary")
            self.lbl_status.setText(
                "A rede mudou. Repita o teste na nova conexão."
                if self.network_changed
                else "Teste cancelado"
            )
        self.copy.setEnabled(bool(self.batch))
        self.details_btn.setEnabled(bool(self.previous))
        self.series.setVisible(bool(self.batch))
        self.settings_btn.setEnabled(self.monitor_worker is None)
        self.server.setEnabled(True)
        self.btn_servers.setEnabled(True)
        self.compare.setEnabled(True)
        if self.worker and isinstance(self.worker.region_note, str):
            self.region_note = self.worker.region_note
        self.method.setEnabled(True)
        self.manual.setEnabled(True)
        self.probe_btn.setEnabled(True)
        self.diagnose.setEnabled(True)
        if self.want_id and self.server.currentIndex() == 0 and not self.network_changed:
            # Uma consulta interrompida também não deve transformar um ID solicitado em Automático.
            self.server.setEditable(True)
            self.server.setInsertPolicy(QComboBox.NoInsert)
            self.server.setCurrentIndex(-1)
            self.server.setEditText(self.want_id)
        self.offer_last_id()
        self.want_id = ""
        self.btn_start.show()
        self.btn_stop.hide()
        if self.worker and self.worker.discovery and self.server.isEditable():
            self.server.setFocus()
            self.server.lineEdit().selectAll()
        self.worker = None
