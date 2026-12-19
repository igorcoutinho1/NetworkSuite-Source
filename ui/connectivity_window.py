"""Diagnóstico IPv4. Cada coluna representa uma rodada, mesmo no modo manual."""

from collections import deque

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ui.dashboard import panel
from utils.theme import AMBER, BLUE, MINT, SUB, TEXT, icon, label, tone
from workers.connectivity_worker import (
    DOMAIN,
    EXTERNAL,
    HISTORY_LIMIT,
    INTERVAL,
    ConnectivityWorker,
)
from workers.ipv4_route import REFERENCE

NAMES = ("Gateway", "Internet 1", "Internet 2", "DNS")
METHODS = ("Ping ICMP", "TCP", "TCP", "Registro A")
TARGETS = ("Automático", *(f"{ip}:443" for ip in EXTERNAL), DOMAIN.rstrip("."))
COLORS = {True: MINT, False: AMBER, None: "#788494"}


def copy_text(row):
    description = row.diagnosis
    lines = [f"Conectividade IPv4  ·  {row.stamp.isoformat(timespec='seconds')}", description.title]
    for index, check in enumerate(row.checks):
        # O resumo omite gateway, interface, resolvedor e endereços do usuário.
        name = NAMES[index] + ("  " + row.targets[index] if index else "")
        lines.append(f"{name} ({METHODS[index]})   ·   {check.detail}   ·   {check.duration}")
    lines.append(description.guidance)
    return "\n".join(lines)


class HistoryStrip(QWidget):
    picked = Signal(int)

    def __init__(self, index, history):
        super().__init__()
        self.index = index
        self.history = history
        self.selected = None
        self.setMinimumSize(206, 34)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(f"Histórico de {NAMES[index]}. Use as setas para escolher uma rodada.")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        size = (self.width() - 4) / HISTORY_LIMIT
        width = max(2, size * 0.72)
        height = min(34, self.height() - 10)
        start = HISTORY_LIMIT - len(self.history)
        p.setPen(Qt.NoPen)
        for i in range(HISTORY_LIMIT):
            row = self.history[i - start] if i >= start else None
            color = COLORS[row.checks[self.index].ok] if row else "#303740"
            selected = row and row is self.selected
            h = height if row else 7
            x = 2 + (i + 0.5) * size
            rect = QRectF(x - width / 2, (self.height() - h) / 2, width, h)
            p.setBrush(QColor(color))
            p.drawRoundedRect(rect, 1.5, 1.5)
            if selected:
                p.setPen(QPen(QColor(TEXT), 1.3))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(rect.adjusted(-1, -3, 1, 3), 2, 2)
                p.setPen(Qt.NoPen)
        if self.hasFocus():
            p.setPen(QColor(BLUE))
            p.drawLine(1, self.height() - 1, self.width() - 1, self.height() - 1)
        p.end()

    def hit(self, x):
        cell = int((x - 2) * HISTORY_LIMIT / (self.width() - 4))
        index = cell - HISTORY_LIMIT + len(self.history)
        return index if 2 <= x < self.width() - 2 and 0 <= index < len(self.history) else None

    def mouseMoveEvent(self, event):
        i = self.hit(event.position().x())
        self.setCursor(Qt.PointingHandCursor if i is not None else Qt.ArrowCursor)
        if i is None:
            QToolTip.hideText()
            return
        item = self.history[i]
        check = item.checks[self.index]
        info = f"{item.stamp:%H:%M:%S}   ·   {NAMES[self.index]}   ·   {check.detail}   ·   {check.duration}"
        QToolTip.showText(event.globalPosition().toPoint(), info, self)

    def mousePressEvent(self, event):
        i = self.hit(event.position().x())
        if i is not None and event.button() == Qt.LeftButton:
            self.picked.emit(i)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if self.history and event.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End):
            last = len(self.history) - 1
            pos = next((i for i, x in enumerate(self.history) if x is self.selected), last)
            at = {Qt.Key_Left: pos - 1, Qt.Key_Right: pos + 1, Qt.Key_Home: 0, Qt.Key_End: last}[
                event.key()
            ]
            self.picked.emit(min(last, max(0, at)))
            return
        super().keyPressEvent(event)


