"""Latência ICMP no próprio servidor de medição. Tempos em milissegundos."""

from dataclasses import dataclass
from statistics import median
from threading import Event, Thread

MIN_SAMPLES = 3
LOAD_ALERT_MS = 25
JITTER_ALERT_MS = 15


@dataclass(frozen=True)
class Latency:
    count: int
    ms: float | None

    @classmethod
    def from_samples(cls, samples):
        return cls(len(samples), median(samples) if len(samples) >= MIN_SAMPLES else None)

    def change(self, idle):
        if self.ms is None or idle.ms is None:
            return None
        return round(self.ms - idle.ms, 2)


@dataclass(frozen=True)
class LatencyReport:
    idle: Latency
    download: Latency
    upload: Latency

    def diagnosis(self, loss, jitter):
        observations = []
        # Limiares locais de triagem. Nenhum deles identifica a causa da variação.
        if loss is not None and 0 < loss < 100:
            observations.append(f"{loss:g}% de perda ICMP em repouso".replace(".", ","))
        if jitter is not None and self.idle.ms is not None and jitter >= JITTER_ALERT_MS:
            observations.append("Variação alta em repouso")
        if self.idle.ms is None:
            observations.append("Poucas respostas em repouso para comparar a latência")
        else:
            missing = []
            for label, phase in (("download", self.download), ("upload", self.upload)):
                delta = phase.change(self.idle)
                if delta is None:
                    missing.append(label)
                elif delta >= LOAD_ALERT_MS:
                    observations.append(f"Latência aumentou {delta:.1f} ms no {label}".replace(".", ","))
            if missing:
                observations.append("Poucas respostas durante " + " e ".join(missing))
        return (
            ". ".join(observations) + "."
            if observations
            else "Sem variação acentuada nas amostras deste teste."
        )


class LoadProbe:
    """Uma única série, disparada na primeira requisição e encerrada com a fase."""

    def __init__(self, service, host, cancelled):
        self.service = service
        self.host = host
        self.cancelled = cancelled
        self.finished = Event()
        self.result = Latency(0, None)
        self.thread = None

    def _stopped(self):
        return self.finished.is_set() or self.cancelled()

    def _sample(self):
        try:
            _, samples = self.service.execute_icmp_ping(self.host, 60, self._stopped)
            self.result = Latency.from_samples(samples)
        except (OSError, ValueError):
            self.result = Latency(0, None)

    def begin(self):
        if self.thread is None and not self._stopped():
            self.thread = Thread(target=self._sample, name="icmp-load", daemon=True)
            self.thread.start()

    def finish(self):
        self.finished.set()
        if self.thread is not None:
            self.service.interrupt()
            self.thread.join(timeout=2)
            if self.thread.is_alive():
                raise ConnectionError("Não foi possível encerrar a medição de latência. Repita o teste.")
        return self.result
