# 智能数据分析平台 — 逐脚本伪代码讲解

> 版本：V2（当前运行版）。文档覆盖 backend 与 frontend 全部脚本，用伪代码描述功能与逻辑。

## 架构总览

```
浏览器 (frontend/app.js)
   │ ① 上传 CSV (POST /api/upload)
   ▼
FastAPI (backend/app/main.py)
   │ ② 存文件 + 发 Celery 任务
   ▼
Redis (broker db0 / result db1)
   │ ③ worker 拉取任务
   ▼
Celery worker (backend/app/tasks.py)
   │ ④ 调分析引擎
   ▼
DataAnalyzer (backend/app/analysis/engine.py)
   │ ⑤ 读→洗→图→训练
   ▼
报告生成 (backend/app/report/generator.py)
   │ ⑥ 渲染 HTML
   ▼
/tmp/reports/{task_id}.html  ← 前端轮询状态后展示/下载
```

---

## 1. `backend/app/config.py` — 全局配置

```python
功能: 集中定义所有路径与连接配置，模块被 import 时执行。

BASE_DIR = config.py 所在目录向上两级        # 即项目根（依赖目录层级，勿乱改结构）
TEMP_DIR = /tmp 若存在，否则 BASE_DIR/tmp    # Linux/Docker 用 /tmp；Windows 用项目 tmp/
UPLOAD_DIR  = TEMP_DIR/uploads               # 上传文件落盘
CHART_DIR   = TEMP_DIR/charts                # EDA 图表
REPORT_DIR  = TEMP_DIR/reports               # HTML 报告
FRONTEND_DIR = BASE_DIR/frontend             # 前端静态文件

BROKER_URL       = 环境变量 CELERY_BROKER_URL, 默认 redis://localhost:6379/0
RESULT_BACKEND   = 环境变量 CELERY_RESULT_BACKEND, 默认 redis://localhost:6379/1

启动时: 自动创建 uploads/charts/reports 三个目录
```

---

## 2. `backend/app/main.py` — FastAPI Web 层

```python
功能: 提供 REST API 与静态文件服务。

启动时:
  创建 FastAPI 应用 (标题"智能数据分析平台")
  挂载静态目录: /assets → frontend/    # 页面 js/css
               /charts → CHART_DIR    # 图表图片直出

路由 GET  /                 → 返回 index.html
路由 GET  /health           → {"status": "ok"}

路由 POST /api/upload (multipart: file, target_column 可选)
  校验: 文件名后缀必须是 .csv，否则 400
  生成唯一 task_id (uuid4)
  读取上传内容到内存 → 空文件 400；>50MB 返回 413
  写入 UPLOAD_DIR/{task_id}.csv
  调用 analyze_csv.apply_async(任务入队, task_id 复用)
  立即返回 {"task_id", "status":"processing"}

路由 GET /api/status/{task_id}
  查 Celery AsyncResult（问 Redis）
  PENDING  → {"status":"pending"}
  PROGRESS → 透传 worker 的 stage/progress
  SUCCESS  → 把图表相对路径拼成 /charts/{task_id}/xxx 返回 result
  其他     → {"status":"failed","error"}

路由 GET /api/download/{task_id}
  REPORT_DIR/{task_id}.html 存在则返回下载，否则 404
```

---

## 3. `backend/app/tasks.py` — Celery 任务定义

