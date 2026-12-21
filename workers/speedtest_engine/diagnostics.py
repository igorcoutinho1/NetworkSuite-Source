"""Causas seguras para exibição. URLs e exceções de rede podem conter dados locais."""

import errno
import socket
import ssl
from dataclasses import dataclass
from http.client import IncompleteRead, RemoteDisconnected
from urllib.error import HTTPError

import requests
from urllib3 import exceptions as http


class InvalidTransfer(RuntimeError):
    """Mensagem gerada pela suíte, sem o texto bruto da resposta de rede."""


class Rejected(OSError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"HTTP {status}")


def describe(exc):
    causes = []
    pending = [exc]
    while pending and len(causes) < 12:
        e = pending.pop()
        if any(e is prev for prev in causes):
            continue
        causes.append(e)
        pending.extend(
            child
            for child in (e.__cause__, e.__context__, getattr(e, "reason", None), *e.args)
            if isinstance(child, BaseException)
        )

    def has(*types):
        return any(isinstance(e, types) for e in causes)

    for e in causes:
        if isinstance(e, InvalidTransfer):
            return str(e)
        if isinstance(e, (HTTPError, Rejected)):
            code = e.code if isinstance(e, HTTPError) else e.status
            detail = {
                401: "autenticação exigida",
                403: "acesso recusado",
                404: "arquivo de teste ausente",
                407: "autenticação do proxy exigida",
                429: "limite de solicitações atingido",
                503: "serviço indisponível",
            }.get(code, "redirecionamento recusado" if 300 <= code < 400 else "resposta inesperada")
            return f"HTTP {code} · {detail}"
    if has(ssl.SSLCertVerificationError):
        code = next(
            (
                getattr(e, "verify_code", None)
                for e in causes
                if isinstance(e, ssl.SSLCertVerificationError)
            ),
            None,
        )
        detail = {
            9: "ainda não válido",
            10: "expirado",
            18: "autoassinado",
            19: "cadeia sem confiança",
            20: "emissor não reconhecido",
            21: "cadeia incompleta",
            62: "nome do servidor divergente",
            64: "IP divergente",
        }.get(code)
        return f"Certificado TLS · {detail}" if detail else "Certificado TLS inválido ou sem confiança"
    if has(http.ProxyError, requests.exceptions.ProxyError):
        return "Não foi possível conectar ao proxy"
    if has(socket.gaierror, http.NameResolutionError):
        return "Falha de DNS ao localizar o servidor"
    if has(TimeoutError, http.TimeoutError, requests.Timeout) and not has(http.NewConnectionError):
        return "Tempo de conexão ou leitura esgotado"
    if has(ssl.SSLError, http.SSLError, requests.exceptions.SSLError):
        return "Falha ao estabelecer a conexão TLS"
    if has(ConnectionRefusedError):
        return "Conexão recusada pelo destino"
    if has(http.IncompleteRead, IncompleteRead):
        return "Resposta incompleta"
    if has(ConnectionResetError, RemoteDisconnected, http.ProtocolError, BrokenPipeError):
        return "Conexão interrompida durante a transferência"
    if any(
        isinstance(e, OSError) and e.errno in {errno.ENETUNREACH, errno.EHOSTUNREACH} for e in causes
    ):
        return "Rede ou destino inacessível"
    return "Não foi possível concluir a transferência HTTPS"


def validate_download(headers, chunk):
    if not chunk:
        raise InvalidTransfer("Resposta vazia do servidor")
    content = headers.get("Content-Type", "").lower()
    if (
        "html" in content
        or "json" in content
        or content.startswith("text/")
        or chunk[:128]
        .lstrip()
        .lower()
        .startswith((b"<!doctype", b"<html", b"<head", b"<body", b"<?xml"))
    ):
        raise InvalidTransfer("O servidor devolveu uma página ou texto em vez do arquivo de teste")
    if headers.get("Content-Encoding", "identity").lower() != "identity":
        raise InvalidTransfer("O arquivo de teste chegou comprimido")
    declared = headers.get("Content-Length")
    if declared is not None and (
        not str(declared).isdigit() or len(str(declared)) > 12 or int(declared) < 1024
    ):
        raise InvalidTransfer("Tamanho de download incompatível")


@dataclass(frozen=True)
class Attempt:
    server_id: str
    phase: str
    mode: str
    reason: str
    count: int = 0
    failures: int = 0
    volume: int = 0
    elapsed: float = 0
    success: bool = False
    port: int = 0

    def line(self):
        target = (
            "Cloudflare"
            if self.server_id == "CF"
            else (f"ID {self.server_id}" if self.server_id else "Catálogo")
        )
        if self.port:
            target += f" · TCP {self.port}"
        return f"{target}   ·   {self.phase}   ·   {self.reason}"

    def detail(self):
        lines = [self.line(), self.mode]
        if self.count:
            count = "1 solicitação" if self.count == 1 else f"{self.count} solicitações"
            failures = "1 falha" if self.failures == 1 else f"{self.failures} falhas"
            volume = "1 byte" if self.volume == 1 else f"{self.volume} bytes"
            duration = f"{self.elapsed:.2f} s".replace(".", ",")
            lines.append("   ·   ".join((count, failures, volume, duration)))
        return "\n".join(lines)


def suggestion(reason):
    if "TLS" in reason:
        return "Houve resposta TLS. Confira a data e a hora do computador. A falha de certificado não confirma bloqueio de porta."
    if "429" in reason:
        return "Aguarde antes de repetir o teste com este servidor."
    if "upload" in reason.lower():
        return "O download respondeu, mas o envio não foi confirmado. Repita a verificação antes de medir a velocidade."
    if "DNS" in reason:
        return "Verifique a resolução de nomes em Conectividade."
    if "página" in reason or "407" in reason or "401" in reason:
        return "Verifique se a rede ou o proxy exige login."
    if "403" in reason or "404" in reason:
        return "O servidor pode responder ao ping e recusar o arquivo de teste. Confira o ID e a compatibilidade HTTPS."
    if "Tempo" in reason:
        return "Verifique a estabilidade da conexão e repita com o mesmo ID."
    return "Confira o servidor selecionado e o método em Ajustes antes de repetir o teste."
