# Workspace

`data/workspace/` 是小蟹决策 3.0 的工作区，不放一级入口文件。

## 职责

- `data/`：行情缓存、龙虎榜、公告、派生摘要。
- `inputs/`：盘前计划、盘中案例、个股消息。
- `outputs/`：每日复盘、调试结果、策略图、benchmark。
- `site/`：网页资源层，包含 `backend/`、`frontend/`、`review_site/`。
- `assets/`：角色、图片、字体、模板等输出素材。
- `docs/`：非核心说明和旧文档沉淀。
- `_compat/`：迁移记录和旧脚本临时存放区，不作为新路径依赖。

## 不放在这里

- 股票配置表在 `data/stock/review_stock_pool.xlsx`。
- API token 在本地 `config/token.json`，不提交。
- 3.0 应用入口在 `apps/backend/` 和 `apps/frontend/`。
- 可复用业务脚本在 `data/skills/current/<skill-name>/scripts/`。

## 规则

- 不创建旧路径快捷入口。
- 不把选股实验混入正式每日复盘。
- 结构变化必须同步 `data/skills/current/_shared/references/task_manifest.json` 和 `verify.py` 验收。
- 数据获取先读取 `data/skills/current/market-data-source-router/SKILL.md`，由统一路由决定 Tushare、知兔、东方财富和本地缓存的优先级、字段口径、补缺规则和失败降级；不得直接绕过路由把单一数据源写成固定真相。
- 盘前、盘中、盘后报告分别读取对应业务 Skill；盘前正式预测使用 `PRE_OPEN_0850` 证据冻结，不得用盘中或盘后数据倒推。
- 近期大事件是独立业务模块，读取 `data/skills/current/market-event-calendar/SKILL.md`，必须区分已确认消息、市场流言和已结束事件。
- 正式运行只依赖仓库根目录内部资源。
