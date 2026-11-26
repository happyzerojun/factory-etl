import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS equipment (
  equipment_id TEXT PRIMARY KEY,
  equipment_type TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ingest_batch (
  batch_id     TEXT PRIMARY KEY,               -- 파일 내용 SHA-256
  source_file  TEXT NOT NULL,
  row_count    INTEGER NOT NULL,
  inserted     INTEGER NOT NULL,
  duplicated   INTEGER NOT NULL,
  rejected     INTEGER NOT NULL,
  loaded_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S','now'))
);
CREATE TABLE IF NOT EXISTS sensor_reading (
  equipment_id   TEXT NOT NULL REFERENCES equipment(equipment_id),
  ts             TEXT NOT NULL,                -- ISO8601, 1분 간격
  temp_c         REAL NOT NULL,
  vibration_mm_s REAL NOT NULL,
  current_a      REAL NOT NULL,
  status         TEXT NOT NULL CHECK (status IN ('RUN','IDLE','DOWN')),
  alarm_code     TEXT,
  batch_id       TEXT NOT NULL REFERENCES ingest_batch(batch_id),
  PRIMARY KEY (equipment_id, ts)               -- 멱등 적재의 핵심 키
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_reading_ts ON sensor_reading(ts);
CREATE TABLE IF NOT EXISTS rejected_row (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id TEXT NOT NULL REFERENCES ingest_batch(batch_id),
  line_no INTEGER NOT NULL,
  reason TEXT NOT NULL,
  raw TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ingest_error (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_file TEXT NOT NULL,
  error TEXT NOT NULL,
  occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S','now'))
);
CREATE TABLE IF NOT EXISTS anomaly_score (
  equipment_id TEXT NOT NULL,
  ts           TEXT NOT NULL,
  model        TEXT NOT NULL,
  score        REAL NOT NULL,
  is_anomaly   INTEGER NOT NULL,
  split        TEXT NOT NULL CHECK (split IN ('train','test')),
  PRIMARY KEY (equipment_id, ts, model)
) WITHOUT ROWID;
"""


def connect(path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30, isolation_level=None)  # 트랜잭션은 직접 BEGIN
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(SCHEMA)
    return conn
