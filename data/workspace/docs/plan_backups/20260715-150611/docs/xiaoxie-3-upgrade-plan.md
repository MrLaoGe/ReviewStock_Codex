# 小蟹 3.0 完整升级计划与交接说明

更新时间：2026-07-05

当前分支：`codex/xiaoxie-upgrade-foundation`

目标主线：`main`

## 1. 总目标

小蟹 3.0 当前定位已调整为“信息驾驶舱 + 维护后台”，不是 2.0 静态页面和 BAT 工具的简单重写，也不再把自动做 T、自动交易决策或买卖命令作为主产品能力。

核心目标：

- 保留 2.0 的盘前策略、复盘、主升决策、个股分析、日内 T 和 Skill 体系作为底层资产，但 3.0 主界面先聚焦信息展示、数据证据、复盘参考和维护能力。
- 将原本依赖手动触发、手写 JSON、BAT 窗口和静态页面的流程，升级为可页面查看、可统一取数、可缓存追踪、可报告索引、可健康检查、可新机器部署的系统。
- 3.0 必须作为独立盒体运行，不读取或写入 `1.0/`、`2.0/` 的业务文件。
- 用户可见内容默认中文。
- 当前阶段只做信息辅助、复盘参考和纪律训练，不自动下单，不输出买卖执行命令或收益承诺。

## 1.1 当前产品导航

业务板块：

- `市场监控`：指数、市场宽度、成交额、资金流状态、简化情绪、个股排行、板块排行和数据状态。
- `新闻时报`：新闻与公告列表。
- `情绪大盘`：完整情绪时间轴和板块指数情绪。
- `热力大图`：A 股热力图大画布和回放。
- `策略报告`：本地早盘、午盘、收盘、晚间与主升策略报告索引。

维护板块：

- `自动任务`
- `Skill蓝图`
- `数据审计`

隐藏但保留代码和 API：

- `数据录入`
- `做T`
- `部署诊断`

## 2. 当前标准目录

`3.0/` 已按标准项目结构拆分：

| 目录 | 用途 |
| --- | --- |
| `3.0/apps/backend/` | FastAPI 后端、数据契约、任务中心、数据库适配、Skill 蓝图接口、提醒接口 |
| `3.0/apps/frontend/` | React + TypeScript + Vite 前端工作台 |
| `3.0/data/skills/current/` | 3.0 独立 Skill 副本 |
| `3.0/data/workspace/` | 3.0 独立输入、输出、站点、历史数据和缓存目录 |
| `3.0/data/tools/` | 3.0 独立工具配置和旧工具兼容文件 |
| `3.0/data/stock/review_stock_pool.xlsx` | 3.0 独立股票池 |
| `3.0/config/` | 配置目录，含 `config.example.json`、本地 `config.local.json`、本地 `token.json` |
| `3.0/ops/scripts/` | 初始化、启动、健康检查、备份、恢复脚本 |
| `3.0/runtime/` | 运行日志、SQLite、备份和临时文件 |
| `3.0/docs/` | 计划、状态、调试、交接和设计文档 |

## 3. 已实现内容

