# workers/speedtest_engine/location_service.py
import requests
import logging
from typing import Optional
from .models import LocationInfo
from .constants import LOCATION_APIS, TIMEOUT_SEC

class LocationService:
    """
    Serviço robusto para descoberta de Geolocalização, IP e ASN.
    Possui sistema de fallback para evitar que o software trave caso uma API caia.
    """
    def __init__(self) -> None:
        self.logger = logging.getLogger("SpeedTest.Location")

    def get_location(self) -> LocationInfo:
        """Tenta obter a localização iterando pelas APIs cadastradas."""
        for api_url in LOCATION_APIS:
            try:
                self.logger.info(f"Tentando obter localização via: {api_url}")
                response = requests.get(api_url, timeout=TIMEOUT_SEC)
                response.raise_for_status()
                data = response.json()
                
                parsed_data = self._parse_location_data(api_url, data)
                if parsed_data:
                    self.logger.info(f"Localização obtida com sucesso via {api_url}")
                    return parsed_data
                    
            except requests.RequestException as e:
                self.logger.warning(f"Falha na API de localização ({api_url}): {e}")
                continue
                
        self.logger.error("Todas as APIs de localização falharam.")
        raise ConnectionError("Não foi possível determinar a conexão de internet ou IP Público.")

    def _parse_location_data(self, source: str, data: dict) -> Optional[LocationInfo]:
        """Normaliza os diferentes formatos de JSON das APIs para a Dataclass padronizada."""
        try:
            if "ip-api" in source:
                return LocationInfo(
                    ip=data.get("query", ""),
                    isp=data.get("isp", ""),
                    asn=data.get("as", ""),
                    city=data.get("city", ""),
                    region=data.get("regionName", ""),
                    country=data.get("country", ""),
                    lat=float(data.get("lat", 0.0)),
                    lon=float(data.get("lon", 0.0)),
                    timezone=data.get("timezone", "")
                )
            elif "ipinfo" in source:
                loc = data.get("loc", "0.0,0.0").split(",")
                return LocationInfo(
                    ip=data.get("ip", ""),
                    isp=data.get("org", ""), # Em ipinfo o ISP vem no campo org
                    asn=data.get("org", "").split(" ")[0] if data.get("org") else "",
                    city=data.get("city", ""),
                    region=data.get("region", ""),
                    country=data.get("country", ""),
                    lat=float(loc[0]) if len(loc) == 2 else 0.0,
                    lon=float(loc[1]) if len(loc) == 2 else 0.0,
                    timezone=data.get("timezone", "")
                )
        except Exception as e:
            self.logger.error(f"Erro ao fazer parsing dos dados da API {source}: {e}")
            return None
        return None