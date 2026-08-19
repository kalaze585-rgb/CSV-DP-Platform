from __future__ import annotations
from pathlib import Path
from jinja2 import Template
from app.config import CHART_DIR, REPORT_DIR

TEMPLATE = """<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>数据分析报告</title><style>body{font-family:Arial,'Microsoft YaHei';margin:36px;color:#172033}table{border-collapse:collapse;width:100%;margin:12px 0}th,td{border:1px solid #d9e0ea;padding:8px;text-align:left}th{background:#edf4ff}img{max-width:850px;width:100%;margin:12px 0}.card{background:#f7faff;padding:16px;margin:12px 0;border-radius:8px}</style></head><body><h1>数据分析报告</h1><p>任务 ID：{{ task_id }}</p><div class='card'><h2>数据概览</h2><p>{{ overview.shape[0] }} 行，{{ overview.shape[1] }} 列；读取编码：{{ overview.encoding }}</p><table><tr><th>列名</th><th>类型</th><th>原始缺失值</th></tr>{% for c in overview.columns %}<tr><td>{{ c }}</td><td>{{ overview.dtypes[c] }}</td><td>{{ overview.missing[c] }}</td></tr>{% endfor %}</table></div><div class='card'><h2>清洗结果</h2><p>填补缺失值：{{ cleaning.filled_missing_values }}；删除全空列：{{ cleaning.dropped_empty_columns|join(', ') or '无' }}</p></div><h2>探索性分析</h2>{% for chart in charts %}<img src='../charts/{{ task_id }}/{{ chart }}'>{% endfor %}<div class='card'><h2>模型评估</h2><p>任务：{{ training.task_type }}；目标列：{{ training.target }}；最佳模型：{{ training.model }}</p>{% if training.task_type == 'classification' %}<p>准确率：{{ training.accuracy }}；加权 F1：{{ training.f1_weighted }}</p>{% else %}<p>R²：{{ training.r2 }}；MAE：{{ training.mae }}；RMSE：{{ training.rmse }}</p>{% endif %}<h3>重要特征</h3><table><tr><th>特征</th><th>重要性</th></tr>{% for item in training.feature_importance %}<tr><td>{{ item.feature }}</td><td>{{ item.importance }}</td></tr>{% endfor %}</table></div></body></html>"""

def generate_report(task_id: str, overview: dict, cleaning: dict, charts: list[str], training: dict) -> str:
    path = REPORT_DIR / f"{task_id}.html"
    path.write_text(Template(TEMPLATE).render(task_id=task_id, overview=overview, cleaning=cleaning, charts=charts, training=training), encoding="utf-8")
    return str(path)