| 模块 | 状态 | 说明 |
| --- | --- | --- |
| 版本分离 | 已完成 | `1.0/`、`2.0/`、`3.0/` 已按版本分离 |
| 3.0 标准目录 | 已完成 | 迁移到 `apps/data/config/ops/runtime/docs` |
| 后端骨架 | 已完成 | FastAPI 应用、健康检查、任务中心、数据库基础、接口契约 |
| 前端骨架 | 已完成 | React + TypeScript + Vite 工作台 |
| 多数据库配置基础 | 部分完成 | 配置支持 SQLite/MySQL，当前主要验证 SQLite |
| 3.0 独立 Skill 副本 | 已完成 | Skill 已复制到 `3.0/data/skills/current/` |
| 旧脚本路径适配 | 已完成 | 3.0 Skill 脚本已适配 `data/workspace`、`data/tools`、`config/token.json` |
| 股票池独立化 | 已完成 | `review_stock_pool.xlsx` 已迁移到 `3.0/data/stock/` |
| 工具配置独立化 | 已完成 | `tools` 已迁移到 `3.0/data/tools/` |
| Workspace 独立化 | 已完成 | 站点、输入、输出已迁移到 `3.0/data/workspace/` |
| Skill 蓝图 | 已完成基础版 | 支持扫描、自动布局、脚本/文档展开合并隐藏、包节点、详情、校验 |
| Skill 蓝图实时同步 | 已完成基础版 | 后端版本号、WebSocket 事件、前端同步状态和轮询兜底 |
| Skill 资产治理 | 已完成第一轮 | 建立 `skill-asset-registry`、脚本索引、文档索引、审计报告 |
| 数据可得性审计 | 第一阶段已完成 | 已完成 11 项中文审计矩阵、轻量探测、状态口径、前端展示和缺口规则 |
| 数据录入中心 | 部分完成 | 有交易动作录入基础，尚未完成完整业务闭环 |
| 日内 T 兼容 | 部分完成 | 旧 JSON 和工具可预览，收益口径仍需继续重构 |
| 信息驾驶舱导航 | 已完成基础版 | 左侧栏已分为业务板块和维护板块，默认进入市场监控 |
| 市场监控首页 | 已完成基础版 | 已聚合指数、市场宽度、成交额、资金流状态、情绪摘要、个股排行、板块排行和数据状态；热力图摘要卡已按用户要求移除 |
| 新闻时报 | 已完成基础版 | 已通过统一数据源入口展示新闻和公告 |
| 策略报告 | 已完成三段式定制 | 已按交易日聚合盘前决策、盘中验证和盘后复盘，保留盘中三次快照、盘后初版/终版及历史只读映射 |
| 启动脚本 | 已完成 | `3.0/start-xiaoxie.cmd`、`3.0/ops/scripts/start-xiaoxie.ps1` |
| 健康检查 | 已完成 | `3.0/healthcheck.cmd` 可检查后端、股票池、token、Skill、任务 |
| 前端构建 | 已完成 | `3.0/build-frontend.cmd` 可构建 |
| 备份恢复脚本 | 已完成基础版 | `3.0/ops/scripts/backup.ps1`、`restore.ps1` |
| Git 推送 | 已完成 | 已推送升级分支，待合入主线 |

## 4. 尚未实现或需要继续推进

| 模块 | 状态 | 下一步 |
| --- | --- | --- |
| 自动任务中心 | 已完成闭环基础版 | 已接入交易日调度、用户自定义检查间隔、单任务固定/周期/手动模式、依赖重试、补跑窗口和 Windows 手动启停；不作为自动交易中心 |
| 盘前决策报告 | 已接入 | 09:05 生成盘前假设、主线分层、风险和观察清单 |
| 盘中验证报告 | 已接入 | 10:00、11:30、14:00 生成命题验证快照 |
| 盘后复盘报告 | 已接入 | 15:15 生成初版，19:30 补齐晚间数据后生成终版 |
| 市场监控深化 | 部分完成 | 已有首页聚合；后续继续接成交额趋势、资金流校准和更多排行口径 |
| 做 T 驾驶舱 | 暂缓展示 | 前端主导航已隐藏，保留后端 `/api/realtime/intraday-t` 和 Skill 能力供持仓纪律参考 |
| 资金流动监控 | 部分完成 | 市场监控显示资金流状态；公开源不可用时保持缺口可见，不生成资金结论 |
| 热力大图 | 已完成基础版 | 见 `3.0/docs/market-heatmap-plan.md`；当前支持大画布、折叠控制面板、快照回放和统一数据源状态 |
| 桌面提醒中心 | 未完成 | Windows 右下角提醒：风险、机会、做 T、任务异常、数据失败、黑天鹅 |
| 数据录入中心 | 暂缓展示 | 前端主导航已隐藏，交易动作 API 保留为后续备用 |
| 数据源适配层 | 第一版已完成 | 已建立 `DataSourceRouter`、标准 `DataResult`、provider/cache/quality 分层和 `/api/data-sources/{data_id}`；已支持 11 项审计、过期快照回退、热力图/市场宽度本地快照兜底；后续继续校准字段和扩展来源 |
| 数据缓存与回放 | 未完成 | DuckDB/Parquet 保存行情、资金流、热力图、可回放快照 |
| MySQL 落地验证 | 未完成 | 完成 MySQL 配置、迁移、连接测试、业务读写验证 |
| Alembic 迁移 | 未完整完成 | 为核心表建立稳定迁移版本 |
| 部署恢复中心 | 未完整完成 | 一键部署、健康检查、备份、恢复、迁移检查页面化 |
| Skill 蓝图性能优化 | 未完成 | ELKJS 动态加载，减少前端包体过大问题 |
| Skill 模板强校验 | 部分完成 | 继续减少缺少模板字段，建立创建 Skill 必填模板 |
| 蓝图依赖语义校验 | 部分完成 | 继续校验断链、重复引用、无效路径、孤儿 Skill、共享资源 |
| 行动卡引擎 | 暂缓主线 | 当前产品不展示自动交易行动卡，后续如恢复也只能作为信息状态卡 |

