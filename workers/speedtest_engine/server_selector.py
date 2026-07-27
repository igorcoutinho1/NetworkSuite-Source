# workers/speedtest_engine/server_selector.py
import re
import requests
import xml.etree.ElementTree as ET
import logging
from typing import List, Callable
from .models import LocationInfo, ServerInfo
from .utils import calculate_haversine_distance

class ServerSelector:
    def __init__(self) -> None:
        self.logger = logging.getLogger("SpeedTest.ServerSelector")

    def fetch_servers(self, client_location: LocationInfo, is_cancelled: Callable[[], bool]) -> List[ServerInfo]:
        """Baixa a lista GLOBAL de servidores, ignorando bloqueios geográficos falsos do IP."""
        self.logger.info("Baixando lista Global de servidores da Ookla (Bypass de GeoIP)...")
        servers = []
        try:
            # Requisita o XML bruto com milhares de servidores
            headers = {'User-Agent': 'Mozilla/5.0'}
            resp = requests.get("https://c.speedtest.net/speedtest-servers-static.php", headers=headers, timeout=10)
            root = ET.fromstring(resp.content)

            for server_xml in root.findall('.//server'):
                if is_cancelled(): return []
                
                country = server_xml.get('country', '')
                # Filtra apenas servidores do mesmo país do usuário para economizar memória
                if client_location.country and country != client_location.country:
                    continue

                lat = float(server_xml.get('lat', 0.0))
                lon = float(server_xml.get('lon', 0.0))
                distance = calculate_haversine_distance(client_location.lat, client_location.lon, lat, lon)
                
                server = ServerInfo(
                    url=server_xml.get('url', ''),
                    lat=lat,
                    lon=lon,
                    name=server_xml.get('name', ''),
                    country=country,
                    sponsor=server_xml.get('sponsor', ''),
                    server_id=str(server_xml.get('id', '')),
                    host=server_xml.get('host', ''),
                    distance=distance
                )
                servers.append(server)
        except Exception as e:
            self.logger.error(f"Erro ao buscar servidores globais: {e}")
            raise ConnectionError("Falha ao baixar lista de servidores.")
        return servers

    def get_best_servers(self, servers: List[ServerInfo], client_location: LocationInfo, limit: int = 10) -> List[ServerInfo]:
        """Extrai a essência do Provedor (NLP) e aplica pontuação baseada em proximidade e ISP."""
        client_isp = client_location.isp.lower()
        stopwords = {'provedor', 'banda', 'larga', 'eireli', 'ltda', 'telecom', 'internet', 's.a.', 'sa', 's/a', 'comunicações', 'fibra', 'net', 'com', 'br', 'isp', 'tecnologia'}
        
        raw_words = re.findall(r'\b[a-z]{3,}\b', client_isp)
        keywords = [w for w in raw_words if w not in stopwords]

        def ranking_score(srv: ServerInfo) -> float:
            sponsor_clean = srv.sponsor.lower()
            name_clean = srv.name.lower()
            bonus = 0
            
            # Se encontrar a palavra-chave do provedor (ex: "way"), joga o servidor para o 1º lugar absoluto
            for kw in keywords:
                if kw in sponsor_clean or kw in name_clean:
                    bonus -= 100000 
                    break
            
            return srv.distance + bonus

        ranked_servers = sorted(servers, key=ranking_score)
        return ranked_servers[:limit]