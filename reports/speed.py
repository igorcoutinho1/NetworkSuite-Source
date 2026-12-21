"""Medições do mesmo servidor e método. Horários locais, velocidades em Mbps."""

import csv
import io
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median

from PySide6.QtCore import QIODevice, QMarginsF, QPointF, QRectF, QSaveFile, Qt
from PySide6.QtGui import QColor, QFont, QPageSize, QPainter, QPdfWriter, QPen

from constants import APP_VERSION

MODES = ("Velocidade", "Jitter", "Perda ICMP")
UNITS = ("Mbps", "ms", "%")
HEADER = ("Hora local", "Download", "Upload", "Ping", "Jitter", "Perda", "Lat. ↓", "Lat. ↑")
NOTE = "Velocidade em Mbps. Ping médio, jitter e latência sob carga (↓/↑) em ms. Perda ICMP em %."
LIMITS = (
    "O caminho, o horário e o método afetam a medição. Uma diferença isolada não identifica a causa."
)


def number(value, decimals=2):
    return "—" if value is None else f"{value:.{decimals}f}".replace(".", ",")


def safe_text(text):
    return " ".join(str(text).split())[:180]


@dataclass(frozen=True)
class Sample:
    stamp: str
    server: str
    server_id: str
    method: str
    down: float
    up: float
    jitter: float | None
    loss: float | None
    ping: float | None
    loaded_down: float | None
    loaded_up: float | None
    volumes: tuple

    @classmethod
    def from_data(cls, d):
        name = d["server"]
        key = str(d.get("server_id", "—"))
        if not d.get("historical"):
            name = f"{name} ({d.get('location', '')}) · ID {key}"
        r = d.get("latency")
        return cls(
            d["timestamp"],
            safe_text(name),
            key,
            safe_text(d.get("transport", "Modo não registrado")),
            d["down_mbps"],
            d["up_mbps"],
            d.get("jitter_ms"),
            d.get("loss_pct"),
            d.get("ping_ms"),
            r.download.ms if r else None,
            r.upload.ms if r else None,
            tuple(
                d.get(k)
                for k in ("download_bytes", "download_seconds", "upload_bytes", "upload_seconds")
            ),
        )

    @property
    def group(self):
        return self.server, self.server_id, self.method

    @property
    def date(self):
        return datetime.fromisoformat(self.stamp).strftime("%d/%m/%Y %H:%M:%S")

    def row(self):
        return (
            self.date,
            *(
                number(n)
                for n in (
                    self.down,
                    self.up,
                    self.ping,
                    self.jitter,
                    self.loss,
                    self.loaded_down,
                    self.loaded_up,
                )
            ),
        )


def grouped(saved, batch):
    groups = {}
    for data in [*reversed(batch), *saved]:
        sample = Sample.from_data(data)
        groups.setdefault(sample.group, {})[sample] = None
    return {
        k: tuple(sorted(rows, key=lambda x: x.stamp, reverse=True)[:200]) for k, rows in groups.items()
    }


@dataclass(frozen=True)
class Reference:
    server_id: str = ""
    values: tuple = ()
    same_place: bool = False

    def validate(self, expected):
        if not self.values and not self.server_id:
            return
        if len(self.values) not in (1, 3) or any(
            len(pair) != 2 or any(not math.isfinite(x) or x <= 0 for x in pair) for pair in self.values
        ):
            raise ValueError("Informe download e upload de uma ou três medições completas.")
        if expected == "CF":
            raise ValueError("O teste da Cloudflare usa outra rede. Compare com o plano contratado.")
        if self.server_id:
            if not re.fullmatch("[0-9]{1,10}", self.server_id) or self.server_id != expected:
                raise ValueError(
                    "O ID diverge do servidor selecionado. Confira o servidor, não o ID do resultado."
                )
        elif not self.same_place:
            raise ValueError("Sem o ID, confirme a empresa e a cidade do servidor para comparar.")


def pair_median(values):
    return tuple(median(column) for column in zip(*values, strict=True))


def compare(values, baseline, *, plan=False):
    result = []
    for actual, ref in zip(values, baseline, strict=True):
        if not ref:
            result.append("—")
        elif plan:
            result.append(number(actual / ref * 100, 1) + "%")
        else:
            diff = 100 * (actual - ref) / ref
            result.append(f"{diff:+.1f}%".replace(".", ","))
    return tuple(result)


