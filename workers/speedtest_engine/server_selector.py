import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

import requests

from .models import ServerInfo
from .utils import calculate_haversine_distance


def country_code(country):
    name = country.strip().casefold()
    return {"brasil": "br", "brazil": "br"}.get(name, name)


class ServerSelector:
    catalogs = (
        "https://c.speedtest.net/speedtest-servers-static.php",
        "https://www.speedtest.net/speedtest-servers.php",
    )

    def fetch_servers(self, client_location, is_cancelled, *, expanded=False):
        by_id = {}
        received = False
        for url in self.catalogs:
            if is_cancelled():
                return []
            try:
                response = requests.get(url, timeout=(4, 8), allow_redirects=False)
                if response.status_code != 200:
                    continue
                root = ET.fromstring(response.content)
            except (requests.RequestException, ET.ParseError):
                continue
            received = True
            for server in self._parse(root, client_location, is_cancelled):
                prior = by_id.get(server.server_id)
                if prior is None or (server.advertised_https and not prior.advertised_https):
                    by_id[server.server_id] = server
            if by_id and not expanded:
                break
        if not received:
            raise ConnectionError("Não foi possível obter a lista de servidores.")
        return [] if is_cancelled() else list(by_id.values())

    @staticmethod
    def _parse(root, client_location, is_cancelled):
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
                    not entry.get("id", "").isascii()
                    or not entry.get("id", "").isdecimal()
                    or url.port == 0
                    or url.scheme not in ("https", "http")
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
                        advertised_https=url.scheme == "https",
                    )
                )
            except (ValueError, TypeError):
                continue
        return servers

    def get_best_servers(self, servers, client_location, limit=5):
        return sorted(servers, key=lambda item: item.distance)[:limit]
