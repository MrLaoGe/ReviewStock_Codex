from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2] / "data" / "skills" / "current"


DOCS: dict[str, str] = {
    "_shared/references/base-tags.md": """# 基础标签与通用边界

## 用户画像

- 用户是非职业投资者，需要清晰、实用、保护性的表达。
- 所有投资相关输出只用于复盘、模型验证和纪律训练，不构成投资建议、收益承诺或确定性判断。

## 启动规则

- 开始复盘、选股、个股分析、网站生成、Git 推送或仓库同步前，先读取仓库的版本边界说明。
- 每个模型都视为假设，不视为保证。
- 区分案例学习、模型验证和真实交易决策。
- 判断用户模型是否匹配市场阶段、股票类型、流动性、风险画像和时间周期。

## 输出规则

- 面向用户的解释、报告、摘要和回复默认中文。
- 英文状态值、阶段标签、动作标签和风险标签必须翻译为中文；专有名词、API 名、路径、字段名和指标缩写可以保留。
- 少用专业黑话；必要时用白话解释。
- 优先给出风险边界、触发条件、失效条件和复盘口径，而不是自信预测。

## 安全规则

- 不承诺收益，不暗示确定性。
- `token.json` 只保存在本地，不提交、不复制到生成文件、不在日志或回复中打印真实 token。
- 主仓库跟踪 3.0 Skill 内容；不得提交嵌套 `.git`、运行缓存、调试输出、数据库文件、node_modules、构建产物或密钥。
""",
    "_shared/references/skill-optimization-playbook.md": """# Skill 优化手册

## 目标

创建或重构 ReviewStock Skill 时，以减少上下文消耗、缩短决策时间、提高复用性为目标。

## 标准结构

```text
skill-name/
  SKILL.md
  agents/openai.yaml
  scripts/
  references/
  assets/
```

只保留真正有用的目录；不要为 Skill 增加 README、安装指南、更新日志或速查表。

## SKILL.md 规则

- frontmatter 只包含 `name` 和 `description`。
- `name` 必须保持小写英文、数字和连字符，供 Codex 识别。
- `description` 说明 Skill 做什么、何时使用；后续小蟹 3.0 Skill 的说明默认中文。
- 正文保持短、程序化、可执行。
- 详细规则、例子、契约和策略逻辑放入 `references/`。
- 可重复或易错操作放入 `scripts/`。
- 模板、图片、字体或输出材料放入 `assets/`。

## 决策链

稳定工作流优先走：

```text
用户意图 -> skill 触发 -> task_manifest 任务 -> 确定性脚本 -> 标准校验 -> 输出产物
```

重复超过两次的任务应进入 `_shared/references/task_manifest.json`。

## Manifest 规则

标准任务应定义 `skill`、`script`、`outputs`、`description`。
标准校验应定义 `files_exist`、`contains`、`not_contains`、`not_exists`。

## 校验规则

- 优先使用 `verify.py` 的 PASS/FAIL 结果。
- 新增标准产物时同步补校验。
- 校验结构、必要章节、版本隔离和任务分离，不对普通文风过度校验。

## 新 Skill 清单

1. 定义 3-5 个触发例子。
2. 写精简 `SKILL.md`。
3. 详细规则拆到一层 `references/`。
4. 重复操作写入 `scripts/`。
5. 可重复任务写入 `task_manifest.json`。
6. 标准产物加入校验。
7. 跑任务或脚本。
8. 跑对应 `verify.py` 校验。
9. 需要性能对比时，把结果写入 `workspace/outputs/benchmarks/`。
10. 根据真实使用继续收敛，删除重复规则。
""",
    "daily-review-report/references/data-contract.md": """# 复盘数据契约

- 不暴露 token。
- 请求次数、失败原因和数据来源写入 `manifest.json`。
- 只改文案时不要重新抓取行情。
""",
    "daily-review-report/references/decision-model-learning.md": """# 决策模型学习

每日复盘不能只追加盘中案例，必须提炼可复用的决策逻辑，并在必要时更新模型库。

## 流程

1. 读取盘中案例、龙虎榜、公告和量价证据。
2. 判断案例是新模型、旧模型验证还是失败样本。
3. 把案例压缩为背景、触发、验证、失效和动作。
4. 将提炼后的逻辑用于持仓、重点关注、持续关注评分和次日优先级。
5. 复盘沉淀只写规则，不粘贴长篇故事，除非用于教学。

## 使用前自问

- 案例是否依赖真实市场阶段，还是单只股票的随机波动？
- 是否依赖板块强度、指数环境、流动性或市场情绪？
- 明天什么信号能验证模型？
- 什么信号会快速证伪模型？
- 对持有者和非持有者的动作是否不同？

## 输出要求

- 每次高影响失败或重复失败，都必须沉淀一条可复用修正规则。
- 不在事后编造盘前预测；只验证已有命题和真实盘中数据。
""",
    "daily-review-report/references/market-emotion.md": """# 市场情绪契约

- 涨停、跌停、强势股池、龙虎榜、公告和市场宽度只作为决策证据。
- 公共宽度数据源失败或缺失时，必须标注缺口口径。
- 情绪分数进入网站日历前，必须有来源和日期。
""",
    "daily-review-report/references/review-contract.md": """# 每日复盘契约

## 必要模块

- 市场趋势
- 涨停复盘
- 龙虎榜
- 相关公告/新闻
- 盘中决策复核
- 盘前策略评估
- 分时量能复核
- 当前持有
- 重点关注
- 持续关注

## 正文规则

- 不输出 `premarket_plans验证`。
- 同日盘前存在 `## 盘前预测命题` 时，正文必须输出紧凑的 `## 盘前策略评估`，完整明细仍保存到 `workspace/outputs/debug_outputs/YYYY-MM-DD_premarket_prediction_backtest.md`。
- 不单独输出 `## 上证指数走势` 或 `## 主线板块`。
- `## 市场趋势` 使用紧凑项目符号。
- 首页 `每日复盘` 卡片只概括当日整体市场，来源于 `## 市场趋势`。
- 首页摘要不得使用数据源说明、API 口径、龙虎榜/公告口径或空泛纪律口号。

## 股票池模块

- 当前持有分析最深。
- 重点关注和持续关注使用紧凑表格，并保留次日优先级。
- 重点关注和持续关注表格不得包含 `支撑证据` 列。
- 避免“老鼠仓”等法律结论，用“疑似提前博弈资金”等可检验表达。
""",
    "single-stock-analysis/references/risk-business-contract.md": """# 风险与业务契约

- 检查业务真实性、项目、合同、订单、客户导入和历史风险。
- 存在重大未解决风险的股票，不能只因图形好看而升级。
- 高风险结论必须给出证据来源和失效条件。
""",
    "intraday-note-archive/references/case-schema.md": """# 盘中案例结构

字段包括：股票名称、代码、标签、形态类型、盘中判断、决策词、Excel 关联、晚间验证点。

每个案例还应生成紧凑模型笔记：

- `model_candidate`：已有模型名或新假设。
- `validation_signal`：下一步验证信号。
- `failure_signal`：取消模型的信号。
- `holder_action`：持有者动作。
- `non_holder_action`：非持有者动作。

不要只保存故事，要保存之后能复用的决策逻辑。
""",
    "intraday-note-archive/references/input-contract.md": """# 笔记输入契约

- 盘前计划写入 `premarket_plans/YYYY-MM-DD_premarket_plan.md`。
- 盘中笔记写入 `intraday_notes/YYYY-MM-DD_intraday_notes.md`。
- 文件名使用目标交易日。
- 用户原意必须保留，但模板化免责声明可以过滤。
""",
    "main-uptrend-decision/references/mainline-contract.md": """# 主线契约

- 寻找真正主线，而不是单日热点。
- 主线必须体现连续性、资金集中度、内部梯队和分歧后的修复能力。
- 宽度要求多个市场池股票参与，不能只有一只孤立股票。
- 容量要求中大市值股票能承接成交量。
- 每日复盘文本只能解释逻辑，市场池资金行为才是主线判断的事实来源。
""",
    "main-uptrend-decision/references/top-risk-contract.md": """# 逃顶与高风险契约

- 及早发现后周期和高风险条件，用于停止追高、降低暴露或重置模型。
- 这不是预测最高点，而是识别风险收益已经明显恶化的阶段。
- 个股到达目标区但量能呈派发状态时，必须提高风险等级。
- 高风险警告优先于新开仓计划；如果风险等级为 `reduce` 或 `exit`，报告不能把新候选写成主动买入计划。
""",
    "main-uptrend-decision/references/trade-plan-contract.md": """# 交易计划契约

把候选股转换为条件化操作计划：入场时机、确认条件、风险线、目标区、仓位模式和失效条件。

字段含义：

- `observation_zone`：观察区域，不是盲买区域。
- `entry_trigger`：入场有效前必须出现的触发。
- `risk_line`：计划失效的价格或结构线。
- `target_zone_1` / `target_zone_2`：目标验证区和延展区。
- `failure_action`：观察、降级、减仓、退出或重置模型。

计划必须使用条件语言，禁止无条件买卖命令。
""",
    "premarket-trading-plan/references/news-scope.md": """# 新闻范围

优先关注：

- 中国政策、监管、流动性、资本市场改革和行业指导。
- 宏观数据：CPI/PPI/PMI、信贷、利率、汇率、财政和货币信号。
- 全球风险：美联储、美债收益率、美元、油、金和地缘事件。
- 市场结构：机构流向、ETF/基金方向、大盘/小盘风格压力。
- 个股公告：只覆盖股票池、持仓、关注股和用户提到的股票，除非新闻足以影响主线。
- 涨停和龙虎榜：只在连接用户股票池或主线时纳入。
- 风险事件：问询、调查、诉讼、质押、减持、担保、业绩差、退市或 ST 风险。
""",
    "premarket-trading-plan/references/output-contract.md": """# 盘前策略输出契约

## 必要结构

- `一句话结论`：首页卡片来源，80-160 个中文字符，覆盖今日市场预期和板块预期；不得写口号、情绪、数据源说明或执行元数据。
- `隔夜核心信息`：事实与推断分开。
- `个股消息面`：默认只覆盖股票池、持仓、关注股和用户点名股票。
- `美股与外围市场`：必要时纳入美股指数、板块、中概股、美元、收益率和商品。
- `今日主线推演`：使用强开、弱开、盘中反转、修复失败等场景分支。
- `盘前预测命题`：把主线场景改写为 3-7 条可评分命题，包含 ID、触发条件、验证指标、预期动作、失效条件和权重。
- `交易模式提醒`：强化纪律，识别用户当日认知风险。
- `今日观察清单`：保持简短，只放指数位置、板块确认、个股触发和风险失效。

## 格式规则

- 公开正文和标题中的日期使用 `MMDD`，例如 `0529`；`YYYY-MM-DD` 只用于文件名、机器元数据或隐藏属性。
- 不跟踪或打印用户真实仓位比例。
- 公开输出只在末尾保留一次风险免责声明。
- 首页短文优先使用 `行情：...。板块：...。` 这种高信息密度表达。
""",
    "review-site-builder/references/site-contract.md": """# 网站生成契约

- `index.html` 是根入口。
- 站点资源保存在 `workspace/site/backend`、`workspace/site/frontend`、`workspace/site/review_site`、`workspace/site/premarket_site`。
- 首页 hero 标题和浏览器标题必须使用 `小蟹量化决策模型`。
- 每个复盘 Markdown 都必须有详情页，最新日期必须写入后端数据。
- 盘前计划存在时应生成盘前详情页，最新盘前日期也必须写入后端数据。
- 首页日历和复盘卡片不得展示账户日收益或月累计收益。
- 首页必须把 `盘前策略` 和 `每日复盘` 放在同一个可切换归档面板中，`盘前策略` 在左侧且默认激活。
- `盘前策略` 卡片只展示短市场预测和板块预测，优先读取 `## 一句话结论`。
- `每日复盘` 卡片只展示 `## 市场趋势` 中的整体市场摘要。
""",
    "stock-pool-management/references/code-map-contract.md": """# 代码映射契约

- 优先使用已知股票代码。
- 只新增已经确认的股票。
- 参考资料中可保存六位代码加市场后缀，Excel 中保留六位代码。
""",
    "stock-pool-management/references/excel-contract.md": """# Excel 契约

- 只读取仓库根目录 `review_stock_pool.xlsx`。
- 忽略 `~$*.xlsx` 锁文件。
- 保留原有列、公式和工作表结构。
- 不通过不安全的 PowerShell 到 Python 管道写中文文字。
""",
    "zhitu-market-data/references/zhitu-api-map.md": """# 知兔 API 地图

## 调用规则

- 使用共享客户端追加 `token=<token>`，不要把真实 token 写入输出。
- 优先级：`zhituapi-plus` -> `zhituapi` -> 公开兜底源。
- 只有知兔缺少接口、接口失败或确认无数据时，才使用东方财富、迈瑞或其他公开源。
- 衍生输出必须标注兜底来源和置信度。

## 编码规则

- 股票接口使用 `{code}` 时通常为六位代码，例如 `000001`。
- 时间序列接口使用 `{code_with_exchange}` 时带交易所后缀，例如 `000001.SZ`、`600519.SH`。
- 指数接口使用后缀，例如 `000001.SH`、`399006.SZ`。
- 日期参数通常为 `YYYYMMDD`，市场池接口使用 `YYYY-MM-DD`。

## 常用范围

- A 股股票、指数、北交所、实时行情、日线/分时、涨停池、强势股池、炸板池、板块、财务表和技术指标。
- 具体 endpoint 以官方知兔文档和共享客户端能力为准。
""",
    "deployment-recovery/references/deployment-paths.md": """# 部署路径契约

用于在新机器恢复小蟹决策时确认路径和隐私边界。

## 主仓库保存

- `data/skills/current/`
- `data/workspace/` 的正式业务结构
- `data/stock/review_stock_pool.xlsx`
- `apps/`
- `ops/`
- 必要配置样例和入口文件

## 主仓库忽略

- `token.json`
- `config.local.json`
- 运行缓存、数据库、日志、调试输出
- `node_modules`
- 构建产物
- 嵌套 `.git`

## 运行边界

- 3.0 不依赖旧根目录 `daily_data/`、`tools/`、`review_site/`、`debug_outputs/` 或 `strategy_charts/`。
- 恢复至少要保留所有包含 `SKILL.md` 的目录，否则会出现任务清单失败、行情路由不完整或 agent 思考模式缺失。
""",
    "deployment-recovery/references/recovery-checklist.md": """# 恢复检查清单

## 文件恢复

1. 从主仓库恢复 `data/skills/current/`。
2. 不恢复历史归档或旧逻辑快照作为活动规则。
3. 确认每个包含 `SKILL.md` 的目录都已恢复。
4. 确认核心 Skill 存在：`daily-review-report`、`premarket-trading-plan`、`intraday-note-archive`、`single-stock-analysis`、`stock-pool-management`、`review-site-builder`、`zhitu-market-data`、`trading-model-library`、`tail-close-overnight-strategy`、`joinquant-strategy-export`。

## token 规则

1. 真实 token 只放本地。
2. 不把 token 放入 `workspace/data/`。
3. 不在日志、报告、Git 提交或生成文档中打印真实 token。
4. `token.example.json` 只作为结构参考。

## 验证

在复盘、选股、网站生成或 Git 工作前，运行 3.0 健康检查和必要任务校验。
""",
    "trading-model-library/references/model-index.md": """# 模型索引

用本文件选择最小必要模型参考。

## 选择链

1. 先判断市场阶段。
2. 再判断主线强度和资金行为。
3. 然后选择个股形态、持仓风控或盘前预测模型。
4. 最后给出触发、确认、失效和动作。

## 参考文件

- `premarket-prediction-model.md`：盘前预测和复盘评分。
- `mainline-models.md`：主线、风格、板块和涨停扩散模型。
- `individual-stock-models.md`：个股形态模型。
- `position-risk-models.md`：持仓、目标价和风险模型。
- `scoring-and-backtest.md`：评分和失败原因沉淀。
""",
    "trading-model-library/references/position-risk-models.md": """# 持仓与风险模型

## 破箱风控

- 跌破箱体后，攻击模型切换为修复或风控模型。
- 第一任务是生存、减小回撤和等待结构修复。

## 目标价纪律

- 每日输出当前价格、剩余空间、当日回撤、累计回撤、剩余回撤、周期进度和 MA21 偏离。
- 目标区是压力和验证区，不是收益承诺。

## 修复跟踪

- 关注 MA21 修复、量能收缩、主动资金回流和失败信号。
- 未重新站回关键结构前，不把左侧猜测当成执行。
""",
    "daily-review-report/references/holding-target-price.md": """# 当前持仓目标价模型

## 通用规则

- 目标价是压力区、验证区和纪律锚点，不是收益承诺。
- 每日复盘需要记录当前价格、目标空间、预期回撤、周期进度、MA21 距离和失效条件。
- 个股策略名称可以保留公司简称或专有名词。

## 中超控股策略

- 跟踪目标区、成交量、公告催化和主力压制/释放行为。
- 到达目标区后观察是否放量派发；若出现风险信号，优先处理持仓纪律。

## 国机精工策略

- 跟踪军工/高端制造主线、目标区、回撤容忍和修复信号。
- 未确认修复前，不把目标区当成确定兑现空间。
""",
    "single-stock-analysis/references/strategy-models.md": """# 个股策略模型

所有模型都只是带触发、验证、失效和动作的假设。案例叙事不能直接变成交易决策，必须先被市场和个股结构验证。

## 输出拆分

- 持有者建议和非持有者建议必须分开。
- 持有者关注风险线、减仓、观察和持仓纪律。
- 非持有者关注是否等待、观察、小仓试错或回避。

## 案例提炼字段

- `market_stage`：指数状态、市场宽度、涨跌停压力、趋势维持、修复或派发。
- `sector_role`：主线、分支、补涨、后排、退潮。
- `stock_setup`：箱体、破箱、MA21 修复、N 字反包、前高突破、高位保护或锚定风险。
- `validation_signal`：下一步证明模型的信号。
- `failure_signal`：取消模型的信号。
- `holder_action`：已有仓位如何处理。
- `non_holder_action`：新资金等待、观察、试错或回避。

## 常用模型

- 趋势回踩：股价仍在有效趋势或箱体内，回踩 MA7、MA21、前高或箱体支撑；缩量企稳后放量修复才算验证。
- N 字反包：先有强势突破，再缩量回踩，随后主动资金重新上攻；跌回关键结构则失效。
- 深蹲起跳：下杀不破核心结构，随后放量修复；若只是弱反弹，不升级。
- 箱体震荡：只在箱体内做观察，破箱后切换到修复或风控模型。
- 热点趋势：板块主线和个股主动资金同时存在时才有效。
""",
    "joinquant-strategy-export/references/codex-to-joinquant.md": """# Codex 模型到 JoinQuant 转换规则

## 静态信号结构

生成静态信号回放策略时，使用 JSON 保存日期、股票代码、候选理由、风险线、买入触发、卖出触发和风险备注。字段名可以保持英文，便于脚本读取。

## 无交易日期

如果小蟹模型判断不交易，可以保留空列表，也可以省略该日期；不得为了回测曲线强行补候选。

## 代码映射

- 已经带 `.XSHG`、`.XSHE`、`.CCFX` 等后缀的 JoinQuant 代码保持原样。
- A 股六位代码按交易所映射为 JoinQuant 格式。

## 初始化

- 设置 benchmark、真实价格、手续费、印花税和滑点。
- 把模型元数据保存到 `g.model_node`。
- 把日期信号字典保存到 `g.signals_by_date`。

## T 日买入

1. 用 `context.current_dt.strftime('%Y-%m-%d')` 取得日期。
2. 读取当日信号。
3. 没有信号时记录“不交易”并返回。
4. 涨停附近、停牌、价格无效或现金不足时跳过。
5. 按候选数量分配现金并下单。

## T+1 卖出

- 保守模式按开盘或早盘条件卖出。
- 激进模式允许按模型定义的确认条件延后。
- 涨停无法卖出时记录持有，直到首次可卖交易日。
""",
    "joinquant-strategy-export/references/joinquant-api-summary.md": """# JoinQuant API 策略移植摘要

这是实现摘要，不是完整文档镜像。保留官方链接作为来源，避免长篇复制。

## 环境规则

- 策略通常以 `import jqdata` 开头。
- 官方回测环境常见为 Python 2.7，因此生成代码应避免 f-string、类型注解、dataclass 和较新的语法。
- `context`、`Portfolio`、`Position`、`Order`、`SecurityUnitData` 等对象按只读对象处理。
- 未完成订单会在收盘后自动撤销。

## 常用函数

- `initialize(context)`：策略启动时运行一次，用于基准、手续费、滑点、全局变量和定时函数。
- `handle_data(context, data)`：日频每天一次，分钟级每分钟一次。
- `after_trading_end(context)`：收盘后运行。
- `process_initialize(context)`：模拟进程重启时运行，用于不可 pickle 的对象。
- `set_order_cost(OrderCost(...), type='stock')`：设置股票交易成本。
- `set_universe(security_list)`：主要服务历史数据，不把它当成通用股票池引擎。

## 交易限制

- A 股买入按 100 股整数手；清仓卖出可例外。
- 需要处理停牌、涨跌停、现金不足、订单失败和频率限制。
""",
    "main-uptrend-decision/references/market-cycle-contract.md": """# 市场周期契约

在任何主线选股之前，先判断当前 A 股市场阶段；市场门槛决定后续系统的进攻程度。

## 数据来源

- 主要数据：目标日期和近几日知兔市场池，含 `qsgc` 强势股池、`ztgc` 涨停股池、`zbgc` 炸板股池。
- 主线连续性：相同题材是否连续出现在近期市场池中。
- 流动性代理：可用时使用市场池成交额和换手。
- 复盘文字只是辅助证据，不能单独创造股票候选。
- 目标日期市场池不可用但存在最近有效缓存时，可作为明确标注的参考基线，候选必须降级为观察/确认语言。

## 阶段

- `repair`：修复。
- `early_uptrend`：早期上行。
- `main_uptrend`：主升。
- `late_cycle`：后周期。
- `distribution`：派发。
- `avoid`：回避。
- `data_insufficient`：数据不足。

## 评分口径

- `>= 75` 且无高风险压制时，可判断为主升。
- 严重逃顶风险簇可以强制切换到后周期或派发。
""",
    "main-uptrend-decision/references/stock-selection-contract.md": """# 股票筛选契约

只有在市场阶段和主线明确后才能选股。排序重点是主线角色、可执行结构、量价质量、风险质量和容量。

## 候选来源

- 只能来自目标日期的知兔市场池或本地市场池缓存。
- 不从 `review_stock_pool.xlsx`、当前持仓、每日复盘持仓段或普通复盘表格中创造候选。
- 目标日期市场池缺失时，可以使用最近有效缓存作为参考候选，但必须降级为观察/确认语言。

## 硬过滤

- 排除 ST、*ST 和退市风险。
- 排除未解决重大风险、主动再融资压力、重大利空、严重流动性缺口或明显监管风险。
- 排除最近两年年报净利润为负的股票；财务数据缺失时标注缺口并要求人工复核。
- 默认排除创业板和科创板，除非用户明确允许。
- 趋势持有或可控退出场景下，排除过小市值和流动性差的股票。
- 只有概念标签、没有资金行为的股票不得入选。
- 市场趋势通道不是右侧挤压或右侧上行时，全部候选降级或清空。

详细模型规则读取 `trading-model-library`。
""",
    "premarket-trading-plan/references/trading-mode-coach.md": """# 交易模式教练

## 用户前提

- 用户是学习结构化 A 股复盘的非职业投资者。
- 用户重视模式学习、案例教学和交易纪律。
- 用户可能在强案例后过度相信模型，也可能在短期波动后过早放弃模型。

## 教练规则

- 始终区分模型前提、触发、确认、失效和动作。
- 检查用户是否把正确模型用于正确市场阶段。
- 当模型需要确认时，提醒不要左侧冲动。
- 板块已经加速时，提醒防止 FOMO。

## 常用提醒

- 结构仍有效或重新夺回关键结构时，才允许继续使用原模型。
- 关键不是预测第三笔，而是看到主动资金开始画第三笔：等待盘中主动拉升、量能确认和结构不破。
- 趋势和资金结构仍有效才持有；不要用单日噪音破坏趋势，也不要忽视高位放量派发。
- 一旦破箱，第一任务是生存和模型重置；目标区、预期回撤和 MA21 修复变成跟踪锚点。
""",
    "premarket-trading-plan/references/us-market-mapping.md": """# 美股到 A 股映射

## 观察对象

- 主要指数：纳斯达克、标普 500、道琼斯、罗素 2000。
- 科技巨头：Nvidia、Microsoft、Apple、Tesla、Meta、Amazon、Google。
- 中概股：互联网、新能源车、教育、生物医药。
- 宏观：美债收益率、美元指数、黄金、原油。

## 映射规则

- 纳斯达克或 AI 硬件强：映射到 A 股 AI 硬件、PCB、CPO/光通信、服务器供应链、半导体和数据中心电力，但要检查 A 股是否已提前反应。
- 美国半导体强：映射到 A 股半导体设备、材料、设计，但需确认 A 股内部结构。
- 收益率或美元大涨：降低高估值成长风险偏好，关注高位科技压力。
- 中概股弱：关注港股和 A 股情绪外溢，但必须有政策或流动性确认。
- 如果美股信号和 A 股内部结构冲突，优先服从 A 股结构。
""",
    "repository-git-workflow/references/git-contract.md": """# Git 契约

## 仓库边界

- `data/skills/current/` 由主仓库跟踪。
- 不提交 token、缓存、运行输出、构建产物、嵌套 `.git` 或无关临时文件。

## 提交信息格式

每个提交信息必须使用：

```text
小蟹决策(版号)中文简述
```

规则：

- 版号紧跟在 `小蟹决策` 后的括号中。
- 右括号后使用中文摘要。
- 摘要要简洁、具体。
- 不使用 `update`、`fix`、`commit`、`wip` 等空泛词。
- 不在提交信息中写 token、账号、凭据或私有 URL。

## 更新日志版本

- 小蟹决策更新日志使用 `YY.N`。
- `YY` 是两位年份，例如 `26` 表示 `2026`。
- `N` 是当年更新序号，例如 `26.1` 表示 2026 年第 1 次更新。
- 不使用 `0.x.x` 语义版本作为小蟹更新日志版本。
- 更新日志文件名使用 `更新日志_版号.md`。
""",
    "stock-pool-management/references/selection-contract.md": """# 股票池筛选契约

硬过滤先于排序。排序强调模式匹配、趋势/量能结构、概念真实性、市值、风险质量和板块角色。

## 硬过滤

- 主动再融资/定增压力：存在进行中的再融资、定增或定向发行流程时排除。
- 连续年度亏损：最近两年年报净利润为负时排除；使用年报利润表确认。
- 板块过滤：默认排除创业板和科创板，除非用户明确允许。
- 市值过滤：低于配置市值下限的股票排除。
- 拥挤分支过滤：默认不新增后周期光模块/CPO/光通信后排。
- 放量过热过滤：最近 3 个交易日均显著高于前期基准量时排除。

## 输出

默认输出优先级、股票、代码、入选理由、策略信号、硬过滤原因和历史风险。
""",
    "tail-close-overnight-strategy/references/signal-contract.md": """# 尾盘隔夜信号契约

## 模型目标

模型服务 `尾盘买入 -> 次日早盘卖出` 的超短信号，追求隔夜溢价，不追求波段收益。

## 候选数量

- 模型必须克制。每日输出 `0-10` 只股票。
- 常态为 `1-3` 只；只有市场阶段和高质量候选密度都支持时，才扩展到 `4-10`。
- 扩展是风险分散工具，不是提高频率目标。

## 禁止未来函数

- T 日买入决策只能使用 `<= T` 的数据：T 日市场池、T 日价格和换手、T 日市场宽度、T 日复盘和此前生命周期。
- T+1 开盘、T+1 涨停状态、T+1 板块强度、后续复盘和已实现收益不得影响 T 日候选。
- 回测只能在 T 日候选固定后读取未来 K 线，用于卖出结算、涨停持有、费用和业绩统计。
- 规则必须能在下一交易日未知时应用，并能跨多个验证窗口保持合理。

## 市场门槛

市场门槛失败时不交易。参考指标包括指数语言、主线集中度、炸板压力、连板开板风险、后排补涨和复盘谨慎语言。

## 输出字段

保留脚本需要的英文字段名，但字段含义必须在报告中用中文解释。
""",
    "tail-close-overnight-strategy/references/operations-runbook.md": """# 尾盘隔夜超短运行手册

## 定位

本文件是当前尾盘隔夜超短 Skill 的迁移和运行手册。脚本是执行真源，手册只记录标准流程和部署边界。

## 仓库布局

模型期待小蟹 3.0 标准布局：

```text
data/skills/current/
data/workspace/
data/stock/review_stock_pool.xlsx
config/token.json
```

`token.json` 只保存在本地，不提交、不打印。

## 依赖

- 市场更新和候选筛选脚本只依赖标准库。
- 月度、资本曲线和网格回测需要 `openpyxl`。
- 如果默认 Python 没有 `openpyxl`，使用 Codex 内置 Python 或把依赖安装到目标 Python。

## 标准流程

1. 运行市场更新，生成全市场评分。
2. 运行尾盘候选筛选。
3. 弱市、数据不足或候选质量不足时输出“不交易”。
4. 回测只允许在候选固定后读取未来数据。
5. 所有参数调整必须同时写入脚本和文档，并用分段窗口验证。

## 安全边界

- 不打印真实 token。
- 不提交运行缓存和调试输出。
- 不把模型结果写成收益承诺。
- 不把条件触发写成无条件买卖命令。
""",
    "trading-model-library/references/individual-stock-models.md": """# 个股模型

## 深蹲起跳

- 前提：趋势或箱体结构未破。
- 触发：下杀后快速修复，主动资金重新出现。
- 失效：跌破关键结构且量能无法修复。

## N 字反包

- 前提：已有第一笔强势和第二笔缩量回踩。
- 触发：第三笔放量突破或重新夺回关键位。
- 失效：回踩变放量下跌，或板块主线消失。

## 趋势抱团

- 前提：市场和板块支持，个股处在趋势通道。
- 动作：持有者按趋势和风险线处理，非持有者等待回踩确认。

## 箱体震荡

- 箱体内观察，靠近支撑看确认，跌破箱体转风控。

## 低位建仓

- 只在成交量、结构和板块角色同时改善时观察，不把低价当成买点。
""",
    "trading-model-library/references/mainline-models.md": """# 主线模型

## 政策/外围映射

用于把政策、海外市场、行业新闻或宏观变化映射到 A 股板块。映射后必须再用 A 股内部结构确认。

## 盘前主线命题

写盘前策略或复盘验证盘前逻辑时使用。把每个场景分支转换为 `盘前预测命题`，收盘后评分。

## 涨停扩散

前一日涨停数量大幅扩张，特别是风险偏好修复后，观察主线是否从个股扩散到板块。

## 修复延续

前一日广泛修复后，盘前逻辑希望延续同一主线时使用；若情绪风险被反复低估，提高对应命题权重。

## 主线轮动

主线仍在，但资金在子板块或个股之间轮动时使用；关注前排、容量和修复能力。

## 风格切换

科技/成长转弱，而防御、消费、金融、地产或电力增强时使用；若反复漏判风格切换，盘前命题必须比较进攻主题与至少一个防守方向。
""",
    "trading-model-library/references/premarket-prediction-model.md": """# 盘前预测模型

写盘前策略或收盘后验证盘前策略时使用。

## 目标

每份完整盘前策略都必须可检验。好的盘前观点应产生可评分命题，随后每日复盘验证哪些触发、哪些正确或错误、为什么准确率下降，以及模型是否需要更新。

## 命题字段

- `ID`：命题编号。
- `触发条件`：盘中什么情况会激活命题。
- `验证指标`：收盘后用于评分的数据。
- `预期动作`：操作者应遵守的纪律动作。
- `失效条件`：什么情况证明命题错误或需要降级。
- `权重`：普通为 1，重要为 2，账户/风险关键为 3。

## 输出要求

完整盘前策略必须包含 `## 盘前预测命题`。
该章节通常 3-7 条，不超过 7 条，避免命题过多稀释纪律。

## 复盘要求

每日复盘要评分命题、记录失败原因，并只在重复或高影响原因出现时更新模型。
""",
    "trading-model-library/references/scoring-and-backtest.md": """# 评分与回测

验证盘前策略、盘中判断或模型有效性时使用。

## 评分

- 命中：`1` 分，预测条件触发，建议模型/动作与实际市场匹配。
- 部分命中：`0.5` 分，条件部分成立，模型避免重大错误，或纪律有效但方向不完整。
- 未命中：`0` 分，实际市场与模型相反，或模型会鼓励错误动作。
- 未触发：单独记录。若避免错误动作，可只按纪律部分计入。
- 加权得分：按 `premarket-prediction-model.md` 中权重相乘。

## 失败原因

- `wrong_market_stage`：市场阶段或风险偏好误读。
- `wrong_sector_role`：板块角色判断错误。
- `wrong_capital_behavior`：资金行为判断错误。
- `wrong_trigger`：写了模型但没有定义具体触发。
- `ignored_failure_signal`：忽略失效信号。
- `weak_stock_inside_strong_theme`：把强主题逻辑套到弱个股。

## 修正

每个失败或部分失败模型都必须产生一条可复用修正：降低/提高模型优先级、拆分场景、增加失效条件或调整权重。
""",
}


