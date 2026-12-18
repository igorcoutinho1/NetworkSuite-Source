import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

import requests

from .models import ServerInfo
from .utils import calculate_haversine_distance


def country_code(country):
    name = country.strip().casefold()
    return {"brasil": "br", "brazil": "br"}.get(name, name)


class ServerSelector:
    def fetch_servers(self, client_location, is_cancelled):
        try:
            response = requests.get(
                "https://c.speedtest.net/speedtest-servers-static.php", timeout=10, allow_redirects=False
            )
            if response.status_code != 200:
                raise ConnectionError("O catálogo de servidores está indisponível.")
            root = ET.fromstring(response.content)
        except (requests.RequestException, ET.ParseError) as exc:
            raise ConnectionError("Não foi possível obter a lista de servidores.") from exc
        country = country_code(client_location.country)
        servers = []
        for entry in root.iter("server"):
            if is_cancelled():
                return []
            if country and country not in (
                country_code(entry.get("country", "")),
                country_code(entry.get("cc", "")),
            ):
                continue
            try:
                lat, lon = float(entry.get("lat")), float(entry.get("lon"))
                url = urlsplit(entry.get("url", ""))
                if (
                    url.scheme not in ("https", "http")
                    or not url.hostname
                    or url.username is not None
                    or not -90 <= lat <= 90
                    or not -180 <= lon <= 180
                    or url.hostname.startswith("-")
                ):
                    continue
                distance = calculate_haversine_distance(
                    client_location.lat, client_location.lon, lat, lon
                )
                servers.append(
                    ServerInfo(
                        url._replace(scheme="https").geturl(),
                        lat,
                        lon,
                        entry.get("name", ""),
                        entry.get("country", ""),
                        entry.get("sponsor", ""),
                        entry.get("id", ""),
                        url.hostname,
                        distance,
                    )
                )
            except (ValueError, TypeError):
                continue
        return servers

    def get_best_servers(self, servers, client_location, limit=5):
        return sorted(servers, key=lambda item: item.distance)[:limit]
