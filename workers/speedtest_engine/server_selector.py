import re
import unicodedata
import xml.etree.ElementTree as ET
from ipaddress import ip_address
from urllib.parse import urlsplit

import requests

from .models import ServerInfo
from .utils import calculate_haversine_distance


def country_code(country):
    name = country.strip().casefold()
    return {"brasil": "br", "brazil": "br"}.get(name, name)


def city_key(value):
    """Trata grafias como Marília, Marilia e Marília - SP."""
    value = re.sub(r"(?:,\s*|\s+-\s*|\s*\()([A-Za-z]{2})\)?$", "", str(value).strip())
    return " ".join(
        "".join(
            c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c)
        ).split()
    )


def public_name(host):
    if not host:
        return False
    try:
        return ip_address(host).is_global
    except ValueError:
        return (
            len(host) <= 253
            and "." in host
            and not host.endswith((".local", ".localhost", ".internal"))
            and host.split(".")[-1].isalpha()
            and all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in host.split(".")
            )
        )


class ServerSelector:
    regional_url = "https://www.speedtest.net/api/js/servers"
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

    def regional(self, location, cancelled, *, search=""):
        if cancelled():
            return []
        params = {"engine": "js", "https_functional": "true", "limit": 40}
        if search:
            params["search"] = search[:80]
        try:
            response = requests.get(
                self.regional_url, params=params, timeout=(2, 4), allow_redirects=False
            )
            if response.status_code != 200 or len(response.content) > 1_000_000:
                return []
            rows = response.json()
        except (requests.RequestException, ValueError):
            return []
        if not isinstance(rows, list):
            return []
        entries = []
        for raw in rows[:100]:
            if not isinstance(raw, dict) or str(raw.get("https_functional", "")).casefold() in (
                "false",
                "0",
            ):
                continue
            entry = {k: str(v) for k, v in raw.items() if isinstance(v, (int, float, str))}
            for field in ("url_https", "https_url", "url_secure"):
                if entry.get(field, "").startswith("https://"):
                    entry["url"] = entry[field]
                    break
            if entry.get("url", "").startswith("//"):
                entry["url"] = "https:" + entry["url"]
            if not entry.get("url") and re.fullmatch(
                r"[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", entry.get("host", "")
            ):
                entry["url"] = "https://" + entry["host"] + "/speedtest/upload.php"
            entries.append(entry)
        return self._entries(entries, location, cancelled)

    def combined(self, location, cancelled, *, discovery=False):
        # A lista regional é consultada pela saída de rede do cliente. A lista
        # estática pode conter outros IDs ou estar indisponível.
        regional = self.regional(location, cancelled)
        city = city_key(location.city) if location else ""

        def local(server):
            return bool(city and city_key(server.name) == city)

        if city and not any(map(local, regional)) and not cancelled():
            regional.extend(self.regional(location, cancelled, search=city))
        if cancelled():
            return []
        catalog = []
        if discovery or (location and (len(regional) < 5 or not any(map(local, regional)))):
            try:
                catalog = self.fetch_servers(location, cancelled, expanded=True)
            except ConnectionError:
                pass
        by_id = {}
        for server in [*regional, *catalog]:
            previous = by_id.get(server.server_id)
            if not previous or (server.advertised_https and not previous.advertised_https):
                by_id[server.server_id] = server
        return sorted(by_id.values(), key=lambda s: (not local(s), s.distance))

    @classmethod
    def _parse(cls, root, client_location, is_cancelled):
        return cls._entries(root.iter("server"), client_location, is_cancelled)

    @staticmethod
    def _entries(entries, client_location, is_cancelled):
        country = country_code(client_location.country) if client_location else ""
        servers = []
        for entry in entries:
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
                    or len(entry.get("id", "")) > 10
                    or url.port == 0
                    or len(entry.get("url", "")) > 2048
                    or url.scheme not in ("https", "http")
                    or not public_name(url.hostname)
                    or url.username is not None
                    or url.fragment
                    or not url.path.startswith("/")
                    or any(c in entry.get("url", "") for c in ("\\", "\r", "\n", "\t"))
                    or not -90 <= lat <= 90
                    or not -180 <= lon <= 180
                ):
                    continue
                distance = (
                    calculate_haversine_distance(client_location.lat, client_location.lon, lat, lon)
                    if client_location
                    else float("inf")
                )
                servers.append(
                    ServerInfo(
                        url._replace(scheme="https").geturl(),
                        lat,
                        lon,
                        entry.get("name", "")[:80],
                        entry.get("country", "")[:64],
                        entry.get("sponsor", "")[:96],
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
