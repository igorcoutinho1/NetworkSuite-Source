import csv
import subprocess

from PySide6.QtCore import QThread, Signal

from workers.ip_worker import active_interface
from workers.native_tools import WINDOWS, process_options, tool


def parse_nmcli(text):
    rows = csv.reader(text.splitlines(), delimiter=":", escapechar="\\", quoting=csv.QUOTE_NONE)
    for row in rows:
        if len(row) != 6 or row[0] != "*":
            continue
        _, ssid, channel, strength, security, device = row
        return {
            "Nome": device,
            "SSID": ssid or "Rede oculta",
            "Canal": channel,
            "Sinal": strength,
            "Autenticação": security or "—",
            "Estado": "Conectado",
        }
    return {}


def parse_netsh(text):
    data = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        key = key.strip()
        if not sep or not key or "bssid" in key.lower():
            continue
        if key in ("Name", "Nome") and data:
            if "Signal" in data or "Sinal" in data:
                break
            data = {}
        data[key] = value.strip()
    return data


class WifiWorker(QThread):
    result_ready = Signal(dict)
    error = Signal(str)

    def _get_independent_local_ip(self):
        return active_interface()[1]

    def run(self):
        try:
            if WINDOWS:
                cmd = [tool("netsh"), "wlan", "show", "interfaces"]
            else:
                cmd = [
                    tool("nmcli"),
                    "-t",
                    "-e",
                    "yes",
                    "-f",
                    "IN-USE,SSID,CHAN,SIGNAL,SECURITY,DEVICE",
                    "device",
                    "wifi",
                    "list",
                    "--rescan",
                    "no",
                ]
            output = subprocess.check_output(
                cmd, stderr=subprocess.DEVNULL, timeout=8, **process_options()
            )
            data = parse_netsh(output) if WINDOWS else parse_nmcli(output)
            value = data.get("Sinal", data.get("Signal"))
            if value is None:
                self.error.emit(
                    "Sem sinal disponível. Confira a conexão Wi-Fi e as permissões do sistema."
                )
                return
            signal = int(value.strip().rstrip("%"))
            if not 0 <= signal <= 100:
                raise ValueError
            data["signal_percent"] = signal
            data["IP Local da Máquina"] = self._get_independent_local_ip() or "—"
            self.result_ready.emit(data)
        except FileNotFoundError:
            self.error.emit(
                "O Windows não encontrou netsh."
                if WINDOWS
                else "Wi-Fi requer o utilitário nmcli do NetworkManager."
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            self.error.emit("Confira o serviço de rede sem fio e as permissões de acesso.")
