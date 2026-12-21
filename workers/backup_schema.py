"""Esquemas do formato NDSB. O arquivo de backup contém apenas valores."""

from workers.incidents import SCHEMA as INCIDENTS

SCHEMAS = {
    "checks": """
CREATE TABLE checks(
    id INTEGER PRIMARY KEY, stamp REAL, name TEXT, summary TEXT, detail TEXT, payload TEXT);
""",
    "history": """
CREATE TABLE speedtest_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT,
    server_name TEXT, ping REAL, jitter REAL, download REAL,
    upload REAL, packet_loss REAL, version TEXT);
CREATE TABLE speedtest_latency (
    test_id INTEGER PRIMARY KEY REFERENCES speedtest_history(id) ON DELETE CASCADE,
    idle_ms REAL, download_ms REAL, upload_ms REAL,
    idle_count INTEGER, download_count INTEGER, upload_count INTEGER);
CREATE TABLE speedtest_method (
    test_id INTEGER PRIMARY KEY REFERENCES speedtest_history(id) ON DELETE CASCADE,
    method TEXT, server_id TEXT, down_bytes INTEGER, up_bytes INTEGER,
    down_seconds REAL, up_seconds REAL);
""",
    "stability": """
CREATE TABLE sessions(
    key TEXT PRIMARY KEY, started REAL NOT NULL, threshold INTEGER NOT NULL,
    elapsed REAL NOT NULL, probes INTEGER NOT NULL, missed INTEGER NOT NULL,
    events TEXT NOT NULL, closed INTEGER NOT NULL);
""",
    "devices": """
CREATE TABLE devices(
    id TEXT PRIMARY KEY, name TEXT NOT NULL, host TEXT UNIQUE NOT NULL);
CREATE TABLE runs(
    id TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    first REAL NOT NULL, last REAL NOT NULL, observed REAL, downtime REAL,
    probes INTEGER, replies INTEGER, total_ms REAL, outages INTEGER);
CREATE INDEX by_device ON runs(device);
CREATE TABLE incidents(
    run TEXT REFERENCES runs(id) ON DELETE CASCADE, seq INTEGER,
    start REAL, end REAL, seconds REAL, recovered INTEGER, PRIMARY KEY(run,seq));
CREATE TABLE services(
    device TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
    channel TEXT UNIQUE NOT NULL, protocol TEXT NOT NULL, port INTEGER NOT NULL);
CREATE TABLE trend(
    device TEXT REFERENCES devices(id) ON DELETE CASCADE, minute INTEGER, last REAL, state TEXT,
    observed REAL, downtime REAL, probes INTEGER, replies INTEGER, total_ms REAL, outages INTEGER,
    PRIMARY KEY(device,minute));
CREATE INDEX trend_minute ON trend(minute);
CREATE TABLE health(
    channel TEXT REFERENCES services(channel) ON DELETE CASCADE, minute INTEGER, last REAL,
    result INTEGER, detail TEXT, ms REAL, successes INTEGER, checks INTEGER,
    PRIMARY KEY(channel,minute));
CREATE INDEX health_minute ON health(minute);
"""
    + INCIDENTS,
}
