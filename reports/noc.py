"""Um único recorte do NOC alimenta a prévia e os três formatos de saída."""

import csv
import io
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile

from reports import comparison
from reports.devices import aggregate, latency
from reports.stability import duration, percent, stamp
from workers.device_history import Stats
from workers.incidents import CATEGORIES, STATUS, Occurrence, reference
from workers.noc import snapshot
from workers.noc_comparison import Comparison

TITLE = "Disponibilidade e incidentes"
COLUMNS = (
    "Equipamento",
    "Disponib.",
    "Meta",
    "Cobertura",
    "Observado",
    "Indisponível",
    "Média ICMP",
    "Serviços",
    "Incidentes",
    "MTTR",
)
KINDS = ("Tipo", "Total", "Recuperados", "Em aberto", "Sem confirmação", "MTTR")
NOTES = (
    "A meta usa a disponibilidade ICMP sem arredondamento. Pausas e lacunas ficam fora do tempo observado.",
    "A cobertura estima a fração do período observada por equipamento. Os intervalos seguem o minuto de registro.",
    "O total soma o tempo dos equipamentos. Falhas de serviço e latência alta não somam tempo à indisponibilidade ICMP.",
    "O total de serviços considera apenas testes conclusivos. Eventos simultâneos contam separadamente.",
    "O MTTR é a média das durações dos incidentes recuperados no período, inclusive os iniciados antes dele.",
    "Sem confirmação indica fim da coleta sem recuperação observada. Um traço indica ausência de medição.",
)


@dataclass(frozen=True)
class Counts:
    total: int
    recovered: int
    opened: int
    interrupted: int
    mttr: float | None

    @property
    def mean(self):
        return duration(self.mttr) if self.mttr is not None else "—"

    def cells(self):
        return tuple(map(str, (self.total, self.recovered, self.opened, self.interrupted, self.mean)))


def counts(events):
    recovered = [e.seconds for e in events if e.state == "recovered"]
    return Counts(
        len(events),
        len(recovered),
        sum(e.state == "open" for e in events),
        sum(e.state == "interrupted" for e in events),
        sum(recovered) / len(recovered) if recovered else None,
    )


@dataclass(frozen=True)
class Result:
    name: str
    stats: Stats
    coverage: float | None
    successes: int
    checks: int
    outcome: str
    incidents: Counts
    key: str = ""
    comparison: Comparison | None = None

    def cells(self):
        return (
            self.name,
            percent(self.stats.availability),
            self.outcome,
            percent(self.coverage),
            duration(self.stats.observed),
            duration(self.stats.downtime) if self.stats.observed else "—",
            latency(self.stats.average),
            f"{self.successes}/{self.checks}" if self.checks else "—",
            str(self.incidents.total),
            self.incidents.mean,
        )


@dataclass(frozen=True)
class Rank:
    index: int
    rows: tuple[int, ...]
    categories: tuple[int, ...]
    repeated: int
    opened: int


def ranking(devices, events):
    # Use o índice da ocorrência para que o mesmo recorte também funcione com códigos temporários.
    groups = defaultdict(list)
    for i, event in enumerate(events):
        groups[event.device].append(i)
    result = []
    for i, device in enumerate(devices):
        rows = tuple(groups[device.key])
        kinds = Counter(events[j].kind for j in rows)
        result.append(
            Rank(
                i,
                rows,
                tuple(kinds[key] for key in CATEGORIES),
                len(rows) - len(kinds),
                sum(events[j].state == "open" for j in rows),
            )
        )
    return tuple(sorted(result, key=lambda r: (-len(r.rows), -r.repeated, -r.opened, r.index)))


@dataclass(frozen=True)
class Report:
    start: float
    end: float
    goal: float
    total: Result
    devices: tuple[Result, ...]
    categories: tuple[tuple[str, Counts], ...]
    events: tuple[Occurrence, ...]
    hours: int = 0
    shared: bool = False
    ranks: tuple[Rank, ...] = ()

    def masked(self):
        if self.shared:
            return self
        names = {d.key: alias(i) for i, d in enumerate(self.devices)}
        if len(names) != len(self.devices) or any(e.device not in names for e in self.events):
            raise ValueError("O cadastro mudou. Reabra o relatório.")
        devices = tuple(replace(d, key=names[d.key], name=names[d.key]) for d in self.devices)
        events = tuple(
            replace(
                e,
                key=f"EV{i:08d}",
                name=names[e.device],
                device=names[e.device],
                reason="Detalhes omitidos",
            )
            for i, e in enumerate(self.events, 1)
        )
        return replace(self, devices=devices, events=events, shared=True)

    def period(self, *, utc=True):
        return f"{stamp(self.start, utc=utc)}   a   {stamp(self.end, utc=utc)}" + (
            "   UTC" if utc else "   ·   hora local"
        )


def alias(index):
    return f"Ativo {index + 1:02d}"


