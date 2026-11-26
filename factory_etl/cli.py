"""python -m factory_etl.cli {simulate|ingest|detect|report|dashboard|all}"""
import argparse

from . import collector, config, dashboard, db, detect, report, simulator


def main(argv=None):
    ap = argparse.ArgumentParser(prog="factory_etl")
    ap.add_argument("cmd", choices=["simulate", "ingest", "detect", "report", "dashboard", "all"])
    a = ap.parse_args(argv)
    if a.cmd in ("simulate", "all"):
        print(f"생성 파일 {len(simulator.generate())}개 -> {config.RAW_DIR}")
    conn = db.connect(config.DB_PATH)
    if a.cmd in ("ingest", "all"):
        for r in collector.ingest_dir(conn, config.RAW_DIR):
            print(r)
    if a.cmd in ("detect", "all"):
        res = detect.run(conn, config.RAW_DIR / "_truth_events.csv")
        for k in ("rule_alarm_all_codes", "rule_alarm_threshold_only", "isolation_forest", "lightgbm"):
            print(k, res[k])
    if a.cmd in ("report", "all"):
        print(report.build(conn))
    if a.cmd in ("dashboard", "all"):
        print(dashboard.build())


if __name__ == "__main__":
    main()
