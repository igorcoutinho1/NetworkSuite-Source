"""Relatório por sessão. A tela usa a hora local e os arquivos usam UTC."""

import csv
import io
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QIODevice, QMarginsF, QRectF, QSaveFile, Qt
from PySide6.QtGui import QColor, QFont, QPageSize, QPainter, QPdfWriter

from workers.stability_worker import PRIMARY, SECONDARY

HEADERS = ("Início", "Fim observado", "Duração", "Ocorrência", "Desfecho")


def stamp(epoch, *, utc=False):
    moment = datetime.fromtimestamp(epoch, UTC)
    if not utc:
        moment = moment.astimezone()
    return moment.strftime("%d/%m/%Y  %H:%M:%S")


def duration(value):
    if 0 < value < 1:
        return "<1 s"
    h, rest = divmod(round(value), 3600)
    m, s = divmod(rest, 60)
    return f"{h:02}:{m:02}:{s:02}"


def percent(value):
    if value is None:
        return "—"
    if 99.995 <= value < 100:
        return ">99,99%"
    if 0 < value < 0.005:
        return "<0,01%"
    return f"{value:.2f}%".replace(".", ",")


def event_row(session, event, *, utc=False):
    name = {"down": "Queda provável", "uncertain": "Sem confirmação", "gap": "Sem amostras"}[event.kind]
    if event.kind == "gap":
        outcome = "Pausa"
    elif event.outcome == "interrupted":
        outcome = "Fim da observação"
    elif event.outcome == "open":
        outcome = "Em andamento"
    else:
        outcome = "Resposta recebida"
    return (
        stamp(session.started + event.begin, utc=utc),
        stamp(session.started + event.end, utc=utc),
        duration(event.duration),
        name,
        outcome,
    )


def metrics(session):
    return (
        ("Disponibilidade", percent(session.availability)),
        ("Tempo observado", duration(session.observed)),
        ("Indisponível", duration(session.downtime)),
        ("Quedas prováveis", str(session.outages)),
    )


def method(session):
    return (
        f"ICMP em {PRIMARY} e confirmação TCP em {SECONDARY}:443. "
        f"Queda provável após {session.limit} falhas consecutivas nos dois destinos."
    )


def text_table(session, csv_mode):
    table = [
        ("Início UTC", stamp(session.started, utc=True)),
        ("Última amostra UTC", stamp(session.started + session.elapsed, utc=True)),
        ("Monitoramento", "Encerrado" if session.closed else "Parcial"),
        *metrics(session),
        ("Tempo excluído", duration(session.unknown)),
        ("Tentativas ICMP", str(session.probes)),
        ("Sem resposta ICMP", str(session.missed)),
        ("Método", method(session)),
        (
            "Critério",
            "O tempo observado exclui pausas e falhas sem confirmação. Bloqueios podem afetar o resultado.",
        ),
    ]
    events = [event_row(session, e, utc=True) for e in session.events]
    if csv_mode:
        buf = io.StringIO(newline="")
        writer = csv.writer(buf, delimiter=";")
        writer.writerow(
            [k for k, _ in table]
            + ["Início do evento UTC", "Fim observado UTC", *HEADERS[2:], "Duração em segundos"]
        )
        base = [v for _, v in table]
        if not events:
            writer.writerow(base + [""] * 6)
        for row, event in zip(events, session.events, strict=True):
            writer.writerow(base + list(row) + [f"{event.duration:.3f}".replace(".", ",")])
        return buf.getvalue().encode("utf-8-sig")
    lines = ["Network Diagnostic Suite    /    Estabilidade da conexão", ""]
    lines.extend(f"{k:<24}  {v}" for k, v in table)
    lines.extend(["", "Ocorrências em UTC", "    |    ".join(HEADERS)])
    lines.extend("    |    ".join(row) for row in events)
    if not events:
        lines.append("Nenhuma ocorrência registrada.")
    return ("\n".join(lines) + "\n").encode()


def paint_timeline(p, session, rect, *, paper=False):
    """O comprimento de cada faixa representa a parcela do tempo total."""
    ok, down, unknown = ("#16787D", "#C13B38", "#ACB4BE") if paper else ("#47C1B8", "#FF8885", "#697687")
    p.fillRect(rect, QColor(ok if session.elapsed else unknown))
    if not session.elapsed:
        return
    for e in session.events:
        if e.duration <= 0:
            continue
        scale = rect.width() / session.elapsed
        width = max(1.5, e.duration * scale)
        x = min(rect.left() + e.begin * scale, rect.right() - width)
        p.fillRect(
            QRectF(x, rect.top(), width, rect.height()), QColor(down if e.kind == "down" else unknown)
        )


