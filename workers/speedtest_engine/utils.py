# workers/speedtest_engine/utils.py
import math


def bps_to_mbps(bps: float) -> float:
    """Converte Bits per Second para Megabits per Second."""
    return bps / 1_000_000


def bytes_to_mbps(bytes_val: float, duration_sec: float) -> float:
    """Calcula a taxa de transferência em Mbps baseado nos bytes baixados e no tempo."""
    if duration_sec <= 0:
        return 0.0
    bits = bytes_val * 8
    return (bits / duration_sec) / 1_000_000


def calculate_haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calcula a distância geodésica entre dois pontos na Terra (em km).
    Crucial para descobrir o servidor físico mais próximo.
    """
    earth_radius_km = 6371.0

    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )

    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return earth_radius_km * c
