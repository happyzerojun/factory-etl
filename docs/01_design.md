# 설계 문서

시뮬레이션 데이터 기반 개인 프로젝트. 요구사항 → ERD → 모듈 스펙 → 실행 환경 → 2~3일 일정 순.

## 1. 요구사항

| 코드 | 요구사항 | 확인 방법 |
|---|---|---|
| R1 | 설비 로그 CSV 배치를 자동으로 읽어 DB에 적재한다 | `cli ingest`, 테스트 |
| R2 | 같은 배치를 다시 실행하거나 동시에 실행해도 행이 중복되지 않는다 | `test_same_file_twice...`, `test_concurrent...` |
| R3 | 적재 중 실패하면 그 배치는 아무것도 남기지 않고, 다시 실행하면 복구된다 | `test_forced_failure...` |
| R4 | 결측·범위 밖 값은 적재하지 않고 사유와 함께 따로 남긴다 | `rejected_row` |
| R5 | 이상 탐지 모델을 시간 순서 분할로 평가하고 측정 조건을 기록한다 | `results/metrics.json` |
| R6 | 일/설비별 요약과 이상 건수 리포트를 자동 생성한다 | `reports/summary.md` |

범위 밖: 실시간 스트리밍, 실제 장비 통신, 웹 대시보드.

## 2. ERD

```
equipment 1 ──< sensor_reading >── 1 ingest_batch 1 ──< rejected_row
                     │ (equipment_id, ts)
                     └── anomaly_score (equipment_id, ts, model)
ingest_error (실패 기록, 외래 키 없음)
```

| 테이블 | 키 | 비고 |
|---|---|---|
| equipment | equipment_id | 설비 종류 |
| ingest_batch | batch_id(파일 SHA-256) | 행 수, 적재·중복·거부 건수 |
| sensor_reading | PK (equipment_id, ts), WITHOUT ROWID | 온도·진동·전류·상태·알람, batch_id |
| rejected_row | id | batch_id, 줄 번호, 사유, 원문 |
| ingest_error | id | 롤백 뒤 별도 트랜잭션으로 남기는 실패 기록 |
| anomaly_score | PK (equipment_id, ts, model) | 점수, 판정, train/test |

인덱스
- PK `(equipment_id, ts)`: 멱등 키이자 설비별 시간 범위 조회용. WITHOUT ROWID라 행이 PK 순서로 저장된다.
- `idx_reading_ts(ts)`: 일별 전 설비 집계용. 리포트 쿼리가 쓴다. 쓰기마다 인덱스 한 개가 더 갱신되는 비용이 있다.

## 3. 모듈 스펙

| 모듈 | 책임 | 핵심 함수 |
|---|---|---|
| simulator | 가상 로그와 정답 구간 생성, 센서 오류·중복 줄 주입 | `generate(out_dir, start, days, n_equipment, seed, dirty)` |
| db | 스키마, WAL, 외래 키 설정 | `connect(path)` |
| collector | 검증 후 배치 단위 멱등 적재 | `ingest_file(conn, path, fail_after_chunks=None)`, `ingest_dir` |
| features | 롤링 특징, 정답 라벨 붙이기 | `build_features`, `add_labels` |
| detect | Isolation Forest, LightGBM, 규칙 알람 평가 | `run(conn, truth_path, train_days)` |
| report | 일/설비별 집계와 이상 구간 수 | `build(conn, out_dir)` |

적재 흐름: 파일 해시 계산 → 행 검증(통과/거부 분리) → `BEGIN IMMEDIATE` → 이미 적재한 해시면 건너뜀 → 배치 행 INSERT → 1,000행 청크로 `INSERT OR IGNORE` → 거부 행 INSERT → 건수 UPDATE → `COMMIT`. 예외면 `ROLLBACK` 후 `ingest_error`에 기록.

## 4. 트랜잭션·동시성·인덱스·데이터 증가

- **롤백**: 배치 기록, 센서 행, 거부 행이 한 트랜잭션이라 중간 실패 시 모두 사라진다. 실험 2에서 실패 직후 행 0건, 복구 후 8,615건으로 정상 실행과 같았다.
- **레이스 컨디션**: 두 프로세스가 같은 파일을 동시에 처리하면 "해시 확인 후 삽입" 사이에 끼어들 수 있다. `BEGIN IMMEDIATE`로 쓰기 락을 먼저 잡아 확인과 삽입을 직렬화했다. 락을 못 잡으면 `timeout=30`초 대기. 실험 3에서 4개 프로세스 중 1개만 적재했다. 행 단위 PK는 해시가 다른 파일이 겹칠 때의 2차 방어다.
- **SQLite의 한계**: 쓰기 락은 DB 전체에 하나다. 수집기가 여러 대로 늘면 PostgreSQL로 옮기고 `INSERT ... ON CONFLICT DO NOTHING`과 어드바이저리 락 또는 배치 테이블 UNIQUE 제약을 쓰는 것이 자연스럽다(구현하지 않음).
- **데이터 증가**: 30일 259,200행에서 적재 2.1초(약 12만 행/초). 일별 전 설비 집계는 `idx_reading_ts`가 있으면 5.8ms, 없으면 풀 스캔 21.3ms. 행이 10배 되면 풀 스캔은 선형으로 늘고 인덱스 탐색은 대상 일자 행 수에만 비례한다. 지금 병목은 모델 학습과 롤링 특징 계산이고, 설비·기간이 커지면 DB 파티셔닝(월별 테이블)이 필요하다.
- **리포트 쿼리**: 설비별 범위 조회는 PK로 0.08ms. 인덱스 유무와 무관.

## 5. 실행 환경

- Python 3.13, `pip install -r requirements.txt` (numpy, pandas, scikit-learn, lightgbm, pytest)
- DB는 SQLite 파일 하나로 설치가 필요 없다. 로컬 PostgreSQL로 바꾸려면 `db.py`의 연결과 `INSERT OR IGNORE`만 바꾸면 된다.
- 산출물: `data/factory.db`, `results/*.json`, `reports/summary.md`

## 6. 일정 (2~3일)

| 일차 | 작업 |
|---|---|
| 1일 | 시뮬레이터, 스키마, 수집기, 멱등·롤백 테스트 |
| 2일 | 특징, 모델 두 개와 규칙 알람 비교, 리포트 |
| 3일 | 망가뜨리기 실험, README, 학습 문서 (시간이 남으면 PostgreSQL 이식) |
