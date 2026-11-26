from __future__ import annotations

import numpy as np
import pandas as pd

FEATURES = ["temp_c", "vibration_mm_s", "current_a", "is_run", "temp_mean10", "temp_std10",
            "vib_max10", "cur_mean10", "temp_diff5"]


def load_readings(conn) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT equipment_id, ts, temp_c, vibration_mm_s, current_a, status, alarm_code FROM sensor_reading "
        "ORDER BY equipment_id, ts", conn)
    df["ts"] = pd.to_datetime(df["ts"])
    return df


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """롤링 통계는 RUN 구간만 이어 붙여 계산한다. IDLE에서 복귀할 때 생기는 온도 점프를 이상으로 오인하지 않기 위해서다."""
    out = df.copy()
    out["is_run"] = (out["status"] == "RUN").astype(int)
    out["temp_mean10"], out["temp_std10"] = out["temp_c"], 0.0
    out["vib_max10"], out["cur_mean10"], out["temp_diff5"] = out["vibration_mm_s"], out["current_a"], 0.0
    for _, idx in out[out.is_run == 1].groupby("equipment_id", sort=False).groups.items():
        g = out.loc[idx]
        out.loc[idx, "temp_mean10"] = g["temp_c"].rolling(10, min_periods=1).mean()
        out.loc[idx, "temp_std10"] = g["temp_c"].rolling(10, min_periods=2).std().fillna(0)
        out.loc[idx, "vib_max10"] = g["vibration_mm_s"].rolling(10, min_periods=1).max()
        out.loc[idx, "cur_mean10"] = g["current_a"].rolling(10, min_periods=1).mean()
        out.loc[idx, "temp_diff5"] = g["temp_c"].diff(5).fillna(0)
    return out


def add_labels(df: pd.DataFrame, truth: pd.DataFrame) -> pd.DataFrame:
    """정답 구간(시뮬레이터가 주입한 이벤트) 안의 행을 1로 표시. 평가 전용이며 raw 로그에는 없다."""
    y = np.zeros(len(df), dtype=int)
    truth = truth.assign(start_ts=pd.to_datetime(truth.start_ts), end_ts=pd.to_datetime(truth.end_ts))
    for r in truth.itertuples():
        y[((df.equipment_id == r.equipment_id) & (df.ts >= r.start_ts) & (df.ts <= r.end_ts)).to_numpy()] = 1
    out = df.copy()
    out["label"] = y
    return out
