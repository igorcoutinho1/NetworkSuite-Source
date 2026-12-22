"""Comandos do sistema para diagnósticos IPv4, sem interpretação pelo shell."""

import ipaddress
import os
import re
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
RTT = re.compile(r"(?:time|tempo|zeit)\s*[=<]\s*(\d+(?:[.,]\d+)?)\s*ms", re.I)


def destination(value):
    name = value.strip().rstrip(".")
    try:
        return str(ipaddress.IPv4Address(name))
    except ValueError:
        pass
    try:
        name = name.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("Informe um domínio ou IPv4 válido.") from exc
    if (
        not name
        or len(name) > 253
        or any(
            not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part)
            for part in name.split(".")
        )
    ):
        raise ValueError("Informe um domínio ou IPv4 válido.")
    return name


def tool(name):
    if not re.fullmatch("[a-z][a-z0-9-]*", name):
        raise ValueError("Nome de utilitário inválido.")
    if WINDOWS:
        return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / (name + ".exe"))
    for folder in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"):
        path = Path(folder) / name
        if path.is_file():
            return str(path)
    return "/usr/bin/" + name


def process_options():
    env = os.environ.copy()
    if not WINDOWS:
        env["LC_ALL"] = "C"
        if getattr(sys, "frozen", False):
            original = env.get("LD_LIBRARY_PATH_ORIG")
            if original:
                env["LD_LIBRARY_PATH"] = original
            else:
                env.pop("LD_LIBRARY_PATH", None)
    return dict(
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        text=True,
        errors="replace",
        encoding="cp850" if WINDOWS else "utf-8",
    )


def ping_command(host, count=None, size=None):
    options = [tool("ping"), "-4"]
    if WINDOWS:
        options += ["-n", str(count)] if count else ["-t"]
        options += ["-w", "1200"]
        if size is not None:
            options += ["-l", str(size)]
    else:
        options += ["-n", "-W", "2"]
        options += ["-c", str(count)] if count else ["-O"]
        if size is not None:
            options += ["-s", str(size)]
    return [*options, destination(host)]


def trace_command(host, quick=False):
    if WINDOWS:
        options = [tool("tracert"), "-4"]
        if quick:
            options += ["-d", "-h", "30", "-w", "800"]
    else:
        options = [tool("traceroute"), "-4", "-n", "-q", "3", "-w", "1" if quick else "2"]
    return [*options, destination(host)]


def parse_rtt(line):
    match = RTT.search(line)
    if match:
        return float(match[1].replace(",", "."))
    return None


def stop_process(proc):
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except OSError:
            pass


def reap(proc):
    """Somente no worker que abriu o subprocesso."""
    stop_process(proc)
    proc.stdout.close()
    try:
        proc.wait(timeout=1)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
