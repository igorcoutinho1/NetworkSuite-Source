from itertools import pairwise
from statistics import mean


class JitterService:
    def calculate_jitter(self, rtt_list):
        """Média das diferenças absolutas entre tempos de ida e volta consecutivos."""
        if len(rtt_list) < 2:
            return None
        return mean(abs(b - a) for a, b in pairwise(rtt_list))