@dataclass(frozen=True)
class Report:
    rows: tuple
    selected: int
    plan: tuple
    reference: Reference
    batch: tuple = ()

    def __post_init__(self):
        if not 0 <= self.selected < len(self.rows) or any(
            x.group != self.rows[0].group for x in (*self.rows, *self.batch)
        ):
            raise ValueError("Selecione um único servidor e um método.")
        if self.batch and (len(self.batch) != 3 or not all(x in self.rows for x in self.batch)):
            raise ValueError("São necessárias três medições da série atual.")
        self.reference.validate(self.rows[0].server_id)

    @property
    def current(self):
        return self.rows[self.selected]

    def summary(self):
        s = self.current
        if self.batch:
            values = pair_median([(m.down, m.up) for m in self.batch])
            title = "Mediana da série atual (3)"
        else:
            values = (s.down, s.up)
            title = s.date
        data = [(title, *(number(n) for n in values))]
        data.append(("Plano atual", *(number(n or None, 0) for n in self.plan)))
        data.append(("Percentual do plano", *compare(values, self.plan, plan=True)))
        if self.reference.values:
            baseline = pair_median(self.reference.values)
            data.append(
                (
                    "Speedtest.net" + (" (mediana de 3)" if len(self.reference.values) == 3 else ""),
                    *(number(n) for n in baseline),
                )
            )
            data.append(("Diferença para o site", *compare(values, baseline)))
        return data

    def reference_note(self):
        if not self.reference.values:
            return "Sem referência do site"
        return "Speedtest.net · dados manuais   ·   " + (
            f"ID {self.reference.server_id}"
            if self.reference.server_id
            else "empresa e cidade confirmadas, sem ID"
        )


def paint_chart(p, rect, rows, mode=0, selected=None, *, printing=False):
    values = [[(x.down, x.up), (x.jitter,), (x.loss,)][mode] for x in reversed(rows)]
    if not values:
        return
    p.save()
    p.translate(rect.topLeft())
    w, h = rect.width(), rect.height()
    p.setRenderHint(QPainter.Antialiasing)
    muted = QColor("#526479" if printing else "#acb8c4")
    guide = QColor("#d6e0e9" if printing else "#35404b")
    colors = ("#0964b3", "#087760") if printing else ("#41D6DC", "#B29BFF")
    if mode and not printing:
        colors = ("#F4C579" if mode == 1 else "#FF948F",)
    font = p.font()
    font.setPixelSize(11)
    p.setFont(font)
    ceiling = max([1, *[x for group in values for x in group if x is not None]]) * 1.1
    left, right, top, bottom = 65, w - 16, 10, h - 25
    for t in (0, 0.5, 1):
        y = bottom - t * (bottom - top)
        p.setPen(guide)
        p.drawLine(QPointF(left, y), QPointF(right, y))
        p.setPen(muted)
        p.drawText(
            QRectF(0, y - 9, left - 9, 18),
            Qt.AlignRight | Qt.AlignVCenter,
            number(ceiling * t, 1 if ceiling < 20 else 0),
        )

    def pos(i):
        return left + (right - left) * (i / (len(values) - 1) if len(values) > 1 else 0.5)

    if selected is not None:
        x = pos(len(values) - 1 - selected)
        p.setPen(QPen(muted, 1, Qt.DashLine))
        p.drawLine(QPointF(x, top), QPointF(x, bottom))
    for n in range(len(values[0])):
        previous = None
        color = QColor(colors[n])
        p.setPen(QPen(color, 2))
        for i, measure in enumerate(values):
            if measure[n] is None:
                previous = None
                continue
            point = QPointF(pos(i), bottom - (bottom - top) * measure[n] / ceiling)
            if previous is not None:
                p.drawLine(previous, point)
            radius = 4 if len(values) - 1 - i == selected else 2 if len(values) < 50 else 1
            p.setBrush(color)
            p.drawEllipse(point, radius, radius)
            previous = point
    p.setPen(muted)
    if all(x is None for group in values for x in group):
        p.drawText(
            QRectF(left, top, right - left, bottom - top),
            Qt.AlignCenter,
            "Sem amostras para este indicador",
        )
    p.drawText(QRectF(left, bottom + 4, right - left, 18), Qt.AlignLeft, rows[-1].date)
    if len(rows) > 1:
        p.drawText(QRectF(left, bottom + 4, right - left, 18), Qt.AlignRight, rows[0].date)
    p.restore()


