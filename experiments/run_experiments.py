"""망가뜨려 보는 실험. 결과는 results/experiments.json 에 실제 측정값으로 쓴다.
실행: python -m experiments.run_experiments  (프로젝트 루트에서)"""
import json
import multiprocessing as mp
import platform
import sqlite3
import tempfile
import time
from pathlib import Path

from factory_etl import collector, config, db, simulator


def n(conn, t="sensor_reading"):
    return conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]


def _worker(a):
    c = db.connect(a[0])
    t = time.perf_counter()
    st = collector.ingest_file(c, a[1]).status
    return st, round(time.perf_counter() - t, 3)


def main():
    out = {"env": {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version}}
    tmp = Path(tempfile.mkdtemp())
    raw = tmp / "raw"
    files = simulator.generate(raw, days=3, seed=config.SEED)
    f = files[0]

    # 실험 1: 같은 배치 2회 실행
    c = db.connect(tmp / "e1.db")
    r1, r2 = collector.ingest_file(c, f), collector.ingest_file(c, f)
    out["exp1_same_batch_twice"] = {"first": r1.__dict__, "second": r2.__dict__, "rows_after": n(c)}

    # 실험 1b: 내용이 다른 파일이 같은 (설비, 시각) 행을 포함(겹치는 재전송)
    ov = tmp / "overlap.csv"
    lines = f.read_text().splitlines()
    ov.write_text("\n".join(lines[:2001]) + "\n")  # 앞 2000행만 잘라 다시 보낸 파일(해시 다름)
    r3 = collector.ingest_file(c, ov)
    out["exp1b_overlapping_file"] = {"result": r3.__dict__, "rows_after": n(c)}

    # 실험 2: 적재 중 강제 실패 후 복구
    c2 = db.connect(tmp / "e2.db")
    try:
        collector.ingest_file(c2, f, fail_after_chunks=4)
        failed = False
    except RuntimeError:
        failed = True
    after_fail = {"sensor_reading": n(c2), "ingest_batch": n(c2, "ingest_batch"),
                  "rejected_row": n(c2, "rejected_row"), "ingest_error": n(c2, "ingest_error")}
    rec = collector.ingest_file(c2, f)
    out["exp2_forced_failure"] = {"raised": failed, "after_failure": after_fail, "recovery": rec.__dict__,
                                  "rows_after_recovery": n(c2), "same_as_exp1_first_run": n(c2) == r1.inserted}

    # 실험 3: 같은 파일을 4개 프로세스가 동시에 적재
    p3 = tmp / "e3.db"
    db.connect(p3)
    with mp.get_context("spawn").Pool(4) as pool:
        res = pool.map(_worker, [(str(p3), str(f))] * 4)
    c3 = db.connect(p3)
    out["exp3_concurrent_4proc"] = {"statuses": sorted(s for s, _ in res), "seconds": [t for _, t in res],
                                    "rows_after": n(c3), "expected": r1.inserted}

    # 실험 4: 인덱스 영향과 데이터 증가 (30일 x 6설비 = 약 26만 행)
    big = tmp / "big"
    simulator.generate(big, days=30, seed=config.SEED, dirty=False)
    c4 = db.connect(tmp / "e4.db")
    t = time.perf_counter()
    collector.ingest_dir(c4, big)
    ingest_s = round(time.perf_counter() - t, 2)
    total = n(c4)
    q_day = "SELECT equipment_id, AVG(temp_c), MAX(vibration_mm_s) FROM sensor_reading WHERE ts >= ? AND ts < ? GROUP BY equipment_id"
    q_eq = "SELECT AVG(temp_c) FROM sensor_reading WHERE equipment_id = ? AND ts >= ? AND ts < ?"
    args_day, args_eq = ("2026-11-15", "2026-11-16"), ("EQ-03", "2026-11-15", "2026-11-16")

    def timed(q, a, rep=20):
        t = time.perf_counter()
        for _ in range(rep):
            c4.execute(q, a).fetchall()
        return round((time.perf_counter() - t) / rep * 1000, 2)

    def plan(q, a):
        return " | ".join(r[3] for r in c4.execute("EXPLAIN QUERY PLAN " + q, a))
    with_idx = {"day_all_equipment_ms": timed(q_day, args_day), "plan_day": plan(q_day, args_day),
                "one_equipment_ms": timed(q_eq, args_eq), "plan_eq": plan(q_eq, args_eq)}
    c4.execute("DROP INDEX idx_reading_ts")
    c4.close()
    c4 = sqlite3.connect(str(tmp / "e4.db"))  # 새 연결: 캐시된 실행 계획을 쓰지 않도록
    without_idx = {"day_all_equipment_ms": timed(q_day, args_day), "plan_day": plan(q_day, args_day),
                   "one_equipment_ms": timed(q_eq, args_eq), "plan_eq": plan(q_eq, args_eq)}
    out["exp4_index_and_growth"] = {"rows": total, "ingest_seconds": ingest_s,
                                    "rows_per_second": round(total / ingest_s), "with_idx_reading_ts": with_idx,
                                    "without_idx_reading_ts": without_idx}
    config.RESULT_DIR.mkdir(parents=True, exist_ok=True)
    (config.RESULT_DIR / "experiments.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
