"""Métricas TCP locais. O diário e a exportação padrão omitem os dois endereços."""

from itertools import zip_longest

from reports.stability import stamp
from reports.tabular import export_tables

METHOD = (
    "Médias calculadas pelo iPerf3 no receptor de cada etapa. Os intervalos são observados neste "
    "computador e podem diferir da média final. As etapas são consecutivas. MB e Mbps usam base decimal. "
    "Um traço indica informação indisponível."
)


def number(value):
    return f"{value:.2f}".replace(".", ",")


def rate(reading):
    return number(reading.mbps) + " Mbps"


def summary(result):
    return f"Envio   {rate(result.sent)}    ·    Recebimento   {rate(result.received)}"


def retries(reading):
    return "—" if reading.retransmits is None else str(reading.retransmits)


def tables(result, hidden):
    plan = result.plan
    config = [
        ("Início (UTC)", stamp(result.started, utc=True)),
        ("Fluxos TCP", str(plan.streams)),
        ("Duração por sentido", f"{plan.seconds} s"),
        ("Alvo de tráfego", f"{plan.cap} Mbps" if plan.cap else "Sem limite de taxa"),
    ]
    if not hidden:
        config.extend(
            [
                ("Servidor", f"{plan.host}:{plan.port}"),
                ("Interface", result.link.name),
                ("IP de origem", result.link.address),
            ]
        )
    yield "Rede local · iPerf3", ("Parâmetro", "Configuração"), config
    values = (("Envio", result.sent), ("Recebimento", result.received))
    yield (
        "Resultado no receptor",
        ("Sentido", "Mbps", "Volume (MB)", "Tempo (s)", "Retransmissões"),
        [
            (name, number(value.mbps), number(value.size / 1e6), number(value.seconds), retries(value))
            for name, value in values
        ],
    )

    def interval(row):
        return tuple(map(number, row)) if row else ("—", "—")

    yield (
        "Intervalos locais",
        ("Tempo de envio (s)", "Envio (Mbps)", "Tempo de recepção (s)", "Recepção (Mbps)"),
        [
            (*interval(sent), *interval(received))
            for sent, received in zip_longest(result.sent.samples, result.received.samples)
        ],
    )


def history(result):
    return "\n\n".join(
        title + "\n" + "\n".join("    ".join(row) for row in [headers, *rows])
        for title, headers, rows in tables(result, True)
    )


def export(path, result, hidden=True):
    export_tables(path, tables(result, hidden), METHOD)
