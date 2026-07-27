# workers/tracert_worker.py
import subprocess
import re
from typing import Dict, Any, Optional
from PySide6.QtCore import QThread, Signal

class TracertWorker(QThread):
    """
    Worker para executar o Tracert em segundo plano e fazer o parsing linha a linha.
    """
    new_hop = Signal(dict)
    finished = Signal()
    error = Signal(str)

    def __init__(self, host: str) -> None:
        super().__init__()
        self.host = host
        self._is_running = True
        self.process: Optional[subprocess.Popen] = None

    def run(self) -> None:
        # Comando tracert nativo do Windows forçando IPv4
        cmd = ["tracert", "-4", self.host]
        
        try:
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=0x08000000  # Oculta a janela do CMD
            )
        except Exception as e:
            self.error.emit(f"Erro ao iniciar tracert: {e}")
            return

        while self._is_running and self.process.poll() is None:
            line = self.process.stdout.readline()
            if not line:
                break
                
            line = line.strip()
            # Ignora cabeçalhos e linhas vazias
            if not line or "Rastreando" in line or "Tracing" in line or "sobre" in line or "over" in line:
                continue
                
            if "Concluído" in line or "Complete" in line:
                break

            hop_data = self._parse_line(line)
            if hop_data:
                self.new_hop.emit(hop_data)

        self.finished.emit()

    def _parse_line(self, line: str) -> Optional[Dict[str, Any]]:
        """Interpreta uma linha de saída do Tracert do Windows."""
        # Padrão para pegar o número do salto (Hop) no início da linha
        hop_match = re.match(r'^(\d+)\s+(.*)', line)
        if not hop_match:
            return None

        hop_num = hop_match.group(1)
        remainder = hop_match.group(2)

        # Extrai os três tempos (ou asteriscos de timeout)
        # O Regex busca algo como "10 ms", "<1 ms" ou "*"
        times_regex = r'(<?\d+\s+ms|\*)'
        times = re.findall(times_regex, remainder)
        
        # Garante que sempre teremos 3 posições lidas para os tempos
        while len(times) < 3:
            times.append("*")
            
        t1, t2, t3 = times[:3]

        # Extrai o resto da string que contém Host e IP
        # Ex: "dns.google [8.8.8.8]" ou "8.8.8.8" ou "Esgotado o tempo limite"
        host_ip_str = re.sub(times_regex, '', remainder).strip()
        
        hostname = "-"
        ip = "-"
        status = "Sucesso"
        
        if "esgotado" in host_ip_str.lower() or "timed out" in host_ip_str.lower() or not host_ip_str:
            status = "Timeout"
        else:
            # Tenta separar Hostname de IP
            ip_match = re.search(r'\[(.*?)\]', host_ip_str)
            if ip_match:
                ip = ip_match.group(1)
                hostname = host_ip_str.replace(f"[{ip}]", "").strip()
            else:
                # Se não tem colchetes, é apenas IP ou apenas Host
                ip = host_ip_str
                hostname = host_ip_str

        # Cálculos de tempo médio e Perda
        numeric_times = []
        lost_count = 0
        
        for t in [t1, t2, t3]:
            if t == '*':
                lost_count += 1
            else:
                num = int(re.sub(r'[^\d]', '', t))  # Limpa "<" e "ms"
                numeric_times.append(num)

        avg = sum(numeric_times) // len(numeric_times) if numeric_times else 0
        loss_pct = (lost_count / 3) * 100

        if loss_pct == 100:
            status = "Drop"
        elif loss_pct > 0:
            status = "Instável"

        return {
            "hop": hop_num,
            "t1": t1,
            "t2": t2,
            "t3": t3,
            "avg": f"{avg} ms" if numeric_times else "-",
            "loss": f"{loss_pct:.0f}%",
            "hostname": hostname,
            "ip": ip,
            "status": status
        }

    def stop(self) -> None:
        self._is_running = False
        if self.process:
            self.process.terminate()
        self.wait()