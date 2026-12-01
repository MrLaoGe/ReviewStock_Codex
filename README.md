# 小蟹 3.0

整套程序与核心数据免安装换机，请参阅 [迁移说明](ops/PORTABLE-MIGRATION.md)。个人迁移包通过私有渠道单独传输，解压后运行 `start-portable.bat`；不上传GitHub。

## 1. 这个项目是什么

小蟹 3.0 是一个面向 A 股研究、市场观察和交易复盘的信息工作台。它把分散的行情、新闻、公告、资金、情绪、股票池和策略报告整理到同一套本地系统中，帮助用户建立可追踪、可验证的决策过程。

当前主要业务包括：

- 市场监控：指数、市场宽度、成交额、热点和风险状态。
- 韭菜及格线：今日韭菜及格线与本月韭菜及格线；月度值按自然月内有效交易日的今日值简单累加。
- 个股监控：用户维护压力位、支撑位和可选备注，轮询行情并记录压力/支撑转换与对子数提醒。
- 资金流动：行业与概念板块的日内主力资金轨迹和历史快照。
- 新闻时报：新闻与公告同步、规则评分、股票和板块映射、单条 AI 解读。
- 近期大事件：维护未来重要事件日历，严格区分已确认消息与未确认市场流言。
- 情绪大盘：市场情绪时间轴、阶段和极端状态观察。
- 热力大图：按行业组织全 A 股票，展示涨跌、市值和市场结构。
- 策略报告：盘前决策、盘中验证、盘后复盘三段式报告。
- 自动任务：按用户配置的时间和间隔运行数据刷新及报告任务，并支持手动启停。
- Skill 蓝图与数据审计：维护业务能力、数据来源、依赖关系和可用状态。
- 股票池与个股分析：围绕本地股票池进行观察、复盘和模型验证。

项目只维护 3.0，仓库根目录就是应用根目录。前端位于 `apps/frontend/`，后端位于 `apps/backend/`，正式 Skill 位于 `data/skills/current/`，业务工作区位于 `data/workspace/`。

本项目用于信息辅助、研究复盘和纪律训练，不执行自动交易，不提供无条件买卖指令或收益承诺。数据不足时必须标明缓存、回退、过期或不可用，不能由 LLM 补造事实。

## 2. 新对话开发与日常维护

### 最新交接提示词

在新的 Codex 对话中发送下面这段提示词，并在最后一行补充本次具体需求：

```text
请接入并持续维护本地项目 E:\ReviewStock_Codex。

这是“小蟹 3.0”的唯一正式仓库，根目录就是应用根目录。当前任务只处理 3.0；E:\XiaoXieStock 是独立的 4.0 重建仓库，除非我明确提出，否则不要读取、修改、迁移或混用其中的代码和方案。不得恢复或引入 1.0、2.0、legacy_archive。

开始前依次读取：
1. README.md
2. data/workspace/WORKSPACE.md
3. data/skills/current/skill-asset-registry/SKILL.md

然后执行：
python data\skills\current\_shared\scripts\task.py --list
python data\skills\current\_shared\scripts\verify.py --repository
git status --short
git branch --show-current
git log -5 --oneline

技术与运行结构：
- 前端：React、TypeScript、Vite，目录 apps/frontend，开发地址 http://127.0.0.1:5173。
- 后端：FastAPI、Python、SQLite，目录 apps/backend/xiaoxie3，服务地址 http://127.0.0.1:8130。
- 行情、缓存、历史快照、报告和本地运行数据位于 runtime/、data/runtime/、data/workspace/；接口失败时不得用空结果覆盖已有有效数据。
- 前端 /api 代理指向 8130。先检查现有服务与端口，不要无故停止正在运行的服务。

当前 3.0 重点功能：
- 市场监控：指数、市场宽度、成交额、热点板块、情绪与风险状态。
- 今日韭菜及格线与本月韭菜及格线：本月按当前自然月有效交易日的日值算术累加，页面每 5 秒在今日/月度之间切换；正值红色、负值绿色。
- 个股监控：最多 30 只，压力位/支撑位至少一个，可选标签备注；用户确认提醒后，突破压力位转为支撑位、跌破支撑位转为压力位。对子数是价格字符串规则，不是传统双顶形态：小数两位重复，或整数末两位等于小数两位；高价红色、低价和开盘价绿色。
- 资金流动、新闻时报、近期大事件、情绪大盘、热力大图、策略报告、自动任务、Skill 蓝图、数据审计、股票池与个股分析。

`task.py --list` 和 `data/skills/current/_shared/references/task_manifest.json` 是任务入口的单一事实源。根据本次任务，从 data/skills/current/ 读取对应业务 Skill。不要一次性扫描全部历史资料，也不要直接使用 .github/ 下的参考项目作为运行依赖。

常用业务 Skill 路由：
- 行情数据源、字段口径、补缺规则：data/skills/current/market-data-source-router/SKILL.md
- 08:50 盘前预测、隔夜消息、板块轮动：data/skills/current/premarket-trading-plan/SKILL.md
- 盘中策略报告：data/skills/current/intraday-strategy-report/SKILL.md
- 盘后复盘报告：data/skills/current/postmarket-strategy-report/SKILL.md
- 近期大事件、已确认消息、市场流言：data/skills/current/market-event-calendar/SKILL.md
- 风险指数、机遇指数、建议仓位：data/skills/current/market-emotion-indicator/SKILL.md
- 拥挤度：data/skills/current/market-crowding-monitor/SKILL.md
- 今日及格收益线/平均收益参考：data/skills/current/market-pass-line/SKILL.md
- 股票池、板块选股、个股筛选：data/skills/current/stock-pool-management/SKILL.md

策略报告当前规则：盘前正式预测为 PRE_OPEN_0850，08:45 完成信息采集，08:50 冻结证据并生成报告；隔夜消息严格截止 08:30；手动补跑只能重放已有证据快照，不得使用盘中或盘后数据倒推盘前判断。

当前工作区可能包含尚未提交的用户修改。不得 reset、checkout、覆盖或删除与本次任务无关的改动。不得输出或提交 token、数据库、日志、缓存、node_modules 和构建产物。

首次接入时先不要修改代码。请先输出：
1. 项目用途和当前业务模块。
2. 前后端、数据库、数据源、Skill、股票池和运维入口。
3. 当前 Git 状态及不可覆盖的修改。
4. 当前服务、端口、可用接口及数据新鲜度。
5. 与本次任务有关的实现、数据源、数据契约和测试。
6. 建议的执行步骤。

完成同步后，等待我给出具体需求；一旦我要求实现，就直接完成代码修改、定向测试、构建验证和必要的服务重启。每次修改前说明将改动什么；完成后简要说明文件、验证结果和仍存在的风险。

开发约束：
- 优先遵循现有架构、数据源优先级、缓存与回退策略；数据过期、缺失或接口不可用时必须如实展示状态，不能编造或清空用户配置。
- A 股颜色规则固定为红涨绿跌；涉及价格、涨跌幅、阈值或提醒时需同时核对显示口径和后端计算口径。
- 用户配置、SQLite 记录、提醒确认状态和历史快照均属于业务数据。除非我明确要求，不删除、不重建、不批量覆盖。
- 修改前端后运行 npm.cmd run build；修改后端后至少运行相关 unittest，必要时运行 python -m compileall -q apps\backend\xiaoxie3。
- 不提交、不推送 Git，除非我明确要求。

本次具体需求：
[在这里填写]
```

