from datetime import datetime
from math import isfinite
from statistics import median
from threading import Event

import speedtest
from PySide6.QtCore import QThread, Signal

from workers.speedtest_engine.automatic import choose, port
from workers.speedtest_engine.constants import APP_VERSION, PING_PACKETS
from workers.speedtest_engine.diagnostics import Attempt, describe
from workers.speedtest_engine.download_upload_service import (
    DownloadUploadService,
    InvalidTransfer,
)
from workers.speedtest_engine.history_service import HistoryService
from workers.speedtest_engine.https_transport import check_download, direct_connection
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
from workers.speedtest_engine.parallel import ParallelHTTPS, check_upload
from workers.speedtest_engine.ping_service import PingService
from workers.speedtest_engine.server_selector import ServerSelector, city_key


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
    diagnostics = Signal(object)
    checked = Signal(object)

    def __init__(self, selected=None, discovery=False):
        super().__init__()
        self.selected = selected
        self.check_only = False
        self.automatic = False
        self.recent_id = ""
        self.via_proxy = False
        self.region_note = ""
        self.candidates = []
        self.observations = []
        self.phase = "Localização"
        self.target = None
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
        if self.discovery or self.automatic:
            servers = self.server_selector.combined(
                location, self._check_cancel, discovery=self.discovery
            )
            if self._check_cancel():
                raise InterruptedError
            if location and location.city:
                city = city_key(location.city)
                count = sum(city_key(s.name) == city for s in servers)
                description = "1 servidor" if count == 1 else f"{count} servidores"
                self.region_note = (
                    f"Cidade estimada por IP · {location.city[:70]} · {description} no catálogo local"
                )
            else:
                self.region_note = "Cidade indisponível. A seleção usa a lista regional do serviço."
            if self.automatic and not self.discovery:
                self.via_proxy = not direct_connection()
                if not self.via_proxy:
                    self.streams = 8
                    self.phase = "Seleção automática"
                    self.target = choose(
                        servers,
                        location,
                        self.recent_id,
                        self._check_cancel,
                        self.stage,
                        self.observations,
                    )
                    return self.target
                # O modo clássico usa o proxy configurado no sistema.
                self.streams = 0
        else:
            servers = self.server_selector.fetch_servers(location, self._check_cancel, expanded=True)
        candidates = (
            servers if self.discovery else self.server_selector.get_best_servers(servers, location, 5)
        )
        if not candidates:
            raise InvalidTransfer("Nenhum servidor na região estimada.")
        if self.discovery:
            self.servers_found.emit(candidates)
            return None
        scores = []
        for i, server in enumerate(candidates):
            self.stage(20 + i * 4, f"Comparando latência   {i + 1} de {len(candidates)}")
            _, samples = self.ping_service.execute_icmp_ping(server.host, 3, self._check_cancel)
            if len(samples) >= 2:
                scores.append((median(samples), server.distance, i))
        ranked = [i for _, _, i in sorted(scores)]
        ranked.extend(i for i in range(len(candidates)) if i not in ranked)
        self.candidates = [candidates[i] for i in ranked]
        return self.candidates[0]

    def _mode(self):
        if self.check_only:
            name = "Verificação HTTPS"
        elif self.streams:
            name = f"HTTPS paralelo · {self.streams}"
        elif self.phase in ("Download", "Upload") and self.transfer_service.failed_record:
            name = (
                "HTTPS persistente"
                if self.transfer_service.failed_record["pooled"]
                else "HTTPS compatível"
            )
        else:
            name = "Clássico"
        return ("Manual" if self.selected else "Automático") + "   /   " + name

    def _validate_target(self, preferred):
        self.target = preferred
        if self.automatic and not self.selected:
            return preferred
        if not self.check_only and (self.selected or len(self.candidates) < 2):
            return preferred
        self.phase = "Amostra de download"
        if not direct_connection():
            if self.check_only:
                raise InvalidTransfer(
                    "Há um proxy configurado. Use o teste clássico pela rota do sistema."
                )
            return preferred
        choices = [preferred] if self.selected else self.candidates[:3]
        for i, candidate in enumerate(choices):
            self.target = candidate
            self.stage(39, f"Conferindo o download HTTPS   ·   ID {candidate.server_id}")
            try:
                check_download(candidate, bool(self.streams))
            except Exception as exc:
                if self._check_cancel():
                    raise InterruptedError from exc
                if i == len(choices) - 1:
                    raise InvalidTransfer(describe(exc)) from exc
                self.observations.append(
                    Attempt(
                        candidate.server_id,
                        self.phase,
                        self._mode(),
                        describe(exc),
                        port=port(candidate),
                    )
                )
                continue
            return candidate
        raise InvalidTransfer("Nenhum servidor para verificar.")

    def _report_failure(self, exc):
        if self._check_cancel():
            return
        reason = describe(exc)
        if self.phase == "Localização" and type(exc) is ConnectionError:
            reason = "Não foi possível estimar a região da conexão."
        elif self.phase == "Catálogo" and type(exc) is ConnectionError:
            reason = "Não foi possível obter a lista de servidores."
        record = self.transfer_service.failed_record if self.phase in ("Download", "Upload") else {}
        last = Attempt(
            self.target.server_id if self.target else "",
            self.phase,
            self._mode(),
            reason,
            record.get("attempts", 0),
            record.get("failures", 0),
            record.get("bytes", 0),
            record.get("seconds", 0),
            port=port(self.target)
            if self.phase in ("Download", "Upload", "Amostra de download", "Amostra de upload")
            else 0,
        )
        if self.phase == "Amostra de download" and self.target is not None:
            self.selected_server.emit(self.target)
        self.diagnostics.emit(tuple([*self.observations, last]))
        self.error.emit(last.line())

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
            if not self.selected:
                self.stage(5, "Identificando a região aproximada…")
                try:
                    location = self.location_service.get_location()
                except ConnectionError:
                    if not (self.automatic or self.discovery):
                        raise
                    location = None
            else:
                location = None
            self.phase = "Catálogo"
            target = self._choose(location)
            if not target:
                return
            target = self._validate_target(target)
            if self._check_cancel():
                return
            self.selected_server.emit(target)
            if self.check_only and self.automatic and not self.selected:
                if self.via_proxy:
                    raise InvalidTransfer(
                        "Há um proxy configurado. Use o teste clássico pela rota do sistema."
                    )
                self.diagnostics.emit(tuple(self.observations))
                self.checked.emit(target)
                return
            if self.check_only:
                self.observations.append(
                    Attempt(
                        target.server_id,
                        self.phase,
                        self._mode(),
                        "1 KiB recebido",
                        success=True,
                        port=port(target),
                    )
                )
                self.phase = "Amostra de upload"
                self.stage(65, f"Verificando upload HTTPS   ·   ID {target.server_id}   ·   32 KiB")
                check_upload(target, self._check_cancel)
                if self._check_cancel():
                    return
                self.observations.append(
                    Attempt(
                        target.server_id,
                        self.phase,
                        self._mode(),
                        "32 KiB confirmados",
                        success=True,
                        port=port(target),
                    )
                )
                self.diagnostics.emit(tuple(self.observations))
                self.checked.emit(target)
                return
            self.phase = "Latência"
            self.stage(40, f"Medindo latência em {target.name}…")
            ping, samples = self.ping_service.execute_icmp_ping(
                target.host, PING_PACKETS, self._check_cancel
            )
            jitter = self.jitter_service.calculate_jitter(samples)
            if jitter is not None:
                self.reading.emit("jitter", float(jitter))
            if ping.packet_loss is not None:
                self.reading.emit("loss", float(ping.packet_loss))
            self.phase = "Configuração do motor"
            self.stage(50, "Preparando conexão segura…")
            if self.streams:
                client = target
                self.transfer_service = ParallelHTTPS(self.streams, self.reading.emit)
            else:
                client = speedtest.Speedtest(secure=True, timeout=8, shutdown_event=self.cancelled)
                client._best = {"url": target.url, "id": target.server_id, "host": target.host}
            self.phase = "Download"
            self.stage(60, "Medindo download…")
            down, loaded_down = self._measure(client, "download", target.host)
            self.phase = "Upload"
            self.stage(82, "Medindo upload…")
            up, loaded_up = self._measure(client, "upload", target.host)
            self.phase = "Resultado"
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
            route = "Via proxy do sistema" if self.via_proxy else "HTTPS"
            details = [f"{route} · TCP {port(target)}"]
            if self.automatic and not self.selected:
                details.append(
                    "Seleção regional automática"
                    if target.server_id != "CF"
                    else "Rede alternativa da Cloudflare · TCP 443"
                )
            for phase, record in self.transfer_service.records.items():
                amount = metric(record["bytes"] / 1e6, "MB", 1)
                duration = metric(record["seconds"], "s", 2)
                limit = record.get("limit")
                peak = record.get("peak")
                concurrency = f" · pico simultâneo {peak} de {limit}" if peak and limit else ""
                details.append(
                    f"{phase.capitalize()}   {amount} · {duration} no total · {record['attempts']} requisições{concurrency}"
                )
            self.stage(100, "Teste concluído")
            skipped = tuple(a.server_id for a in self.observations if a.server_id and not a.success)
            if self.observations:
                self.observations.append(
                    Attempt(
                        target.server_id,
                        "Resultado",
                        method,
                        "Teste concluído",
                        success=True,
                        port=port(target),
                    )
                )
                self.diagnostics.emit(tuple(self.observations))
            self.result.emit(
                dict(
                    details="\n".join(details),
                    skipped_ids=skipped,
                    port=port(target),
                    automatic=self.automatic,
                    region_note=self.region_note,
                    via_proxy=self.via_proxy,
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
                    isp=location.isp if location else "Não consultado",
                    distance=metric(target.distance, "km", 1)
                    if isfinite(target.distance)
                    else "Indisponível",
                    saved=saved,
                )
            )
        except InterruptedError:
            return
        except Exception as exc:
            self._report_failure(exc)

    def stop(self):
        self.cancelled.set()
        self.ping_service.interrupt()
        self.requestInterruption()