## 5. 数据提交边界

当前项目只有个人维护，3.0 的复盘、页面、样本、历史输出、股票池、运行缓存、workspace 数据、SQLite 和其他运行数据都可以随项目提交，默认不再做额外数据脱敏，也不再对运行数据做 Git 隔离，方便多机器直接同步。

仍然不提交以下内容：

- `3.0/config/token.json`
- `3.0/config/config.local.json`
- `3.0/apps/frontend/node_modules/`
- `3.0/apps/frontend/dist/`
- 各类密钥、凭证和仅本机依赖目录

原因：凭证和本地依赖目录仍然不适合进入 Git；除此之外，运行数据在当前私人项目里视为需要跨机器同步的业务资产。

## 6. 其他机器如何继续调试

### 6.1 拉取代码

```powershell
git clone https://github.com/MrLaoGe/ReviewStock_Codex.git
cd ReviewStock_Codex
git checkout main
git pull
```

如果需要继续当前升级分支：

```powershell
git checkout codex/xiaoxie-upgrade-foundation
git pull
```

### 6.2 准备本地配置

复制配置样例：

```powershell
Copy-Item 3.0\config\config.example.json 3.0\config\config.local.json
```

准备本地 token：

```powershell
notepad 3.0\config\token.json
```

`token.json` 不从 Git 获取，需要在新机器本地补齐。

### 6.3 初始化依赖

```powershell
cd E:\ReviewStock_Codex
powershell -NoProfile -ExecutionPolicy Bypass -File .\3.0\ops\scripts\bootstrap.ps1
```

### 6.4 启动

```powershell
.\3.0\start-xiaoxie.cmd
```

