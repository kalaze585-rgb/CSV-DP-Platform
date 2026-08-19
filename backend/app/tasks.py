from celery import Celery
import pandas as pd
from app.analysis.engine import DataAnalyzer
from app.config import BROKER_URL, RESULT_BACKEND
from app.report.generator import generate_report

celery_app = Celery("smart_data_platform", broker=BROKER_URL, backend=RESULT_BACKEND)
celery_app.conf.update(task_track_started=True, result_expires=86400, task_serializer="json", result_serializer="json", accept_content=["json"])


@celery_app.task(bind=True, name="analyze_csv")
def analyze_csv(self, task_id: str, file_path: str, target_column: str | None = None):
    try:
        self.update_state(state="PROGRESS", meta={"stage": "正在读取数据", "progress": 10})
        analyzer = DataAnalyzer(file_path, task_id)
        overview = analyzer.get_overview()
        self.update_state(state="PROGRESS", meta={"stage": "正在清洗数据", "progress": 35})
        cleaning = analyzer.clean_data()
        self.update_state(state="PROGRESS", meta={"stage": "正在生成图表", "progress": 55})
        charts = analyzer.generate_eda_charts()
        self.update_state(state="PROGRESS", meta={"stage": "正在训练模型", "progress": 75})
        if target_column:
            target = target_column
        else:
            numeric_cols = [c for c in analyzer.df.columns if pd.api.types.is_numeric_dtype(analyzer.df[c])]
            # 默认目标列：优先选数值列（若全为文本列则退回最后一列，让引擎给出清晰错误）
            target = numeric_cols[-1] if numeric_cols else analyzer.df.columns[-1]
        training = analyzer.train_models(target)
        self.update_state(state="PROGRESS", meta={"stage": "正在生成报告", "progress": 92})
        report_path = generate_report(task_id, overview, cleaning, charts, training)
        return {"status": "completed", "overview": overview, "cleaning": cleaning, "charts": charts, "training": training, "report_path": report_path}
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc
