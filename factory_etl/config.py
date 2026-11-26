from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "factory.db"
REPORT_DIR = ROOT / "reports"
RESULT_DIR = ROOT / "results"

EQUIPMENT_TYPES = ["WIRE_BONDER", "WIRE_BONDER", "MOLDER", "MOLDER", "TESTER", "TESTER"]
SEED = 42
START_DATE = "2026-11-01"
DAYS = 7
TRAIN_DAYS = 4  # 앞 4일 학습, 뒤 3일 평가 (시간 순서 분할)