```python
功能: 定义异步分析任务 analyze_csv，串联引擎各阶段并上报进度。

celery_app = Celery(broker=Redis db0, backend=Redis db1)
配置: task_track_started, result 24h 过期, JSON 序列化

@任务 analyze_csv(task_id, file_path, target_column=None)
  上报进度 10% "正在读取数据"
  创建 DataAnalyzer(file_path, task_id)      # 构造时即读 CSV
  overview  = analyzer.get_overview()        # 数据概览
  上报进度 35% "正在清洗数据"
  cleaning  = analyzer.clean_data()          # 填缺失/删空列
  上报进度 55% "正在生成图表"
  charts    = analyzer.generate_eda_charts() # 3 张图
  上报进度 75% "正在训练模型"
  确定目标列:
    若调用方指定 target_column → 用它
    否则 → 优先取最后一个数值列；全为文本则取最后一列(引擎会给清晰报错)
  training  = analyzer.train_models(target)  # 训练+评估
  上报进度 92% "正在生成报告"
  report_path = generate_report(...)         # 渲染 HTML
  返回 {status:"completed", overview, cleaning, charts, training, report_path}
  任何异常 → raise RuntimeError(原始错误)     # 前端能拿到错误文案
```

---

## 4. `backend/app/analysis/engine.py` — 分析引擎（核心）

```python
class DataAnalyzer:
  功能: 一条 CSV 的完整分析流水线。

  __init__(file_path, task_id):
    探测编码: 依次尝试 utf-8-sig/utf-8/gb18030/gbk/latin-1
    探测分隔符: csv.Sniffer 从开头 10KB 猜 (逗号/分号/Tab/竖线)
    pd.read_csv 载入 DataFrame
    记录原始缺失值统计
    创建图表目录 (Linux: /tmp/charts/{task_id}; Windows: 同级 tmp/charts/{task_id})

  get_overview() → dict
    数值列 describe() 统计 → numeric_stats
    返回: shape, columns, dtypes, missing, numeric_stats, encoding, separator

  clean_data() → dict
    删掉整列全空的列
    数值列: 缺失填中位数
    文本列: 缺失填众数(无众数填"未知")
    返回: 前后行列数、删除列、填补数

  generate_eda_charts() → list[str]
    图1 missing_values.png: 全表缺失热力图
    图2 distributions.png: 数值列直方图+KDE (最多 4 列)
    图3 correlation.png:  数值列≥2 时相关矩阵热力图

  detect_task_type(target) → "classification" | "regression"
    目标列非数值 或 唯一值≤max(10, 行数×5%上限30) → 分类
    否则 → 回归
    【V2 保护】分类但类别数 > max(50, 行数×50%) → 抛错:
      "目标列类别数过多…请选择数值列或类别较少的列"

  train_models(target) → dict
    1) 校验目标列存在；去缺失行；行<12 或列<2 报错
    2) 【V2 保护】排除超长文本列:
       平均长度>100 或 最大长度>1000 的文本列 → 剔除 (防 JSON 字符串撑爆内存)
    3) 【V2 保护】高基数列截断:
       文本列唯一值>50 → 只保留 top-50 高频值, 其余归"其他"
       若剔完没剩特征 → 报错提示
    4) 特征预处理管线:
       数值列: 中位数填充 → 标准化
       文本列: 众数填充 → OneHotEncoder(未知类忽略)
    5) 按 8:2 切训练/测试集 (分类且各类≥2 时分层抽样)
    6) 候选模型:
       分类: 随机森林(180树,balanced) vs 逻辑回归
       回归: 随机森林 vs 梯度提升 vs Ridge
       逐个训练并打分 (分类 F1加权 / 回归 R²), 取最优
    7) 特征重要性:
       树模型 → feature_importances_
       线性模型 → |coef_|；【V2 修复】多分类 coef_ 是 (类别数,特征数)
                  取各类绝对值的均值, 不再只取第一类
       排序取前 15
    8) 返回 task_type/model/target/样本数/重要性
       分类附: accuracy, f1_weighted, 分类报告, 混淆矩阵, 类别标签
       回归附: r2, mae, rmse
```

---

## 5. `backend/app/report/generator.py` — 报告渲染

```python
功能: 用 Jinja2 模板把分析结果渲染成独立 HTML 报告。

TEMPLATE = 内嵌单行模板 (无外部模板文件)
  结构: 标题/任务ID → 数据概览表(列/类型/缺失) → 清洗结果
        → EDA 图(img) → 模型评估(指标) → 前15特征重要性表

generate_report(task_id, overview, cleaning, charts, training) → str
  模板.render(...) → 写入 REPORT_DIR/{task_id}.html (UTF-8)
  返回文件路径
```