def write_docs() -> None:
    for rel, text in DOCS.items():
        path = ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")


def localize_manifest() -> None:
    path = ROOT / "_shared" / "references" / "task_manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["purpose"] = "小蟹决策任务入口和校验规则的单一事实源。"
    translations = {
        "daily-review": "使用通用每日复盘生成器生成复盘和独立选股调试产物。",
        "market-emotion-refresh": "先刷新 ARBR 情绪快照，再用每日复盘输出重新生成网站。",
        "live-emotion-proxy": "启动本地实时情绪代理；读取本地 token.json，仅在 A 股交易时段轮询知兔，并向首页提供 /api/emotion。",
        "site": "从正式复盘和盘前计划生成小蟹网站。",
        "tail-close-update-market": "使用知兔活跃池更新尾盘隔夜模型的全市场评分。",
        "tail-close-market-update": "使用知兔活跃池更新尾盘隔夜模型的全市场评分。",
        "tail-close-select": "从最新市场评分中筛选 0-3 个条件化尾盘隔夜候选，不用弱候选凑数。",
        "main-uptrend-decision": "生成小蟹一体化主升决策报告：市场阶段、主线识别、股票候选、条件计划和逃顶风险。",
        "intraday-t-monitor": "监控已有持仓的日内正 T/反 T 信号，只使用知兔数据、VWAP、成交量、RSI、KDJ 和风控规则。",
        "intraday-t-monitoring": "监控已有持仓的日内正 T/反 T 信号，只使用知兔数据、VWAP、成交量、RSI、KDJ 和风控规则。",
        "skill-registry": "生成小蟹 Skill 注册表、脚本索引、文档索引和治理审计报告。",
        "skill-asset-registry": "生成小蟹 Skill 注册表、脚本索引、文档索引和治理审计报告。",
    }
    for key, value in data.get("tasks", {}).items():
        if key in translations:
            value["description"] = translations[key]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    result: dict[str, str] = {}
    for line in text[3:end].strip().splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def extract_first_bullet(text: str, heading: str) -> str:
    marker = f"## {heading}"
    start = text.find(marker)
    if start < 0:
        return ""
    rest = text[start + len(marker):]
    next_heading = rest.find("\n## ")
    if next_heading >= 0:
        rest = rest[:next_heading]
    fallback = ""
    for line in rest.splitlines():
        line = line.strip()
        if line.startswith("- "):
            return line[2:].strip()
        if line and not line.startswith("#") and not fallback:
            fallback = line
    return fallback


