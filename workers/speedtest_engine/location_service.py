import requests

from .constants import LOCATION_APIS, TIMEOUT_SEC
from .models import LocationInfo


class LocationService:
    def get_location(self):
        for url in LOCATION_APIS:
            try:
                response = requests.get(url, timeout=TIMEOUT_SEC, allow_redirects=False)
                if response.status_code == 200:
                    data = self._parse_location_data(url, response.json())
                    if data:
                        return data
            except (requests.RequestException, ValueError):
                continue
        raise ConnectionError("Não foi possível estimar a região da conexão.")

    def _parse_location_data(self, source, data):
        if not isinstance(data, dict) or data.get("success") is False:
            return None
        try:
            if "ipinfo" in source:
                lat, lon = map(float, data["loc"].split(","))
                isp = data.get("org", "")
                country = data["country"]
            else:
                lat, lon = float(data["latitude"]), float(data["longitude"])
                isp = (data.get("connection") or {}).get("isp", "")
                country = data["country_code"]
            if not -90 <= lat <= 90 or not -180 <= lon <= 180 or not country:
                return None
            return LocationInfo(
                "",
                str(isp or "Indisponível"),
                "",
                str(data.get("city", "")),
                str(data.get("region", "")),
                str(country),
                lat,
                lon,
                "",
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