class ConnectivityWindow(QWidget):
    recorded = Signal(object)
    cleared = Signal()
    open_dns = Signal()
    monitoring = Signal(bool)

    def __init__(self):
        super().__init__()
        self.worker = None
        self.history = deque(maxlen=HISTORY_LIMIT)
        self._restored = set()
        self.selected = None
        self.stopping = False
        self.error = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 16)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(label("Conectividade", "title"))
        top.addStretch()
        self.watch = QPushButton(f"Monitorar a cada {INTERVAL} s")
        self.watch.setToolTip("Continua ao trocar de tela. Clique em Parar para encerrar.")
        self.watch.clicked.connect(lambda: self.start(True))
        self.btn_start = QPushButton("Verificar agora")
        self.btn_start.clicked.connect(lambda: self.start(False))
        self.stop_button = QPushButton("Parar")
        self.stop_button.clicked.connect(self.stop)
        self.stop_button.hide()
        for button in (self.watch, self.btn_start, self.stop_button):
            top.addWidget(button)
        layout.addLayout(top)
        self.info = label(
            "Verifique a rede local, o acesso por IP e a resolução de nomes na mesma rodada."
        )
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        box, body = panel()
        body.setContentsMargins(18, 12, 18, 12)
        body.setSpacing(8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(5)
        grid.setColumnStretch(3, 1)
        for i, heading in enumerate(("Verificação", "Resultado", "Tempo")):
            grid.addWidget(label(heading, "meta"), 0, i)
        self.count = label(f"Histórico   ·   até {HISTORY_LIMIT} rodadas", "meta")
        grid.addWidget(self.count, 0, 3)
        grid.setColumnMinimumWidth(0, 174)
        grid.setColumnMinimumWidth(1, 144)
        grid.setColumnMinimumWidth(2, 74)
        self.fields = []
        for i, (name, symbol) in enumerate(
            zip(NAMES, ("connectivity", "globe", "globe", "nslookup"), strict=True)
        ):
            line = i * 2 + 2
            border = QFrame()
            border.setObjectName("divider")
            border.setFixedHeight(1)
            grid.addWidget(border, line - 1, 0, 1, 4)
            target = label(TARGETS[i], "meta")
            title = label(name, "section")
            glyph = label("")
            glyph.setPixmap(icon(symbol).pixmap(21, 21))
            group = QHBoxLayout()
            group.setSpacing(10)
            group.addWidget(glyph)
            captions = QVBoxLayout()
            captions.setSpacing(4)
            captions.addStretch()
            captions.addWidget(title)
            captions.addWidget(target)
            captions.addStretch()
            group.addLayout(captions, 1)
            grid.addLayout(group, line, 0)
            result = label("—", "value")
            duration = label("—", "value")
            strip = HistoryStrip(i, self.history)
            strip.picked.connect(self.select)
            grid.addWidget(result, line, 1)
            grid.addWidget(duration, line, 2)
            grid.addWidget(strip, line, 3)
            grid.setRowStretch(line, 1)
            self.fields.append((target, result, duration, strip))
        body.addLayout(grid, 1)
        legend = QHBoxLayout()
        for name, color in (("Respondeu", MINT), ("Falhou", AMBER), ("Inconclusivo", SUB)):
            spot = label("■")
            spot.setStyleSheet(f"color:{color}")
            legend.addWidget(spot)
            legend.addWidget(label(name, "meta"))
            legend.addSpacing(8)
        legend.addStretch()
        self.hint = label("Cada coluna representa uma rodada.", "meta")
        legend.addWidget(self.hint)
        body.addLayout(legend)
        layout.addWidget(box, 1)
        verdict, body = panel()
        body.setContentsMargins(18, 12, 18, 12)
        bar = QHBoxLayout()
        self.title = label("Antes de verificar", "section")
        self.title.setWordWrap(True)
        self.stamp = label("", "meta")
        bar.addWidget(self.title, 1)
        bar.addWidget(self.stamp)
        body.addLayout(bar)
        self.explanation = label(
            f"O teste usa ping no gateway da rota para {REFERENCE}, conexões TCP na porta 443 dos dois IPs e uma consulta a {DOMAIN.rstrip('.')} com o DNS configurado."
        )
        self.explanation.setWordWrap(True)
        body.addWidget(self.explanation)
        layout.addWidget(verdict)
        actions = QHBoxLayout()
        self.status = label("Histórico mantido apenas nesta janela.", "meta")
        self.status.setWordWrap(True)
        actions.addWidget(self.status, 1)
        self.dns_button = QPushButton("Abrir Consulta DNS")
        self.dns_button.setToolTip("Abre a ferramenta sem iniciar outra consulta.")
        self.dns_button.clicked.connect(lambda: self.open_dns.emit())
        self.dns_button.hide()
        actions.addWidget(self.dns_button)
        self.follow = QPushButton("Ver mais recente")
        self.follow.clicked.connect(self.latest)
        self.follow.hide()
        self.clear_button = QPushButton("Limpar")
        self.clear_button.clicked.connect(self.clear)
        self.copy = QPushButton("Copiar resumo")
        self.copy.setToolTip("Copia a rodada exibida sem os endereços locais e o nome da interface.")
        self.copy.clicked.connect(self.copy_current)
        for widget in (self.follow, self.clear_button, self.copy):
            actions.addWidget(widget)
        self.copy.setEnabled(False)
        self.clear_button.setEnabled(False)
        layout.addLayout(actions)
        self.intro = self.explanation.text()

    def start(self, continuous):
        if self.worker is not None:
            return
        self.latest()
        self.stopping = self.error = False
        self.btn_start.hide()
        self.watch.hide()
        self.stop_button.show()
        self.stop_button.setEnabled(True)
        self.clear_button.setEnabled(False)
        self.info.setText(
            "Monitoramento ativo   ·   Uma rodada a cada 5 segundos"
            if continuous
            else "Verificação em andamento…"
        )
        self.status.setText("Verificações em andamento…")
        worker = ConnectivityWorker(continuous)
        self.worker = worker
        self.monitoring.emit(continuous)
        worker.measured.connect(self.accept_round)
        worker.failed.connect(self.problem)
        worker.finished.connect(self.finished)
        worker.start()

    def stop(self):
        if self.worker is not None:
            self.stopping = True
            self.stop_button.setEnabled(False)
            self.info.setText("Parando…")
            self.worker.stop()

    def problem(self):
        self.error = True

    def finished(self):
        self.worker = None
        self.monitoring.emit(False)
        self.watch.show()
        self.btn_start.show()
        self.stop_button.hide()
        self.clear_button.setEnabled(bool(self.history))
        if self.stopping or self.error:
            self.info.setText(
                "Não foi possível concluir esta rodada." if self.error else "Verificação interrompida."
            )
            self.status.setText(
                "Última rodada completa preservada." if self.history else "Nenhuma rodada concluída."
            )
        else:
            self.info.setText(
                "Verificação concluída. Selecione uma coluna para consultar uma rodada anterior."
            )
            self.status.setText("Histórico mantido apenas nesta janela.")
        self.stopping = False

    def accept_round(self, row):
        if self.stopping:
            return
        self.history.append(row)
        self.recorded.emit(row)
        if not any(x is self.selected for x in self.history):
            self.selected = None
        self.render_round()
        self.status.setText(f"Última rodada às {row.stamp:%H:%M:%S}   ·   Horário local")
        self.clear_button.setEnabled(self.worker is None)
        self.copy.setEnabled(True)

    def select(self, index):
        self.selected = None if index == len(self.history) - 1 else self.history[index]
        self.render_round()

    def latest(self):
        self.selected = None
        if self.history:
            self.render_round()

    def current(self):
        return self.selected or (self.history[-1] if self.history else None)

    def render_round(self):
        row = self.current()
        self.follow.setVisible(self.selected is not None)
        self.count.setText(f"Histórico   ·   {len(self.history)} de {HISTORY_LIMIT} rodadas")
        self.hint.setText("Selecione uma coluna para ver os resultados.")
        self.stamp.setText(
            f"{'Selecionada' if self.selected else 'Mais recente'}   ·   {row.stamp:%d/%m   %H:%M:%S}"
        )
        diagnosis = row.diagnosis
        self.dns_button.setVisible(bool((row.first.ok or row.second.ok) and row.dns.ok is not True))
        self.title.setText(diagnosis.title)
        tone(self.title, diagnosis.tone)
        self.explanation.setText(diagnosis.guidance)
        for i, (target, result, duration, strip) in enumerate(self.fields):
            check = row.checks[i]
            target.setText(f"{METHODS[i]}   ·   {row.targets[i]}")
            result.setText(check.detail)
            tone(result, {True: "good", False: "warning", None: "secondary"}[check.ok])
            duration.setText(check.duration)
            strip.selected = row
            strip.update()

    def copy_current(self):
        if self.current():
            QApplication.clipboard().setText(copy_text(self.current()))
            self.status.setText("Resumo copiado sem os endereços locais.")

    def restore(self, rows):
        if not rows or self.history or self.worker:
            return
        self.history.extend(rows)
        self._restored = {row.stamp for row in rows}
        self.render_round()
        self.clear_button.setEnabled(True)
        self.copy.setEnabled(True)
        self.status.setText(f"Histórico recuperado   ·   {rows[-1].stamp:%d/%m/%Y   %H:%M:%S}")
        self.info.setText("Dados de uma sessão anterior. Verifique agora para consultar a rede atual.")

    def reconcile_history(self, retained):
        expired = self._restored - retained
        if not expired:
            return
        self._restored.difference_update(expired)
        current = [row for row in self.history if row.stamp not in expired]
        self.history.clear()
        self.history.extend(current)
        if self.selected and self.selected.stamp in expired:
            self.selected = None
        if current:
            self.render_round()
        else:
            self._clear_display()

    def clear(self, *, notify=True):
        if self.worker is not None:
            return
        self.history.clear()
        self._restored.clear()
        if notify:
            self.cleared.emit()
        self._clear_display()

    def _clear_display(self):
        self.selected = None
        self.follow.hide()
        self.dns_button.hide()
        self.copy.setEnabled(False)
        self.clear_button.setEnabled(False)
        if not self.worker:
            self.status.setText("Histórico limpo.")
        self.stamp.clear()
        self.count.setText(f"Histórico   ·   até {HISTORY_LIMIT} rodadas")
        self.hint.setText("Cada coluna representa uma rodada.")
        self.info.setText(
            "Verifique a rede local, o acesso por IP e a resolução de nomes na mesma rodada."
        )
        self.title.setText("Antes de verificar")
        tone(self.title, "")
        self.explanation.setText(self.intro)
        for i, (target, result, duration, strip) in enumerate(self.fields):
            target.setText(TARGETS[i])
            result.setText("—")
            tone(result, "secondary")
            duration.setText("—")
            strip.selected = None
            strip.update()
