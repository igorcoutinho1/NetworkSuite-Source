from datetime import datetime
from statistics import median
from threading import Event

import speedtest
from PySide6.QtCore import QThread, Signal

from workers.speedtest_engine.constants import APP_VERSION, PING_PACKETS
from workers.speedtest_engine.download_upload_service import (
    DownloadUploadService,
    InvalidTransfer,
)
from workers.speedtest_engine.history_service import HistoryService
from workers.speedtest_engine.jitter_service import JitterService
from workers.speedtest_engine.latency import (
    JITTER_ALERT_MS,
    LOAD_ALERT_MS,
    Latency,
    LatencyReport,
    LoadProbe,
)
from workers.speedtest_engine.location_service import LocationService
from workers.speedtest_engine.models import HistoryItem
from workers.speedtest_engine.parallel import ParallelHTTPS
from workers.speedtest_engine.ping_service import PingService
from workers.speedtest_engine.server_selector import ServerSelector


def metric(value, unit="ms", precision=1):
    if value is None:
        return "—"
    return f"{value:.{precision}f} {unit}".replace(".", ",")


class SpeedtestWorker(QThread):
    reading = Signal(str, float)
    selected_server = Signal(object)
    progress_msg = Signal(str)
    progress_val = Signal(int)
    result = Signal(dict)
    servers_found = Signal(list)
    error = Signal(str)

    def __init__(self, selected=None, discovery=False):
        super().__init__()
        self.selected = selected
        self.save_history = True
        self.streams = 0
        self.discovery = discovery
        self.cancelled = Event()
        self.location_service = LocationService()
        self.server_selector = ServerSelector()
        self.ping_service = PingService()
        self.jitter_service = JitterService()
        self.transfer_service = DownloadUploadService(self.reading.emit)

    def _check_cancel(self):
        return self.cancelled.is_set() or self.isInterruptionRequested()

    def stage(self, percent, text):
        if self._check_cancel():
            raise InterruptedError
        self.progress_val.emit(percent)
        self.progress_msg.emit(text)

    def _choose(self, location):
        if self.selected:
            return self.selected
        self.stage(15, "Buscando servidores próximos…")
        servers = self.server_selector.fetch_servers(
            location, self._check_cancel, expanded=self.discovery
        )
        candidates = self.server_selector.get_best_servers(
            servers, location, len(servers) if self.discovery else 5
        )
        if not candidates:
            raise ConnectionError("Nenhum servidor na região estimada.")
        if self.discovery:
            self.servers_found.emit(candidates)
            return None
        scores = []
        for i, server in enumerate(candidates):
            self.stage(20 + i * 4, f"Comparando latência   {i + 1} de {len(candidates)}")
            _, samples = self.ping_service.execute_icmp_ping(server.host, 3, self._check_cancel)
            if len(samples) >= 2:
                scores.append((median(samples), server.distance, i))
        return candidates[min(scores)[2]] if scores else candidates[0]

    def _measure(self, client, phase, host):
        probe = LoadProbe(self.ping_service, host, self._check_cancel)
        try:
            value = self.transfer_service.measure(
                client, phase, self._check_cancel, on_first=probe.begin
            )
        finally:
            latency = probe.finish()
        return value, latency

    def run(self):
        try:
            self.stage(5, "Identificando a região aproximada…")
            location = self.location_service.get_location()
            target = self._choose(location)
            if not target:
                return
            self.selected_server.emit(target)
            self.stage(40, f"Medindo latência em {target.name}…")
            ping, samples = self.ping_service.execute_icmp_ping(
                target.host, PING_PACKETS, self._check_cancel
            )
            jitter = self.jitter_service.calculate_jitter(samples)
            if jitter is not None:
                self.reading.emit("jitter", float(jitter))
            if ping.packet_loss is not None:
                self.reading.emit("loss", float(ping.packet_loss))
            self.stage(50, "Preparando conexão segura…")
            if self.streams:
                client = target
                self.transfer_service = ParallelHTTPS(self.streams, self.reading.emit)
            else:
                client = speedtest.Speedtest(secure=True, timeout=8, shutdown_event=self.cancelled)
                client._best = {"url": target.url, "id": target.server_id, "host": target.host}
            self.stage(60, "Medindo download…")
            down, loaded_down = self._measure(client, "download", target.host)
            self.stage(82, "Medindo upload…")
            up, loaded_up = self._measure(client, "upload", target.host)
            report = LatencyReport(Latency.from_samples(samples), loaded_down, loaded_up)
            self.stage(96, "Conferindo resultado…")
            records = self.transfer_service.records
            if self.streams:
                method = f"HTTPS paralelo · {self.streams}"
            else:
                method = "HTTPS persistente" if records["upload"]["pooled"] else "HTTPS compatível"
            item = HistoryItem(
                timestamp=datetime.now().isoformat(timespec="seconds"),
                server_name=f"{target.sponsor} ({target.name}) · ID {target.server_id}",
                ping=ping.avg_rtt,
                jitter=jitter,
                download=down,
                upload=up,
                packet_loss=ping.packet_loss,
                version=APP_VERSION,
                method=method,
                server_id=str(target.server_id),
                download_bytes=records.get("download", {}).get("bytes"),
                upload_bytes=records["upload"]["bytes"],
                download_seconds=records.get("download", {}).get("seconds"),
                upload_seconds=records["upload"]["seconds"],
                latency=report,
            )
            saved = None
            if self.save_history:
                try:
                    saved = HistoryService().save_result(item)
                except OSError:
                    saved = False
            details = []
            for phase, record in self.transfer_service.records.items():
                amount = metric(record["bytes"] / 1e6, "MB", 1)
                duration = metric(record["seconds"], "s", 2)
                details.append(
                    f"{phase.capitalize()}   {amount} em {duration} · {record['attempts']} requisições"
                )
            self.stage(100, "Teste concluído")
            self.result.emit(
                dict(
                    details="       /       ".join(details),
                    transport=method,
                    download_bytes=item.download_bytes,
                    upload_bytes=item.upload_bytes,
                    download_seconds=item.download_seconds,
                    upload_seconds=item.upload_seconds,
                    server=target.sponsor,
                    location=target.name,
                    server_id=target.server_id,
                    ping=metric(report.idle.ms),
                    ping_ms=ping.avg_rtt,
                    latency=report,
                    diagnosis=report.diagnosis(ping.packet_loss, jitter),
                    timestamp=item.timestamp,
                    down_mbps=down,
                    up_mbps=up,
                    alert=bool(
                        ping.packet_loss
                        or not all(
                            p.ms is not None for p in (report.idle, report.download, report.upload)
                        )
                        or (jitter or 0) >= JITTER_ALERT_MS
                        or any(
                            (p.change(report.idle) or 0) >= LOAD_ALERT_MS
                            for p in (report.download, report.upload)
                        )
                    ),
                    jitter_ms=jitter,
                    loss_pct=ping.packet_loss,
                    jitter=metric(jitter),
                    loss=metric(ping.packet_loss, "%"),
                    download=metric(down, "Mbps", 2),
                    upload=metric(up, "Mbps", 2),
                    isp=location.isp,
                    distance=metric(target.distance, "km", 1),
                    saved=saved,
                )
            )
        except InterruptedError:
            return
        except (ConnectionError, InvalidTransfer) as exc:
            if not self._check_cancel():
                self.error.emit(str(exc))
        except Exception:
            if not self._check_cancel():
                self.error.emit("Teste indisponível. Confira a conexão e tente outro servidor HTTPS.")

    def stop(self):
        self.cancelled.set()
        self.ping_service.interrupt()
        self.requestInterruption()
