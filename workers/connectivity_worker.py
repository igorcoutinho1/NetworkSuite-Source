"""Quatro observações independentes da conexão IPv4 em uma única rodada."""

import logging
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from threading import Event

import dns.exception
import dns.resolver
from PySide6.QtCore import QThread, Signal

from workers.ipv4_route import REFERENCE, Route, current_route
from workers.speedtest_engine.ping_service import PingService

EXTERNAL = (REFERENCE, "1.1.1.1")
DOMAIN = "example.com."
INTERVAL = 5
HISTORY_LIMIT = 60


@dataclass(frozen=True)
class Reading:
    ok: bool | None
    detail: str
    ms: float | None = None
    refused: bool = False

    @property
    def duration(self):
        if self.ms is None:
            return "—"
        if self.ms < 0.1:
            return "<0,1 ms"
        return f"{self.ms:.1f} ms".replace(".", ",")


@dataclass(frozen=True)
class Diagnosis:
    title: str
    guidance: str
    tone: str


@dataclass(frozen=True)
class Round:
    stamp: datetime
    route: Route
    gateway: Reading
    first: Reading
    second: Reading
    dns: Reading

    @property
    def checks(self):
        return self.gateway, self.first, self.second, self.dns

    @property
    def targets(self):
        return (self.route.gateway or "Rota IPv4", *(f"{ip}:443" for ip in EXTERNAL), DOMAIN.rstrip("."))

    @property
    def diagnosis(self):
        return interpret(self)


def interpret(row):
    if row.route.state == "changed":
        return Diagnosis(
            "A rota mudou durante a medição",
            "Repita a verificação na conexão atual. Os resultados desta rodada foram descartados.",
            "warning",
        )
    a, b = row.first.ok, row.second.ok
    external = a is True or b is True
    dns_ok = row.dns.ok
    if external:
        if dns_ok is False:
            return Diagnosis(
                "Falha na consulta DNS",
                "Houve conexão por IP. Use Consulta DNS para verificar outro domínio com o mesmo resolvedor.",
                "warning",
            )
        if dns_ok is None:
            return Diagnosis(
                "Acesso por IP com DNS inconclusivo",
                "Confira se há servidores DNS configurados na conexão ativa e repita a consulta.",
                "warning",
            )
        if a is not True or b is not True:
            return Diagnosis(
                "Acesso externo parcial",
                "Apenas um destino confirmou conexão TCP. Confira a rota e possíveis filtros para o outro endereço.",
                "warning",
            )
        if row.gateway.ok is False:
            return Diagnosis(
                "Acesso externo com gateway sem resposta",
                "Os dois destinos e o DNS responderam. O roteador pode filtrar ping ou limitar as respostas ICMP.",
                "info",
            )
        if row.gateway.ok is None:
            return Diagnosis(
                "Internet e DNS responderam",
                "O gateway não pôde ser testado. Uma VPN ou rota direta pode não ter um próximo salto IPv4.",
                "info",
            )
        return Diagnosis(
            "Conectividade verificada",
            "O gateway, os dois destinos TCP e a consulta DNS responderam nesta rodada.",
            "good",
        )
    if row.first.refused or row.second.refused:
        return Diagnosis(
            "Conexão TCP recusada",
            "Houve uma recusa na porta 443. Verifique regras de saída e o destino antes de concluir que a rede caiu.",
            "warning",
        )
    if row.route.state == "missing":
        return Diagnosis(
            "Rota IPv4 indisponível",
            "Confira o adaptador, o endereço IPv4 e a rota de saída. Uma resposta DNS pode vir da rede local ou do cache.",
            "error",
        )
    if a is None or b is None:
        return Diagnosis(
            "Verificação externa inconclusiva",
            "Confira permissões e filtros locais. Faltam resultados para avaliar o acesso por IP.",
            "warning",
        )
    if row.gateway.ok is True:
        return Diagnosis(
            "Gateway acessível, destinos externos sem conexão",
            "Verifique a saída para a internet, a VPN e as regras de TCP na porta 443. A falha pode estar após o gateway.",
            "warning",
        )
    if dns_ok is True:
        return Diagnosis(
            "DNS respondeu, mas o acesso por IP falhou",
            "O DNS pode ter usado uma resposta em cache. Confira a rede local, o proxy e as regras de saída.",
            "warning",
        )
    if row.gateway.ok is False:
        return Diagnosis(
            "Possível falha na rede local",
            "O gateway e os dois destinos externos não responderam. Confira o cabo ou Wi-Fi e o roteador antes de avaliar a operadora.",
            "error",
        )
    return Diagnosis(
        "Sem confirmação de acesso externo",
        "O gateway não pôde ser testado. Verifique a interface ativa e possíveis restrições de saída.",
        "warning",
    )


