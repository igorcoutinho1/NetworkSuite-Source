# workers/speedtest_engine/models.py
from dataclasses import dataclass
from typing import Optional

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
    latency: float = float('inf')

@dataclass
class PingResult:
    min_rtt: float
    max_rtt: float
    avg_rtt: float
    packet_loss: float
    sent: int
    received: int

@dataclass
class SpeedResult:
    download_mbps: float
    upload_mbps: float
    threads_used: int

@dataclass
class HistoryItem:
    timestamp: str
    server_name: str
    city: str
    ping: float
    jitter: float
    download: float
    upload: float
    packet_loss: float
    isp: str
    ip: str
    lat: float
    lon: float
    version: str