"""이상 탐지: Isolation Forest(비지도)와 LightGBM(지도), 규칙 알람을 같은 조건에서 비교한다.

평가는 시간 순서 분할(앞 TRAIN_DAYS일 학습, 나머지 평가)이며 정답은 시뮬레이터가 주입한 구간이다.
데이터가 시뮬레이션이라 점수는 이 생성기에서의 값이지 실제 설비 성능이 아니다.
"""
from __future__ import annotations

import json
import platform
import sqlite3

import lightgbm as lgb
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, precision_recall_fscore_support

from . import config
from .features import FEATURES, add_labels, build_features, load_readings

IF_QUANTILE = 0.99  # 학습 구간 점수 상위 1%를 이상으로 본다


def _metrics(y, pred, score=None) -> dict:
    p, r, f, _ = precision_recall_fscore_support(y, pred, average="binary", zero_division=0)
    m = {"precision": round(float(p), 4), "recall": round(float(r), 4), "f1": round(float(f), 4)}
    if score is not None:
        m["pr_auc"] = round(float(average_precision_score(y, score)), 4)
    return m


def _event_recall(df, pred, truth) -> float:
    hit = 0
    for r in truth.itertuples():
        m = (df.equipment_id == r.equipment_id) & (df.ts >= pd.Timestamp(r.start_ts)) & (df.ts <= pd.Timestamp(r.end_ts))
        hit += int(pred[m.to_numpy()].any())
    return round(hit / max(len(truth), 1), 4)


def run(conn: sqlite3.Connection, truth_path, train_days: int = config.TRAIN_DAYS, seed: int = config.SEED,
        save: bool = True) -> dict:
    truth = pd.read_csv(truth_path)
    df = add_labels(build_features(load_readings(conn)), truth)
    split_ts = df.ts.min().normalize() + pd.Timedelta(days=train_days)
    tr, te = df[df.ts < split_ts], df[df.ts >= split_ts]

    # IDLE는 정상 상태 전환이라 비지도 모델은 RUN 행만 학습·판정한다(IDLE 점수는 최저값으로 둔다).
    run_tr, run_te = (tr.status == "RUN").to_numpy(), (te.status == "RUN").to_numpy()
    iso = IsolationForest(n_estimators=200, random_state=seed, n_jobs=1).fit(tr.loc[run_tr, FEATURES])

    def score(part, mask):
        s = np.full(len(part), -1.0)
        s[mask] = -iso.score_samples(part.loc[mask, FEATURES])
        return s
    sc_tr, sc_te = score(tr, run_tr), score(te, run_te)
    thr = float(np.quantile(sc_tr[run_tr], IF_QUANTILE))
    pred_if = (sc_te >= thr).astype(int)

    clf = lgb.LGBMClassifier(n_estimators=200, learning_rate=0.05, num_leaves=15, random_state=seed, verbose=-1,
                             scale_pos_weight=float((tr.label == 0).sum() / max((tr.label == 1).sum(), 1)))
    clf.fit(tr[FEATURES], tr.label)
    p_te = clf.predict_proba(te[FEATURES])[:, 1]
    pred_lgb = (p_te >= 0.5).astype(int)

    pred_rule = te.alarm_code.notna().to_numpy().astype(int)
    pred_rule_real = (te.alarm_code.isin(["TEMP_HIGH", "VIB_HIGH", "CUR_HIGH"])).to_numpy().astype(int)

    te_truth = truth[pd.to_datetime(truth.start_ts) >= split_ts]
    y = te.label.to_numpy()
    res = {
        "conditions": {
            "data": "시뮬레이션 데이터(가상 설비 6대, 1분 간격)", "seed": seed, "rows_total": int(len(df)),
            "train_rows": int(len(tr)), "test_rows": int(len(te)), "split_ts": str(split_ts),
            "test_positive_rows": int(y.sum()), "test_positive_ratio": round(float(y.mean()), 4),
            "test_events": int(len(te_truth)), "if_threshold_quantile": IF_QUANTILE,
            "features": FEATURES, "python": platform.python_version(), "sklearn": sklearn.__version__,
            "lightgbm": lgb.__version__,
        },
        "rule_alarm_all_codes": {**_metrics(y, pred_rule), "event_recall": _event_recall(te, pred_rule, te_truth)},
        "rule_alarm_threshold_only": {**_metrics(y, pred_rule_real), "event_recall": _event_recall(te, pred_rule_real, te_truth)},
        "isolation_forest": {**_metrics(y, pred_if, sc_te), "event_recall": _event_recall(te, pred_if, te_truth)},
        "lightgbm": {**_metrics(y, pred_lgb, p_te), "event_recall": _event_recall(te, pred_lgb, te_truth)},
    }
    if save:
        config.RESULT_DIR.mkdir(parents=True, exist_ok=True)
        (config.RESULT_DIR / "metrics.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
        rows = []
        for part, split, s, pr in ((tr, "train", sc_tr, (sc_tr >= thr)), (te, "test", sc_te, pred_if.astype(bool))):
            rows += list(zip(part.equipment_id, part.ts.dt.strftime("%Y-%m-%dT%H:%M:%S"), ["iforest"] * len(part),
                             s.astype(float).tolist(), pr.astype(int).tolist(), [split] * len(part)))
        conn.execute("BEGIN IMMEDIATE")
        conn.executemany("INSERT OR REPLACE INTO anomaly_score VALUES (?,?,?,?,?,?)", rows)
        conn.execute("COMMIT")
    return res
