from __future__ import annotations

import uuid
from pathlib import Path
from celery.result import AsyncResult
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import CHART_DIR, FRONTEND_DIR, REPORT_DIR, UPLOAD_DIR
from app.tasks import analyze_csv, celery_app

app = FastAPI(title="智能数据分析平台", version="1.0.0")
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR), name="assets")
app.mount("/charts", StaticFiles(directory=CHART_DIR), name="charts")


@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...), target_column: str | None = Form(None)):
    if not file.filename or Path(file.filename).suffix.lower() != ".csv":
        raise HTTPException(400, "只支持 CSV 文件")
    task_id = str(uuid.uuid4())
    destination = UPLOAD_DIR / f"{task_id}.csv"
    content = await file.read()
    if not content:
        raise HTTPException(400, "上传的文件为空")
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(413, "文件不能超过 50 MB")
    destination.write_bytes(content)
    analyze_csv.apply_async(args=[task_id, str(destination), target_column or None], task_id=task_id)
    return {"task_id": task_id, "status": "processing"}


@app.get("/api/status/{task_id}")
async def get_status(task_id: str):
    task = AsyncResult(task_id, app=celery_app)
    if task.state == "PENDING":
        return {"status": "pending", "stage": "任务排队中", "progress": 0}
    if task.state in {"STARTED", "PROGRESS"}:
        meta = task.info if isinstance(task.info, dict) else {}
        return {"status": "processing", **meta}
    if task.state == "SUCCESS":
        result = task.result
        result["charts"] = [f"/charts/{task_id}/{chart}" for chart in result.get("charts", [])]
        return {"status": "completed", "result": result}
    return {"status": "failed", "error": str(task.info)}


@app.get("/api/download/{task_id}")
async def download_report(task_id: str):
    path = REPORT_DIR / f"{task_id}.html"
    if not path.exists():
        raise HTTPException(404, "报告尚未生成")
    return FileResponse(path, media_type="text/html", filename="data-analysis-report.html")


@app.get("/health")
async def health():
    return {"status": "ok"}