def rebuild_registry_indexes() -> None:
    registry_dir = ROOT / "skill-asset-registry" / "references"
    registry_dir.mkdir(parents=True, exist_ok=True)
    skills = []
    scripts = []
    documents = []
    for skill_md in sorted(ROOT.glob("*/SKILL.md")):
        skill_dir = skill_md.parent
        text = skill_md.read_text(encoding="utf-8")
        metadata = parse_frontmatter(text)
        skill_id = metadata.get("name", skill_dir.name)
        skill_scripts = [p.relative_to(ROOT).as_posix() for p in sorted((skill_dir / "scripts").rglob("*")) if p.is_file()] if (skill_dir / "scripts").exists() else []
        skill_docs = [p.relative_to(ROOT).as_posix() for p in sorted((skill_dir / "references").rglob("*")) if p.is_file()] if (skill_dir / "references").exists() else []
        skills.append({
            "id": skill_id,
            "name": skill_id,
            "title": text.split("\n# ", 1)[1].splitlines()[0] if "\n# " in text else skill_id,
            "description": metadata.get("description", ""),
            "summary": extract_first_bullet(text, "中文功能摘要"),
            "inputs": extract_first_bullet(text, "输入"),
            "outputs": extract_first_bullet(text, "输出"),
            "scenarios": extract_first_bullet(text, "适用场景"),
            "scripts": skill_scripts,
            "documents": skill_docs,
            "status": "active",
        })
        for item in skill_scripts:
            scripts.append({"path": item, "skill": skill_id, "purpose": "Skill 运行脚本"})
        for item in skill_docs:
            documents.append({"path": item, "skill": skill_id, "purpose": "Skill 参考文档"})

    ops_scripts = [
        {
            "path": "ops/scripts/check-encoding.ps1",
            "skill": "project-maintenance",
            "purpose": "项目维护编码巡检：中文文案、参考文档、启动脚本或部署恢复后检查严格 UTF-8 和常见乱码。",
        },
        {
            "path": "ops/scripts/healthcheck.ps1",
            "skill": "project-maintenance",
            "purpose": "项目维护健康检查：检查后端、数据库、股票池、token、Skill 数和任务数。",
        },
        {
            "path": "ops/scripts/bootstrap.ps1",
            "skill": "project-maintenance",
            "purpose": "项目维护初始化：新机器、依赖缺失或启动链路异常时恢复后端/前端依赖。",
        },
        {
            "path": "ops/scripts/start-xiaoxie.ps1",
            "skill": "project-maintenance",
            "purpose": "项目维护启动：启动或重启 3.0 后端和前端。",
        },
        {
            "path": "ops/scripts/localize_skill_entries.py",
            "skill": "project-maintenance; skill-asset-registry",
            "purpose": "Skill 入口中文化：由 skill-asset-registry 路由到资产治理或项目维护后，用于治理 3.0 SKILL.md 与 agents/openai.yaml。",
        },
        {
            "path": "ops/scripts/localize_skill_references.py",
            "skill": "project-maintenance; skill-asset-registry",
            "purpose": "Skill 参考文档中文化：由 skill-asset-registry 路由到资产治理或项目维护后，用于治理 references、task_manifest 和注册表索引。",
        },
        {
            "path": "data/skills/current/_shared/scripts/govern_skill_assets.py",
            "skill": "skill-asset-registry; project-maintenance",
            "purpose": "Skill 资产治理：新增、合并、拆分或审计 Skill 后生成注册表、脚本索引、文档索引和审计报告。",
        },
    ]
    scripts.extend(ops_scripts)

    payload = {
        "schema_version": "0.2.0",
        "language": "zh-CN",
        "note": "用户可见说明默认中文；路径、name、脚本名、字段名和专有名词保持原样。",
        "skills": skills,
        "scripts": scripts,
        "documents": documents,
    }
    (registry_dir / "skill-asset-registry.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    rows = ["| Skill | 标题 | 摘要 |", "| --- | --- | --- |"]
    rows += [f"| {item['id']} | {item['title']} | {item['summary']} |" for item in skills]
    (registry_dir / "skill-asset-registry.md").write_text("# Skill 注册表\n\n" + "\n".join(rows) + "\n", encoding="utf-8", newline="\n")

    script_rows = ["| 路径 | 所属 Skill | 用途 |", "| --- | --- | --- |"]
    script_rows += [f"| {item['path']} | {item['skill']} | {item['purpose']} |" for item in scripts]
    (registry_dir / "scripts-index.md").write_text("# 脚本索引\n\n" + "\n".join(script_rows) + "\n", encoding="utf-8", newline="\n")

    doc_rows = ["| 路径 | 所属 Skill | 用途 |", "| --- | --- | --- |"]
    doc_rows += [f"| {item['path']} | {item['skill']} | {item['purpose']} |" for item in documents]
    (registry_dir / "docs-index.md").write_text("# 文档索引\n\n" + "\n".join(doc_rows) + "\n", encoding="utf-8", newline="\n")

    (registry_dir / "asset-audit-report.md").write_text(
        "# Skill 资产治理审计报告\n\n"
        "- 用户可见说明已统一为中文。\n"
        "- `name`、路径、脚本名、字段名、API 名和专有名词保持原样。\n"
        "- 未删除 Skill、脚本或参考文档。\n"
        "- 后续新增 Skill 时，正文、description、agents 展示文案默认中文。\n",
        encoding="utf-8",
        newline="\n",
    )


def main() -> None:
    write_docs()
    localize_manifest()
    rebuild_registry_indexes()
    print(f"localized {len(DOCS)} reference files, task manifest, and registry indexes")


if __name__ == "__main__":
    main()