### Agent 读取顺序

1. `README.md`：理解项目用途、边界和接入流程。
2. `data/workspace/WORKSPACE.md`：定位正式输入、输出和业务资产。
3. `data/skills/current/skill-asset-registry/SKILL.md`：理解 Skill 总入口和资产治理规则。
4. `data/skills/current/_shared/references/task_manifest.json`：确认正式任务、脚本、输出和校验入口。
5. `data/skills/current/<skill-name>/SKILL.md`：读取本次任务对应的业务契约。
6. 相关代码、接口和测试：只读取完成任务所需的最小范围。

### 常用业务 Skill 路由

| 任务类型 | 优先读取 |
| --- | --- |
| 行情数据源、字段口径、补缺规则 | `data/skills/current/market-data-source-router/SKILL.md` |
| 08:50 盘前预测、隔夜消息、板块轮动 | `data/skills/current/premarket-trading-plan/SKILL.md` |
| 盘中策略报告 | `data/skills/current/intraday-strategy-report/SKILL.md` |
| 盘后复盘报告 | `data/skills/current/postmarket-strategy-report/SKILL.md` |
| 近期大事件、已确认消息、市场流言 | `data/skills/current/market-event-calendar/SKILL.md` |
| 风险指数、机遇指数、建议仓位 | `data/skills/current/market-emotion-indicator/SKILL.md` |
| 拥挤度 | `data/skills/current/market-crowding-monitor/SKILL.md` |
| 今日及格收益线/平均收益参考 | `data/skills/current/market-pass-line/SKILL.md` |
| 股票池、板块选股、个股筛选 | `data/skills/current/stock-pool-management/SKILL.md` |

盘前策略相关任务必须遵守 `PRE_OPEN_0850` 证据冻结规则：08:45 完成采集，08:50 生成 `premarket-0850-evidence.json`、`today-forecast-0850.json` 和 `premarket-0850.json/.md/.html`；不存在 08:50 证据快照时只能生成调试样品或标记无法回放。

### 初始化与启动

首次运行或依赖不完整时执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\bootstrap.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\healthcheck.ps1
```

正常启动可双击 `start-xiaoxie.bat`，也可以在 PowerShell 中运行：

```powershell
.\start-xiaoxie.bat
```

启动后访问：

- 前端：`http://127.0.0.1:5173`
- 后端：`http://127.0.0.1:8130`

自动任务调度器使用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\start-task-scheduler.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\stop-task-scheduler.ps1
```

### 修改后的最低验证

```powershell
python -m compileall -q apps\backend\xiaoxie3
python -m unittest discover -s apps\backend\tests -p "test_*.py"
python data\skills\current\_shared\scripts\verify.py
Push-Location .\apps\frontend
npm.cmd run build
Pop-Location
```

`verify.py --repository` 只校验 Git 跟踪的仓库资产，适用于全新克隆；不带参数时还会校验本地 token 和运行快照。

只运行与任务相关的额外测试。没有明确要求时，不提交、不推送 Git。

### 安全边界

- `config/token.json`、`config/config.local.json` 和 `.env` 只保存在本地；仓库根目录不得放置 `token.json`。
- 不提交 SQLite、运行日志、行情缓存、调试输出、`node_modules` 或前端构建产物。
- `.github/` 下的外部项目只用于研究参考。
- 数据源优先级、评分规则和输出约束以对应 Skill 为准。
- 投资分析仅用于研究与复盘，不构成投资建议。
