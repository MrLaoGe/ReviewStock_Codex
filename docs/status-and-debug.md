# 3.0 状态与调试

## 当前目录标准

| 类型 | 路径 | 说明 |
| --- | --- | --- |
| 后端 | `apps/backend/` | FastAPI、数据库、任务中心、Skill 蓝图接口 |
| 前端 | `apps/frontend/` | React + TypeScript + Vite |
| Skill | `data/skills/current/` | 3.0 独立 Skill 副本 |
| Workspace | `data/workspace/` | 3.0 独立输入、输出、站点和缓存 |
| 工具配置 | `data/tools/` | 3.0 独立工具配置 |
| 股票池 | `data/stock/review_stock_pool.xlsx` | 3.0 独立股票池 |
| 配置 | `config/` | `config.example.json`、本地 `config.local.json`、本地 `token.json` |
| 运维脚本 | `ops/scripts/` | bootstrap、start、healthcheck、backup、restore |
| 运行时 | `runtime/` | 日志、SQLite、备份、临时文件 |

## 已完成

- 3.0 已与 1.0、2.0 的运行文件分离。
- 3.0 产品主线已调整为“信息驾驶舱 + 维护后台”，主导航包含市场监控、新闻时报、情绪大盘、热力大图、策略报告、自动任务、Skill蓝图、数据审计。
- 策略报告已升级为三段式决策链：盘前提出命题，盘中在 10:00/11:30/14:00 验证，盘后生成收盘初版和晚间终版；页面按交易日聚合展示。
- 新报告规范 JSON 位于 `data/workspace/outputs/strategy_reports/YYYY-MM-DD/`，Markdown为阅读副本；旧五类报告保持只读映射。
- 自动任务中心已完成真实交易日调度、固定/周期/手动三种模式、依赖编排、失败退避重试、补跑窗口和 Windows 任务计划接入；全部 25 项现有任务保留手动启停入口。
- 新闻自动同步已改为规则-only：只有新闻页处于活动状态时才定时同步，LLM 仅通过用户点击“生成 AI 解读”调用；多个页面的同步请求由后端互斥锁串行化。
- 后端路径常量统一从 `apps/backend/xiaoxie3/paths.py` 输出。
- Skill 蓝图读取 `data/skills/current/`。
- 旧任务脚本在 3.0 副本内适配 `data/workspace`、`data/stock`、`data/tools`、`config/token.json`。
- 启动、构建、健康检查、备份、恢复脚本已迁移到 `ops/scripts/`。

## 常用调试命令

健康检查：

```powershell
cd E:\ReviewStock_Codex
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\healthcheck.ps1
```

启动工作台：

```powershell
cd E:\ReviewStock_Codex
.\start-xiaoxie.bat
```

构建前端：

```powershell
cd E:\ReviewStock_Codex
Push-Location .\apps\frontend
npm.cmd run build
Pop-Location
```

直接启动后端：

```powershell
cd E:\ReviewStock_Codex\apps\backend
$env:PYTHONPATH = "E:\ReviewStock_Codex\apps\backend"
python -m xiaoxie3.main
```

直接启动前端：

```powershell
cd E:\ReviewStock_Codex\apps\frontend
npm.cmd run dev
```

检查 Skill 蓝图接口：

```powershell
cd E:\ReviewStock_Codex
$env:PYTHONPATH = "E:\ReviewStock_Codex\apps\backend"
python - <<'PY'
from xiaoxie3.skill_graph import build_skill_graph
g = build_skill_graph()
print(len(g.nodes), len(g.edges), len(g.warnings))
PY
```

检查统一数据源适配层：

```powershell
cd E:\ReviewStock_Codex
$env:PYTHONPATH = "E:\ReviewStock_Codex\apps\backend"
python - <<'PY'
from xiaoxie3.data_sources import get_data_source_router
r = get_data_source_router().get("realtime_quotes", {"code": "000001"})
print(r.status, r.source, r.metadata.cache_hit)
PY
```

检查信息驾驶舱聚合接口。首屏应先测快照模式，完整模式只用于确认后台聚合：

```powershell
cd E:\ReviewStock_Codex
$env:PYTHONPATH = "E:\ReviewStock_Codex\apps\backend"
python - <<'PY'
from xiaoxie3.market_monitor import get_market_monitor_overview_fast, get_market_monitor_overview
from xiaoxie3.reports import list_strategy_reports
monitor = get_market_monitor_overview_fast()
reports = list_strategy_reports()
print("fast", len(monitor.indexes), monitor.heatmap_summary.get("stock_count"), reports.report_count)
# 完整聚合会同步等待行情、宽度和自选板块等慢源，排查时再放开下一行。
# print("full", len(get_market_monitor_overview().indexes))
PY
```

备份当前计划书：

```powershell
cd E:\ReviewStock_Codex
python -X utf8 ops\scripts\backup_plan_docs.py
```

运行 3.0 内部任务中心：

```powershell
cd E:\ReviewStock_Codex
$env:PYTHONPATH = "E:\ReviewStock_Codex\apps\backend"
python - <<'PY'
from xiaoxie3.task_center import list_tasks
print(len(list_tasks()))
PY
```

自动任务调度器：

```powershell
cd E:\ReviewStock_Codex
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\install-task-scheduler.ps1 -WhatIf
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\start-task-scheduler.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\get-task-scheduler-status.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\get-task-scheduler-status.ps1 -Full
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\stop-task-scheduler.ps1
$env:PYTHONPATH = "E:\ReviewStock_Codex\apps\backend"
python -m xiaoxie3.scheduler tick --dry-run
```

调度器配置写入本地 `config.local.json`。全局检查间隔为 1-60 分钟；单任务支持固定时间、1-1440 分钟周期和仅手动模式。默认状态命令输出精简摘要；`-Full` 会输出完整任务实例和日志尾部。详细说明见 `docs/automatic-task-center-maintenance.md` 和 `docs/deployment-runbook.md`。

## 提交边界

- 不提交 `config/token.json`。
- 不提交 `config/config.local.json`。
- 不提交 `apps/frontend/node_modules/` 或 `apps/frontend/dist/`。
- 正式业务输出可以提交；运行数据、缓存、SQLite、日志和调试输出只保存在本地。

## 注意

3.0 仍允许复制自 2.0 的业务脚本作为兼容层，但运行路径必须指向 `data/...` 和 `config/...`。如果新增脚本，不要再写死 `workspace`、`tools`、`.codex`、`token.json` 等旧路径。

## 2026-07-13 维护记录

- Skill 蓝图画布内 React Flow 默认控制按钮已补充主题样式，修复深色网格背景下缩放、适配和锁定按钮只显示白块的问题。
- 变更位置：`apps/frontend/src/styles.css` 的 `.flow-wrap .react-flow__controls`、`.react-flow__controls-button` 和 SVG 图标样式。
- 验证：`npm run build` 通过；使用系统 Edge 打开 `http://127.0.0.1:5173`，进入维护板块的 `Skill蓝图`，确认 4 个控制按钮可见且图标为深色。
- 截图：`runtime/skill-blueprint-controls-visible.png`。
