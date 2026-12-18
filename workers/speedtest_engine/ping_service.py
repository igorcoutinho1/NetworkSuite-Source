import subprocess
from threading import Lock

from workers.native_tools import (
    parse_rtt,
    ping_command,
    process_options,
    reap,
    stop_process,
)

from .models import PingResult


class PingService:
    def __init__(self):
        self._lock = Lock()
        self._active = None

    def interrupt(self):
        with self._lock:
            stop_process(self._active)

    def execute_icmp_ping(self, host, count, is_cancelled):
        unavailable = PingResult(None, None, None, None, 0, 0)
        if is_cancelled():
            return unavailable, []
        try:
            proc = subprocess.Popen(
                ping_command(host, count),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                **process_options(),
            )
        except (OSError, ValueError):
            return unavailable, []
        times = []
        with self._lock:
            self._active = proc
        try:
            while not is_cancelled():
                line = proc.stdout.readline()
                if not line or is_cancelled():
                    if not line and not is_cancelled():
                        try:
                            proc.wait(timeout=0.3)
                        except subprocess.TimeoutExpired:
                            pass
                    break
                value = parse_rtt(line)
                if value is not None:
                    times.append(value)
        finally:
            with self._lock:
                self._active = None
            reap(proc)
        if not times:
            if proc.poll() not in (0, 1):
                return unavailable, []
            return PingResult(None, None, None, 100.0, count, 0), []
        loss = 100 * max(0, count - len(times)) / count
        return PingResult(
            min(times), max(times), sum(times) / len(times), loss, count, len(times)
        ), times
