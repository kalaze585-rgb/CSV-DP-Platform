from __future__ import annotations

import base64
import csv
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor, RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score, mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


class DataAnalyzer:
    def __init__(self, file_path: str | Path, task_id: str):
        self.file_path = Path(file_path)
        self.task_id = task_id
        self.df, self.encoding, self.separator = self._read_csv()
        self.original_missing = self.df.isna().sum().to_dict()
        self.chart_dir = Path("/tmp") / "charts" / task_id if Path("/tmp").exists() else self.file_path.parents[1] / "charts" / task_id
        self.chart_dir.mkdir(parents=True, exist_ok=True)

    def _read_csv(self):
        raw = self.file_path.read_bytes()
        encoding = next((e for e in ("utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1") if self._can_decode(raw, e)), "latin-1")
        text = raw[:10000].decode(encoding, errors="replace")
        try:
            delimiter = csv.Sniffer().sniff(text, delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
        return pd.read_csv(self.file_path, encoding=encoding, sep=delimiter), encoding, delimiter

    @staticmethod
    def _can_decode(raw: bytes, encoding: str) -> bool:
        try:
            raw.decode(encoding)
            return True
        except UnicodeDecodeError:
            return False

    @staticmethod
    def _json_safe(value):
        if isinstance(value, (np.integer, np.floating)):
            return value.item()
        if isinstance(value, (np.ndarray,)):
            return value.tolist()
        if pd.isna(value):
            return None
        return value

    def get_overview(self) -> dict:
        numeric = self.df.select_dtypes(include=np.number)
        stats = {col: {k: self._json_safe(v) for k, v in values.items()} for col, values in numeric.describe().to_dict().items()}
        return {
            "shape": [int(self.df.shape[0]), int(self.df.shape[1])], "columns": list(self.df.columns),
            "dtypes": self.df.dtypes.astype(str).to_dict(), "missing": {k: int(v) for k, v in self.original_missing.items()},
            "numeric_stats": stats, "encoding": self.encoding, "separator": self.separator,
        }

    def clean_data(self) -> dict:
        before_rows, before_cols = self.df.shape
        all_empty = self.df.columns[self.df.isna().all()].tolist()
        self.df = self.df.drop(columns=all_empty)
        for col in self.df.select_dtypes(include=np.number):
            self.df[col] = self.df[col].fillna(self.df[col].median())
        for col in self.df.select_dtypes(exclude=np.number):
            mode = self.df[col].mode(dropna=True)
            self.df[col] = self.df[col].fillna(mode.iloc[0] if not mode.empty else "未知")
        return {"rows_before": int(before_rows), "columns_before": int(before_cols), "columns_after": int(self.df.shape[1]), "dropped_empty_columns": all_empty, "filled_missing_values": int(sum(self.original_missing.values()))}

    def _save_chart(self, name: str):
        path = self.chart_dir / name
        plt.savefig(path, dpi=140, bbox_inches="tight")
        plt.close()
        return name

    def generate_eda_charts(self) -> list[str]:
        charts = []
        plt.figure(figsize=(10, max(3, min(8, self.df.shape[0] / 15))))
        sns.heatmap(self.df.isna(), cbar=False, yticklabels=False, cmap="viridis")
        plt.title("Missing values")
        charts.append(self._save_chart("missing_values.png"))
        numeric = self.df.select_dtypes(include=np.number).columns.tolist()[:4]
        if numeric:
            fig, axes = plt.subplots(len(numeric), 1, figsize=(9, 3 * len(numeric)))
            axes = np.atleast_1d(axes)
            for ax, col in zip(axes, numeric):
                sns.histplot(self.df[col], bins=25, kde=True, ax=ax, color="#3b82f6")
                ax.set_title(f"Distribution: {col}")
            plt.tight_layout()
            charts.append(self._save_chart("distributions.png"))
        if len(numeric) >= 2:
            plt.figure(figsize=(8, 6))
            sns.heatmap(self.df[numeric].corr(), annot=True, fmt=".2f", cmap="coolwarm", center=0)
            plt.title("Feature correlation")
            charts.append(self._save_chart("correlation.png"))
        return charts

    def detect_task_type(self, target: str) -> str:
        y = self.df[target]
        unique = y.nunique()
        if not pd.api.types.is_numeric_dtype(y) or unique <= max(10, min(30, len(y) * 0.05)):
            # 分类目标类别数保护：类别过多（近乎每行一类）时训练无意义且极易 OOM
            if unique > max(50, int(len(y) * 0.5)):
                raise ValueError(
                    f"目标列 '{target}' 类别数过多（{unique} 个，数据共 {len(y)} 行），无法训练有意义的分类模型。"
                    f"请选择数值列或类别较少的列作为目标列"
                )
            return "classification"
        return "regression"

    def train_models(self, target: str) -> dict:
        if target not in self.df.columns:
            raise ValueError("目标列不存在")
        data = self.df.dropna(subset=[target]).copy()
        if len(data) < 12 or data.shape[1] < 2:
            raise ValueError("训练至少需要 12 行数据以及一个特征列")
        X, y = data.drop(columns=[target]), data[target]
        task_type = self.detect_task_type(target)
        if task_type == "classification" and y.nunique() < 2:
            raise ValueError("分类目标列至少需要两个类别")
        # 超长文本列保护：如 JSON 字符串列（cast/crew 类），做特征毫无意义且会撑爆内存，直接排除
        text_cols = []
        for col in X.select_dtypes(include="object").columns:
            s = X[col].astype(str)
            if s.str.len().mean() > 100 or s.str.len().max() > 1000:
                text_cols.append(col)
        if text_cols:
            X = X.drop(columns=text_cols)
        # 高基数列保护：分类列唯一值过多时只保留 top-50 高频值，其余归为 "其他"，避免 one-hot 特征爆炸
        for col in X.select_dtypes(include="object").columns:
            if X[col].nunique() > 50:
                top = X[col].value_counts().head(50).index
                X[col] = X[col].where(X[col].isin(top), "其他")
        if X.shape[1] == 0:
            raise ValueError("剔除超长文本列后没有剩余特征可用于训练，请选择数值/低基数类别列作为特征")
        numeric = X.select_dtypes(include=np.number).columns.tolist()
        categorical = [c for c in X.columns if c not in numeric]
        preprocessor = ColumnTransformer([
            ("numeric", Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), numeric),
            ("categorical", Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("encoder", OneHotEncoder(handle_unknown="ignore"))]), categorical),
        ], remainder="drop")
        stratify = y if task_type == "classification" and y.value_counts().min() >= 2 else None
        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=stratify)
        if task_type == "classification":
            candidates = {"Random Forest": RandomForestClassifier(n_estimators=180, random_state=42, class_weight="balanced"), "Logistic Regression": LogisticRegression(max_iter=1000)}
            scoring = lambda actual, predicted: f1_score(actual, predicted, average="weighted", zero_division=0)
        else:
            candidates = {"Random Forest": RandomForestRegressor(n_estimators=180, random_state=42), "Gradient Boosting": GradientBoostingRegressor(random_state=42), "Ridge": Ridge()}
            scoring = r2_score
        best_name, best_model, best_score, best_pred = None, None, -np.inf, None
        for name, estimator in candidates.items():
            model = Pipeline([("preprocessor", preprocessor), ("model", estimator)])
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                model.fit(X_train, y_train)
            pred, score = model.predict(X_test), scoring(y_test, model.predict(X_test))
            if score > best_score:
                best_name, best_model, best_score, best_pred = name, model, float(score), pred
        feature_names = best_model.named_steps["preprocessor"].get_feature_names_out()
        estimator = best_model.named_steps["model"]
        coef = getattr(estimator, "coef_", None)
        if coef is not None and getattr(coef, "ndim", 0) > 1:
            # 多分类：coef_ 形状 (n_classes, n_features)，取各类系数绝对值的均值作为整体重要性
            weights = np.abs(coef).mean(axis=0)
        else:
            weights = getattr(estimator, "feature_importances_", np.abs(np.ravel(coef)) if coef is not None else np.zeros(len(feature_names)))
        importance = sorted(({"feature": str(k).replace("numeric__", "").replace("categorical__", ""), "importance": round(float(v), 5)} for k, v in zip(feature_names, weights)), key=lambda x: x["importance"], reverse=True)[:15]
        result = {"task_type": task_type, "model": best_name, "target": target, "sample_count": int(len(data)), "feature_importance": importance}
        if task_type == "classification":
            result.update({"accuracy": round(float(accuracy_score(y_test, best_pred)), 4), "f1_weighted": round(float(best_score), 4), "classification_report": classification_report(y_test, best_pred, output_dict=True, zero_division=0), "confusion_matrix": confusion_matrix(y_test, best_pred).tolist(), "labels": [str(x) for x in sorted(y.unique())]})
        else:
            result.update({"r2": round(float(r2_score(y_test, best_pred)), 4), "mae": round(float(mean_absolute_error(y_test, best_pred)), 4), "rmse": round(float(mean_squared_error(y_test, best_pred) ** 0.5), 4)})
        return result
