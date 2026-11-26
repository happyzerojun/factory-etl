"""가상 설비 로그 생성기. 실제 장비 통신이 아니라 난수로 만든 시뮬레이션 데이터다.

1분 간격으로 설비마다 온도·진동·전류·가동상태를 만들고, 구간 단위 이상(온도 드리프트,
진동 스파이크, 전류 서지)을 주입한다. 정답 구간은 raw 로그와 분리해 _truth_events.csv에만 둔다.
컨트롤러 알람은 고정 임계값 규칙(온도>72, 진동>1.2, 전류>20)이라 약한 이상은 놓친다.
센서 오류(결측, 범위 밖 값)와 중복 줄도 일부러 섞는다.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import config

TEMP_ALARM, VIB_ALARM, CUR_ALARM = 72.0, 1.2, 20.0
COLUMNS = ["equipment_id", "ts", "temp_c", "vibration_mm_s", "current_a", "status", "alarm_code"]


def _simulate_equipment(rng, n: int, eq_idx: int, days: int):
    m = np.arange(n)
    tod = (m % 1440) / 1440
    temp = 60 + 3 * np.sin(2 * np.pi * tod + eq_idx) + rng.normal(0, 0.8, n)
    vib = 0.5 + rng.normal(0, 0.05, n)
    cur = 12 + rng.normal(0, 0.4, n)
    status = np.full(n, "RUN", dtype=object)
    i = 0
    while i < n:
        i += int(rng.exponential(300))
        length = int(rng.integers(10, 40))
        status[i:i + length] = "IDLE"
        i += length
    idle = status == "IDLE"
    temp[idle] -= 15
    vib[idle] = 0.1 + rng.normal(0, 0.02, idle.sum())
    cur[idle] = 3 + rng.normal(0, 0.2, idle.sum())

    events = []
    for d in range(days):
        for _ in range(int(rng.choice([0, 1, 2], p=[0.3, 0.5, 0.2]))):
            kind = str(rng.choice(["temp_drift", "vib_spike", "current_surge"]))
            dur = int(rng.integers(30, 61)) if kind == "temp_drift" else int(rng.integers(5, 16))
            s = d * 1440 + int(rng.integers(60, 1440 - 120))
            e = s + dur
            status[s:e] = "RUN"
            if kind == "temp_drift":
                temp[s:e] = 60 + 3 * np.sin(2 * np.pi * tod[s:e] + eq_idx) + rng.normal(0, 0.8, dur) \
                    + np.linspace(0, rng.uniform(8, 15), dur)
            elif kind == "vib_spike":
                vib[s:e] = 0.5 + rng.normal(0, 0.05, dur) + rng.uniform(0.4, 1.2)
            else:
                cur[s:e] = 12 + rng.normal(0, 0.4, dur) + rng.uniform(3, 9)
            events.append((s, e, kind))
    return temp, vib, cur, status, events


def generate(out_dir: Path = config.RAW_DIR, start: str = config.START_DATE, days: int = config.DAYS,
             n_equipment: int = 6, seed: int = config.SEED, dirty: bool = True) -> list[Path]:
    rng = np.random.default_rng(seed)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = pd.Timestamp(start)
    n = days * 1440
    ts_all = t0 + pd.to_timedelta(np.arange(n), unit="min")
    frames, truth = [], []
    for k in range(n_equipment):
        eid = f"EQ-{k + 1:02d}"
        temp, vib, cur, status, events = _simulate_equipment(rng, n, k, days)
        alarm = np.full(n, "", dtype=object)
        alarm[cur > CUR_ALARM] = "CUR_HIGH"
        alarm[vib > VIB_ALARM] = "VIB_HIGH"
        alarm[temp > TEMP_ALARM] = "TEMP_HIGH"
        spurious = (rng.random(n) < 0.0005) & (alarm == "")
        alarm[spurious] = "COMM_WARN"
        frames.append(pd.DataFrame({
            "equipment_id": eid, "ts": ts_all, "temp_c": temp.round(2), "vibration_mm_s": vib.round(3),
            "current_a": cur.round(2), "status": status, "alarm_code": alarm}))
        for s, e, kind in events:
            truth.append((eid, ts_all[s], ts_all[e - 1], kind))
    df = pd.concat(frames).sort_values(["ts", "equipment_id"]).reset_index(drop=True)
    pd.DataFrame(truth, columns=["equipment_id", "start_ts", "end_ts", "type"]).to_csv(
        out_dir / "_truth_events.csv", index=False)

    paths = []
    for d in range(days):
        day = df[(df.ts >= t0 + pd.Timedelta(days=d)) & (df.ts < t0 + pd.Timedelta(days=d + 1))].copy()
        day["ts"] = day["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S")
        day = day[COLUMNS].astype(object)
        if dirty:
            r = rng.random(len(day))
            day.loc[r < 0.002, "temp_c"] = ""          # 센서 결측
            day.loc[(r >= 0.002) & (r < 0.003), "temp_c"] = -999  # 범위 밖 값
            dup = day.sample(frac=0.002, random_state=int(rng.integers(1_000_000)))
            day = pd.concat([day, dup]).sort_values(["ts", "equipment_id"], kind="stable")
        p = out_dir / f"{(t0 + pd.Timedelta(days=d)).date()}.csv"
        day.to_csv(p, index=False)
        paths.append(p)
    return paths
