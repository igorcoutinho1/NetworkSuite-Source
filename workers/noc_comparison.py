"""Compara apenas minutos equivalentes das duas janelas completas mais recentes."""

from dataclasses import dataclass
from math import isclose

MIN_COVERAGE = 80
AVAILABILITY_DROP = 1
LATENCY_RISE = 10
LATENCY_RATIO = 0.25
SERVICE_DROP = 5


@dataclass(frozen=True)
class Metric:
    before: float | None
    after: float | None
    coverage: float
    limit: float
    increasing: bool = False

    @property
    def delta(self):
        if self.coverage < MIN_COVERAGE or self.before is None or self.after is None:
            return None
        return self.after - self.before

    @property
    def worse(self):
        diff = self.delta
        if diff is None:
            return False
        deterioration = diff if self.increasing else -diff
        return deterioration >= self.limit or isclose(deterioration, self.limit, abs_tol=1e-9)


@dataclass(frozen=True)
class Comparison:
    availability: Metric
    latency: Metric
    service: Metric | None

    @property
    def metrics(self):
        return self.availability, self.latency, self.service

    @property
    def reasons(self):
        return tuple(
            name
            for name, m in zip(("Disponibilidade", "Latência", "Serviço"), self.metrics, strict=True)
            if m and m.worse
        )

    @property
    def status(self):
        if self.reasons:
            return "Piora"
        valid = [m.delta is not None for m in self.metrics if m is not None]
        if not any(valid):
            return "Inconclusivo"
        return "Sem piora" if all(valid) else "Parcial"


def compare_device(db, device, channel, end, span):
    """As tabelas são indexadas por identificador e minuto. O fim é exclusivo."""
    start = end - span
    # A disponibilidade inclui minutos de queda total. A latência só compara
    # minutos nos quais houve respostas nos dois períodos.
    observed = db.execute(
        """WITH pairs AS (
        SELECT a.observed ao, a.downtime ad,b.observed bo,b.downtime bd,
               a.total_ms am,b.total_ms bm,a.replies ar,b.replies br,
               min(60,a.observed,b.observed) common
        FROM trend b JOIN trend a ON a.device=b.device AND a.minute=b.minute-?
        WHERE b.device=? AND b.minute>=? AND b.minute<?
          AND a.observed>0 AND b.observed>0)
        SELECT sum(common), sum(ao),sum(ad),sum(bo),sum(bd),
               sum(common) FILTER (WHERE ar>0 AND br>0),
               sum(am) FILTER (WHERE ar>0 AND br>0),sum(ar) FILTER (WHERE ar>0 AND br>0),
               sum(bm) FILTER (WHERE ar>0 AND br>0),sum(br) FILTER (WHERE ar>0 AND br>0)
        FROM pairs""",
        (span, device, start, end),
    ).fetchone()
    seconds, ao, ad, bo, bd, timed, am, ar, bm, br = observed
    availability = Metric(
        max(0, 100 * (1 - ad / ao)) if ao else None,
        max(0, 100 * (1 - bd / bo)) if bo else None,
        100 * (seconds or 0) / span,
        AVAILABILITY_DROP,
    )
    before = am / ar if ar else None
    latency = Metric(
        before,
        bm / br if br else None,
        100 * (timed or 0) / span,
        max(LATENCY_RISE, (before or 0) * LATENCY_RATIO),
        True,
    )
    service = None
    if channel:
        minutes, success_a, count_a, success_b, count_b = db.execute(
            """SELECT count(*),sum(a.successes),sum(a.checks),sum(b.successes),sum(b.checks)
            FROM health b JOIN health a ON a.channel=b.channel AND a.minute=b.minute-?
            WHERE b.channel=? AND b.minute>=? AND b.minute<? AND a.checks>0 AND b.checks>0""",
            (span, channel, start, end),
        ).fetchone()
        service = Metric(
            100 * success_a / count_a if count_a else None,
            100 * success_b / count_b if count_b else None,
            6000 * minutes / span,
            SERVICE_DROP,
        )
    return Comparison(availability, latency, service)
