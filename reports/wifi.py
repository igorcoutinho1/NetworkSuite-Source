from reports.stability import stamp
from reports.tabular import export_tables
from workers.wifi_quality import advice
from workers.wifi_worker import rssi


def number(value):
    return "—" if value is None else f"{value:.1f}".replace(".", ",")


def metrics(stats):
    return (
        f"{stats.replies} respostas · {stats.missed} sem resposta · {stats.unknown} inconclusivas · "
        f"média {number(stats.mean)} ms · jitter {number(stats.jitter)} ms · perda {number(stats.loss)} %"
    )


def summary(result):
    point = result.samples[-1]
    signal = f"{point.signal}%" if point.signal is not None else "—"
    return f"Sinal {signal}   ·   Roteador {number(result.local.mean)} ms   ·   Perda {number(result.local.loss)} %"


def fields(result, hidden=True):
    data = result.radio
    rows = [
        ("Início (UTC)", stamp(result.started, utc=True)),
        ("Rodadas", str(result.rounds)),
        ("Roteador", metrics(result.local)),
        ("Internet", metrics(result.external)),
        ("Último DNS do sistema", result.dns),
        ("Falhas de DNS", str(result.dns_failures)),
        ("Consultas DNS inconclusivas", str(result.dns_unknown)),
        ("Sessão", result.assessment()[1]),
        ("Última rodada", advice(result.samples[-1])),
        ("Pausas na coleta", str(result.gaps)),
        ("Último sinal lido", str(data["signal_percent"]) + " %"),
        ("RSSI", rssi(data)),
    ]
    for pt, en in (
        ("Canal", "Channel"),
        ("Banda", "Band"),
        ("Frequência", "Frequency"),
        ("Largura do canal", "Channel width"),
        ("Tipo de rádio", "Radio type"),
        ("Autenticação", "Authentication"),
        ("Taxa de recepção (Mbps)", "Receive rate (Mbps)"),
        ("Taxa de transmissão (Mbps)", "Transmit rate (Mbps)"),
    ):
        val = data.get(pt, data.get(en))
        if val:
            rows.append((pt, str(val)))
    if not hidden:
        for pt, en in (
            ("SSID", "SSID"),
            ("Nome", "Name"),
            ("Endereço físico", "Physical address"),
            ("IP Local da Máquina", "IP Local da Máquina"),
        ):
            val = data.get(pt, data.get(en))
            if val:
                rows.append((pt, " ".join(str(val).split())))
    return rows


def history(result):
    return "\n".join(
        [
            *(f"{k}    {v}" for k, v in fields(result)),
            "Mudanças recentes",
            *(f"+{t:.0f} s    {note}" for t, note in result.events),
        ]
    )


def reading(probe):
    return (
        number(probe[1])
        if probe[0] == "ok"
        else "Sem resposta"
        if probe[0] == "miss"
        else "Indisponível"
    )


def tables(result, hidden):
    yield "Qualidade do Wi-Fi", ("Indicador", "Medição"), fields(result, hidden)
    yield (
        "Mudanças de estado · últimas 30",
        ("Tempo (s)", "Leitura"),
        [(number(t), note) for t, note in result.events],
    )
    yield (
        "Amostras · últimas 120",
        ("Tempo (s)", "Sinal (%)", "Roteador (ms)", "Internet (ms)", "TCP 443"),
        [
            (
                number(p.elapsed),
                number(p.signal),
                reading(p.local),
                reading(p.external),
                {True: "Respondeu", False: "Falhou", None: "—"}[p.tcp],
            )
            for p in result.samples
        ],
    )


METHOD = (
    "Médias de toda a sessão. Jitter é a média das diferenças absolutas entre respostas consecutivas. "
    "Perda ICMP exclui leituras inconclusivas. O DNS usa o resolvedor do sistema. Taxas do rádio indicam o enlace."
)


def export(path, result, hidden=True):
    export_tables(path, tables(result, hidden), METHOD)
