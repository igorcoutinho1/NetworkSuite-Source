import re
import subprocess
import sys

from .models import PingResult


class PingService:
    def execute_icmp_ping(self, host, count, is_cancelled):
        windows = sys.platform == "win32"
        cmd = (
            ["ping", "-4", "-n", str(count), "-w", "1200", host]
            if windows
            else ["ping", "-4", "-n", "-c", str(count), "-W", "2", host]
        )
        times = []
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            return PingResult(None, None, None, None, 0, 0), []
        try:
            while True:
                if is_cancelled():
                    proc.terminate()
                    break
                line = proc.stdout.readline()
                if not line:
                    break
                sample = re.search(
                    r"(?:time|tempo|zeit)\s*[=<]\s*(\d+(?:[.,]\d+)?)\s*ms", line, re.IGNORECASE
                )
                if sample:
                    times.append(float(sample[1].replace(",", ".")))
        finally:
            proc.stdout.close()
            proc.wait()
        if not times:
            return PingResult(None, None, None, 100.0, count, 0), []
        loss = max(0, count - len(times)) * 100 / count
        return PingResult(
            min(times), max(times), sum(times) / len(times), loss, count, len(times)
        ), times
