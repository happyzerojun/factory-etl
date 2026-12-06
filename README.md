<div align="center">
  <img width="160" height="160" alt="설비 공장 캐릭터" src="images/logo.png" />
  <h1>설비 데이터 자동수집·분석 미니 프로젝트</h1>
  <p><strong>가상 설비 로그를 수집·적재하고 이상을 찾아 일/설비별 리포트를 만드는 Python 파이프라인입니다.</strong></p>
  <p>2026.11.26 · macOS · Python 3.13 · 시뮬레이션 데이터 · 외부 API 미사용</p>
  <p><a href="https://github.com/happyzerojun/factory-etl/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/happyzerojun/factory-etl/actions/workflows/ci.yml/badge.svg" /></a> <img alt="tests" src="https://img.shields.io/badge/tests-8_passed-brightgreen" /></p>
</div>

> **시뮬레이션 데이터 기반 개인 프로젝트입니다.** 데이터는 난수로 만든 가상 설비 로그이고, 실제 반도체 장비나 SECS/GEM 같은 장비 통신을 다루지 않았습니다. 아래 점수는 이 시뮬레이터에서 나온 값이며 실제 설비 성능을 뜻하지 않습니다.

## 개요

- **문제**: 설비 로그를 사람이 모아 엑셀로 보면 파일을 다시 받을 때마다 중복이 생기고, 컨트롤러 고정 임계값 알람은 약한 이상을 놓친다.
- **해결**: Python 수집기가 CSV 배치를 검증해 SQLite에 멱등 적재하고(파일 해시 + `(equipment_id, ts)` 기본키, 배치 단위 트랜잭션), Isolation Forest와 LightGBM으로 이상을 찾고, 일/설비별 리포트를 자동 생성한다.
- **결과**(시드 42, 평가 3일 25,859행, 이상 14건): 고정 임계값 알람은 이상 구간 14건 중 5건(35.7%)만 잡았고, Isolation Forest는 14건 전부(100%)를 잡았다. 행 단위 F1은 알람 0.229, Isolation Forest 0.421, LightGBM 0.646. 같은 배치를 4개 프로세스로 동시에 적재해도 8,615행으로 중복이 없었다.

## 결과 그래프

<img alt="이상 탐지 방식별 결과" src="images/chart-detection.png" />

`results/metrics.json`의 값을 그대로 그렸습니다.

## ✨ 화면

**▶ 내레이션 시연 영상 (41초, 목소리·배경음 포함)**

https://github.com/user-attachments/assets/caa8fc15-4617-4b66-9324-ffe1211703d9

<sub>재생이 안 되면 [영상 파일](docs/demo/narrated.mp4)을 열어 주세요.</sub>

**GIF**

<img alt="파이프라인 실행 데모" src="docs/demo/demo.gif" width="760" />

수집·적재·탐지·리포트 전체 실행 → 같은 배치 재적재(파일 해시로 `SKIPPED`, 멱등) → `pytest` 8개 통과 → 생성된 대시보드 순서입니다. 터미널 출력은 실제 실행 결과이고 데이터는 가상입니다. [MP4](docs/demo/demo.mp4)

## Tech Stacks

