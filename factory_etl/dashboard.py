"""정적 대시보드: reports/daily_equipment_summary.csv 와 results/metrics.json 값을 그대로 읽어
의존성 없는 단일 HTML(reports/dashboard.html)로 쓴다. 값을 계산·보정하지 않고 표시만 한다."""
from __future__ import annotations

import csv
import html
import json
from pathlib import Path

from . import config

METHODS = [("rule_alarm_threshold_only", "고정 임계값 알람"), ("isolation_forest", "Isolation Forest"),
           ("lightgbm", "LightGBM")]
COLORS = ["#2a6fdb", "#e0731f", "#1c9a6b", "#8a4fd6", "#c23b5a", "#6b7280"]


def _line_chart(days, series, w=640, h=260) -> str:
    l, r, t, b = 44, 12, 14, 30
    ymax = max([max(v) for v in series.values()] + [1])
    ymax = ((ymax + 4) // 5) * 5
    x = lambda i: l + i * (w - l - r) / max(len(days) - 1, 1)
    y = lambda v: t + (h - t - b) * (1 - v / ymax)
    s = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="설비별 일별 컨트롤러 알람 행 수">']
    for g in range(0, ymax + 1, max(ymax // 4, 1)):
        s.append(f'<line x1="{l}" x2="{w - r}" y1="{y(g):.1f}" y2="{y(g):.1f}" stroke="#e5e7eb"/>'
                 f'<text x="{l - 6}" y="{y(g) + 4:.1f}" text-anchor="end" font-size="11" fill="#6b7280">{g}</text>')
    for i, d in enumerate(days):
        s.append(f'<text x="{x(i):.1f}" y="{h - 10}" text-anchor="middle" font-size="11" fill="#6b7280">{d[5:]}</text>')
    for k, (eq, vals) in enumerate(series.items()):
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(vals))
        c = COLORS[k % len(COLORS)]
        s.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2"/>')
        s += [f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="2.5" fill="{c}"><title>{eq} {days[i]}: {v}</title></circle>'
              for i, v in enumerate(vals)]
    s.append("</svg>")
    return "".join(s)


def _bar_chart(res, w=640, h=220) -> str:
    keys = [("precision", "정밀도"), ("recall", "재현율"), ("f1", "F1"), ("event_recall", "이상 구간 탐지율")]
    gw = (w - 50) / len(METHODS)
    bw = gw / (len(keys) + 1)
    s = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="탐지 방식별 지표">']
    for g in (0, 0.5, 1.0):
        yy = 14 + (h - 56) * (1 - g)
        s.append(f'<line x1="40" x2="{w - 6}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="#e5e7eb"/>'
                 f'<text x="34" y="{yy + 4:.1f}" text-anchor="end" font-size="11" fill="#6b7280">{g}</text>')
    for m, (key, name) in enumerate(METHODS):
        for k, (mk, _) in enumerate(keys):
            v = res[key][mk]
            bh = (h - 56) * v
            bx = 46 + m * gw + k * bw + bw / 2
            s.append(f'<rect x="{bx:.1f}" y="{h - 42 - bh:.1f}" width="{bw - 3:.1f}" height="{bh:.1f}" '
                     f'fill="{COLORS[k]}"><title>{name} {keys[k][1]} {v}</title></rect>')
        s.append(f'<text x="{46 + m * gw + gw / 2:.1f}" y="{h - 22}" text-anchor="middle" font-size="12">{name}</text>')
    s.append("</svg>")
    legend = "".join(f'<span><i style="background:{COLORS[k]}"></i>{n}</span>' for k, (_, n) in enumerate(keys))
    return "".join(s) + f'<div class="legend">{legend}</div>'


def build(csv_path=None, metrics_path=None, out_path=None) -> Path:
    csv_path = Path(csv_path or config.REPORT_DIR / "daily_equipment_summary.csv")
    metrics_path = Path(metrics_path or config.RESULT_DIR / "metrics.json")
    out_path = Path(out_path or config.REPORT_DIR / "dashboard.html")
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
    res = json.loads(metrics_path.read_text(encoding="utf-8"))
    cond = res["conditions"]
    days = sorted({r["day"] for r in rows})
    eqs = sorted({r["equipment_id"] for r in rows})
    series = {e: [int(next(r["alarm_rows"] for r in rows if r["day"] == d and r["equipment_id"] == e)) for d in days]
              for e in eqs}
    legend = "".join(f'<span><i style="background:{COLORS[k]}"></i>{e}</span>' for k, e in enumerate(eqs))

    mrows = "".join(
        f"<tr><td>{n}</td><td>{res[k]['precision']}</td><td>{res[k]['recall']}</td><td>{res[k]['f1']}</td>"
        f"<td>{res[k].get('pr_auc', '-')}</td><td>{res[k]['event_recall']}</td></tr>" for k, n in METHODS)
    drows = "".join(
        "<tr data-day='{day}'>" + "".join(f"<td>{html.escape(r[c])}</td>" for c in
        ("day", "equipment_id", "rows", "run_pct", "temp_avg", "temp_max", "vib_max", "cur_avg", "alarm_rows",
         "anomaly_incidents")).format(day=r["day"]) + "</tr>" for r in rows)
    opts = '<option value="">전체</option>' + "".join(f'<option>{d}</option>' for d in days)
    page = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>설비 데이터 대시보드</title>
<style>
body{{font:14px/1.5 -apple-system,"Apple SD Gothic Neo","Noto Sans KR",sans-serif;margin:0;background:#f6f7f9;color:#111827}}
main{{max-width:960px;margin:0 auto;padding:20px 16px}}
h1{{font-size:20px;margin:0 0 8px}} h2{{font-size:15px;margin:0 0 10px}}
.notice{{background:#fff4e0;border:1px solid #f0c987;border-radius:8px;padding:8px 12px;margin-bottom:14px}}
.card{{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:14px 16px;margin-bottom:14px}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{padding:5px 8px;border-bottom:1px solid #eef0f3;text-align:right}}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){{text-align:left}} th{{color:#4b5563;font-weight:600}}
.legend{{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;margin-top:6px}} .legend i{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px}}
svg{{width:100%;height:auto}} .meta{{color:#6b7280;font-size:12px}} .scroll{{max-height:300px;overflow:auto}}
</style></head><body><main>
<h1>설비 데이터 자동수집·분석 대시보드</h1>
<div class="notice"><b>시뮬레이션 데이터 기반 개인 프로젝트</b>입니다. 난수로 만든 가상 설비 로그이고 실제 장비 데이터가 아닙니다. 아래 점수는 이 시뮬레이터에서의 값입니다.</div>
<div class="card"><h2>탐지 방식별 결과 (평가 {cond['test_rows']:,}행, 이상 구간 {cond['test_events']}건)</h2>
{_bar_chart(res)}
<table><tr><th>방식</th><th>정밀도</th><th>재현율</th><th>F1</th><th>PR-AUC</th><th>이상 구간 탐지율</th></tr>{mrows}</table>
<p class="meta">시드 {cond['seed']}, 시간 순서 분할(분할 시각 {cond['split_ts']}), 학습 {cond['train_rows']:,}행, Python {cond['python']}, scikit-learn {cond['sklearn']}, LightGBM {cond['lightgbm']}. 임계값 알람은 컨트롤러 알람 중 임계값 코드만 집계.</p></div>
<div class="card"><h2>설비별 일별 컨트롤러 알람 행 수</h2>{_line_chart(days, series)}<div class="legend">{legend}</div></div>
<div class="card"><h2>일/설비별 요약</h2>
<label>날짜 <select id="day">{opts}</select></label>
<div class="scroll"><table><thead><tr><th>날짜</th><th>설비</th><th>행</th><th>가동률(%)</th><th>온도 평균</th><th>온도 최대</th><th>진동 최대</th><th>전류 평균</th><th>알람 행</th><th>모델 이상 구간</th></tr></thead>
<tbody id="rows">{drows}</tbody></table></div>
<p class="meta">모델 이상 구간은 Isolation Forest 판정(연속 5분 이내 묶음). 앞 4일은 학습에 쓴 날짜라 참고용입니다.</p></div>
</main><script>
document.getElementById('day').onchange=function(){{var v=this.value;
document.querySelectorAll('#rows tr').forEach(function(r){{r.style.display=(!v||r.dataset.day===v)?'':'none'}})}};
</script></body></html>"""
    out_path.write_text(page, encoding="utf-8")
    return out_path
