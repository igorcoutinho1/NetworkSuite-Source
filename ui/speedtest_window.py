from collections import deque
from statistics import median

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.dashboard import Metric, panel
from ui.latency_panel import LatencyPanel
from utils.theme import label, tone
from workers.speedtest_worker import SpeedtestWorker, metric


class SpeedtestWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.cancelling = False
        self.previous = None
        self.network = None
        self.batch = deque(maxlen=3)
        self.batch_key = None
        self.network_changed = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Teste de velocidade", "title"))
        row = QHBoxLayout()
        self.server = QComboBox()
        self.server.setAccessibleName("Servidor de teste")
        self.server.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.server.setMinimumContentsLength(16)
        self.server.addItem("Automático · menor latência entre servidores próximos", None)
        self.btn_servers = QPushButton("Buscar servidores")
        self.btn_servers.clicked.connect(lambda: self.start_test(True))
        row.addWidget(self.server, 1)
        row.addWidget(self.btn_servers)
        layout.addLayout(row)
        self.lbl_info = label("A localização estimada pelo IP pode diferir da sua cidade.")
        self.lbl_info.setWordWrap(True)
        layout.addWidget(self.lbl_info)
        group, body = panel()
        body.setSpacing(14)
        self.cards = {}
        strip = QHBoxLayout()
        for key, title in (
            ("download", "Download"),
            ("upload", "Upload"),
            ("jitter", "Jitter em repouso"),
            ("loss", "Perda ICMP em repouso"),
        ):
            card = Metric(title)
            rate = key in ("download", "upload")
            if rate:
                tone(card.lbl_title, "info" if key == "download" else "upload")
            else:
                card.lbl_value.setObjectName("reading")
            self.cards[key] = card
            strip.addWidget(card, 5 if rate else 4)
        body.addLayout(strip)
        self.latencies = LatencyPanel()
        body.addWidget(self.latencies)
        self.diagnosis = label("")
        self.diagnosis.setWordWrap(True)
        self.diagnosis.hide()
        body.addWidget(self.diagnosis)
        layout.addWidget(group)
        self.details = label("", "meta")
        self.details.setWordWrap(True)
        self.details.hide()
        layout.addWidget(self.details)
        self.lbl_status = label("Pronto para medir")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)
        controls = QHBoxLayout()
        self.btn_start = QPushButton("Iniciar teste")
        self.btn_stop = QPushButton("Cancelar")
        self.btn_stop.setEnabled(False)
        self.btn_start.clicked.connect(lambda: self.start_test(False))
        self.btn_stop.clicked.connect(self.stop_test)
        controls.addWidget(self.btn_start)
        controls.addWidget(self.btn_stop)
        self.copy = QPushButton("Copiar medições")
        self.copy.setToolTip(
            "Copia até três medições consecutivas do mesmo servidor e interface, sem o IP do usuário."
        )
        self.copy.setEnabled(False)
        self.copy.clicked.connect(self.copy_batch)
        controls.addStretch()
        self.series = label("", "meta")
        self.series.setWordWrap(False)
        controls.addWidget(self.series)
        controls.addWidget(self.copy)
        layout.addLayout(controls)
        self.note = note = label(
            "O teste consome dados. Para comparar com o Speedtest.net, repita no mesmo servidor e na mesma conexão.",
            "meta",
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()

    def set_interface(self, name, address):
        identity = (name, address)
        if self.network and identity != self.network:
            self.batch.clear()
            self.batch_key = None
            self.series.clear()
            self.copy.setEnabled(False)
            if self.worker and self.worker.isRunning() and not self.worker.discovery:
                self.network_changed = True
                self.stop_test()
        self.network = identity

    def _remember(self, data):
        key = (data["server_id"], data["server"], data["location"], self.network)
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
                f"{entry['timestamp']}  ·  Servidor {entry['server_id']}  ·  Download {entry['download']}  ·  Upload {entry['upload']}"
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

    def start_test(self, discovery=False):
        if self.worker and self.worker.isRunning():
            return
        if not discovery and self.server.isEditable():
            index = self.server.findText(self.server.currentText())
            if index < 0:
                self.show_error("Selecione um servidor da lista ou escolha Automático.")
                return
            self.server.setCurrentIndex(index)
        self.cancelling = False
        for control in (self.btn_start, self.server, self.btn_servers):
            control.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress_bar.setValue(0)
        tone(self.lbl_status, "secondary")
        self.network_changed = False
        self.details.hide()
        self.latencies.show_report()
        self.diagnosis.hide()
        self.copy.setEnabled(False)
        self.series.hide()
        self.note.show()
        for card in self.cards.values():
            card.set_value("—")
        self.lbl_info.setText("Consulta de servidores" if discovery else self.server.currentText())
        worker = SpeedtestWorker(None if discovery else self.server.currentData(), discovery)
        self.worker = worker
        worker.progress_msg.connect(self.update_status_msg)
        worker.progress_val.connect(self.progress_bar.setValue)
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
        self.server.addItem("Automático · menor latência entre servidores próximos", None)
        for item in servers:
            self.server.addItem(
                f"{item.name} · {item.sponsor} · {item.distance:.0f} km · ID {item.server_id}", item
            )
        self.server.completer().setFilterMode(Qt.MatchContains)
        self.server.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.server.setCurrentIndex(0)
        self.lbl_info.setText("Digite a cidade, o nome do servidor ou o ID e escolha uma opção.")
        self.lbl_status.setText(f"{len(servers)} servidores encontrados")
        self.progress_bar.setValue(0)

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
        self.latencies.show_report(data.get("latency"))
        self.diagnosis.setText(data.get("diagnosis", ""))
        self.diagnosis.setVisible(bool(self.diagnosis.text()))
        self.series.show()
        self.note.hide()
        self.details.setText(data.get("details", ""))
        self.details.setVisible(bool(self.details.text()))
        for key, card in self.cards.items():
            card.set_value(data.get(key, "—"))
        self.lbl_info.setText(
            f"Interface   {data.get('interface') or '—'}     ·     Provedor   {data['isp']}\nServidor   {data['server']} · {data['location']} · {data['distance']} · ID {data.get('server_id', '—')}"
        )
        saved = data.get("saved", True)
        tone(self.lbl_status, "good" if saved else "warning")
        self.lbl_status.setText(
            "Teste concluído" if saved else "Teste concluído. Histórico local indisponível."
        )

    def _restore_previous(self):
        if not self.previous:
            return
        self.populate_results(self.previous, restore=True)
        self.lbl_info.setText("Último teste válido   ·   " + self.lbl_info.text())

    def show_error(self, msg):
        if not self.cancelling:
            self._restore_previous()
            self.lbl_status.setText(msg)
            self.progress_bar.setValue(0)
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
            self.progress_bar.setValue(0)
        self.copy.setEnabled(bool(self.batch))
        self.series.setVisible(bool(self.batch))
        for control in (self.btn_start, self.server, self.btn_servers):
            control.setEnabled(True)
        self.btn_stop.setEnabled(False)
