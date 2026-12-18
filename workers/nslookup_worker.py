# workers/nslookup_worker.py
import ipaddress
import time

import dns.resolver
import dns.reversename
from PySide6.QtCore import QThread, Signal


class NSLookupWorker(QThread):
    """
    Worker para realizar consultas DNS (NSLookup).
    Inteligente: Detecta se é Domínio (busca A, MX, etc) ou IP (Busca Reversa PTR).
    """

    new_record = Signal(dict)
    error = Signal(str)

    def __init__(self, target: str, dns_server: str = "") -> None:
        super().__init__()
        self.target = target.strip()
        self.dns_server = dns_server.strip()
        self._is_running = True

        # Mapeamento para nomes descritivos
        self.type_names = {
            "A": "Endereço IPv4 (A)",
            "AAAA": "Endereço IPv6 (AAAA)",
            "CNAME": "Nome Canônico (CNAME)",
            "MX": "Servidor de E-mail (MX)",
            "NS": "Servidor de Nomes (NS)",
            "TXT": "Texto (TXT)",
            "PTR": "DNS Reverso (PTR)",
        }

    def _resolve_ip(self, hostname: str, parent_resolver: dns.resolver.Resolver) -> str:
        """Tenta descobrir o IPv4 de um hostname retornado nos registros MX, NS ou CNAME."""
        try:
            sub_resolver = dns.resolver.Resolver(configure=False)
            sub_resolver.nameservers = parent_resolver.nameservers
            sub_resolver.lifetime = 2.0

            answer = sub_resolver.resolve(hostname, "A")
            return answer[0].to_text()
        except (dns.exception.DNSException, OSError, ValueError, IndexError):
            return ""

    def run(self) -> None:
        try:
            resolver = dns.resolver.Resolver(configure=not self.dns_server)
        except (OSError, dns.exception.DNSException):
            self.error.emit("O sistema não informou um servidor DNS. Informe um servidor na consulta.")
            return
        resolver.lifetime = 5.0

        if self.dns_server:
            try:
                resolver.nameservers = [self.dns_server]
            except (dns.exception.DNSException, OSError, ValueError, IndexError) as e:
                self.error.emit(f"Servidor DNS inválido: {e}")
                return

        # 1. Detecta se o Alvo é um IP ou Domínio
        is_ip = False
        try:
            ipaddress.ip_address(self.target)
            is_ip = True
        except ValueError:
            pass

        # 2. Define a estratégia de busca
        if is_ip:
            # Estratégia para IP: Tentar DNS Reverso (PTR)
            self._do_reverse_lookup(resolver)
        else:
            # Estratégia para Domínio: Buscar registros comuns
            self._do_domain_lookup(resolver)

    def _do_reverse_lookup(self, resolver: dns.resolver.Resolver) -> None:
        """Executa a consulta de DNS Reverso (PTR) para um IP."""
        start_time = time.time()
        try:
            # Converte o IP para o formato in-addr.arpa (Ex: 8.8.8.8 -> 8.8.8.8.in-addr.arpa)
            rev_name = dns.reversename.from_address(self.target)
            answers = resolver.resolve(rev_name, "PTR")
            elapsed_ms = int((time.time() - start_time) * 1000)

            for rdata in answers:
                if not self._is_running:
                    break

                value = rdata.to_text().strip('"')

                record_data = {
                    "type": self.type_names["PTR"],
                    "target": self.target,
                    "value": value,
                    "ttl": str(answers.rrset.ttl),
                    "time": f"{elapsed_ms} ms",
                    "server": resolver.nameservers[0] if resolver.nameservers else "Padrão",
                    "status": "Sucesso",
                }
                self.new_record.emit(record_data)

        except dns.resolver.NXDOMAIN:
            self.error.emit(f"Sem registro reverso (NXDOMAIN) para o IP: {self.target}")
        except dns.resolver.Timeout:
            self.error.emit("Timeout ao tentar o DNS Reverso.")
        except (dns.exception.DNSException, OSError, ValueError, IndexError) as e:
            self.error.emit(f"Erro na consulta reversa: {e!s}")

    def _do_domain_lookup(self, resolver: dns.resolver.Resolver) -> None:
        """Executa as consultas normais para um Domínio."""
        record_types = ["A", "AAAA", "CNAME", "MX", "NS", "TXT"]

        for qtype in record_types:
            if not self._is_running:
                break

            start_time = time.time()
            try:
                answers = resolver.resolve(self.target, qtype)
                elapsed_ms = int((time.time() - start_time) * 1000)

                for rdata in answers:
                    if not self._is_running:
                        break

                    value = rdata.to_text().strip('"')
                    extra_ip = ""

                    if qtype == "MX":
                        extra_ip = self._resolve_ip(rdata.exchange.to_text(), resolver)
                    elif qtype in ["NS", "CNAME"]:
                        extra_ip = self._resolve_ip(rdata.target.to_text(), resolver)

                    if extra_ip:
                        value = f"{value}  ➔  [{extra_ip}]"

                    type_friendly = self.type_names.get(qtype, qtype)

                    record_data = {
                        "type": type_friendly,
                        "target": self.target,
                        "value": value,
                        "ttl": str(answers.rrset.ttl),
                        "time": f"{elapsed_ms} ms",
                        "server": resolver.nameservers[0] if resolver.nameservers else "Padrão",
                        "status": "Sucesso",
                    }
                    self.new_record.emit(record_data)

            except dns.resolver.NoAnswer:
                pass
            except dns.resolver.NXDOMAIN:
                # Só avisa erro se falhar no primeiro registro (A), para evitar spam
                if qtype == "A":
                    self.error.emit(f"Domínio inexistente (NXDOMAIN): {self.target}")
                break
            except dns.resolver.Timeout:
                self.error.emit(f"Tempo esgotado na consulta {qtype}. Resultado incompleto.")
                break
            except (dns.exception.DNSException, OSError, ValueError, IndexError):
                self.error.emit(f"Consulta {qtype} indisponível. Confira o servidor DNS.")
                break

    def stop(self) -> None:
        self._is_running = False
