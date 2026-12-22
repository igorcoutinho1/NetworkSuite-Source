"""Instrumentos do teste e série temporal. Os dados brutos ficam separados do desenho."""

import math
from collections import deque

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from utils.theme import AMBER, BLUE, RED, SUB, TEXT
from workers.stability_history import MAX_GAP
from workers.stability_worker import WINDOW

CYAN = "#41D6DC"
PURPLE = "#B29BFF"
TRACK = "#333C48"
COLORS = {
    "wifi": BLUE,
    "gateway": CYAN,
    "wifi_jitter": AMBER,
    "wifi_loss": RED,
    "download": CYAN,
    "upload": PURPLE,
    "jitter": AMBER,
    "loss": RED,
}


def font(p, size, bold=False):
    face = QFont(p.font())
    face.setPixelSize(int(size))
    face.setWeight(QFont.DemiBold if bold else QFont.Normal)
    p.setFont(face)


def shown(value, precision=1):
    return "—" if value is None else f"{value:.{precision}f}".replace(".", ",")


class Gauge(QWidget):
    def __init__(self, key, title, unit):
        super().__init__()
        self.key, self.title, self.unit = key, title, unit
        self.color = QColor(COLORS[key])
        self.precision = 2 if unit == "Mbps" else 1
        self.base = 1000 if unit == "Mbps" else 100
        self.ceiling = self.base
        self.value = None
        self.fraction = 0.0
        self.setMinimumSize(132, 126)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMaximumHeight(236)
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(190)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.animation.valueChanged.connect(self._move)
        self.setAccessibleName(title)
        self.set_value(None)

    def sizeHint(self):
        return QSize(195, 174)

    def _move(self, number):
        self.fraction = float(number)
        self.update()

    def set_value(self, value):
        self.animation.stop()
        self.value = value
        if value is None:
            self.ceiling = self.base
            self.fraction = 0.0
        else:
            while value > self.ceiling:
                self.ceiling *= 2
            target = min(1.0, max(0.0, value / self.ceiling))
            if self.isVisible():
                self.animation.setStartValue(self.fraction)
                self.animation.setEndValue(target)
                self.animation.start()
            else:
                self.fraction = target
        reading = (
            f"{shown(value, self.precision)} {self.unit}" if value is not None else "Aguardando medição"
        )
        self.setAccessibleDescription(reading)
        scope = " ICMP em repouso" if self.key in ("loss", "jitter") else ""
        self.setToolTip(f"{self.title}{scope} · {reading}\nEscala de 0 a {self.ceiling} {self.unit}")
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        r = min((w - 38) / 2, (h - 47) / 1.58)
        cx, cy = w / 2, 32 + r

        def point(t, radius):
            angle = math.radians(215 - 250 * t)
            return QPointF(cx + radius * math.cos(angle), cy - radius * math.sin(angle))

        font(p, 14, True)
        p.setPen(self.color)
        p.drawText(QRectF(0, 0, w, 22), Qt.AlignCenter, self.title)
        rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        stroke = max(6, r * 0.105)
        for color, proportion in [(QColor(TRACK), 1), (self.color, self.fraction)]:
            if proportion > 0:
                p.setPen(QPen(color, stroke, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(rect, 215 * 16, -round(250 * 16 * proportion))
        for i in range(21):
            t = i / 20
            p.setPen(
                QPen(self.color if self.fraction > 0 and t <= self.fraction else QColor("#617083"), 1)
            )
            radius = r - stroke * 0.5 - 4
            p.drawLine(point(t, radius), point(t, radius - (5 if i % 5 == 0 else 2)))
        if self.value is not None:
            p.setPen(QPen(self.color, 2))
            p.setBrush(QColor("#171C22"))
            p.drawEllipse(point(self.fraction, r), stroke * 0.58, stroke * 0.58)
        value = shown(self.value, self.precision)
        font(p, min(32, max(18, r * 0.39)), True)
        if p.fontMetrics().horizontalAdvance(value) > r * 1.42:
            font(
                p,
                max(14, p.font().pixelSize() * r * 1.42 / p.fontMetrics().horizontalAdvance(value)),
                True,
            )
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(0, cy - 23, w, 37), Qt.AlignCenter, value)
        font(p, 12)
        p.setPen(QColor(SUB))
        p.drawText(QRectF(0, cy + 10, w, 19), Qt.AlignCenter, self.unit)
        font(p, 11)
        for t, caption in ((0, "0"), (1, f"{self.ceiling:,}".replace(",", "."))):
            pos = point(t, r)
            p.drawText(QRectF(pos.x() - 22, pos.y() + 4, 44, 16), Qt.AlignCenter, caption)
        p.end()


class StabilityGraph(QWidget):
    def __init__(self):
        super().__init__()
        self.points = deque(maxlen=150)
        self.setMouseTracking(True)
        self.setMinimumHeight(94)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName("Tempo de resposta dos últimos dois minutos")
        self.coords = []

    def clear(self):
        self.points.clear()
        self.coords = []
        self.update()

    def push(self, sample):
        self.points.append(sample)
        while self.points and sample.at - self.points[0].at > WINDOW:
            self.points.popleft()
        self.update()

    def mouseMoveEvent(self, event):
        if not self.coords:
            return
        x, sample = min(self.coords, key=lambda pair: abs(pair[0] - event.position().x()))
        if abs(x - event.position().x()) > 10:
            QToolTip.hideText()
            return
        age = round(self.points[-1].at - sample.at)
        if sample.rtt is None:
            status = {
                "offline": "Sem conexão provável",
                "checking": "Aguardando confirmação",
                "loss": "Perda ICMP",
                "unavailable": "ICMP indisponível",
            }.get(sample.state, "Sem resposta")
        else:
            status = f"{shown(sample.rtt)} ms   ·   Jitter {shown(sample.jitter)} ms"
        QToolTip.showText(event.globalPosition().toPoint(), f"Há {age} s   ·   {status}", self)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font(p, 11)
        left, right, top = 60, self.width() - 22, 10
        bottom = self.height() - 22
        zero = bottom - min(25, max(15, self.height() * 0.14))
        scale = max([20] + [s.rtt or 0 for s in self.points])
        unit = 10 ** math.floor(math.log10(scale))
        high = math.ceil(scale / unit) * unit

        def draw_text(x, y, width, txt, color=SUB):
            p.setPen(QColor(color))
            p.drawText(QRectF(x, y - 8, width, 16), Qt.AlignCenter, txt)

        p.fillRect(QRectF(left, zero, right - left, bottom - zero), QColor("#2B2228"))
        for index in range(5):
            x = left + (right - left) * index / 4
            p.setPen(QPen(QColor("#2B323B"), 1, Qt.DotLine))
            p.drawLine(QPointF(x, top), QPointF(x, bottom))
            draw_text(x - 22, bottom + 12, 44, "agora" if index == 4 else f"−{120 - index * 30} s")
        for frac in [0, 0.5, 1] if self.height() < 174 else [0, 0.25, 0.5, 0.75, 1]:
            y = zero - (zero - top) * frac
            p.setPen(QPen(QColor("#424A53" if not frac else "#303741"), 1))
            p.drawLine(QPointF(left, y), QPointF(right, y))
            draw_text(0, y, 54, f"{high * frac:g} ms")
        draw_text(0, zero + 14, 54, "Queda", RED)
        self.coords = []
        if not self.points:
            draw_text(
                left,
                (top + zero) / 2,
                right - left,
                "Ative o monitor para acompanhar o tempo de resposta.",
            )
            p.end()
            return
        prev = None
        for sample in self.points:
            x = right - (self.points[-1].at - sample.at) * (right - left) / WINDOW
            self.coords.append((x, sample))
            if sample.state == "unavailable":
                prev = None
                continue
            # A banda negativa é categórica. Nenhum RTT negativo entra no cálculo.
            y = (
                zero - (zero - top) * sample.rtt / high
                if sample.rtt is not None
                else ((zero + bottom) / 2 if sample.state == "offline" else zero)
            )
            color = QColor(
                {"offline": RED, "checking": AMBER, "loss": AMBER, "slow": AMBER}.get(sample.state, CYAN)
            )
            pos = QPointF(x, y)
            if prev and sample.at - prev[0].at <= MAX_GAP:
                p.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(prev[1], pos)
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            if sample.rtt is None or sample.state == "slow" or sample is self.points[-1] or not prev:
                p.drawEllipse(pos, 3, 3)
            prev = (sample, pos)
        p.end()
