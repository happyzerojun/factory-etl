from factory_etl import collector, detect, report, simulator


def test_simulator_is_deterministic(tmp_path):
    a = simulator.generate(tmp_path / "a", days=1, n_equipment=2, seed=1)
    b = simulator.generate(tmp_path / "b", days=1, n_equipment=2, seed=1)
    assert a[0].read_bytes() == b[0].read_bytes()


def test_detect_and_report_smoke(conn, raw, tmp_path):
    collector.ingest_dir(conn, raw)
    from factory_etl import config
    config.RESULT_DIR = tmp_path / "res"
    res = detect.run(conn, raw / "_truth_events.csv", train_days=2)
    assert 0 <= res["isolation_forest"]["precision"] <= 1
    assert res["conditions"]["test_rows"] > 0
    out = tmp_path / "rep"
    info = report.build(conn, out)
    assert info["days"] == 3 and (out / "summary.md").exists()
    # numpy 정수가 BLOB으로 저장되는 문제를 막는 회귀 테스트
    typ = conn.execute("SELECT DISTINCT typeof(is_anomaly) FROM anomaly_score").fetchall()
    assert typ == [("integer",)]
    assert conn.execute("SELECT SUM(is_anomaly) FROM anomaly_score").fetchone()[0] > 0