| 구분 | 기술 스택 |
|---|---|
| **Language** | ![Python](https://img.shields.io/badge/Python_3.13-3776AB?style=flat&logo=python&logoColor=white) |
| **Data** | ![SQLite](https://img.shields.io/badge/SQLite_(WAL)-003B57?style=flat&logo=sqlite&logoColor=white) ![pandas](https://img.shields.io/badge/pandas-150458?style=flat&logo=pandas&logoColor=white) ![NumPy](https://img.shields.io/badge/NumPy-013243?style=flat&logo=numpy&logoColor=white) |
| **ML** | ![scikit-learn](https://img.shields.io/badge/scikit--learn_1.9-F7931E?style=flat&logo=scikitlearn&logoColor=white) ![LightGBM](https://img.shields.io/badge/LightGBM_4.7-02569B?style=flat) |
| **테스트** | ![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=flat&logo=pytest&logoColor=white) |

## 디렉터리 구조와 데이터 흐름

```
simulator.py ──> data/raw/YYYY-MM-DD.csv (+ _truth_events.csv: 평가용 정답, 로그와 분리)
                      │
collector.py ── 검증 ─┴─> SQLite(WAL)  sensor_reading / ingest_batch / rejected_row / ingest_error
                                   │
features.py ──> detect.py ──> anomaly_score ──> report.py ──> reports/summary.md, daily_equipment_summary.csv
                    └──> results/metrics.json
```

## 실행 방법

```bash
pip install -r requirements.txt     # Python 3.13에서 확인, SQLite는 표준 라이브러리
python -m factory_etl.cli all       # 생성 → 적재 → 탐지 → 리포트 (약 10초)
python -m pytest -q                 # 테스트 8개
python -m factory_etl.cli dashboard # reports/dashboard.html 생성(CSV·metrics.json 값을 그대로 표시)
python -m experiments.run_experiments   # 망가뜨리기 실험, results/experiments.json
```

## 대시보드

![대시보드](docs/img/dashboard.png)

`reports/dashboard.html`은 의존성 없는 단일 파일이며 값을 계산하지 않고 CSV와 `metrics.json`을 그대로 표시한다. 화면의 데이터도 시뮬레이션이다.

## 측정 조건

| 항목 | 값 |
|---|---|
| 데이터 | 가상 설비 6대, 1분 간격, 7일, 60,315행(적재 후) |
| 분할 | 시간 순서. 앞 4일 학습, 뒤 3일 평가 (평가 25,859행, 이상 행 387개(1.5%), 이상 구간 14건) |
| 정답 | 시뮬레이터가 주입한 구간(온도 드리프트·진동 스파이크·전류 서지) 안의 모든 행 |
| Isolation Forest | RUN 행만 학습·판정, 임계값은 학습 점수 상위 1% |
| LightGBM | 정답 라벨로 지도 학습, 임계값 0.5, `scale_pos_weight` 적용 |
| 환경 | Python 3.13.18, scikit-learn 1.9.1, LightGBM 4.7.0, SQLite 3.53.1, 단일 머신 |

| 방식 | 정밀도 | 재현율 | F1 | PR-AUC | 이상 구간 탐지율 |
|---|---|---|---|---|---|
| 컨트롤러 임계값 알람(임계값 코드만) | 1.000 | 0.129 | 0.229 | - | 5/14 (0.357) |
| Isolation Forest (비지도) | 0.669 | 0.308 | 0.421 | 0.400 | 14/14 (1.000) |
| LightGBM (지도) | 0.616 | 0.680 | 0.646 | 0.704 | 14/14 (1.000) |

한계는 문서에 그대로 둔다.
- 이상은 단순한 패턴 3종이라 실제 설비보다 쉽다. LightGBM이 더 높은 것도 정답을 보고 배웠기 때문이다.
- 평가 구간 이상이 14건뿐이라 점수 변동이 크다. 시드 하나만 측정했다.
- 롤링 특징을 RUN 구간만 이어 계산하도록 바꾼 것은 첫 실행에서 Isolation Forest가 IDLE 복귀 구간을 이상으로 오인하는 것을 본 뒤다. 평가 구간 결과를 본 뒤의 수정이라, 평가 점수는 약간 낙관적일 수 있다.
- 인덱스 쓰기 비용(적재 속도 변화)은 측정하지 않았다.

## 문서

- [요구사항·ERD·모듈 스펙·실행 환경·일정](docs/01_design.md)
- [망가뜨려 본 실험 결과](docs/02_experiments.md)
- [학습 문서(세미나 1분 설명, 회상 질문 5개)](docs/03_study.md)
