---
name: premarket-trading-plan
description: 生成、维护、回放或结算小蟹 3.0 A股盘前策略报告与08:50盘前预测。用于调整盘前报告结构、隔夜消息、板块轮动、今日预测、证据快照、HTML 渲染、11:30结算、任务调度和相关测试时保持统一规则。
---

# 盘前策略报告

## 工作流

1. 先读取 `references/report-structure.md` 与 `references/forecast-workflow.md`。
2. 生成 `PRE_OPEN_0850` 时冻结截至08:50的结构化证据；隔夜消息窗口仍截止08:30。
3. 只经3.0数据适配层、新闻雷达和市场事件日历取数；不得直接把网页检索结果写入正式预测。
4. 先写证据JSON，再写预测JSON、Markdown和HTML；不得手改HTML形成第二套规则。
5. 盘中或盘后补跑只能重放既有08:50证据。缺失快照时输出“无法回放”，不得使用后续行情倒推。
6. 涉及规则、字段或页面顺序时同步更新Skill、后端、样品和测试。
7. 涉及HTML时必须沿用现有 `premarket.html` 模板；“今日预测”紧跟“板块轮动”，并按 `forecast-output-contract.md` 的三标签结构渲染。

## 固定边界

- 报告阶段为 `premarket`，正式快照为 `0850`；旧 `premarket.json` 仅用于兼容读取。
- `AUCTION_0926` 只保留模式和命名，不生成竞价预测，直到具备全市场竞价历史与订单数据。
- 盘前页面只表达开盘与开盘初段判断；11:30仅用于后台结算，午盘新判断属于盘中报告。
- 概率、区间和情景概率在通过校准门槛前必须为 `null` 并显示“样本不足”。
- 申万一级行业必须有真实 `SW1` 标识；不得用自定义行业或概念板块冒充。
- 市场流言只能作为低可信情绪因子，不能成为主结论。
- 不输出无条件买卖命令、真实仓位、收益承诺、统一数据来源声明或投资建议声明。

## 参考资料

- `references/report-structure.md`：页面模块顺序和可见字段。
- `references/sector-rotation.md`：板块强5、弱5和轮动节点。
- `references/forecast-workflow.md`：08:50冻结、回放、文件和任务流程。
- `references/forecast-factor-model.md`：权重、阈值、覆盖率和校准门槛。
- `references/forecast-output-contract.md`：今日预测字段、来源链接和渲染约束。
- `references/forecast-evaluation.md`：11:30结算和长期评估。

## 输入

- 目标交易日、上一交易日和截至08:50的可验证证据。
- 市场监控、新闻雷达、市场事件日历、严格申万一级数据和重点方向数据。

## 输出

- `premarket-0850-evidence.json`、`today-forecast-0850.json`、`premarket-0850.json/.md/.html`。
- `today-forecast-0850-settlement.json`，仅记录11:30结算，不改变未定义的盘后页面。

## 脚本

- `scripts/generate_premarket_forecast.py`：生成08:50报告；传入 `--settle` 生成11:30结算。

## 依赖

- `../strategy-report-workflow/SKILL.md`
- `../market-event-calendar/SKILL.md`

## 中文功能摘要

以不可变08:50证据、规则化方向倾向和11:30结算，统一生成可回放的盘前预测。

## 适用场景

- 生成、调试、回放或结算盘前策略报告。
- 修改盘前预测因子、证据边界、HTML页面或任务调度。
- 排查时间穿越、伪概率、行业口径混用和文件覆盖。

## 资产治理字段

- id: premarket-trading-plan
- name: premarket-trading-plan
- title: 盘前策略报告
- summary: 以不可变08:50证据、规则化方向倾向和11:30结算，统一生成可回放的盘前预测。
- purpose: 生成、维护、回放或结算小蟹 3.0 A股盘前策略报告与08:50盘前预测。用于调整盘前报告结构、隔夜消息、板块轮动、今日预测、证据快照、HTML 渲染、11:30结算、任务调度和相关测试时保持统一规则。
- category: 盘前策略
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: premarket-trading-plan/scripts/generate_premarket_forecast.py
- documents: premarket-trading-plan/references/forecast-evaluation.md; premarket-trading-plan/references/forecast-factor-model.md; premarket-trading-plan/references/forecast-output-contract.md; premarket-trading-plan/references/forecast-workflow.md; premarket-trading-plan/references/news-scope.md; premarket-trading-plan/references/output-contract.md; premarket-trading-plan/references/report-structure.md; premarket-trading-plan/references/sector-rotation.md; premarket-trading-plan/references/trading-mode-coach.md; premarket-trading-plan/references/us-market-mapping.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 盘前策略, needs-review
- maintainerNotes: needs-review

