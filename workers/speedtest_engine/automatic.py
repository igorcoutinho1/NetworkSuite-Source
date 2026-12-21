"""Seleção por amostras úteis da aplicação, sem depender de ping ICMP."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from time import perf_counter
from urllib.parse import urlsplit

from urllib3.exceptions import HTTPError

from .diagnostics import Attempt, InvalidTransfer, describe
from .https_transport import EDGE_UPLOAD, check_download
from .models import ServerInfo
from .parallel import check_upload
from .server_selector import city_key


def port(server):
    return (urlsplit(server.url).port or 443) if server else 0


def edge():
    return ServerInfo(
        EDGE_UPLOAD,
        0,
        0,
        "Rede de distribuição",
        "",
        "Cloudflare",
        "CF",
        "speed.cloudflare.com",
        float("inf"),
    )


def shortlist(servers, location, recent_id):
    """Reserva uma vaga para um ID conhecido. Só uma amostra atual permite usá-lo."""
    city = city_key(location.city) if location else ""
    same = [s for s in servers if city and city_key(s.name) == city]
    known = next((s for s in servers if s.server_id == recent_id), None)
    nearby = [s for s in servers if s not in same]
    if known and (known in same or not same or known.distance <= 100):
        # O IP pode localizar a saída da operadora numa cidade vizinha.
        # Um ID recente da região compete com os locais na amostra atual.
        (same if known in same else nearby).remove(known)
        (same if city else nearby).insert(0, known)
    # Limite total de seis candidatos, com até três amostras em paralelo.
    local = same[:4]
    other = nearby[: 6 - len(local)]
    return [group[i : i + 3] for group in (local, other) for i in range(0, len(group), 3)]


def _sample(server, cancelled):
    if cancelled():
        raise InterruptedError
    start = perf_counter()
    try:
        check_download(server, True)
    except InterruptedError:
        raise
    except (OSError, InvalidTransfer, ValueError, HTTPError, HTTPException) as exc:
        return server, None, describe(exc)
    return server, perf_counter() - start, ""


def choose(servers, location, recent_id, cancelled, stage, observations):
    """Só acessa o serviço do catálogo e, como alternativa, o serviço HTTPS fixo."""
    groups = shortlist(servers, location, recent_id)
    if not groups:
        observations.append(
            Attempt("", "Busca regional", "Automático", "Nenhum servidor regional disponível")
        )
    for group in [*groups, [edge()]]:
        if cancelled():
            raise InterruptedError
        alternative = group[0].url == EDGE_UPLOAD
        stage(
            25,
            "Verificando a alternativa da Cloudflare em TCP 443…"
            if alternative
            else "Conferindo a resposta HTTPS dos servidores próximos…",
        )
        with ThreadPoolExecutor(max_workers=len(group), thread_name_prefix="speed-sample") as executor:
            samples = list(executor.map(lambda s: _sample(s, cancelled), group))
        if cancelled():
            raise InterruptedError
        usable = []
        for candidate, elapsed, reason in samples:
            if elapsed is None:
                observations.append(
                    Attempt(candidate.server_id, "Download", "Automático", reason, port=port(candidate))
                )
            else:
                usable.append((candidate, elapsed))
        for server, elapsed in sorted(usable, key=lambda item: item[1]):
            if cancelled():
                raise InterruptedError
            stage(35, f"Confirmando o envio · {server.name} · TCP {port(server)}")
            try:
                check_upload(server, cancelled)
            except InterruptedError:
                raise
            except (OSError, InvalidTransfer, ValueError, HTTPError, HTTPException) as exc:
                observations.append(
                    Attempt(server.server_id, "Upload", "Automático", describe(exc), port=port(server))
                )
                continue
            if cancelled():
                raise InterruptedError
            observations.append(
                Attempt(
                    server.server_id,
                    "HTTPS",
                    "Automático",
                    f"Download e upload confirmados · amostra inicial em {elapsed * 1000:.0f} ms",
                    success=True,
                    port=port(server),
                )
            )
            return server
    raise InvalidTransfer("Nenhum destino confirmou as amostras de download e upload.")
