# 小蟹 3.0 数据源适配层计划书

更新时间：2026-07-05

用途：本文件作为 3.0 数据源适配层升级的本地计划备份，保留当前阶段目标、接口约束、实施路线和验收参考，避免只依赖对话上下文。

当前产品定位补充：2026-07-05 起，3.0 主产品调整为“信息驾驶舱 + 维护后台”。数据源适配层服务市场监控、新闻时报、情绪大盘、热力大图、策略报告、自动任务和数据审计，不服务自动交易或自动做 T 主流程。

## 目标

以 2.0 的 `xiaoxie-data-zhitu` 纪律为参考，把 3.0 行情取数从脚本式混合服务升级为统一数据源适配层。

核心原则：

- 知兔优先，公开源兜底。
- 字段统一，缓存可追踪，缺口可见。
- 业务模块只调用 3.0 后端统一接口，不再分散直连外部行情源。
- 所有适配输出只提供数据和状态，不生成买卖结论。
- 正式业务样本可按需进入 Git；运行数据、缓存、SQLite、热力图快照、数据审计结果、调试输出、token、本地配置、`node_modules` 和 `dist` 均不提交。

## 第一版范围

数据项：

- 实时个股行情
- 5 分钟分时
- 指数行情
- 市场宽度与强弱池
- 资金流
- 龙虎榜
- 公告
- 新闻
- A 股热力图
- 交易动作
- 股票池

统一状态：

- `可用`
- `部分可用`
- `回退`
- `缺凭证`
- `过期`
- `不可用`
- `未验证`
- `不支持`

## 统一接口

后端入口：

```python
DataSourceRouter.get(data_id, params, policy)
```

标准返回：

- `status`
- `source`
- `data`
- `metadata.updated_at`
- `metadata.data_date`
- `metadata.cache_hit`
- `metadata.cache_age_seconds`
- `metadata.endpoint`
- `metadata.confidence`
- `metadata.warnings`
- `fields.present`
- `fields.missing`
- `fields.raw_summary`
- `error`

新增 API：

- `GET /api/data-sources/{data_id}`

兼容 API：

- `GET /api/data-audit`
- `POST /api/data-audit/probe`
- `GET /api/realtime/market`
- `GET /api/realtime/heatmap`
- `GET /api/heatmap/*`

信息驾驶舱新增聚合 API：

- `GET /api/realtime/market-monitor`：聚合指数、市场宽度、成交额、资金流状态、情绪摘要、个股排行、板块排行和数据状态；热力图数据可作为排行底座，但市场监控首页不再展示独立热力图摘要卡。
- `GET /api/reports/strategy`：扫描本地策略/复盘报告索引，供 `策略报告` 页面展示。

## 实施分层

已按以下结构推进：

- `providers/`：知兔、东方财富、新浪、本地输入源、可选依赖探测。
- `models.py`：统一数据契约。
- `router.py`：来源选择、兜底、缓存、错误降级。
- `cache.py`：运行数据缓存与快照读写。
- `quality.py`：字段完整度、置信度、缺口原因。
- `market_data_sources.py`：保留兼容门面，避免旧接口一次性断裂。

## 当前进度

已完成：

- 拆出 `xiaoxie3.data_sources` 统一适配层骨架。
- 接入 `ZhituProvider`、`EastmoneyProvider`、`SinaProvider`、`LocalProvider`、`OptionalPythonProvider`。
- `data_audit.py` 改为审计矩阵和 probe 编排，实际取数交给 router。
- `realtime.py`、`market_heatmap.py` 改为从统一 router 取数。
- 新增 `GET /api/data-sources/{data_id}`。
- 运行缓存写入 `runtime/data_sources/{data_id}/latest.json` 和历史快照。
- 外部源失败时会优先读取 `data_sources` 有效历史快照；热力图和市场宽度还能从 `runtime/market_heatmap/latest.json` 回退，但状态标记为 `过期`。
- 东方财富资金流、龙虎榜、公告、新闻已做第一版业务字段归一化；无样本时保留明确 `不可用`，不补假数据。
- 本地股票池和交易动作已纳入统一 `DataResult` 状态口径。
- Skill 文档已同步：`zhitu-market-data`、`market-heatmap`、`daily-review-report`、`intraday-t-monitoring`、`project-maintenance`。
- 计划书备份脚本已加入 `ops/scripts/backup_plan_docs.py`。

待继续校准：

- 各 provider 的真实字段覆盖率继续按交易日样本校验。
- 东方财富资金流当前公开接口可能返回空或断连；保持 `不可用` 或旧缓存状态，不生成资金强化结论。
- 热力图快照回放继续保留，前端底部冗余来源提示按用户要求隐藏。
- 自动任务中心、做 T 驾驶舱、盘前/午盘/晚间自动化继续统一走 router。
- 2026-07-05 产品重构后，做 T 和数据录入暂缓主导航展示；新增业务页面必须继续通过 3.0 后端统一接口取数，前端不得直连外部行情、新闻或公告源。

## 验收参考

基础命令：

```powershell
python -m compileall .\apps\backend\xiaoxie3
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\healthcheck.ps1
npm.cmd run build
python -X utf8 ops\scripts\backup_plan_docs.py
```

手工检查：

- 数据审计页可见 11 项矩阵、中文状态、来源和缺口原因。
- 实时市场页显示数据来源、缓存状态和过期提示。
- 热力图页仍保持现有前端兼容。
- 无 token 时知兔项返回 `缺凭证`，不输出真实 token，不编造数据。

## 备份规则

每次修改计划书、升级计划、审计计划、子计划、开发流或阶段交接文档后，运行：

```powershell
python -X utf8 ops\scripts\backup_plan_docs.py
```

备份目录：

```text
data/workspace/docs/plan_backups/
```

`latest-plan-backup-manifest.json` 记录最近一次快照和被备份文档清单。
