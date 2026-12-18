"""Consulta local do próximo salto IPv4. Nenhum comando recebe texto da interface."""

import ctypes
import ipaddress
import json
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path

import psutil

from workers import native_tools
from workers.ip_worker import active_interface

REFERENCE = "8.8.8.8"


@dataclass(frozen=True)
class Route:
    gateway: str = ""
    device: str = ""
    source: str = ""
    state: str = "unknown"


def _route(gateway, device, source=""):
    ip = ipaddress.IPv4Address(gateway or "0.0.0.0")
    if ip.is_unspecified or ip.is_loopback:
        return Route("", device, source, "direct")
    if ip.is_multicast or ip.is_reserved:
        return Route(device=device, source=source)
    return Route(str(ip), device, source, "ok")


class _ForwardRow(ctypes.Structure):
    # MIB_IPFORWARDROW do IP Helper. Todos os campos ocupam 32 bits.
    _fields_ = [
        (name, ctypes.c_uint32)
        for name in (
            "destination",
            "mask",
            "policy",
            "next_hop",
            "interface",
            "route_type",
            "protocol",
            "age",
            "next_as",
            "metric1",
            "metric2",
            "metric3",
            "metric4",
            "metric5",
        )
    ]


def _windows(target):
    library = ctypes.WinDLL("iphlpapi.dll", winmode=0x800)
    best = library.GetBestRoute
    best.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(_ForwardRow)]
    best.restype = ctypes.c_uint32
    row = _ForwardRow()
    dest = ctypes.c_uint32.from_buffer_copy(socket.inet_aton(target))
    result = best(dest, 0, ctypes.byref(row))
    if result:
        return Route(state="missing" if result in (1231, 1232, 1168) else "unknown")
    hop = socket.inet_ntoa(bytes(ctypes.c_uint32(row.next_hop)))
    return _route(hop, str(row.interface))


def _proc_route(device, source, table):
    """Recurso para distribuições sem iproute2. Restringe a busca à interface ativa."""
    routes = []
    for line in table.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8 or fields[0] != device or fields[1] != "00000000" or fields[7] != "00000000":
            continue
        flags = int(fields[3], 16)
        if (flags & 1) and not flags & 0x200:
            address = socket.inet_ntoa(int(fields[2], 16).to_bytes(4, "little"))
            routes.append((int(fields[6]), address))
    if not routes:
        return Route(device=device, source=source)
    best = min(row[0] for row in routes)
    hops = {addr for metric, addr in routes if metric == best}
    if len(hops) != 1:
        return Route(device=device, source=source)
    return _route(hops.pop(), device, source)


def _linux(target):
    try:
        result = subprocess.run(
            [native_tools.tool("ip"), "-j", "-4", "route", "get", target],
            capture_output=True,
            timeout=1,
            check=False,
            **native_tools.process_options(),
        )
    except FileNotFoundError:
        if target != REFERENCE:
            return Route()
        device, source = active_interface()
        if not device:
            return Route()
        return _proc_route(device, source, Path("/proc/net/route").read_text(encoding="utf-8"))
    if result.returncode:
        missing = "Network is unreachable" in result.stderr or "No route to host" in result.stderr
        return Route(state="missing" if missing else "unknown")
    items = json.loads(result.stdout)
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        return Route()
    data = items[0]
    return _route(data.get("gateway"), data.get("dev", ""), data.get("prefsrc", ""))


def current_route(target=REFERENCE):
    try:
        if native_tools.WINDOWS:
            return _windows(target)
        if native_tools.LINUX:
            return _linux(target)
    except (
        OSError,
        ValueError,
        TypeError,
        OverflowError,
        psutil.Error,
        subprocess.SubprocessError,
        AttributeError,
    ):
        pass
    return Route()
