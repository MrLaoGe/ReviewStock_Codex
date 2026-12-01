---
name: single-stock-analysis
description: 用于指定 A 股个股的中短线、波段和趋势研究，输出多因子决策驾驶舱与固定离线 HTML；不用于无约束批量荐股。
---

# 个股分析 V2.1

这是小蟹 3.0 的正式个股分析入口。面向有约两年经验、偏中短线/波段/趋势的用户。每次点名股票时，自动取数、按最近完整交易日截断、生成结构化 JSON 和固定格式 HTML。

## 核心原则

- 报告采用“数据校验 + 分周期阶段 + 情景 + 动作”，不采用强制综合评分。
- 必须先校验报表金额与供应商比率；出现矛盾时暂停整体结论，并列出矛盾。
- 技术阶段必须分为短线、中线、长线；短线、中线、长期判断不得由一个总标签替代。
- 正式分析的主线是市场环境、行业位置、相对强弱、价格行为、量价资金、公司经营、财务质量、估值事件和风险。
- MA、MACD、RSI、KDJ 仅是可选辅助证据，不是默认触发器，也不能成为报告主标题或主结论。
- 事实、模型推断和待核实线索必须分开；每个重要判断都要有来源或数据缺口。
- 缺失数据保持 `null`，显示“数据不足/待核实”，禁止用零、前值、均值或未来数据补齐。

## 固定流程

1. 规范化代码并识别交易所、名称、上市状态和报告时点。
2. 读取本地有效缓存；缺口通过 `market-data-source-router` 的字段级路由补取。
3. 获取个股日线、主要指数、行业/板块、资金、财务、公告和新闻上下文。
4. 按公告日期和交易日期过滤，重算营收增速、毛利率、净利率、ROE、经营现金流/营收，并执行数据质量校验。
5. 输出当前阶段、强势/基准/弱势情景，以及持有者/非持有者条件化动作。
6. 保存 `YYYY-MM-DD_<ts_code>.json` 并渲染为同名单文件 HTML。

## 正式入口

```text
python data/skills/current/single-stock-analysis/scripts/analyze_stock.py --code 000852.SZ --as-of latest --output-dir data/workspace/outputs/stock_analysis
```

也可以只渲染已有 JSON：

```text
python data/skills/current/single-stock-analysis/scripts/render_stock_analysis.py --input <analysis.json> --output <report.html>
```

## 报告章节

HTML 固定包含：数据校验、一页结论、短线/中线/长线阶段、市场环境、行业与相对强弱、公司业务与油价专题、财务质量与重算结果、估值与预期、价格行为与量价、资金与流动性、可审计图表、支撑压力与验证条件、三种情景、持有者动作、非持有者动作、风险清单与数据缺口、数据来源和免责声明。图表为内嵌 SVG，不依赖 CDN；每张图必须显示区间、坐标轴单位、图例、来源和复权/标准化说明。

## 参考资料

- [V2 数据契约](references/analysis-v2-contract.md)
- [V2 因子框架](references/factor-framework.md)
- [业务与风险检查](references/risk-business-contract.md)
- [策略模型](references/strategy-models.md)
- 使用旧技术指标时，只读作辅助证据，不得恢复为主流程。

## 输出边界

报告不构成投资建议或收益承诺，不输出无条件买卖命令。没有校准样本时不输出情景概率。最终以“AI分析，仅供判断”结尾。

## 审查后的强制校验

- 行业资金流、行业价格代理和精确行业基准必须分栏；最近板块代理可以帮助观察当日结构，但不得被命名或计算为精确行业超额收益。
- 总体覆盖率必须写出分母和聚合方法；关键模块缺失时，即使平均覆盖率较高，也必须保持观察状态。
- 产品收入占比必须写明是主营业务分产品合计还是合并营业收入，不能混用两个分母。
- 供应商财务指标必须保留原始值、单位解释、报表金额重算值和差异状态；正负号矛盾时暂停结论，不用格式化掩盖冲突。
- 供应商净利率若无法由接口文档或同口径字段确认单位，必须标记“单位未知/不可用”，仅保留原始值；不得换算为百分比，也不得参与估值、评分或固定投资门槛。
- 个股和行业资金流必须记录数据时点、源更新时间、缓存状态和证据等级；默认前50排行不足以证明目标股票没有资金流。
- 固定投资规则必须单独列出周期、频率、单次投入上限、估值观察带、暂停加投条件、最大回撤和退出复核条件；当前数据门槛未通过时不得输出加投结论。
- 固定投资计划必须给出计划总额变量、单次金额公式、初始仓位、执行窗口、持有者/非持有者分支，以及达到12%和15%回撤后的具体动作；没有历史校准时不得臆设PB数值估值带。
- 精确行业相对强弱基准缺失时，代理行业只能作辅助观察；“精确行业基准已补齐且覆盖率达到70%以上”是启动或加投前置条件，否则计划金额和仓位均为0%。
- 图表必须同时说明数据区间、日期轴、纵轴单位、图例/序列映射、样本数、缺失数、截至日过滤规则、来源和复权/标准化方式；缺少精确行业基准时，行业曲线必须标注为代理或显示数据不足。

## 中文功能摘要

用于指定 A 股个股的中短线、波段和趋势研究，输出多因子决策驾驶舱、条件化动作和固定格式离线 HTML 报告；不用于无约束批量荐股。

## 依赖

- `market-data-source-router`：字段级数据路由、缓存和来源审计。
- `news-intelligence`：公告与事件线索的结构化归集。
- `skill-asset-registry`：统一登记脚本和文档资产。

## 输入

- 股票名称或代码。
- 正式行情缓存、指数与行业上下文、公司财务、公告和新闻线索。

## 输出

- `StockAnalysisReportV2` JSON。
- 固定格式单文件 HTML、数据来源和数据缺口。

## 适用场景

- 用户点名一只 A 股，需要中短线、波段和趋势的证据化分析。
- 需要按指定历史时点复盘，或重新生成固定格式 JSON/HTML 报告。
- 不适用于无约束批量荐股、未经回测的收益概率承诺或直接交易执行。

## 资产治理字段

- id: single-stock-analysis
- name: single-stock-analysis
- title: 个股分析 V2
- summary: 用于指定 A 股个股的中短线、波段和趋势研究，输出多因子决策驾驶舱、条件化动作和固定格式离线 HTML 报告；不用于无约束批量荐股。
- purpose: 将个股研究从单一技术指标主导升级为市场、行业、相对强弱、价格行为、量价资金、财务质量、估值事件和风险边界的结构化分析。
- category: 数据与行情
- inputs: 股票名称或代码、正式行情缓存、指数与行业上下文、公司财务、公告和新闻线索。
- outputs: StockAnalysisReportV2.1 JSON、固定格式单文件 HTML、数据来源和数据缺口。
- dependencies: 见 `## 依赖`
- scripts: single-stock-analysis/scripts/analyze_stock.py; single-stock-analysis/scripts/render_stock_analysis.py
- documents: single-stock-analysis/references/analysis-v2-contract.md; single-stock-analysis/references/factor-framework.md; single-stock-analysis/references/risk-business-contract.md; single-stock-analysis/references/strategy-models.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 数据与行情, 多因子, 个股分析
- maintainerNotes: 正式入口为 analyze_stock.py；旧技术指标脚本仅保留兼容用途。
