import unicodedata
from collections import deque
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
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from ui.dashboard import panel
from ui.latency_panel import LatencyPanel
from ui.speed_charts import Gauge
from ui.speed_comparison import SpeedComparison
from ui.speed_monitor import MeasurementSettings, MonitorPanel
from utils.theme import label, tone
from workers.speedtest_worker import SpeedtestWorker, metric

AUTO = "Automático · menor latência entre servidores próximos"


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
        self.cancelling = False
        self.previous = None
        self.saved_records = []
        self.references = {}
        self.pending_server = None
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
        row.addWidget(self.server, 1)
        self.pin = QPushButton("Fixar servidor")
        self.pin.setToolTip("Selecionar o servidor automático para repetir a medição")
        self.pin.hide()
        self.pin.clicked.connect(self.pin_server)
        self.server.currentIndexChanged.connect(lambda: self.pin.hide())
        row.addWidget(self.pin)
        row.addWidget(self.btn_servers)
        row.addWidget(self.btn_start)
        row.addWidget(self.btn_stop)
        layout.addLayout(row)
        self.lbl_info = label(
            "O teste consome dados. Para comparar, selecione o mesmo servidor usado no Speedtest.net."
        )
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
        layout.addWidget(self.lbl_status)
        holder, body = panel()
        body.setContentsMargins(14, 7, 14, 10)
        self.monitor = MonitorPanel()
        self.monitor.toggle.clicked.connect(self.toggle_monitor)
        body.addWidget(self.monitor)
        layout.addWidget(holder, 6)

    def ready_text(self):
        streams = self.config.get("speed_streams")
        if streams:
            return f"HTTPS paralelo · {streams}    /    Até 2 GB de dados por teste."
        return "Modo clássico   ·   Selecione o modo paralelo em Ajustes."

    def show_comparison(self):
        dialog = SpeedComparison(self)
        dialog.exec()
        dialog.deleteLater()

    def pin_server(self):
        if self.pending_server and self.worker is None:
            item = self.pending_server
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

    def settings(self):
        dialog = MeasurementSettings(self)
        if dialog.exec() == QDialog.Accepted:
            self.monitor.describe()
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
            data.get("details", ""),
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

    def start_test(self, discovery=False):
        if self.worker is not None:
            return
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
        self.pending_server = None
        self.pin.hide()
        self.compare.setEnabled(False)
        self.btn_start.hide()
        self.btn_stop.show()
        self.btn_stop.setEnabled(True)
        for widget in (self.server, self.btn_servers, self.copy, self.settings_btn, self.details_btn):
            widget.setEnabled(False)
        if not discovery:
            self.series.hide()
            self._reset_values()
        self.lbl_info.setToolTip("")
        self.lbl_info.setText("Consulta de servidores" if discovery else self.server.currentText())
        self.lbl_status.setText("Preparando…")
        tone(self.lbl_status, "secondary")
        worker = SpeedtestWorker(None if discovery else self.server.currentData(), discovery)
        worker.save_history = self.config.get("save_speed")
        worker.streams = self.config.get("speed_streams")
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
        self.server.setEditable(True)
        self.server.setInsertPolicy(QComboBox.NoInsert)
        self.server.clear()
        self.server.addItem(AUTO, None)
        for item in servers:
            self.server.addItem(
                f"{item.name} · {item.sponsor} · ID {item.server_id} · ≈ {item.distance:.0f} km", item
            )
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
        self.lbl_info.setToolTip(
            f"Provedor   {data.get('isp', '—')}\nDistância estimada   {data.get('distance', '—')}"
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
        tone(self.lbl_status, "good" if saved is not False and not data.get("alert") else "warning")

    def discard_history(self):
        if self.worker:
            return
        self.batch.clear()
        self.batch_key = None
        self.references.clear()
        self.saved_records.clear()
        self.pin.hide()
        self.pending_server = None
        self.previous = None
        self.copy.setEnabled(False)
        self.details_btn.setEnabled(False)
        self.series.hide()
        self._reset_values()
        self.lbl_info.setText("Selecione um servidor ou use o modo automático.")
        self.lbl_info.setToolTip("")
        self.lbl_status.setText("Histórico de velocidade limpo.")
        tone(self.lbl_status, "secondary")

    def _restore_previous(self):
        if not self.previous:
            self._reset_values()
            return
        self.populate_results(self.previous, restore=True)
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
        if (
            self.pending_server
            and self.previous
            and self.server.currentIndex() == 0
            and self.previous.get("server_id") == self.pending_server.server_id
            and not self.network_changed
        ):
            self.pin.setText("Fixar ID " + self.pending_server.server_id)
            self.pin.show()
        self.btn_start.show()
        self.btn_stop.hide()
        if self.worker and self.worker.discovery and self.server.isEditable():
            self.server.setFocus()
            self.server.lineEdit().selectAll()
        self.worker = None