def render_pdf(output, session):
    pdf = QPdfWriter(output)
    pdf.setResolution(144)
    pdf.setPageSize(QPageSize(QPageSize.A4))
    pdf.setPageMargins(QMarginsF(12, 12, 12, 12))
    pdf.setTitle("Estabilidade da conexão")
    pdf.setCreator("Network Diagnostic Suite")
    p = QPainter(pdf)
    if not p.isActive():
        raise OSError("PDF indisponível")
    w = 760
    h = int(w * pdf.height() / pdf.width())
    p.setWindow(0, 0, w, h)
    ink = "#172733"
    sub = "#455869"
    teal = "#136F70"

    def text(x, y, width, content, size=13, color=ink, bold=False):
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setBold(bold)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(QRectF(x, y, width, size + 9), Qt.AlignVCenter | Qt.AlignLeft, content)

    columns = (6, 176, 346, 439, 580, w)
    per_page = (h - 395) // 32
    pages = max(1, (len(session.events) + per_page - 1) // per_page)
    try:
        for page in range(pages):
            if page and not pdf.newPage():
                raise OSError("Falha ao criar página")
            text(0, 0, 460, "Network Diagnostic Suite", 15, teal, True)
            text(618, 0, 142, f"Página {page + 1} de {pages}", 13, sub)
            text(0, 34, w, "Estabilidade da conexão", 26, ink, True)
            span = f"{stamp(session.started, utc=True)}   até   {stamp(session.started + session.elapsed, utc=True)}   UTC"
            text(
                0,
                77,
                w,
                span + "     /     " + ("Sessão encerrada" if session.closed else "Relatório parcial"),
                14,
                sub,
            )
            for i, (title, value) in enumerate(metrics(session)):
                text(i * 190, 125, 190, title, 13, sub)
                text(i * 190, 149, 190, value, 22, teal if i == 0 else ink, True)
            paint_timeline(p, session, QRectF(0, 197, w, 12), paper=True)
            text(0, 216, 179, "Disponível", 12, teal, True)
            text(176, 216, 170, "Queda provável", 12, "#AF3534", True)
            text(346, 216, 410, "Tempo excluído   " + duration(session.unknown), 12, sub)
            text(
                0,
                254,
                w,
                f"{session.probes} tentativas ICMP    /    {session.missed} sem resposta    /    Horários em UTC",
                13,
                sub,
            )
            p.fillRect(QRectF(0, 290, w, 30), QColor("#E8EFF3"))
            for i, title in enumerate(HEADERS):
                text(columns[i], 294, columns[i + 1] - columns[i], title, 13, ink, True)
            if not session.events:
                text(6, 338, w - 6, "Nenhuma ocorrência registrada.", 14, sub)
            for j, event in enumerate(session.events[page * per_page : (page + 1) * per_page]):
                y = 326 + j * 32
                for i, value in enumerate(event_row(session, event, utc=True)):
                    text(
                        columns[i],
                        y,
                        columns[i + 1] - columns[i],
                        value,
                        12,
                        "#AF3534" if i == 3 and event.kind == "down" else ink,
                    )
                p.fillRect(QRectF(0, y + 25, w, 1), QColor("#D4DEE4"))
            text(0, h - 66, w, method(session), 12, sub)
            text(
                0,
                h - 44,
                w,
                "A disponibilidade exclui pausas e falhas sem confirmação. Filtros de rede podem bloquear as respostas.",
                12,
                sub,
            )
            text(
                0,
                h - 22,
                w,
                "Sem recuperação observada, a duração termina na última amostra. Os horários são aproximados.",
                12,
                sub,
            )
    finally:
        p.end()


def export_session(path, session):
    target = Path(path)
    ext = target.suffix.lower()
    if ext not in {".txt", ".csv", ".pdf"}:
        raise ValueError("Formato inválido")
    out = QSaveFile(str(target))
    if not out.open(QIODevice.WriteOnly):
        raise OSError("Não foi possível abrir o destino")
    if ext == ".pdf":
        render_pdf(out, session)
    else:
        payload = text_table(session, ext == ".csv")
        if out.write(payload) != len(payload):
            raise OSError("Falha na gravação")
    if not out.commit():
        raise OSError("Falha ao salvar o relatório")
