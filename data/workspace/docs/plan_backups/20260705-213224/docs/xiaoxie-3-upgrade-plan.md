# 小蟹 3.0 完整升级计划与交接说明

更新时间：2026-06-30

当前分支：`codex/xiaoxie-upgrade-foundation`

目标主线：`main`

## 1. 总目标

小蟹 3.0 定位为“自动化 Web 行动工作台”，不是 2.0 静态页面和 BAT 工具的简单重写。

核心目标：

- 保留 2.0 的盘前策略、复盘、主升决策、尾盘选股、个股分析、日内 T、Skill 体系。
- 将原本依赖手动触发、手写 JSON、BAT 窗口和静态页面的流程，升级为可自动执行、可实时监控、可页面操作、可数据库沉淀、可弹窗提醒、可新机器部署的系统。
- 3.0 必须作为独立盒体运行，不读取或写入 `1.0/`、`2.0/` 的业务文件。
- 用户可见内容默认中文。
- 只做纪律辅助，不自动下单，不输出收益承诺。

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
| 启动脚本 | 已完成 | `3.0/start-xiaoxie.cmd`、`3.0/ops/scripts/start-xiaoxie.ps1` |
| 健康检查 | 已完成 | `3.0/healthcheck.cmd` 可检查后端、股票池、token、Skill、任务 |
| 前端构建 | 已完成 | `3.0/build-frontend.cmd` 可构建 |
| 备份恢复脚本 | 已完成基础版 | `3.0/ops/scripts/backup.ps1`、`restore.ps1` |
| Git 推送 | 已完成 | 已推送升级分支，待合入主线 |

## 4. 尚未实现或需要继续推进

| 模块 | 状态 | 下一步 |
| --- | --- | --- |
| 自动任务中心 | 未完整完成 | 按交易日自动执行 08:30、09:05、10:30、11:35、14:30、19:00、19:30、20:00 等任务 |
| 早盘策略自动化 | 未完成 | 自动拉取隔夜美股、外围市场、新闻、公告，生成早盘行动卡 |
| 午盘总结自动化 | 未完成 | 自动收集上午盘面、资金、情绪、主线，生成午盘草稿 |
| 晚间复盘自动化 | 未完成 | 19:00 后补龙虎榜、公告、新闻、资金流，再生成正式复盘 |
| 实时行情驾驶舱 | 未完成 | Web 化替代 BAT，接入实时行情、指数、宽度、热力图、资金流 |
| 做 T 驾驶舱 | 未完成 | 区分当日收益、做 T 差值、卖出后价差、历史持仓收益 |
| 资金流动监控 | 未完成 | 板块轮动、主动资金、承接强弱、异动方向监控 |
| 热力图 | 子计划推进中 | 见 `3.0/docs/market-heatmap-plan.md`；以市场云图、行业热力图、市场宽度图和快照回放为第一阶段目标 |
| 桌面提醒中心 | 未完成 | Windows 右下角提醒：风险、机会、做 T、任务异常、数据失败、黑天鹅 |
| 数据录入中心 | 未完整完成 | Web 表单维护交易、持仓、风控线、做 T 边界，支持交割单/CSV/Excel/剪贴板导入 |
| 数据源适配层 | 第一版已完成 | 已建立 `DataSourceRouter`、标准 `DataResult`、provider/cache/quality 分层和 `/api/data-sources/{data_id}`；已支持 11 项审计、过期快照回退、热力图/市场宽度本地快照兜底；后续继续校准字段和扩展来源 |
| 数据缓存与回放 | 未完成 | DuckDB/Parquet 保存行情、资金流、热力图、可回放快照 |
| MySQL 落地验证 | 未完成 | 完成 MySQL 配置、迁移、连接测试、业务读写验证 |
| Alembic 迁移 | 未完整完成 | 为核心表建立稳定迁移版本 |
| 部署恢复中心 | 未完整完成 | 一键部署、健康检查、备份、恢复、迁移检查页面化 |
| Skill 蓝图性能优化 | 未完成 | ELKJS 动态加载，减少前端包体过大问题 |
| Skill 模板强校验 | 部分完成 | 继续减少缺少模板字段，建立创建 Skill 必填模板 |
| 蓝图依赖语义校验 | 部分完成 | 继续校验断链、重复引用、无效路径、孤儿 Skill、共享资源 |
| 行动卡引擎 | 未完成 | 从“分析说明”升级为“现在能不能做、该不该做、怎么做” |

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

1. 完成实时行情和数据源适配层。
2. Web 化日内 T 和实时驾驶舱。
3. 重构收益口径。
4. 接入自动任务中心。
5. 做桌面提醒中心。
6. 做 Skill 蓝图性能优化和模板强校验。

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

## 9. 已知风险

- 3.0 仍保留大量从 2.0 复制来的历史页面和历史输出；既然当前策略是运行数据随 Git 提交，就需要接受仓库体积持续增长，并在后续视情况再做归档策略。
- 旧脚本已做路径适配，但并非所有业务脚本都完成真实数据端到端回归。
- 当前 MySQL 只是配置层可选，尚未完成真实迁移和业务验证。
- 前端 ELKJS 包体较大，需要后续动态加载。
- 自动任务中心还未真正接入交易日调度和晚间 19:00 后复盘流程。

## 10. 下一阶段建议

第一阶段：数据源适配层。

第二阶段：实时驾驶舱和做 T 驾驶舱。

第三阶段：自动任务中心。

第四阶段：桌面提醒和行动卡。

第五阶段：部署恢复中心和 Skill 蓝图性能优化。
