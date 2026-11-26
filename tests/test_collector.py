import multiprocessing as mp

import pytest

from factory_etl import collector, db


def count(conn, table="sensor_reading"):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_same_file_twice_is_idempotent(conn, raw):
    f = sorted(raw.glob("2*.csv"))[0]
    r1 = collector.ingest_file(conn, f)
    n = count(conn)
    r2 = collector.ingest_file(conn, f)
    assert r1.status == "LOADED" and r2.status == "SKIPPED"
    assert count(conn) == n == r1.inserted


def test_same_rows_under_other_filename_are_deduped_by_primary_key(conn, raw, tmp_path):
    f = sorted(raw.glob("2*.csv"))[0]
    collector.ingest_file(conn, f)
    n = count(conn)
    other = tmp_path / "other.csv"  # 같은 행에 한 줄을 더 붙여 파일 해시만 다르게 만든다
    other.write_text(f.read_text() + f.read_text().splitlines()[1] + "\n")
    r = collector.ingest_file(conn, other)
    assert r.status == "LOADED" and r.inserted == 0 and count(conn) == n


def test_bad_rows_are_rejected_not_loaded(conn, raw):
    r = collector.ingest_file(conn, sorted(raw.glob("2*.csv"))[0])
    assert r.rejected > 0
    assert count(conn, "rejected_row") == r.rejected
    assert conn.execute("SELECT COUNT(*) FROM sensor_reading WHERE temp_c < -20").fetchone()[0] == 0


def test_forced_failure_rolls_back_everything(conn, raw):
    f = sorted(raw.glob("2*.csv"))[0]
    with pytest.raises(RuntimeError):
        collector.ingest_file(conn, f, fail_after_chunks=2)
    assert count(conn) == 0 and count(conn, "ingest_batch") == 0 and count(conn, "rejected_row") == 0
    assert count(conn, "ingest_error") == 1  # 실패 기록은 롤백 뒤 별도로 남는다
    r = collector.ingest_file(conn, f)  # 복구: 같은 파일을 다시 실행
    assert r.status == "LOADED" and count(conn) == r.inserted


def _worker(args):
    db_path, f = args
    c = db.connect(db_path)
    return collector.ingest_file(c, f).status


def test_concurrent_ingest_of_same_file(tmp_path, raw):
    path = tmp_path / "c.db"
    db.connect(path)
    f = sorted(raw.glob("2*.csv"))[0]
    with mp.get_context("spawn").Pool(4) as pool:
        statuses = pool.map(_worker, [(str(path), str(f))] * 4)
    c = db.connect(path)
    assert sorted(statuses) == ["LOADED", "SKIPPED", "SKIPPED", "SKIPPED"]
    assert count(c) == c.execute("SELECT inserted FROM ingest_batch").fetchone()[0]
