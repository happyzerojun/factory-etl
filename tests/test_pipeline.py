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


def test_dashboard_shows_metrics_unchanged(tmp_path):
    import json
    from factory_etl import dashboard
    m = tmp_path / "m.json"
    m.write_text(json.dumps({
        "conditions": {"test_rows": 10, "test_events": 2, "seed": 1, "split_ts": "x", "train_rows": 5,
                       "python": "3", "sklearn": "1", "lightgbm": "4"},
        **{k: {"precision": 0.123, "recall": 0.456, "f1": 0.789, "pr_auc": 0.5, "event_recall": 0.25}
           for k in ("rule_alarm_threshold_only", "isolation_forest", "lightgbm")}}))
    c = tmp_path / "d.csv"
    c.write_text("day,equipment_id,rows,run_pct,temp_avg,temp_max,vib_max,cur_avg,alarm_rows,anomaly_incidents\n"
                 "2026-11-01,EQ-01,10,90.0,60,70,1,12,3,1\n")
    out = dashboard.build(c, m, tmp_path / "o.html")
    t = out.read_text(encoding="utf-8")
    assert "0.123" in t and "0.789" in t and "시뮬레이션 데이터 기반 개인 프로젝트" in t
