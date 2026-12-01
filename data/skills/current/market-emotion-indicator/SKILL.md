---
name: market-emotion-indicator
description: 用于维护、解释、扩展或排查小蟹 3.0 市场情绪、风险指数、机遇指数、60/120/250日周期位置、大盘七阶段、题材结构状态和建议仓位系统。适用于 ARBR、上证周期、行业内部宽度、结构性题材行情、融资仓位、5分钟快照、后端 API、前端展示、验证与维护边界。
---

# 小蟹市场情绪值

## 中文功能摘要

- 维护小蟹 3.0 情绪与仓位系统：版本化规则模型分别输出大盘七阶段与题材结构状态，再合成风险指数、机遇指数及建议仓位。

## 工作流

- 开始开发或排查前，先读取仓库根目录 `README.md` 和 `data/workspace/WORKSPACE.md`。
- 涉及情绪值公式、数据路径、刷新任务、API 或页面布局时，读取 `references/emotion-architecture.md`。
- 涉及风险、机遇、阶段、融资、数据稳定性或建议仓位时，必须读取 `references/risk-opportunity-position-model.md`。
- 3.0 主导航中完整页面展示为 `情绪大盘`；市场监控首页只展示简化情绪卡，数据来自后端情绪 API 或 `/api/realtime/market-monitor`，前端不得自行计算外部行情。
- 保持根目录边界：运行时只读写本仓库的 `data/`、`config/` 和 `runtime/`。
- 改动后按影响面验证：后端编译、前端 build、接口返回、页面显示。
- 用户可见说明默认中文；代码字段、接口路径、文件路径、指数代码和指标缩写按原样保留。

## 规则

- 情绪值只用于观察、复盘、节奏判断和模型验证，不输出无条件买卖建议。
- 风险、机遇、阶段、题材状态与仓位必须由后端 `market-risk-opportunity-v6` 统一计算；前端和 LLM 不得复制公式或手工覆写结果。
- 情绪页面的趋势阶段由后端 `market-emotion-trend-stage-v1` 统一计算，只允许冰点、升温、震荡、分化、降温、高潮和数据不足；前端不得根据绝对情绪值自行推断趋势。
- 趋势阶段以 ARBR 情绪分数为主，但必须叠加当日三大指数价格方向保护：若 ARBR 同步升温而上证、创业板、科创50当日价格同步下跌，显示为`分化`；若 ARBR 同步降温而三者价格同步上涨，也显示为`分化`，并在证据中写明价格方向。
- 以上证指数为70%核心锚点，创业板指和科创50各15%辅助确认；必须同时保留60日当前波段、120日中期位置和250日年度背景。
- 正式阶段只允许：底部筑底、复苏启动、主升浪、高位狂热、见顶分歧、下跌回落、恐慌杀跌；历史不足时只显示非阶段状态“数据不足”。详细边界读取模型参考。
- 题材状态只允许：无主线、题材启动、结构性主升、题材分歧、题材退潮；行业数据不足时显示“数据不足”。不得用全A上涨家数硬性否决题材启动，必须单独计算行业内部宽度、相对强度和成交关注度。
- 题材启动允许单个实时快照即时提示；结构性主升与大盘主升必须跨3个不同交易日确认。同日重复刷新不得增加确认日数。
- 建议仓位采用大众化保守口径：整体约为旧模型的一半；底部筑底、复苏启动、主升浪、高位狂热、见顶分歧、下跌回落、恐慌杀跌的战略仓位约为30%、35%-50%、70%-90%、50%、30%、15%、10%，不自动启用融资。
- 题材启动与结构性主升只能把底部筑底或复苏启动阶段的自有资金战略仓位分别提高到至少35%和45%；不得突破最终风险上限和数据上限。
- 高位狂热阶段阈值从综合阶段位置85%调整为80%，用于更早触发保守风险识别。
- 风险指数、机遇指数和最终建议仓位需要与上一交易日最后有效快照比较；整数展示值变化时使用 `A → B`，其中建议仓位取最终封顶后的 `recommended_position`，不得拿战略仓位替代。
- 核心分数只使用可复算行情、覆盖率和本地快照。新闻、流言、板块资金流只作旁证，不得直接抬高仓位。
- 缺失因子必须降权并降低覆盖率；覆盖率低于 80%禁止新增融资，不得用默认中性值伪造完整性。
- 不输出 token、密钥、完整敏感路径中的秘密内容。
- 情绪快照、运行缓存、调试输出和 SQLite 保存在本地；不得提交 token、本地配置、`node_modules` 或构建产物。
- 历史导入可以从 2.0 同构快照复制到 3.0，但 3.0 运行时不直接读取 2.0。
- 数据缺失时说明缺失的是历史行情、当日实时 bar、快照、API 还是前端服务缓存。

## 输入

- 情绪快照、指数历史日线、实时指数 quote、全A宽度、热力图行业聚合、刷新任务、API 返回、前端页面截图和展示调整要求。

## 输出

- 情绪值与风险机遇公式解释、数据缺口诊断、周期位置、大盘阶段、题材状态、仓位结果、页面改动、刷新脚本维护方案和验收说明。

## 脚本

- `data/skills/current/review-site-builder/scripts/refresh_market_emotion.py`
- `data/skills/current/market-emotion-indicator/scripts/refresh_market_risk_opportunity.py`
- `ops/scripts/start-xiaoxie.ps1`
- `ops/scripts/healthcheck.ps1`

## 参考资料

- `references/emotion-architecture.md`
- `references/risk-opportunity-position-model.md`

## 依赖

- 后端：`apps/backend/xiaoxie3/market_emotion.py`、`market_risk_opportunity.py`、`contracts.py`、`app.py`、`task_center.py`
- 前端：`apps/frontend/src/App.tsx`、`api.ts`、`styles.css`
- 数据：`data/workspace/data/runtime/emotion_snapshots/`、`runtime/market_risk_opportunity/`

## 适用场景

- 适用于情绪值日历、风险/机遇量化、60/120/250日位置、大盘阶段、结构性题材识别、融资仓位、数据稳定性、自动刷新和页面展示问题。

## 资产治理字段

- id: market-emotion-indicator
- name: market-emotion-indicator
- title: 小蟹市场情绪值
- summary: 维护小蟹 3.0 情绪与仓位系统：版本化规则模型分别输出大盘七阶段与题材结构状态，再合成风险指数、机遇指数及建议仓位。
- purpose: 用于维护、解释、扩展或排查小蟹 3.0 市场情绪、风险指数、机遇指数、60/120/250日周期位置、大盘七阶段、题材结构状态和建议仓位系统。适用于 ARBR、上证周期、行业内部宽度、结构性题材行情、融资仓位、5分钟快照、后端 API、前端展示、验证与维护边界。
- category: 未分类
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: market-emotion-indicator/scripts/audit_market_risk_opportunity.py; market-emotion-indicator/scripts/refresh_market_profit_loss.py; market-emotion-indicator/scripts/refresh_market_risk_opportunity.py
- documents: market-emotion-indicator/references/composite-arbr-model.md; market-emotion-indicator/references/emotion-architecture.md; market-emotion-indicator/references/risk-opportunity-position-model.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 未分类, needs-review
- maintainerNotes: needs-review