或：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\3.0\ops\scripts\start-xiaoxie.ps1
```

### 6.5 健康检查

```powershell
.\3.0\healthcheck.cmd
```

预期：

- `status` 为 `正常`
- `stock_pool_exists` 为 `true`
- `token_exists` 为 `true`
- `skill_count` 大于 0
- `task_count` 大于 0

### 6.6 前端构建

```powershell
.\3.0\build-frontend.cmd
```

## 7. 给其他 AI 的快速同步指令

新对话或新机器上，让 AI 先读这些文件：

```text
AGENTS.md
README.md
VERSION_LAYOUT.md
3.0/README.md
3.0/docs/status-and-debug.md
3.0/docs/xiaoxie-3-upgrade-plan.md
3.0/apps/backend/xiaoxie3/paths.py
3.0/data/skills/current/skill-asset-registry/references/skill-asset-registry.md
3.0/data/skills/current/skill-asset-registry/references/asset-audit-report.md
```

然后执行这些检查：

```powershell
git status --short
.\3.0\healthcheck.cmd
cd 3.0\apps\frontend
npm.cmd run build
```

如果要继续开发，优先级如下：

1. 继续校准市场监控首页的数据口径，尤其是资金流、成交额趋势、板块排行和个股排行。
2. 新闻时报的重要性排序、相关代码提取、板块/关键词识别和分场景空状态已于 2026-07-13 完成质量收口；后续进入策略报告与任务中心联动。
3. 三段式策略报告的统一契约、生成任务、本地索引和历史兼容已完成；下一步持续校准命题规则和失败标签。
4. 自动任务中心闭环基础版已完成；下一步通过实际交易日回放继续校准任务窗口和报告质量。
5. 做 Skill 蓝图性能优化和模板强校验。
6. 视用户重新确认后，再评估是否恢复做 T 或交易动作相关页面。

## 8. 当前验证记录

已执行并通过：

```powershell
python -m compileall .\3.0\apps\backend\xiaoxie3
.\3.0\healthcheck.cmd
npm.cmd run build
python data\skills\current\_shared\scripts\task.py main-uptrend-decision --dry-run
```

当前健康检查结果要点：

- 后端状态：正常
- SQLite 路径：`3.0/runtime/xiaoxie3.sqlite3`
- 股票池：存在
- token：存在于本机
- Skill 数量：18
- 任务数量：15

Skill 蓝图构建结果：

- 节点：120
- 连线：196
- 警告：0

### 2026-07-06 收口记录

本次收口将 3.0 作为“信息驾驶舱 + 维护后台”的稳定检查点，纳入以下已完成事项：

- Skill 同步：已读取并重建 3.0 全部 Skill 注册表，当前登记 20 个 Skill、44 个脚本、74 个文档；Skill 图谱校验为 147 个节点、214 条连线、0 个 warnings、0 个 issues。
- 启动修复：`bootstrap.ps1`、`healthcheck.ps1`、`start-xiaoxie.ps1` 已改为优先选择可导入 `fastapi` 的 Python，并支持 `XIAOXIE3_PYTHON` 覆盖；启动等待窗口放宽到 60 秒。
- 无缝换页：前端业务页已加入 GET 内存缓存、请求去重、业务 tab 预热与保活；市场监控、新闻时报、情绪大盘、热力大图和策略报告之间切换不再反复显示“正在读取后端数据”。
- 3.0 路径口径：任务清单、校验脚本、Skill 文案和 workspace 文档已同步为 `3.0/data/...`、`3.0/config/...` 和当前 3.0 根入口。
- 运行数据：2026-07-06 行情、情绪、热力图和数据源快照按当前私人项目策略作为业务资产保留；纯启动日志噪音不纳入提交。

本次收口验证要求：

```powershell
.\3.0\healthcheck.cmd
cd 3.0\apps\frontend
npm.cmd run build
cd E:\ReviewStock_Codex\3.0
python data\skills\current\_shared\scripts\verify.py
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\check-encoding.ps1
```

### 2026-07-13 新闻时报增强

- 默认改为智能混排，并保留最新时间流；筛选、统一搜索、计数和分页下沉到 SQLite 查询。
- 使用数据源层已有的全 A 热力图快照补充股票名称、代码和行业板块，受控业务关键词写入 `tags`。
- 风险、催化、优先级和可操作性改为确定性规则唯一真值，LLM 只增强文字解读。
- 新增 `news-reindex`，支持先 dry-run 再全量重建实体映射、评分和倒排索引，保持事件 ID、标星和忽略状态。
- 页面区分首次无数据、筛选无结果、来源失败、缓存回退、同步中和分页失败。

阶段进展：新闻时报和三段式策略报告已接入自动任务中心，真实交易日调度、依赖失败重试、用户自定义间隔和手动启停已完成；后续优先进行报告质量回放。

## 9. 已知风险

- 3.0 仍保留大量从 2.0 复制来的历史页面和历史输出；既然当前策略是运行数据随 Git 提交，就需要接受仓库体积持续增长，并在后续视情况再做归档策略。
- 旧脚本已做路径适配，但并非所有业务脚本都完成真实数据端到端回归。
- 当前 MySQL 只是配置层可选，尚未完成真实迁移和业务验证。
- 前端 ELKJS 包体较大，需要后续动态加载。
- 自动任务中心已接入晚间流程，但 Windows 全天候执行仍需在目标机器上由用户首次点击“启动”或运行安装脚本完成注册。

## 10. 下一阶段建议

第一阶段：数据源适配层。已完成第一版。

第二阶段：信息驾驶舱产品重构。已完成基础版，见 `3.0/data/workspace/docs/information-dashboard-product-plan.md`。

第三阶段：新闻时报、策略报告和自动任务中心联动。

第四阶段：数据口径校准、缓存回放和资金流监控深化。

第五阶段：部署恢复中心和 Skill 蓝图性能优化。
