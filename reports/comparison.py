"""Apresentação do comparativo do painel, comum à tela e às exportações."""

from datetime import UTC, datetime

from reports.stability import percent
from workers.noc_comparison import (
    AVAILABILITY_DROP,
    LATENCY_RATIO,
    LATENCY_RISE,
    MIN_COVERAGE,
    SERVICE_DROP,
)

COLUMNS = ("Equipamento", "Disponibilidade", "Latência ICMP", "Serviço", "Resultado")
LABELS = ("Disponibilidade", "Latência", "Serviço")
UNITS = ("p.p.", "ms", "p.p.")
CRITERIA = (
    f"Cobertura mínima de {MIN_COVERAGE}%. Sinais de piora incluem queda de {AVAILABILITY_DROP} p.p. na disponibilidade ou {SERVICE_DROP} p.p. no serviço, "
    f"ou alta de pelo menos {LATENCY_RISE} ms e {LATENCY_RATIO:.0%} na latência."
)
NOTES = (
    f"Avaliação por indicador com pelo menos {MIN_COVERAGE}% de cobertura comum. O minuto em curso fica de fora.",
    f"Queda de pelo menos {AVAILABILITY_DROP} ponto percentual na disponibilidade ou {SERVICE_DROP} pontos no sucesso do serviço indica piora.",
    f"Latência tem sinal de piora quando a média sobe pelo menos {LATENCY_RISE} ms e {LATENCY_RATIO:.0%}. Um traço indica dados insuficientes.",
    "Parcial indica que só parte das métricas pôde ser avaliada. A comparação não identifica a causa da variação.",
)


def interval(report, *, utc=True):
    end = int(report.end // 60) * 60
    hours = report.hours

    def label(value):
        dt = datetime.fromtimestamp(value, UTC)
        return (dt if utc else dt.astimezone()).strftime("%d/%m/%Y %H:%M")

    return tuple(label(end - hours * 3600 * i) for i in (2, 1, 0))


def periods(report, *, utc=True):
    a, b, c = interval(report, utc=utc)
    zone = "UTC" if utc else "hora local"
    return f"Anterior   {a} – {b}     |     Atual   {b} – {c}   ({zone})"


def value(v, i):
    if v is None:
        return "—"
    return f"{v:.1f} ms".replace(".", ",") if i == 1 else percent(v)


def pair(m, i):
    if not m or m.delta is None:
        return "—"
    return f"{value(m.before, i)} → {value(m.after, i)}"


def change(m, i):
    if not m or m.delta is None:
        return "—"
    return f"{m.delta:+.2f}".replace(".", ",") + " " + UNITS[i]


def detail(m, i):
    if not m:
        return "Sem serviço configurado"
    coverage = f"Cobertura comum   {percent(m.coverage)}"
    if m.delta is None:
        return f"{coverage}   ·   mínimo de {MIN_COVERAGE}%"
    return f"{coverage}   ·   {change(m, i)}"


def cells(device):
    comp = device.comparison
    return (device.name, *(pair(m, i) for i, m in enumerate(comp.metrics)), comp.status)


def overview(report):
    changes = [d.comparison for d in report.devices]
    return tuple(
        sum(item.status == label for item in changes)
        for label in ("Piora", "Sem piora", "Parcial", "Inconclusivo")
    )


def text_lines(report):
    yield "Comparação com o período anterior"
    yield periods(report)
    yield from NOTES
    for d in report.devices:
        yield ""
        yield f"{d.name}   |   {d.comparison.status}"
        for i, m in enumerate(d.comparison.metrics):
            yield f"  {LABELS[i]}   {pair(m, i)}   |   {detail(m, i)}" + (
                "   |   Piora" if m and m.worse else ""
            )


CSV_COLUMNS = (
    "Início anterior UTC",
    "Início atual UTC",
    "Fim exclusivo UTC",
    "Indicador",
    "Unidade",
    "Anterior",
    "Atual",
    "Variação",
    "Unidade da variação",
    "Cobertura comum (%)",
    "Avaliação",
)


def csv_rows(report, number):
    times = interval(report)
    for d in report.devices:
        for i, m in enumerate(d.comparison.metrics):
            if m:
                result = "Inconclusivo" if m.delta is None else "Piora" if m.worse else "Sem piora"
                yield (
                    d.name,
                    (
                        *times,
                        LABELS[i],
                        "ms" if i == 1 else "%",
                        number(m.before) if m.delta is not None else "",
                        number(m.after) if m.delta is not None else "",
                        number(m.delta),
                        UNITS[i],
                        number(m.coverage),
                        result,
                    ),
                )
