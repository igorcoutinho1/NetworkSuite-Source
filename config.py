import json
import logging
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile

from constants import CONFIG_FILE, REPORTS_DIR

NOC_DAYS = (8, 15)
JOURNAL_DAYS = (1, 7, 30, 90)
SPEED_DAYS = (0, 7, 30, 90, 365)


NOC_DEFAULTS = {"noc_losses": 3, "noc_latency_ms": 100, "noc_slow_samples": 3, "noc_failures": 3}


def defaults():
    return {
        "refresh_interval": 30,
        "export_path": str(REPORTS_DIR),
        "show_public_ip": False,
        "lookup_public_ip": True,
        "delay_ms": 100,
        "jitter_ms": 15,
        "outage_samples": 3,
        "persistent_https": True,
        "speed_streams": 0,
        "plan_down": 0,
        "plan_up": 0,
        "save_stability": True,
        "remember_checks": True,
        "save_speed": True,
        "summary_only": False,
        "journal_days": 30,
        "speed_days": 0,
        "start_noc": False,
        "sla": 9990,
        "noc_hours": 1,
        "noc_days": NOC_DAYS[0],
        **NOC_DEFAULTS,
    }


def parse_settings(data):
    settings = defaults()
    if not isinstance(data, dict):
        raise TypeError("Formato inválido")
    try:
        interval = int(data.get("refresh_interval", data.get("update_interval", 30)))
    except (ValueError, TypeError, OverflowError):
        interval = 30
    settings["refresh_interval"] = max(10, min(300, interval))
    path = data.get("export_path")
    if isinstance(path, str) and Path(path).is_absolute():
        settings["export_path"] = path
    settings["lookup_public_ip"] = data.get("lookup_public_ip") is not False
    settings["show_public_ip"] = data.get("show_public_ip") is True
    settings["persistent_https"] = data.get("persistent_https") is not False
    streams = data.get("speed_streams")
    if type(streams) is int and streams in (0, 1, 4, 8):
        settings["speed_streams"] = streams
    settings["save_stability"] = data.get("save_stability") is not False
    settings["remember_checks"] = data.get("remember_checks") is not False
    settings["summary_only"] = data.get("summary_only") is True
    settings["save_speed"] = data.get("save_speed") is not False
    for name, allowed in (
        ("journal_days", JOURNAL_DAYS),
        ("speed_days", SPEED_DAYS),
        ("noc_days", NOC_DAYS),
    ):
        if type(data.get(name)) is int and data[name] in allowed:
            settings[name] = data[name]
    settings["start_noc"] = data.get("start_noc") is True
    if type(data.get("noc_hours")) is int and data["noc_hours"] in (1, 24, 168):
        settings["noc_hours"] = data["noc_hours"]
    for key, low, high in (
        ("plan_down", 0, 100000),
        ("plan_up", 0, 100000),
        ("sla", 1, 10000),
        ("noc_losses", 2, 10),
        ("noc_latency_ms", 5, 5000),
        ("noc_slow_samples", 2, 10),
        ("noc_failures", 2, 10),
        ("delay_ms", 5, 2000),
        ("jitter_ms", 1, 500),
        ("outage_samples", 2, 10),
    ):
        value = data.get(key)
        if type(value) is int:
            settings[key] = max(low, min(high, value))
    return settings


class ConfigManager:
    """Preferências comuns às telas com gravação atômica por usuário."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            obj = super().__new__(cls)
            obj.config = defaults()
            obj.load()
            cls._instance = obj
        return cls._instance

    def load(self):
        if not CONFIG_FILE.is_file():
            return
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            self.config = parse_settings(data)
        except (OSError, ValueError, TypeError, OverflowError):
            logging.getLogger("NetworkSuite").warning("Não foi possível ler as preferências locais.")

    def get(self, key):
        return self.config.get(key)

    def update(self, **changes):
        data = {**self.config, **changes}
        CONFIG_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        out = QSaveFile(str(CONFIG_FILE))
        payload = json.dumps(data, ensure_ascii=False, indent=2).encode()
        if not out.open(QIODevice.WriteOnly) or out.write(payload) != len(payload) or not out.commit():
            raise OSError(out.errorString())
        self.config = data

    def set(self, key, value):
        self.update(**{key: value})
