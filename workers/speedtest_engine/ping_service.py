# workers/speedtest_engine/ping_service.py
import subprocess
import re
import logging
from typing import List, Callable, Tuple
from .models import PingResult

class PingService:
    """
    Serviço dedicado à medição de latência via protocolo ICMP real.
    Garante que o programa não necessite de privilégios de Administrador.
    """
    def __init__(self) -> None:
        self.logger = logging.getLogger("SpeedTest.PingService")

    def execute_icmp_ping(self, host: str, count: int, is_cancelled: Callable[[], bool]) -> Tuple[PingResult, List[float]]:
        """
        Executa disparos de ping e analisa o retorno em tempo real.
        Retorna o resultado consolidado e a lista bruta de RTTs (usada para o Jitter).
        """
        # Extrai apenas o IP ou Domínio (Remove portas, caso existam ex: host.com:8080)
        target = host.split(":")[0]
        self.logger.info(f"Iniciando Ping ICMP para {target} ({count} pacotes)")
        
        # -n = contagem (Windows), -4 = força IPv4 para evitar timeouts longos de IPv6
        cmd = ["ping", "-4", "-n", str(count), target]
        
        rtt_list: List[float] = []
        sent, received = 0, 0
        
        try:
            # CREATE_NO_WINDOW para esconder a tela do CMD no Windows
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, 
                text=True, creationflags=0x08000000
            )

            while True:
                # Checa interrupção do usuário (Botão Cancelar)
                if is_cancelled():
                    self.logger.info("Ping ICMP cancelado pelo usuário.")
                    proc.terminate()
                    break

                line = proc.stdout.readline()
                if not line and proc.poll() is not None:
                    break

                line = line.strip()
                if not line: continue

                # Identifica linhas de disparo
                if "Disparando" in line or "Pinging" in line:
                    continue
                    
                # Só contabiliza se for uma linha de resposta real
                if "bytes=" in line.lower() or "esgotado" in line.lower() or "timed out" in line.lower():
                    sent += 1

                # Extrai o tempo (ms)
                match = re.search(r'(?:time|tempo)[=<]\s*(\d+)\s*ms', line, re.IGNORECASE)
                if match:
                    ms = float(match.group(1))
                    received += 1
                    rtt_list.append(ms)

        except Exception as e:
            self.logger.error(f"Falha na execução do Ping ICMP: {e}")
            raise RuntimeError(f"Erro ao executar ping contra {target}")

        # Consolidação dos Resultados
        if received == 0:
            return PingResult(0.0, 0.0, 0.0, 100.0, sent, received), []

        min_rtt = min(rtt_list)
        max_rtt = max(rtt_list)
        avg_rtt = sum(rtt_list) / len(rtt_list)
        loss = ((sent - received) / sent) * 100 if sent > 0 else 0.0

        result = PingResult(
            min_rtt=min_rtt,
            max_rtt=max_rtt,
            avg_rtt=avg_rtt,
            packet_loss=loss,
            sent=sent,
            received=received
        )
        return result, rtt_list