# workers/speedtest_engine/models.py
from dataclasses import dataclass

from .latency import LatencyReport


@dataclass
class LocationInfo:
    ip: str
    isp: str
    asn: str
    city: str
    region: str
    country: str
    lat: float
    lon: float
    timezone: str


@dataclass
class ServerInfo:
    url: str
    lat: float
    lon: float
    name: str
    country: str
    sponsor: str
    server_id: str
    host: str
    distance: float = 0.0
    advertised_https: bool = True


@dataclass
class PingResult:
    min_rtt: float | None
    max_rtt: float | None
    avg_rtt: float | None
    packet_loss: float | None
    sent: int
    received: int


@dataclass
class HistoryItem:
    timestamp: str
    server_name: str
    ping: float | None
    jitter: float | None
    download: float
    upload: float
    packet_loss: float | None
    version: str
    latency: "LatencyReport | None" = None
    method: str = ""
    server_id: str = ""
    download_bytes: int | None = None
    upload_bytes: int | None = None
    download_seconds: float | None = None
    upload_seconds: float | None = None
