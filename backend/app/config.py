import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
TEMP_DIR = Path("/tmp") if Path("/tmp").exists() else BASE_DIR / "tmp"
UPLOAD_DIR = TEMP_DIR / "uploads"
CHART_DIR = TEMP_DIR / "charts"
REPORT_DIR = TEMP_DIR / "reports"
FRONTEND_DIR = BASE_DIR / "frontend"
BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")

for directory in (UPLOAD_DIR, CHART_DIR, REPORT_DIR):
    directory.mkdir(parents=True, exist_ok=True)
