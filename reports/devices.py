"""Relatório de equipamentos. A saída sempre usa o mesmo recorte exibido no histórico."""

import csv
import io
from pathlib import Path

from PySide6.QtCore import QIODevice, QMarginsF, QRectF, QSaveFile, Qt
from PySide6.QtGui import QColor, QFont, QPageSize, QPainter, QPdfWriter

from reports.stability import duration, percent, stamp
from workers.device_history import THRESHOLD, Stats

OUTCOME = {"recovered": "Resposta recebida", "interrupted": "Fim da observação", "open": "Em andamento"}
METHOD = (
    f"Interrupção após {THRESHOLD} perdas ICMP consecutivas. Filtros de rede podem impedir respostas."
)
NOTE = "Pausas e perdas sem confirmação ficam fora do tempo observado. O total soma o tempo de cada equipamento."
SUMMARY = ("Disponibilidade", "Observado", "Sem resposta", "Interrupções", "Respostas", "Latência média")
COLUMNS = ("Início UTC", "Última amostra UTC", "Duração", "Desfecho")


def aggregate(records):
    return Stats(*(sum(getattr(r.stats, attr) for r in records) for attr in Stats.__dataclass_fields__))


def latency(value):
    return f"{value:.1f} ms".replace(".", ",") if value is not None else "—"


def summary(stats):
    return (
        percent(stats.availability),
        duration(stats.observed),
        duration(stats.downtime),
        str(stats.outages),
        f"{stats.replies} de {stats.probes}",
        latency(stats.average),
    )


def times(record):
    return tuple(stamp(t, utc=True) if t is not None else "—" for t in (record.first, record.last))


def incident(event, utc=True):
    return (
        stamp(event.start, utc=utc),
        stamp(event.end, utc=utc),
        duration(event.seconds),
        OUTCOME[event.outcome],
    )


def csv_data(records):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, delimiter=";")

    def write(row):
        writer.writerow(["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for v in row])

    write(
        (
            "Tipo",
            "Equipamento",
            "Destino",
            "Primeira coleta UTC",
            "Última coleta UTC",
            *SUMMARY,
            *COLUMNS,
        )
    )
    if len(records) > 1:
        write(("Total", "", "", "", "", *summary(aggregate(records)), *[""] * 4))
    for r in records:
        identity = (r.device.name, r.device.host)
        write(("Resumo", *identity, *times(r), *summary(r.stats), *[""] * 4))
        for e in r.events:
            write(("Interrupção", *identity, *([""] * (len(SUMMARY) + 2)), *incident(e)))
    return buf.getvalue().encode("utf-8-sig")


def sections(records):
    if len(records) > 1:
        yield "Total dos equipamentos", "", aggregate(records), ()
    for r in records:
        first, last = times(r)
        period = f"{first}   a   {last}   UTC" if r.first is not None else "Sem coletas"
        yield r.device.name, r.device.host + "    /    " + period, r.stats, r.events


def plain(records):
    lines = ["Network Diagnostic Suite    /    Equipamentos", METHOD, NOTE]
    for title, details, stats, events in sections(records):
        lines.extend(("", title, details))
        lines.extend(f"{k:<20}  {v}" for k, v in zip(SUMMARY, summary(stats), strict=True))
        if events:
            lines.append("    |    ".join(COLUMNS))
            lines.extend("    |    ".join(incident(e)) for e in events)
    return ("\n".join(lines) + "\n").encode()


def pdf_report(output, records):
    pdf = QPdfWriter(output)
    pdf.setResolution(144)
    pdf.setPageSize(QPageSize(QPageSize.A4))
    pdf.setPageMargins(QMarginsF(13, 12, 13, 12))
    pdf.setTitle("Disponibilidade dos equipamentos")
    pdf.setCreator("Network Diagnostic Suite")
    p = QPainter(pdf)
    if not p.isActive():
        raise OSError("Não foi possível abrir o PDF.")
    w = 840
    h = int(w * pdf.height() / pdf.width())
    p.setWindow(0, 0, w, h)
    ink, sub, accent = "#14293C", "#4A5E6D", "#006D6A"
    page = 0

    def text(x, y, width, value, size=14, color=ink, bold=False):
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setBold(bold)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(QRectF(x, y, width, size + 10), Qt.AlignLeft | Qt.AlignVCenter, value)

    def start():
        nonlocal page
        if page and not pdf.newPage():
            raise OSError("Falha ao criar página.")
        page += 1
        text(0, 0, 620, "Network Diagnostic Suite     /     Equipamentos", 17, accent, True)
        text(w - 110, 0, 110, f"Página {page}", 14, sub)
        text(0, h - 54, w, METHOD, 13, sub)
        text(0, h - 32, w, NOTE, 13, sub)
        return 52

    def row(y, values, header=False):
        columns = (8, 245, 480, 624, w)
        if header:
            p.fillRect(QRectF(0, y, w, 29), QColor("#E7EEF3"))
        for i, value in enumerate(values):
            text(columns[i], y + 2, columns[i + 1] - columns[i], value, 14, ink, header)

    try:
        y = start()
        for title, details, stats, events in sections(records):
            parts = [details[i : i + 78] for i in range(0, len(details), 78)]
            if y + 185 + len(parts) * 22 > h - 68:
                y = start()
            text(0, y, w, title, 18, ink, True)
            y += 32
            for part in parts:
                text(0, y, w, part, 13, sub)
                y += 22
            for i, (name, value) in enumerate(zip(SUMMARY, summary(stats), strict=True)):
                text(i * 140, y + 6, 140, name, 13, sub)
                text(i * 140, y + 30, 140, value, 15, accent, True)
            y += 64
            for i, event in enumerate(events):
                if y + 31 > h - 68:
                    y = start()
                    text(0, y, w, title + "   (continuação)", 15, ink, True)
                    y += 32
                    row(y, COLUMNS, True)
                    y += 31
                elif i == 0:
                    row(y, COLUMNS, True)
                    y += 31
                row(y, incident(event))
                y += 29
            p.fillRect(QRectF(0, y + 4, w, 1), QColor("#C5D4DC"))
            y += 24
    finally:
        p.end()


def export_devices(path, records):
    suffix = Path(path).suffix.lower()
    if not records or suffix not in (".csv", ".txt", ".pdf"):
        raise ValueError("Confira a seleção e o formato.")
    output = QSaveFile(str(path))
    if not output.open(QIODevice.WriteOnly):
        raise OSError("Não foi possível abrir o destino.")
    if suffix == ".pdf":
        pdf_report(output, records)
    else:
        data = csv_data(records) if suffix == ".csv" else plain(records)
        if output.write(data) != len(data):
            raise OSError("Erro ao gravar relatório.")
    if not output.commit():
        raise OSError("Erro ao salvar relatório.")