def text_table(report, as_csv):
    s = report.current
    lines = [
        ("Network Diagnostic Suite", APP_VERSION),
        ("Servidor", s.server),
        ("Método", s.method),
        (report.reference_note(),),
        ("Referência", "Download (Mbps)", "Upload (Mbps)"),
        *report.summary(),
        *((f"Site {i}", number(x), number(y)) for i, (x, y) in enumerate(report.reference.values, 1)),
        (NOTE,),
        (LIMITS,),
        (
            *HEADER,
            "Bytes recebidos",
            "Segundos de download",
            "Bytes enviados",
            "Segundos de upload",
            "Comparada",
        ),
    ]
    for sample in report.rows:
        lines.append(
            (
                *sample.row(),
                *(number(n, 4 if i % 2 else 0) for i, n in enumerate(sample.volumes)),
                "Sim" if sample in (report.batch or (s,)) else "",
            )
        )
    if not as_csv:
        return ("\n".join("   |   ".join(row) for row in lines) + "\n").encode()
    out = io.StringIO(newline="")
    writer = csv.writer(out, delimiter=";")
    for row in lines:
        writer.writerow(["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for v in row])
    return out.getvalue().encode("utf-8-sig")


def render_pdf(out, report):
    pdf = QPdfWriter(out)
    pdf.setResolution(96)
    pdf.setPageSize(QPageSize(QPageSize.A4))
    pdf.setPageMargins(QMarginsF(13, 13, 13, 13))
    pdf.setTitle("Relatório de velocidade")
    p = QPainter(pdf)
    if not p.isActive():
        raise OSError("Falha ao abrir PDF")
    w, h = pdf.width(), pdf.height()
    ink, sub, blue, green = "#172b3e", "#475e72", "#0964b3", "#087760"

    def write(x, y, width, value, size=13, color=ink, bold=False):
        f = QFont("Arial")
        f.setPixelSize(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(
            QRectF(x, y, width, size + 10),
            Qt.AlignLeft | Qt.AlignVCenter,
            p.fontMetrics().elidedText(value, Qt.ElideRight, int(width)),
        )

    s = report.current
    try:
        page, index = 0, 0
        while index < len(report.rows):
            if page and not pdf.newPage():
                raise OSError("Não foi possível criar outra página.")
            page += 1
            write(0, 0, w, "NETWORK DIAGNOSTIC SUITE    /    " + APP_VERSION, 12, blue, True)
            write(0, 29, w, "Relatório de velocidade", 26, ink, True)
            write(0, 74, w, s.server, 16, ink, True)
            write(
                0,
                99,
                w,
                f"{s.method}    /    {len(report.rows)} medições    /    Horários locais",
                13,
                sub,
            )
            y = 138
            if page == 1:
                for i, (title, down, up) in enumerate(
                    [("Comparação", "Download (Mbps)", "Upload (Mbps)"), *report.summary()]
                ):
                    if i % 2 == 0:
                        p.fillRect(QRectF(0, y, w, 28), QColor("#eef4fa"))
                    for x, width, value, color in (
                        (10, 280, title, ink),
                        (300, 195, down, blue),
                        (500, w - 510, up, green),
                    ):
                        write(x, y + 2, width, value, 13, color, i <= 1)
                    y += 28
                write(0, y + 8, w, report.reference_note(), 12, sub)
                y += 38
                if report.reference.values:
                    write(
                        0,
                        y,
                        w,
                        "Site em Mbps (↓ / ↑)    "
                        + "     ·     ".join(
                            f"{number(a)} / {number(b)}" for a, b in report.reference.values
                        ),
                        12,
                        sub,
                    )
                    y += 24
                write(0, y, w, "Histórico por medição", 16, ink, True)
                write(355, y, 160, "Download (Mbps)", 13, blue, True)
                write(515, y, 160, "Upload (Mbps)", 13, green, True)
                paint_chart(
                    p,
                    QRectF(0, y + 32, w, 158),
                    report.rows,
                    selected=None if report.batch else report.selected,
                    printing=True,
                )
                y += 208
            write(0, y, w, "Medições    /    * incluída na comparação", 14, ink, True)
            y += 32
            columns = (6, 160, 253, 342, 400, 460, 520, 608, w)
            for i, title in enumerate(HEADER):
                write(columns[i], y, columns[i + 1] - columns[i], title, 12, sub, True)
            y += 25
            while index < len(report.rows) and y < h - 108:
                row = report.rows[index]
                if index % 2 == 0:
                    p.fillRect(QRectF(0, y, w, 24), QColor("#f2f6f9"))
                for i, value in enumerate(row.row()):
                    if i == 0 and row in (report.batch or (s,)):
                        value += " *"
                    write(columns[i], y + 1, columns[i + 1] - columns[i], value, 12)
                y += 24
                index += 1
            write(0, h - 72, w, NOTE, 12, sub)
            write(0, h - 49, w, LIMITS, 12, sub)
            write(
                0,
                h - 24,
                w,
                f"Página {page}     /     Gerado em {datetime.now():%d/%m/%Y %H:%M}",
                11,
                sub,
            )
    finally:
        p.end()


def export_speed(path, report):
    target = Path(path)
    ext = target.suffix.lower()
    if ext not in (".pdf", ".txt", ".csv"):
        raise ValueError("Formato inválido")
    out = QSaveFile(str(target))
    if not out.open(QIODevice.WriteOnly):
        raise OSError("Destino indisponível")
    if ext == ".pdf":
        render_pdf(out, report)
    else:
        data = text_table(report, ext == ".csv")
        if out.write(data) != len(data):
            raise OSError("Gravação incompleta")
    if not out.commit():
        raise OSError("Falha ao salvar")