def _elapsed(start):
    return (time.perf_counter() - start) * 1000


def tcp_check(ip):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(2)
            start = time.perf_counter()
            sock.connect((ip, 443))
            return Reading(True, "Conectado", _elapsed(start))
    except TimeoutError:
        return Reading(False, "Tempo esgotado")
    except ConnectionRefusedError:
        return Reading(False, "Conexão recusada", refused=True)
    except PermissionError:
        return Reading(None, "Acesso restrito")
    except OSError:
        return Reading(False, "Sem conexão TCP")


def dns_check():
    try:
        resolver = dns.resolver.Resolver()
        resolver.timeout = 1
        start = time.perf_counter()
        answer = resolver.resolve(DOMAIN, "A", search=False, lifetime=2.5)
        if answer.rrset:
            return Reading(True, "Resolvido", _elapsed(start))
        return Reading(False, "Sem registro A")
    except dns.resolver.NoResolverConfiguration:
        return Reading(None, "DNS não configurado")
    except dns.resolver.NXDOMAIN:
        return Reading(False, "Nome inexistente")
    except dns.resolver.NoAnswer:
        return Reading(False, "Sem registro A")
    except dns.resolver.NoNameservers:
        return Reading(False, "Falha no resolvedor")
    except dns.exception.Timeout:
        return Reading(False, "Tempo esgotado")
    except (OSError, dns.exception.DNSException):
        return Reading(None, "DNS indisponível")


class ConnectivityWorker(QThread):
    measured = Signal(object)
    failed = Signal()

    def __init__(self, continuous=False):
        super().__init__()
        self.continuous = continuous
        self.stopping = Event()
        self.ping = PingService()

    def check_gateway(self, route):
        if not route.gateway:
            return Reading(
                None,
                {"direct": "Rota direta", "missing": "Sem rota IPv4"}.get(
                    route.state, "Não identificado"
                ),
            )
        result, values = self.ping.execute_icmp_ping(route.gateway, 1, self.stopping.is_set)
        if values:
            return Reading(True, "Respondeu", values[0])
        if result.packet_loss is None:
            return Reading(None, "Ping indisponível")
        return Reading(False, "Sem resposta")

    def measure(self, pool):
        route = current_route()
        if self.stopping.is_set():
            return None
        stamp = datetime.now().astimezone()
        jobs = [
            pool.submit(self.check_gateway, route),
            pool.submit(tcp_check, EXTERNAL[0]),
            pool.submit(tcp_check, EXTERNAL[1]),
            pool.submit(dns_check),
        ]
        checks = [job.result() for job in jobs]
        if self.stopping.is_set():
            return None
        if current_route() != route:
            return Round(stamp, Route(state="changed"), *([Reading(None, "Rota alterada")] * 4))
        return Round(stamp, route, *checks)

    def run(self):
        try:
            with ThreadPoolExecutor(max_workers=4, thread_name_prefix="connectivity") as pool:
                while not self.stopping.is_set():
                    start = time.monotonic()
                    row = self.measure(pool)
                    if self.stopping.is_set() or row is None:
                        break
                    self.measured.emit(row)
                    if not self.continuous:
                        break
                    self.stopping.wait(max(0.25, INTERVAL - (time.monotonic() - start)))
        except Exception as exc:
            if not self.stopping.is_set():
                logging.getLogger("NetworkSuite").warning(
                    "Falha na rodada de conectividade (%s)", type(exc).__name__
                )
                self.failed.emit()

    def stop(self):
        self.stopping.set()
        self.requestInterruption()
        self.ping.interrupt()
