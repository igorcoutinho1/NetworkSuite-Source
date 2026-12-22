"""Relatório A4 com resumo, comparação por equipamento e memória dos incidentes."""

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPageSize, QPainter, QPdfWriter

from constants import APP_NAME
from reports import comparison
from reports.noc import COLUMNS, KINDS, NOTES, TITLE, details
from reports.stability import percent

INK = "#132D45"
SUB = "#435D72"
RULE = "#CFDBE2"
PALE = "#EDF4F8"
TEAL = "#006E69"
WARN = "#99401E"
WIDTH = 1000
BOTTOM = 1342


def render(output, report):
    doc = QPdfWriter(output)
    doc.setTitle(TITLE)
    doc.setCreator(APP_NAME)
    doc.setResolution(144)
    doc.setPageSize(QPageSize(QPageSize.A4))
    doc.setPageMargins(QMarginsF(13, 13, 13, 13))
    p = QPainter(doc)
    if not p.isActive():
        raise OSError("Falha na abertura do PDF.")
    p.setWindow(0, 0, WIDTH, round(WIDTH * doc.height() / doc.width()))
    page = 0
    y = 0

    def box(x, top, w, h, color):
        p.fillRect(QRectF(x, top, w, h), QColor(color))

    def text(x, top, w, value, size=16, color=INK, bold=False, *, right=False, height=28, wrap=False):
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setBold(bold)
        p.setFont(font)
        p.setPen(QColor(color))
        align = Qt.AlignRight if right else Qt.AlignLeft
        if wrap:
            align |= Qt.TextWrapAnywhere
        else:
            value = p.fontMetrics().elidedText(value, Qt.ElideRight, int(w))
        p.drawText(QRectF(x, top, w, height), Qt.AlignVCenter | align, value)

    def new_page(section, subtitle=None):
        nonlocal page, y
        if page and not doc.newPage():
            raise OSError("Falha ao gerar a página.")
        page += 1
        box(0, 0, WIDTH, 4, TEAL)
        text(0, 18, 510, APP_NAME.upper(), 15, TEAL, True)
        text(
            510,
            18,
            490,
            ("MODO EXTERNO    /    " if report.shared else "") + section.upper(),
            15,
            SUB,
            True,
            right=True,
        )
        text(0, 53, WIDTH, TITLE, 36, INK, True, height=52)
        text(0, 111, 710, subtitle or report.period(), 17, SUB)
        text(720, 111, 280, "Meta de SLA   " + percent(report.goal), 17, INK, True, right=True)
        box(0, 1357, WIDTH, 1, RULE)
        text(
            0,
            1366,
            800,
            "Painel NOC    /    Referência operacional com base nas coletas locais",
            15,
            SUB,
        )
        text(841, 1366, 159, f"Página {page}", 15, SUB, right=True)
        y = 164

    def section(name):
        nonlocal y
        text(0, y, WIDTH, name, 22, INK, True, height=34)
        y += 47

    def row(values, widths, *, header=False, shaded=False, height=41):
        nonlocal y
        if header or shaded:
            box(0, y, WIDTH, height, INK if header else PALE)
        x = 0
        for index, (value, w) in enumerate(zip(values, widths, strict=True)):
            color = "#FFFFFF" if header else {"Abaixo": WARN, "Atingida": TEAL}.get(value, INK)
            text(
                x + 9,
                y,
                w - 18,
                value,
                15 if header else 16,
                color,
                header or index == 0,
                height=height,
                right=index > 0,
                wrap=index == 0 and not header,
            )
            x += w
        y += height
        box(0, y - 1, WIDTH, 1, RULE)

    def devices_header():
        section("Comparativo por equipamento")
        row(
            (COLUMNS[0], "Disponib.", "Meta", "Cobertura", "Observado", "Indisp.", "Eventos", "MTTR"),
            widths,
            header=True,
        )

    def comparison_page():
        nonlocal y
        new_page(
            "Evolução",
            "Duas janelas consecutivas de " + {1: "1 hora", 24: "24 horas", 168: "7 dias"}[report.hours],
        )
        section("Comparação com o período anterior")
        text(0, y, WIDTH, comparison.periods(report), 16, SUB)
        y += 40
        for note in comparison.NOTES:
            text(0, y, WIDTH, note, 14, SUB, height=25)
            y += 25
        y += 18
        row(
            ("Indicador", "Anterior", "Atual", "Variação", "Cobertura comum"),
            (245, 174, 165, 196, 220),
            header=True,
        )
        y += 10

    def draw_comparisons():
        nonlocal y
        for rank, device in enumerate(report.devices):
            if not rank or y + 172 > BOTTOM:
                comparison_page()
            comp = device.comparison
            box(0, y, WIDTH, 45, PALE)
            text(10, y, 753, device.name, 16, INK, True, height=45, wrap=True)
            text(
                774,
                y,
                214,
                comp.status,
                16,
                WARN if comp.reasons else TEAL if comp.status == "Sem piora" else SUB,
                True,
                right=True,
                height=45,
            )
            y += 46
            for i, m in enumerate(comp.metrics):
                color = WARN if m and m.worse else INK
                text(10, y, 224, comparison.LABELS[i], 16, color, True)
                if not m:
                    text(250, y, 740, "Sem serviço configurado", 15, SUB, right=True)
                else:
                    for x, value in (
                        (408, comparison.value(m.before, i) if m.delta is not None else "—"),
                        (573, comparison.value(m.after, i) if m.delta is not None else "—"),
                        (769, comparison.change(m, i)),
                        (990, percent(m.coverage)),
                    ):
                        text(x - 150, y, 150, value, 16, color, m.worse, right=True)
                y += 34
            y += 19

    try:
        new_page("Resumo gerencial")
        summary = report.total.cells()
        box(0, y, WIDTH, 141, PALE)
        for i, (title, value, sub) in enumerate(
            (
                ("Disponibilidade ICMP", summary[1], "Meta   ·   " + summary[2]),
                ("Indisponibilidade", summary[5], "Observado   " + summary[4]),
                ("Cobertura estimada", summary[3], f"Equipamentos   {len(report.devices)}"),
                ("MTTR", summary[9], f"Incidentes   {summary[8]}"),
            )
        ):
            x = 250 * i
            if i:
                box(x, y + 18, 1, 105, RULE)
            text(x + 17, y + 14, 220, title, 16, SUB, True)
            text(
                x + 17,
                y + 47,
                220,
                value,
                31,
                WARN if i == 0 and summary[2] == "Abaixo" else TEAL,
                True,
                height=46,
            )
            text(x + 17, y + 97, 220, sub, 15, SUB)
        y += 148
        text(
            0,
            y,
            WIDTH,
            f"Média ICMP   {summary[6]}        Serviços   {summary[7]}   (sucessos / testes conclusivos)",
            16,
            SUB,
        )
        y += 45
        section("Incidentes por tipo")
        kind_widths = (218, 104, 166, 154, 218, 140)
        row(KINDS, kind_widths, header=True)
        for i, (name, item) in enumerate((*report.categories, ("Total", report.total.incidents))):
            row((name, *item.cells()), kind_widths, shaded=i % 2)
        y += 30
        widths = (249, 117, 112, 114, 115, 110, 81, 102)
        devices_header()
        for i, device in enumerate(report.devices):
            if y + 108 > BOTTOM:
                new_page("Equipamentos")
                devices_header()
            cells = device.cells()
            h = 108 if len(device.name) > 32 else 67 if len(device.name) > 19 else 46
            row((*cells[:6], *cells[-2:]), widths, shaded=i % 2, height=h)
        if y + 335 > BOTTOM:
            new_page("Método de cálculo")
        else:
            y += 30
        section("Como interpretar os dados")
        for note in NOTES:
            text(0, y, WIDTH, note, 15, SUB, height=35, wrap=True)
            y += 35
        if not report.events:
            text(0, y + 14, WIDTH, "Nenhum incidente registrado neste período.", 17, TEAL, True)
        if report.hours:
            draw_comparisons()
        if report.events:
            for i, e in enumerate(report.events):
                if not i or y + 118 > BOTTOM:
                    new_page("Registro de incidentes")
                    section(
                        "Incidentes   /   "
                        + str(len(report.events))
                        + (" registros" if len(report.events) != 1 else " registro")
                    )
                ref, name, kind, state, first, last, elapsed, reason = details(e)
                box(0, y, 4, 98, {"open": WARN, "recovered": TEAL}.get(e.state, SUB))
                text(22, y - 4, 685, name, 16, INK, True, height=38, wrap=True)
                text(
                    710,
                    y,
                    286,
                    state,
                    17,
                    WARN if e.state == "open" else TEAL if e.state == "recovered" else SUB,
                    True,
                    right=True,
                )
                text(22, y + 32, 720, f"{kind}    /    {reason}", 16, SUB)
                text(755, y + 32, 241, ref, 15, SUB, right=True)
                text(22, y + 64, 787, f"Início   {first}      Última amostra   {last}   UTC", 16, INK)
                text(809, y + 64, 187, elapsed, 17, INK, True, right=True)
                y += 118
    finally:
        if not p.end():
            raise OSError("Não foi possível concluir o PDF.")
