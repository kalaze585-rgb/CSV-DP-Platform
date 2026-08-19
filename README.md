# 智能数据分析平台

上传 CSV 后，平台会自动识别编码和分隔符，输出数据概览、自动清洗结果、EDA 图表、分类/回归模型评估，以及可下载的 HTML 报告。

## 启动

推荐使用 Docker（需要先安装 Docker Desktop）：

```bash
cd backend
docker compose up --build
```

打开 http://localhost:8000 。Celery Worker 和 Redis 会随服务一起启动。

本地开发时先安装 `backend/requirements.txt`，再分别启动 Redis、`celery -A app.tasks.celery_app worker --loglevel=info` 和 `uvicorn app.main:app --reload`（在 `backend` 目录）。

## API

- `POST /api/upload`：上传 CSV（可传 `target_column`）
- `GET /api/status/{task_id}`：查询进度和结果
- `GET /api/download/{task_id}`：下载 HTML 报告