def collect(store, hours, key, goal, active=(), *, now=None, compare=False):
    data = snapshot(store, hours, key, now, active=active, full=True, compare=compare)
    lines = tuple(r for r in data.lines if key is None or r.device.key == key)
    if not lines or data.selected != key:
        raise ValueError("O equipamento selecionado não está mais disponível. Confira o filtro.")
    events = tuple(sorted(data.events, key=lambda e: (e.start, e.key), reverse=True))
    by_device = defaultdict(list)
    by_kind = defaultdict(list)
    for event in events:
        by_device[event.device].append(event)
        by_kind[event.kind].append(event)

    def summarize(name, rows, items):
        stats = aggregate(rows)
        span = (data.now - data.start) * len(rows)
        coverage = min(100, 100 * stats.observed / span) if span > 0 else None
        value = stats.availability
        outcome = "Sem dados" if value is None else "Atingida" if value >= goal else "Abaixo"
        return Result(
            name,
            stats,
            coverage,
            sum(r.successes for r in rows),
            sum(r.checks for r in rows),
            outcome,
            counts(items),
        )

    devices = tuple(
        replace(
            summarize(r.device.name, (r,), by_device[r.device.key]),
            key=r.device.key,
            comparison=r.comparison,
        )
        for r in lines
    )
    categories = tuple((name, counts(by_kind[k])) for k, name in CATEGORIES.items())
    return Report(
        data.start,
        data.now,
        goal,
        summarize("Total", lines, events),
        devices,
        categories,
        events,
        hours if compare else 0,
        ranks=ranking(devices, events),
    )


def details(event):
    return (
        reference(event),
        event.name,
        CATEGORIES[event.kind],
        STATUS[event.state],
        stamp(event.start, utc=True),
        stamp(event.last, utc=True),
        duration(event.seconds),
        event.reason,
    )


def plain(report):
    lines = [
        TITLE + ("   /   Identificadores ocultos" if report.shared else ""),
        report.period(),
        f"Meta de SLA   {percent(report.goal)}",
        "",
        "   |   ".join(COLUMNS),
    ]
    for result in (report.total, *report.devices):
        lines.append("   |   ".join(result.cells()))
    lines.extend(("", "   |   ".join(KINDS)))
    for name, item in (*report.categories, ("Total", report.total.incidents)):
        lines.append("   |   ".join((name, *item.cells())))
    if report.hours:
        lines.extend(("", *comparison.text_lines(report)))
    lines.extend(("", *NOTES, "", "Incidentes por ordem de início, dos mais recentes aos mais antigos"))
    if report.events:
        lines.append(
            "Referência | Equipamento | Tipo | Estado | Início UTC | Última amostra UTC | Duração | Motivo"
        )
        lines.extend("   |   ".join(details(e)) for e in report.events)
    else:
        lines.append("Nenhum incidente registrado neste período.")
    return ("\n".join(lines) + "\n").encode()


def number(value):
    return "" if value is None else f"{value:.6f}".rstrip("0").rstrip(".").replace(".", ",")


def csv_data(report):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, delimiter=";")
    header = (
        "Registro",
        "Período inicial UTC",
        "Período final UTC",
        "Meta SLA (%)",
        "Equipamento",
        "Tipo",
        "Disponibilidade ICMP (%)",
        "Meta",
        "Cobertura estimada (%)",
        "Observado (s)",
        "Indisponível ICMP (s)",
        "Média ICMP (ms)",
        "Sucessos de serviço",
        "Verificações de serviço",
        "Incidentes",
        "Recuperados",
        "Em aberto",
        "Sem confirmação",
        "MTTR (s)",
        "Referência",
        "Estado",
        "Início UTC",
        "Última amostra UTC",
        "Duração integral (s)",
        "Motivo",
    )
    writer.writerow(header + (comparison.CSV_COLUMNS if report.hours else ()))
    period = (stamp(report.start, utc=True), stamp(report.end, utc=True), number(report.goal))

    def write(kind, name="", category="", metrics=("",) * 8, tally=None, event=None, extra=()):
        totals = (*tally.cells()[:4], number(tally.mttr)) if tally else ("",) * 5
        info = (
            (
                reference(event),
                STATUS[event.state],
                stamp(event.start, utc=True),
                stamp(event.last, utc=True),
                number(event.seconds),
                event.reason,
            )
            if event
            else ("",) * 6
        )
        row = (kind, *period, name, category, *metrics, *totals, *info)
        if report.hours:
            row += extra or ("",) * len(comparison.CSV_COLUMNS)
        writer.writerow(
            [
                "'" + v
                if isinstance(v, str)
                and i != len(header) + 7
                and v.lstrip().startswith(("=", "+", "-", "@"))
                else v
                for i, v in enumerate(row)
            ]
        )

    for i, r in enumerate((report.total, *report.devices)):
        stats = r.stats
        write(
            "Equipamento" if i else "Total",
            r.name if i else "",
            metrics=(
                number(stats.availability),
                r.outcome,
                number(r.coverage),
                number(stats.observed),
                number(stats.downtime) if stats.observed else "",
                number(stats.average),
                r.successes,
                r.checks,
            ),
            tally=r.incidents,
        )
    for name, tally in report.categories:
        write("Categoria", category=name, tally=tally)
    for e in report.events:
        write("Incidente", e.name, CATEGORIES[e.kind], event=e)
    if report.hours:
        for name, extra in comparison.csv_rows(report, number):
            write("Comparação", name, extra=extra)
    return buf.getvalue().encode("utf-8-sig")


def export_report(path, report):
    suffix = Path(path).suffix.lower()
    if suffix not in (".pdf", ".csv", ".txt"):
        raise ValueError("Escolha um arquivo PDF, CSV ou TXT.")
    output = QSaveFile(str(path))
    if not output.open(QIODevice.WriteOnly):
        raise OSError("Não foi possível abrir o destino.")
    try:
        if suffix == ".pdf":
            from reports.noc_pdf import render

            render(output, report)
        else:
            data = csv_data(report) if suffix == ".csv" else plain(report)
            if output.write(data) != len(data):
                raise OSError("Erro ao gravar relatório.")
    except Exception:
        # O cancelamento marca a escrita como inválida. O commit descarta e fecha o temporário.
        output.cancelWriting()
        output.commit()
        raise
    if not output.commit():
        raise OSError("Erro ao salvar relatório.")
