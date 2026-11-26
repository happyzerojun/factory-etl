"""통계 리포트: DB에서 일/설비별 요약을 집계해 Markdown과 CSV로 쓴다."""
from __future__ import annotations

import pandas as pd

from . import config

SUMMARY_SQL = """
SELECT substr(r.ts,1,10) AS day, r.equipment_id,
       COUNT(*) AS rows,
       ROUND(100.0*SUM(r.status='RUN')/COUNT(*),1) AS run_pct,
       ROUND(AVG(r.temp_c),2) AS temp_avg, ROUND(MAX(r.temp_c),2) AS temp_max,
       ROUND(AVG(r.vibration_mm_s),3) AS vib_avg, ROUND(MAX(r.vibration_mm_s),3) AS vib_max,
       ROUND(AVG(r.current_a),2) AS cur_avg,
       SUM(r.alarm_code IS NOT NULL) AS alarm_rows
FROM sensor_reading r GROUP BY day, r.equipment_id ORDER BY day, r.equipment_id
"""


def _incidents(flag_ts: pd.Series, gap_min: int = 5) -> int:
    if flag_ts.empty:
        return 0
    t = pd.to_datetime(flag_ts).sort_values()
    return int(1 + (t.diff().dt.total_seconds().div(60) > gap_min).iloc[1:].sum())


def build(conn, out_dir=config.REPORT_DIR) -> dict:
    out_dir = config.REPORT_DIR if out_dir is None else out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    s = pd.read_sql_query(SUMMARY_SQL, conn)
    an = pd.read_sql_query("SELECT equipment_id, ts, split FROM anomaly_score WHERE model='iforest' AND is_anomaly=1", conn)
    an["day"] = an.ts.str[:10]
    inc = {(d, e): _incidents(g.ts) for (d, e), g in an.groupby(["day", "equipment_id"])}
    rowsflag = an.groupby(["day", "equipment_id"]).size().to_dict()
    s["anomaly_rows"] = [rowsflag.get((d, e), 0) for d, e in zip(s.day, s.equipment_id)]
    s["anomaly_incidents"] = [inc.get((d, e), 0) for d, e in zip(s.day, s.equipment_id)]
    split_by_day = pd.read_sql_query("SELECT substr(ts,1,10) AS day, MIN(split) AS split FROM anomaly_score "
                                     "GROUP BY day", conn).set_index("day")["split"].to_dict()
    s.to_csv(out_dir / "daily_equipment_summary.csv", index=False)

    lines = ["# 설비 일/설비별 요약 리포트", "",
             "시뮬레이션 데이터 기반 개인 프로젝트의 자동 생성 리포트다. 이상 건수는 Isolation Forest 판정이고, "
             "연속 5분 이내 이어진 이상 행을 한 구간으로 센다. `학습` 표시 날짜는 모델이 본 데이터라 참고용이다.", ""]
    for day, g in s.groupby("day"):
        tag = {"train": "학습", "test": "평가"}.get(split_by_day.get(day, ""), "")
        lines += [f"## {day} ({tag})", "",
                  f"- 적재 행 {int(g.rows.sum()):,}건, 컨트롤러 알람 {int(g.alarm_rows.sum())}행, "
                  f"모델 이상 {int(g.anomaly_incidents.sum())}구간({int(g.anomaly_rows.sum())}행)", "",
                  "| 설비 | 가동률(%) | 온도 평균 | 온도 최대 | 진동 최대 | 전류 평균 | 알람 행 | 이상 구간 |",
                  "|---|---|---|---|---|---|---|---|"]
        for r in g.itertuples():
            lines.append(f"| {r.equipment_id} | {r.run_pct} | {r.temp_avg} | {r.temp_max} | {r.vib_max} | "
                         f"{r.cur_avg} | {r.alarm_rows} | {r.anomaly_incidents} |")
        lines.append("")
    tot = s.groupby("equipment_id").agg(rows=("rows", "sum"), alarm_rows=("alarm_rows", "sum"),
                                        incidents=("anomaly_incidents", "sum")).reset_index()
    lines += ["## 설비별 7일 합계", "", "| 설비 | 행 | 알람 행 | 이상 구간 |", "|---|---|---|---|"]
    lines += [f"| {r.equipment_id} | {r.rows:,} | {r.alarm_rows} | {r.incidents} |" for r in tot.itertuples()]
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"days": s.day.nunique(), "rows": int(s.rows.sum())}
