# workers/wifi_worker.py
import socket
import subprocess

from PySide6.QtCore import QThread, Signal


class WifiWorker(QThread):
    """Lê os dados do Wi-Fi via netsh e obtém o IP local da máquina por comando independente."""

    result_ready = Signal(dict)
    error = Signal(str)

    def _get_independent_local_ip(self) -> str:
        """Função à parte para identificar o IPv4 real da máquina de forma isolada."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                return s.getsockname()[0]
        except OSError:
            try:
                return socket.gethostbyname(socket.gethostname())
            except OSError:
                return "127.0.0.1"

    def run(self) -> None:
        try:
            # 1. Obtém o IP da máquina usando o comando independente à parte
            machine_ipv4 = self._get_independent_local_ip()

            # 2. Executa o netsh apenas para coletar os parâmetros do Wi-Fi
            output = subprocess.check_output(
                ["netsh", "wlan", "show", "interfaces"],
                creationflags=subprocess.CREATE_NO_WINDOW,
                text=True,
                encoding="cp850",
                timeout=8,
                errors="replace",
            )

            if "There is no wireless interface" in output or "Não há interface" in output:
                self.error.emit("Nenhum adaptador Wi-Fi detectado ou conectado no momento.")
                return

            data = {}
            for line in output.split("\n"):
                if ":" in line:
                    parts = line.split(":", 1)
                    key = parts[0].strip()
                    val = parts[1].strip()
                    data[key] = val

            # Remove campos de IPv6 ou BSSID gerados pelo netsh
            keys_to_remove = [
                k for k in data if "ipv6" in k.lower() or "v6" in k.lower() or "bssid" in k.lower()
            ]
            for k in keys_to_remove:
                del data[k]

            # Extração da porcentagem de sinal
            signal_str = data.get("Sinal", data.get("Signal", "0%"))
            if "Sinal" not in data and "Signal" not in data:
                self.error.emit(
                    "Sem dados de sinal. Verifique a conexão Wi-Fi e a permissão de localização no Windows."
                )
                return
            signal_percent = int(signal_str.replace("%", "").strip())
            data["signal_percent"] = signal_percent

            # Adiciona de forma limpa o IP obtido pelo comando isolado
            data["IP Local da Máquina"] = machine_ipv4

            self.result_ready.emit(data)

        except (subprocess.SubprocessError, OSError, ValueError, AttributeError) as e:
            self.error.emit(f"Erro ao ler informações do Wi-Fi: {e!s}")
