import csv
import re
import socket
import subprocess

import psutil
from PySide6.QtCore import QThread, Signal

from workers.ip_worker import active_interface
from workers.native_tools import WINDOWS, process_options, tool


def select_radio(connected):
    if len(connected) > 1:
        active, _ = active_interface()
        for item in connected:
            if item.get("Nome", item.get("Name")) == active:
                return item
    return connected[0] if connected else {}


def parse_nmcli(text):
    connected = []
    rows = csv.reader(text.splitlines(), delimiter=":", escapechar="\\", quoting=csv.QUOTE_NONE)
    for row in rows:
        if len(row) not in (6, 7) or row[0] != "*":
            continue
        _, ssid, channel, strength, security, device, *freq = row
        data = {
            "Nome": device,
            **({"Frequência": freq[0]} if freq and freq[0] else {}),
            "SSID": ssid or "Rede oculta",
            "Canal": channel,
            "Sinal": strength,
            "Autenticação": security or "—",
            "Estado": "Conectado",
        }
        connected.append(data)
    return select_radio(connected)


def parse_netsh(text):
    interfaces = []
    data = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        key = key.strip()
        if not sep or not key or "bssid" in key.lower():
            continue
        if key in ("Name", "Nome") and data:
            interfaces.append(data)
            data = {}
        data[key] = value.strip()
    interfaces.append(data)
    connected = [item for item in interfaces if "Signal" in item or "Sinal" in item]
    return select_radio(connected) or data


def link_details(text):
    data = {}
    for key, pattern in (
        ("RSSI", r"signal:\s*(-?\d+\s+dBm)"),
        ("Frequência", r"freq:\s*(\d+)"),
        ("Largura do canal", r"\b((?:20|40|80|160|320)MHz)\b"),
        ("Taxa de recepção (Mbps)", r"rx bitrate:\s*([\d.]+) MBit/s"),
        ("Taxa de transmissão (Mbps)", r"tx bitrate:\s*([\d.]+) MBit/s"),
    ):
        match = re.search(pattern, text, re.I)
        if match:
            data[key] = match[1] + (" MHz" if key == "Frequência" else "")
    for kind, standard in (("EHT", "be"), ("HE", "ax"), ("VHT", "ac")):
        if re.search(r"\b" + kind + r"-MCS\b", text):
            data["Tipo de rádio"] = "802.11" + standard
            break
    return data


def rssi(data):
    value = data.get("RSSI", "")
    match = re.fullmatch(r"(-\d+)(?:\s*dBm)?", value, re.I)
    if match:
        return f"{match[1]} dBm"
    if "_estimated" in data:
        return f"{data['_estimated']:g} dBm (estimado)".replace(".", ",")
    return "—"


def output(args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=2, **process_options())


class WifiWorker(QThread):
    result_ready = Signal(dict)
    error = Signal(str)

    def _get_independent_local_ip(self, name):
        active, source = active_interface()
        addresses = [
            a.address for a in psutil.net_if_addrs().get(name, ()) if a.family == socket.AF_INET
        ]
        if active == name and source in addresses:
            return source
        return addresses[0] if len(addresses) == 1 else ""

    def read(self):
        if WINDOWS:
            data = parse_netsh(output([tool("netsh"), "wlan", "show", "interfaces"]))
        else:
            data = parse_nmcli(
                output(
                    [
                        tool("nmcli"),
                        "-t",
                        "-e",
                        "yes",
                        "-f",
                        "IN-USE,SSID,CHAN,SIGNAL,SECURITY,DEVICE,FREQ",
                        "device",
                        "wifi",
                        "list",
                        "--rescan",
                        "no",
                    ]
                )
            )
            if data:
                try:
                    data.update(link_details(output([tool("iw"), "dev", data["Nome"], "link"])))
                except (OSError, subprocess.SubprocessError):
                    pass
        value = data.get("Sinal", data.get("Signal"))
        if value is None:
            raise ConnectionError
        signal = int(value.strip().rstrip("%"))
        if not 0 <= signal <= 100:
            raise ValueError
        data["signal_percent"] = signal
        if WINDOWS:
            data["_estimated"] = signal / 2 - 100
        data["IP Local da Máquina"] = (
            self._get_independent_local_ip(data.get("Nome", data.get("Name", ""))) or "—"
        )
        return data

    def run(self):
        try:
            self.result_ready.emit(self.read())
        except FileNotFoundError:
            self.error.emit(
                "O Windows não encontrou netsh."
                if WINDOWS
                else "Wi-Fi requer o utilitário nmcli do NetworkManager."
            )
        except (OSError, subprocess.SubprocessError, ValueError, psutil.Error):
            self.error.emit(
                "Sem leitura do Wi-Fi. Confira a conexão, o serviço de rede e as permissões do sistema."
            )
