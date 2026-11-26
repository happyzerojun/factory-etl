"""수집기: 원본 CSV 배치를 검증하고 SQLite에 멱등 적재한다.

멱등 보장은 두 겹이다.
1) 파일 단위: 내용 SHA-256을 batch_id로 쓰고, ingest_batch에 있으면 건너뛴다.
2) 행 단위: PRIMARY KEY (equipment_id, ts)와 INSERT OR IGNORE. 파일 이름이 달라도, 파일끼리 겹쳐도 중복되지 않는다.
한 배치(적재 + 배치 기록 + 거부 행)는 BEGIN IMMEDIATE 한 트랜잭션이라 중간에 죽으면 통째로 롤백된다.
"""
from __future__ import annotations

import csv
import hashlib
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from . import config

CHUNK = 1000
LIMITS = {"temp_c": (-20, 200), "vibration_mm_s": (0, 50), "current_a": (0, 200)}


@dataclass
class IngestResult:
    source: str
    status: str  # LOADED | SKIPPED
    rows: int = 0
    inserted: int = 0
    duplicated: int = 0
    rejected: int = 0


def _eq_type(eid: str) -> str:
    try:
        return config.EQUIPMENT_TYPES[int(eid.split("-")[1]) - 1]
    except (IndexError, ValueError):
        return "UNKNOWN"


def _validate(row: dict) -> str | None:
    if not row["equipment_id"] or not row["ts"]:
        return "missing_key"
    if row["status"] not in ("RUN", "IDLE", "DOWN"):
        return "bad_status"
    for col, (lo, hi) in LIMITS.items():
        v = row[col]
        if v == "" or v is None:
            return f"null_{col}"
        try:
            f = float(v)
        except ValueError:
            return f"not_number_{col}"
        if not lo <= f <= hi:
            return f"out_of_range_{col}"
    return None


def ingest_file(conn: sqlite3.Connection, path, fail_after_chunks: int | None = None) -> IngestResult:
    """fail_after_chunks: 장애 실험용. N번째 청크 적재 뒤 강제로 예외를 낸다."""
    path = Path(path)
    raw = path.read_bytes()
    batch_id = hashlib.sha256(raw).hexdigest()
    with open(path, newline="", encoding="utf-8") as f:
        lines = list(csv.DictReader(f))

    good, bad = [], []
    for i, row in enumerate(lines, start=2):  # 헤더가 1줄
        reason = _validate(row)
        if reason:
            bad.append((batch_id, i, reason, ",".join(str(row[k]) for k in row)))
        else:
            good.append((row["equipment_id"], row["ts"], float(row["temp_c"]), float(row["vibration_mm_s"]),
                         float(row["current_a"]), row["status"], row["alarm_code"] or None, batch_id))

    conn.execute("BEGIN IMMEDIATE")  # 쓰기 락을 먼저 잡아 두 프로세스의 동시 적재를 직렬화
    try:
        if conn.execute("SELECT 1 FROM ingest_batch WHERE batch_id=?", (batch_id,)).fetchone():
            conn.execute("ROLLBACK")
            return IngestResult(path.name, "SKIPPED", rows=len(lines))
        # 배치 행을 먼저 넣어야 sensor_reading의 외래 키가 맞는다. 건수는 마지막에 UPDATE.
        conn.execute("INSERT INTO ingest_batch(batch_id, source_file, row_count, inserted, duplicated, rejected)"
                     " VALUES (?,?,?,0,0,0)", (batch_id, path.name, len(lines)))
        conn.executemany("INSERT OR IGNORE INTO equipment(equipment_id, equipment_type) VALUES (?, ?)",
                         [(e, _eq_type(e)) for e in sorted({g[0] for g in good})])
        before = conn.execute("SELECT total_changes()").fetchone()[0]
        for n, start in enumerate(range(0, len(good), CHUNK), start=1):
            conn.executemany("INSERT OR IGNORE INTO sensor_reading VALUES (?,?,?,?,?,?,?,?)",
                             good[start:start + CHUNK])
            if fail_after_chunks is not None and n >= fail_after_chunks:
                raise RuntimeError(f"강제 실패 (청크 {n} 적재 직후)")
        inserted = conn.execute("SELECT total_changes()").fetchone()[0] - before
        conn.executemany("INSERT INTO rejected_row(batch_id, line_no, reason, raw) VALUES (?,?,?,?)", bad)
        duplicated = len(good) - inserted
        conn.execute("UPDATE ingest_batch SET inserted=?, duplicated=?, rejected=? WHERE batch_id=?",
                     (inserted, duplicated, len(bad), batch_id))
        conn.execute("COMMIT")
    except BaseException as exc:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.execute("INSERT INTO ingest_error(source_file, error) VALUES (?,?)", (path.name, repr(exc)))
        raise
    return IngestResult(path.name, "LOADED", len(lines), inserted, duplicated, len(bad))


def ingest_dir(conn, raw_dir) -> list[IngestResult]:
    return [ingest_file(conn, p) for p in sorted(Path(raw_dir).glob("*.csv")) if not p.name.startswith("_")]