---

## 6. `frontend/app.js` — 前端交互逻辑

```javascript
功能: 选文件→上传→轮询进度→渲染结果。

状态: selectedFile 记录当前选中的文件

选文件 change 事件:
  记录文件; 显示 "文件名 · 大小KB" 或提示文案
  未选文件时禁用"开始分析"按钮

点"开始分析" click 事件:
  清空错误/隐藏旧结果/显示进度条
  构造 FormData: file + target_column (目标列输入框)
  fetch POST /api/upload
    成功 → 拿 task_id → 进入 poll 轮询
    失败 → 显示 body.detail 错误, 恢复按钮

poll(task_id): 每 1.5 秒
  GET /api/status/{task_id}
  completed → 停止轮询; showResult 渲染结果; 隐藏进度条
  failed    → 停止轮询; 显示"分析失败：{error}"
  其他      → update: 更新阶段文案 + 百分比进度条
  网络异常  → 停止轮询并报错

showResult(id, result):
  下载链接 → /api/download/{task_id}
  摘要卡片: 数据规模 / 任务类型(分类|回归) / 最佳模型+指标
  概览表: 每列 名称/类型/缺失值; 编码与分隔符说明
  图表区: 每张图 <img>
  训练区: 目标列/样本数/指标; 前15特征重要性表
```

---

## 7. `frontend/index.html` — 页面骨架

```html
功能: 单页结构 (原生 CSS 无框架)。

结构:
  <input file> 选 CSV      → 显示文件名
  <input target> 目标列(可空)
  <button analyze> 开始分析
  <div error> 错误提示
  <div progress-card> 进度条(阶段 + 百分比)
  <div result> (初始隐藏)
     下载链接 / 摘要卡片 / 数据概览表 / 图表区 / 训练评估表
  <script app.js>
```

---

## 8. `backend/docker-compose.yml` — 容器编排

```yaml
功能: 一键起三服务。

services:
  redis:  redis:7-alpine, 映射 6379
  celery_worker:
    构建 backend/Dockerfile
    命令: celery worker --concurrency=2 --max-tasks-per-child=50   # V2: 并发2防OOM
    卷: ./tmp:/tmp          # 容器 /tmp ↔ Windows backend/tmp
    环境: broker/backend 指向 redis 服务
    依赖: redis
  web:
    命令: uvicorn app.main:app :8000
    端口: 8000→8000
    卷: ./tmp:/tmp + frontend 只读挂到 /frontend
    依赖: redis
```

---

## 9. `backend/Dockerfile` — 镜像构建

```dockerfile
功能: 生成两个服务共用的 Python 镜像。

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt → pip install (无缓存)
COPY backend/app → /app/app
COPY frontend → /frontend
RUN mkdir /tmp/uploads /tmp/charts /tmp/reports
```

---

## 10. `diag.ps1` — 环境诊断脚本

```powershell
功能: 一键定位"服务无法访问"断点。

Step ① 应用层: 请求 /health → 通/不通
Step ② 端口层: netstat 查 8000/6379 是否有 LISTENING (空闲=服务没起,非端口占用)
Step ③ 容器层: docker ps 看 backend-* 是否 Up
Step ④ 引擎层: docker info 是否有 Server Version
Step ⑤ 桌面层: Docker Desktop 进程 + WSL 状态
结论: 从下往上找第一个 FAIL 即根因
```

---

## 附：V1 → V2 变更点（对应 versions/）

| 脚本 | V2 变更 |
|---|---|
| engine.py | 高基数目标保护；超长文本列排除；高基数特征 top-50 截断；LR 多分类权重修复 |
| tasks.py | 默认目标列优先数值列；新增 pandas import |
| docker-compose.yml | worker 并发 32→2，加 max-tasks-per-child=50 |
