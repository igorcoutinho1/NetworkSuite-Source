# workers/speedtest_engine/jitter_service.py
import logging
from typing import List

class JitterService:
    """
    Serviço matemático para cálculo rigoroso de Jitter.
    Jitter é a flutuação da latência (o desvio padrão entre as amostras de ping).
    """
    def __init__(self) -> None:
        self.logger = logging.getLogger("SpeedTest.JitterService")

    def calculate_jitter(self, rtt_list: List[float]) -> float:
        """
        Calcula o Jitter baseado na especificação IETF RFC 3393 (reduzida).
        Média das diferenças absolutas entre pacotes consecutivos.
        """
        if len(rtt_list) < 2:
            self.logger.warning("Amostras insuficientes para calcular Jitter. Retornando 0.0")
            return 0.0

        differences = []
        for i in range(1, len(rtt_list)):
            # Calcula a diferença absoluta entre o pacote atual e o anterior
            diff = abs(rtt_list[i] - rtt_list[i-1])
            differences.append(diff)

        # O Jitter é a média dessas diferenças
        jitter_value = sum(differences) / len(differences)
        
        self.logger.debug(f"Cálculo de Jitter: {jitter_value:.2f} ms (baseado em {len(rtt_list)} amostras)")
        return jitter_value