from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2] / "data" / "skills" / "current"


SKILLS = {
    "daily-review-report": {
        "title": "每日复盘生成",
        "description": "用于 A 股每日复盘和生成复盘任务：从缓存、API、股票池、盘前计划、盘中笔记、涨停数据、龙虎榜和公告中生成 daily_reviews Markdown。",
        "summary": "整合市场、持仓、关注池、盘前预测评估、分时量能和模型学习，生成正式每日复盘。",
        "workflow": [
            "确定目标日期，读取根目录 `review_stock_pool.xlsx`、同日盘前计划和盘中笔记。",
            "优先读取 `workspace/data/daily_data/YYYY-MM-DD/` 缓存，只补取缺失数据。",
            "对当前持有和重点关注股票补齐 5 分钟分时量价，概括早盘、午盘、尾盘量能行为。",
            "构建市场、涨停、龙虎榜、公告、分时量能、持仓、重点关注和持续关注模块。",
            "同日盘前计划存在 `## 盘前预测命题` 时，收盘后评估命题，并在复盘内写紧凑的 `## 盘前策略评估`。",
            "写入 `workspace/outputs/daily_reviews/YYYY-MM-DD_a_share_review.md`，必要时保存调试明细和衍生摘要。",
        ],
        "rules": [
            "遵守 `../_shared/references/base-tags.md`。",
            "正式输出只写在当前 3.0 仓库边界内。",
            "股票范围只能来自根目录 `review_stock_pool.xlsx`；盘中记录、日内 T JSON 和主升候选不得改写复盘股票池模块。",
            "不要因为文案变化重复拉取数据，必须先读缓存。",
            "复盘正文不得输出 `premarket_plans验证`，有盘前命题时必须输出 `## 盘前策略评估`。",
            "当前持有和重点关注必须包含 `## 分时量能复核`，数据缺失时标明缺口口径。",
            "持仓模块深于关注表，必须在 `#### 今日数据` 上方包含 `#### 目标策略`。",
            "重点关注和持续关注表保留次日优先级，但不放 `支撑证据` 列。",
            "数据源失败时说明缺口口径，并在安全时使用缓存或低置信数据继续。",
            "除非用户明确要求选股，否则不输出策略选股章节。",
            "使用 RSI/RIS、KDJ、成交量、VP、DT、EMA、LHM 或 VWAP 时，必须读取技术指标手册并标注不可用指标。",
        ],
        "scripts": [
            "`scripts/generate_daily_review.py`：通用复盘入口，支持 `--date`、`--prev-date`、`--force`。",
            "`scripts/market_data.py`：行情、股票池、缓存和衍生摘要构建器。",
            "`scripts/review_renderer.py`：持仓、涨停、龙虎榜、公告和选股展示的渲染工具。",
            "`scripts/api_client.py`：复盘数据请求辅助。",
        ],
        "references": [
            "`../_shared/references/base-tags.md`",
            "`references/review-contract.md`",
            "`references/decision-model-learning.md`",
            "`references/holding-target-price.md`",
            "`references/data-contract.md`",
            "`references/market-emotion.md`",
            "`../trading-model-library/references/premarket-prediction-model.md`",
            "`../trading-model-library/references/scoring-and-backtest.md`",
            "`../_shared/references/technical-indicator-playbook.md`",
            "`../daily-analysis-pipeline/references/daily-stock-analysis-pattern.md`",
        ],
        "inputs": "目标日期、根目录股票池、盘前计划、盘中笔记、行情缓存、涨停/龙虎榜/公告数据。",
        "outputs": "每日复盘 Markdown、盘前预测评估明细、缓存摘要和必要调试文件。",
        "scenarios": "适用于收盘后复盘、补生成复盘、验证盘前预测和沉淀盘中案例；不用于临时选股，除非用户明确要求。",
    },
    "single-stock-analysis": {
        "title": "个股分析",
        "description": "用于指定 A 股的个股分析、快速分析和持仓处理，覆盖趋势、支撑、量价、风险、业务真实性以及持有者/非持有者动作。",
        "summary": "围绕单只 A 股输出趋势、支撑、量价、风险、业务和持仓动作判断。",
        "workflow": [
            "识别股票名称和代码。",
            "先读缓存，只在缺失时补取目标股票数据。",
            "分类形态，并验证趋势、量能和支撑。",
            "检查业务真实性、历史风险和概念可信度。",
            "分别输出持有者和非持有者的条件化建议。",
        ],
        "rules": [
            "遵守 `../_shared/references/base-tags.md`。",
            "使用 `workspace/data/daily_data` 下的正式缓存。",
            "不要让精确价格压倒趋势和结构判断。",
            "支撑必须有证据，弱支撑必须标注为弱。",
            "高风险或未经验证的概念股不能只因图形好看而升级。",
            "市场环境会调整买入倾向和重仓倾向。",
            "快速分析保持简短，并以 `AI分析，仅供判断` 结尾。",
        ],
        "scripts": [
            "`scripts/analyze_boyun_model.py`：历史锚定分析原型。",
            "`scripts/render_holding_debug.py`：持仓模块渲染/调试原型。",
            "`scripts/generate_intraday_strategy_charts.py`：盘中策略图表原型。",
        ],
        "references": [
            "`../_shared/references/base-tags.md`",
            "`references/strategy-models.md`",
            "`references/technical-indicators.md`",
            "`references/risk-business-contract.md`",
        ],
        "inputs": "股票名称或代码、行情缓存、业务/风险资料、策略模型和技术指标参考。",
        "outputs": "个股分析结论、风险边界、持仓/非持仓动作建议，以及必要图表或调试输出。",
        "scenarios": "适用于点名个股、快速持仓处理、验证技术结构或业务风险；不用于无约束批量荐股。",
    },
    "intraday-note-archive": {
        "title": "盘中笔记沉淀",
        "description": "用于保存并关联盘前必读、早盘规划、盘中案例教学、心理笔记或个股跟踪笔记。",
        "summary": "将用户输入的盘前、盘中、心理、政策或个股案例笔记沉淀为可复盘材料。",
        "workflow": [
            "把输入分类为盘前、盘中案例、心理、政策或混合笔记。",
            "保存到 `premarket_plans/` 或 `intraday_notes/`。",
            "过滤模板化免责声明。",
            "提取股票、标签、决策词、关联关系和验证点。",
            "未知股票默认连到持续关注，除非文本中有明确相反决策。",
        ],
        "rules": [
            "遵守 `../_shared/references/base-tags.md`。",
            "保留用户核心判断，不把笔记改写成投资建议。",
            "不要把已经在高优先级池中的股票重复放入低优先级列。",
            "政策或心理笔记应沉淀为市场框架观察。",
            "每条个股案例都应包含晚间验证点。",
        ],
        "scripts": [],
        "references": [
            "`../_shared/references/base-tags.md`",
            "`references/input-contract.md`",
            "`references/case-schema.md`",
        ],
        "inputs": "用户文本、目标日期、股票池状态和笔记目录。",
        "outputs": "结构化笔记、股票关联、标签、验证点和复盘可读取的案例材料。",
        "scenarios": "适用于记录盘前必读、早盘规划、盘中教学案例、心理框架和个股观察。",
    },
    "intraday-t-monitoring": {
        "title": "日内分时 T 监控",
        "description": "用于已有持仓的 A 股日内 T+0 风格监控，优先使用 zhituapi-plus 实时数据，结合 VWAP、成交量、RSI/RIS、KDJ，并在数据存在时参考 EMA、VP、DT、LHM；本 Skill 不自动下单。",
        "summary": "监控已有持仓或指定股票的日内正 T/反 T 条件，输出纪律信号，不执行真实交易。",
        "workflow": [
            "读取基础标签，并保持用户可见输出为中文。",
            "写脚本或运行工具前，先确认日内 T 策略边界。",
            "只监控已有持仓或用户明确给出的股票，不生成新选股建议。",
            "实时行情优先走 `zhituapi-plus`，5 分钟指标优先知兔，缺失时才使用公开分时兜底。",
            "BAT 流程读取 `tools/日内分时T监控.json`，先取最新 34 根日线并区分右侧/左侧。",
            "核心指标固定为 VWAP、量比、RSI(6)、KDJ(9,3,3)；EMA、VP、DT、LHM 只作可选背景证据。",
            "缓存缺失、为空或是失败响应时，先刷新并把有效数据写入 `workspace/data/intraday_t_monitor/`。",
            "持续监控到窗口关闭或 Ctrl+C，不使用固定轮数。",
            "内部信号可细分正 T/反 T/撤销/风控；用户表格只显示观察、买入、卖出。",
        ],
        "rules": [
            "模型仅用于持仓管理、复盘和纪律训练。",
            "不得输出无条件买入或卖出命令。",
            "不得自动化真实交易下单。",
            "正 T 必须有既有仓位和计划现金，反 T 必须先减仓，回补需等待下方支撑确认。",
            "跌破日线风险线时，停止把波动当成 T 机会，转入风控。",
            "单边下跌、重大利空、流动性差或盘口异常时不做 T。",
            "操作者无法连续盯盘时，日内 T 失效。",
        ],
        "scripts": [
            "`../../../tools/intraday_t/monitor.py`：命令行监控器。",
            "`scripts/intraday_t_monitor.py`：转发到正式监控器的兼容入口。",
        ],
        "references": [
            "`references/intraday-t-strategy.md`",
            "`../_shared/references/technical-indicator-playbook.md`",
            "`../zhitu-market-data/references/zhitu-api-map.md`",
            "`../trading-model-library/references/position-risk-models.md`",
        ],
        "inputs": "已有持仓或显式股票、token.json、日内监控 JSON、实时行情、5 分钟分时和历史日线。",
        "outputs": "运行快照、监控日志、中文信号表和风险提示。",
        "scenarios": "适用于盘中盯持仓、训练做 T 纪律和复核分时条件；不用于新股推荐或自动下单。",
    },
}


MORE = {
    "joinquant-strategy-export": ("JoinQuant 策略移植", "将 Codex/小蟹 A 股交易模型，特别是尾盘隔夜超短模型和条件候选输出，转换为 JoinQuant 可运行的 Python 策略；用于移植逻辑、编写回测/模拟代码、映射 initialize/run_daily/order API，或解释 JoinQuant API 约束。", "把小蟹模型信号和规则转换为 JoinQuant 可运行策略，说明 API 映射、限制和回测/模拟边界。", "小蟹模型输出、尾盘候选文件、市场评分 JSON、转换规格和 JoinQuant API 参考。", "JoinQuant Python 策略、信号规格、转换说明和风险/限制备注。", "适用于把小蟹策略移植到 JoinQuant 回测或模拟环境；不承诺收益，不调用本地知兔 token。"),
    "main-uptrend-decision": ("主升决策系统", "用于小蟹决策的一体化 A 股主升判断任务：市场阶段识别、主线/题材识别、主线股票筛选、定制化入场/风险/目标计划，以及行情后段的逃顶或风险预警。", "编排市场阶段、主线识别、主线股票筛选、交易计划和逃顶风险，输出一体化主升决策报告。", "目标日期、每日复盘、盘前计划、知兔市场池、本地市场池缓存和交易模型参考。", "决策系统 Markdown 报告和 JSON 结构化结果。", "适用于判断市场是否进入主升、选择主线候选、生成条件计划和风险预警；市场不满足时必须允许空候选。"),
    "premarket-trading-plan": ("盘前策略", "用于 A 股盘前策略、盘前必读、次日交易计划、隔夜消息梳理、美股映射到 A 股，以及开盘前优化用户交易模型。", "生成盘前策略，整理隔夜新闻、政策、公告、美股映射、风险条件和可复盘的盘前预测命题。", "目标交易日、上一交易日、新闻/政策/公告、美股和中概股表现、用户观点和交易模型参考。", "盘前计划、预测命题、风险条件和交易模式提醒。", "适用于开盘前制定策略、拆解隔夜消息和训练交易模型；不用于给出无条件买卖命令。"),
    "review-site-builder": ("复盘网站生成", "用于生成网站或补全网站：把 daily_reviews 和 premarket_plans 渲染为 index.html、review_site 页面、premarket_site 页面、后端数据和前端资源。", "把复盘与盘前计划渲染到小蟹静态网站，生成首页、详情页、后端数据、情绪日历和必要前端资源。", "正式复盘 Markdown、盘前计划 Markdown、站点模板、情绪快照和市场云图数据。", "index.html、workspace/site 后端数据、前端资源、复盘详情页和盘前详情页。", "适用于生成或修复小蟹复盘网站、补齐归档、刷新情绪日历和接入市场云图。"),
    "repository-git-workflow": ("ReviewStock Git 工作流", "用于 ReviewStock 的 Git 推送、分支合并、发布准备、主仓提交（包括 .codex/skill/current），以及任何需要在保留密钥、缓存、运行输出和历史归档边界下推送 Git 的任务。", "规范 ReviewStock 主仓 Git 提交和推送，保护 token、缓存、运行产物、历史归档和嵌套仓库。", "git status、待提交变更、版本号、更新说明、安全忽略规则和 git-contract。", "安全暂存、提交、推送结果、提交信息和被忽略敏感路径说明。", "适用于版本提交、推送、发布准备和合并前检查；不提交 token、缓存、运行时输出或无关临时文件。"),
    "stock-pool-management": ("股票池管理", "用于读取或更新 review_stock_pool.xlsx、同步已知代码、移动股票池列，或按板块和策略筛选候选。", "维护根目录股票池，处理股票跨池移动、代码映射、板块筛选和候选晋级前的硬过滤。", "review_stock_pool.xlsx、股票名称/代码、板块范围、财务数据、代码映射和筛选规则。", "更新后的股票池、代码映射、候选清单和需要人工复核的数据缺口。", "适用于股票池维护、个股归类、板块候选筛选和代码同步；不覆盖当前仓位，除非用户明确要求。"),
    "tail-close-overnight-strategy": ("尾盘隔夜超短", "用于尾盘隔夜超短、更新市场、尾盘选股、尾盘买入次日早盘卖出、全市场 A 股排名、14:30 后买点筛选、次日早盘卖点纪律、主线强度和生命周期判断、Fibonacci 交易日警戒，以及在硬过滤科创/创业/ST/百亿以下小市值后生成 0-10 个动态条件候选。", "维护尾盘隔夜超短模型，先更新全市场评分，再按市场门槛和尾盘确认生成 0-10 个条件候选，并支持无未来函数回测。", "目标日期、知兔活跃池、每日复盘、市场评分文件、尾盘行情、手续费/滑点参数和模型规则。", "市场评分 JSON、尾盘候选 Markdown/JSON、资本曲线回测和参数诊断。", "适用于尾盘前更新市场、选择隔夜超短候选和验证模型；弱市或条件不足时输出零候选。"),
    "daily-analysis-pipeline": ("小蟹日线分析全链路", "用于理解、重构或调试小蟹复盘/个股分析全链路，特别是借鉴 ZhuLinsen/daily_stock_analysis 的数据源回退、上下文打包、模型结构化输出、报告渲染、任务队列、诊断流、API 或通知链路。", "沉淀小蟹日线分析全链路的工程模式，指导数据回退、上下文打包、结构化模型输出、报告渲染和诊断流。", "小蟹现有复盘/个股分析链路、外部 daily_stock_analysis 参考、数据源和任务队列设计需求。", "链路设计建议、接入边界、数据质量要求、诊断流程和工程改造方案。", "适用于重构、调试或扩展复盘/个股分析链路；外部项目只作参考，不覆盖小蟹正式口径。"),
    "zhitu-market-data": ("小蟹知兔数据", "用于小蟹决策的市场数据获取、A 股股票/指数/北交所数据、zhituapi token 路由、价格历史、实时行情、涨停池、板块列表、指标、财务表、对子数回测，以及任何需要行情数据的任务；优先使用 zhituapi-plus/zhituapi，只有知兔不可用或缺少接口时才退回公开源。", "统一小蟹行情数据入口，管理知兔 token、接口选择、缓存、限速、对子数测试和公开源兜底。", "token.json、知兔接口、行情查询参数、日期范围、缓存目录和数据需求。", "行情缓存、调试输出、对子数统计、接口来源记录和数据质量说明。", "适用于任何需要 A 股行情、指数、板块、实时、财务或回测数据的任务；不输出真实 token。"),
    "deployment-recovery": ("小蟹部署恢复", "用于在新机器或仓库克隆上部署、迁移、恢复、审计或重装小蟹决策，覆盖路径布局、受 Git 跟踪的 .codex/skill/current 恢复、token 放置、workspace 接线和 ReviewStock 思考模式验证。", "指导小蟹在新机器或新克隆中的部署恢复，确保 skill、workspace、token、本地配置和验证链路正确。", "仓库根目录、部署路径、Git 跟踪文件、本地 token/config、workspace 和恢复清单。", "恢复步骤、路径校验、缺失项清单、验证命令和部署风险提示。", "适用于迁移电脑、重装环境、恢复仓库、审计路径和发布前部署检查。"),
    "market-heatmap": ("小蟹市场云图", "用于构建、解释或接入 A 股市场热力图、大盘云图、行业热力图、市场宽度云图或小蟹首页市场地图模块，覆盖 treemap 数据契约、板块分组、颜色/面积语义、实时刷新、兜底快照和 wenyuanw/a-share-heatmap 的适配说明。", "构建和解释小蟹市场云图，用面积、颜色、宽度指标和快照展示 A 股市场结构。", "市场/行业/个股数据、云图数据契约、样本快照、站点接入需求和开源参考。", "云图设计、数据结构、中文标签、兜底快照和站点接入说明。", "适用于首页市场云图、行业热力图和市场宽度可视化；只观察结构，不生成买卖指令。"),
    "open-source-integration": ("小蟹开源项目吸收", "用于评估、比较、吸收或接入 `.github/` 下的 A 股、量化、实时行情、资金流、策略回测、交易框架、市场云图、AI 投研工作台开源项目到小蟹 3.0，覆盖 AKShare、AData、easyquotation、Ashare、hikyuu、RQAlpha、Qlib、vn.py、Qbot、QUANTAXIS、zvt、mootdx、pytdx、a-share-heatmap 和 daily_stock_analysis。", "评估并吸收外部 A 股量化开源项目的可用能力，明确优先级、接入边界和禁止照搬内容。", ".github 下开源项目、项目清单、需求类型、3.0 架构目标和安全边界。", "项目比较、吸收建议、适配边界、禁止项和对应小蟹模块。", "适用于研究开源行情、回测、云图、交易框架或 AI 投研工作台；不直接整包替代小蟹正式依赖。"),
    "project-maintenance": ("小蟹项目维护", "当 skill-asset-registry 将任务路由为项目维护类时使用：处理小蟹 3.0 统一巡检、编码检查、前后端启动/健康检查、依赖恢复、运行环境诊断和维护脚本调用；不作为任务总入口。", "承接由 skill-asset-registry 路由过来的项目维护任务，集中管理编码巡检、健康检查、启动修复和依赖恢复。", "3.0 项目目录、ops/scripts 运维脚本、前后端代码、Skill 目录、任务清单、健康检查结果、编码巡检结果、用户截图或报错。", "维护诊断结论、修复后的脚本/配置/Skill 文档、巡检结果、健康检查结果、必要的后续验证命令。", "适用于由 skill-asset-registry 路由过来的前端/后端打不开、端口拒绝连接、健康检查异常、依赖缺失、编码乱码、中文显示异常、启动脚本失效和部署迁移后验证。"),
    "trading-model-library": ("小蟹交易模型库", "用于应用、解释、审计、回测、优化或记录小蟹决策交易模型，覆盖 A 股盘前策略、盘前预测、每日复盘回测、模型准确率跟踪、盘中笔记、个股分析、持仓跟踪、风控、主线推断、N 字反包、深蹲起跳、趋势抱团、破箱风控、目标价纪律，以及 RSI/RIS、KDJ、成交量、VP、DT、EMA、LHM、VWAP 等技术指标。", "统一管理小蟹交易模型、技术指标、盘前命题、复盘评分、个股形态、持仓纪律和失败原因沉淀。", "市场环境、个股结构、盘前命题、复盘结果、技术指标、模型参考和失败案例。", "条件化模型判断、评分/回测模板、模型修正规则和中文纪律建议。", "适用于解释、应用、审计或改进交易模型；所有输出必须是条件判断，不是投资建议或收益承诺。"),
    "skill-asset-registry": ("Skill 总管", "小蟹 3.0 所有任务的 Skill 总入口和路由表。任何任务先用本 Skill 判断任务类型，再分发到对应业务 Skill、项目维护 Skill 或本 Skill 的资产治理流程；同时用于 Skill 资产治理、注册表维护、依赖审计、模板规范化、重复引用检查、孤儿 Skill 分类、脚本/文档索引和 Skill 蓝图结构管理。", "统一登记小蟹 3.0 所有 Skill、脚本、文档、依赖和治理异常，并作为所有任务的第一跳路由器。", "用户任务描述、data/skills/current 下的 SKILL.md、agents/openai.yaml、references、task_manifest、注册表索引和 3.0 运维脚本。", "任务应读取的目标 Skill、必要的辅助 Skill、中文 Skill 入口、中文参考文档、注册表索引、脚本索引、文档索引和编码巡检结果。", "适用于所有 3.0 用户任务的第一跳路由；也适用于新增、修改、合并、废弃 Skill 或排查 Skill 依赖、断链和重复引用。"),
}


for key, value in MORE.items():
    title, description, summary, inputs, outputs, scenarios = value
    SKILLS[key] = {
        "title": title,
        "description": description,
        "summary": summary,
        "workflow": ["按任务读取最小必要参考资料。", "保持用户可见输出为中文。", "只在当前 3.0 边界内读写正式资源。", "保留专有名词、脚本名、字段名、API 名和指标缩写。"],
        "rules": ["不输出无条件买卖命令。", "不暴露 token 或本地密钥。", "不把外部项目或历史版本直接变成正式运行依赖。", "数据缺失时明确说明缺口口径和置信度。"],
        "scripts": [],
        "references": [],
        "inputs": inputs,
        "outputs": outputs,
        "scenarios": scenarios,
    }

SKILLS["skill-asset-registry"]["scripts"] = [
    "`ops/scripts/localize_skill_entries.py`：修改、合并、中文化或重新整理 3.0 Skill 入口说明时运行。",
    "`ops/scripts/localize_skill_references.py`：修改、合并、中文化或重新整理 3.0 Skill 参考文档、任务清单和注册表索引时运行。",
    "`ops/scripts/check-encoding.ps1`：完成 Skill 文案、参考文档、启动脚本或中文内容变更后运行，检查严格 UTF-8 和常见乱码。",
]
SKILLS["skill-asset-registry"]["workflow"] = [
    "所有用户发起的 3.0 任务先读取本 Skill。",
    "先用“任务路由表”判断目标 Skill；不要跳过总管直接读取业务 Skill。",
    "路由完成后，只读取被命中的目标 Skill 及其必要参考资料。",
    "如果一个任务命中多个 Skill，先确定主 Skill，再按主 Skill 的依赖读取辅助 Skill。",
    "保持用户可见输出为中文。",
]
SKILLS["skill-asset-registry"]["rules"].extend([
    "`localize_skill_entries.py` 和 `localize_skill_references.py` 只在 Skill 文案治理、中文化收口或索引重建时使用；普通复盘、选股、日内监控和网站生成任务不要运行。",
    "运行 Skill 治理或中文化脚本后，必须再运行 `check-encoding.ps1`。",
    "不把某个业务 Skill 或项目维护 Skill 设置成新的前置入口；总入口始终是 `skill-asset-registry`。",
])
SKILLS["skill-asset-registry"]["extra_sections"] = """## 任务路由表

- 项目维护、统一巡检、编码检查、前端/后端打不开、依赖恢复、启动诊断、健康检查、维护脚本调用：读取 `../project-maintenance/SKILL.md`。
- Skill 新增、修改、合并、废弃、注册表维护、脚本/文档索引、蓝图结构、孤儿 Skill、重复引用：留在本 Skill，并按本 Skill 的治理脚本执行。
- 部署、迁移、新机器恢复、路径布局、token 放置、workspace 接线：读取 `../deployment-recovery/SKILL.md`。
- Git 提交、推送、合并、发布准备、安全提交边界：读取 `../repository-git-workflow/SKILL.md`。
- 每日复盘、生成复盘、盘前预测评估、分时量能复核：读取 `../daily-review-report/SKILL.md`。
- 盘前策略、隔夜消息、美股映射、次日交易计划：读取 `../premarket-trading-plan/SKILL.md`。
- 个股分析、快速分析、持仓处理：读取 `../single-stock-analysis/SKILL.md`。
- 股票池读取、更新、跨池移动、代码映射、板块候选筛选：读取 `../stock-pool-management/SKILL.md`。
- 日内分时 T 监控、已有持仓正 T/反 T 信号：读取 `../intraday-t-monitoring/SKILL.md`。
- 盘前/盘中/心理/政策/个股案例笔记沉淀：读取 `../intraday-note-archive/SKILL.md`。
- 主升判断、市场阶段、主线识别、主线股票候选、逃顶风险：读取 `../main-uptrend-decision/SKILL.md`。
- 尾盘隔夜超短、更新市场、尾盘选股、隔夜模型回测：读取 `../tail-close-overnight-strategy/SKILL.md`。
- 交易模型解释、审计、回测、技术指标、失败原因沉淀：读取 `../trading-model-library/SKILL.md`。
- 行情数据、知兔接口、实时行情、财务表、对子数测试：读取 `../zhitu-market-data/SKILL.md`。
- 网站生成、复盘/盘前页面、首页数据、情绪日历：读取 `../review-site-builder/SKILL.md`。
- 市场云图、大盘云图、行业热力图、市场宽度可视化：读取 `../market-heatmap/SKILL.md`。
- JoinQuant 策略移植、回测/模拟代码、JoinQuant API 约束：读取 `../joinquant-strategy-export/SKILL.md`。
- 开源项目评估、吸收、`.github/` 项目对比和接入边界：读取 `../open-source-integration/SKILL.md`。
- 复盘/个股分析全链路重构、数据源回退、任务队列、诊断流：读取 `../daily-analysis-pipeline/SKILL.md`。
"""

SKILLS["deployment-recovery"]["scripts"] = [
    "`ops/scripts/check-encoding.ps1`：部署、迁移、恢复、中文文案修改或编码问题排查后运行。",
    "`ops/scripts/localize_skill_entries.py`：仅在恢复或重建 3.0 Skill 入口中文说明时运行；普通部署不需要运行。",
    "`ops/scripts/localize_skill_references.py`：仅在恢复或重建 3.0 Skill 参考文档、任务清单和注册表索引时运行；普通部署不需要运行。",
]
SKILLS["deployment-recovery"]["scenarios"] = "适用于迁移电脑、重装环境、恢复仓库、审计路径和发布前部署检查；恢复后若发现中文乱码、问号替代、Skill 说明变回英文模板或注册表索引陈旧，先运行对应运维脚本，再执行健康检查。"

SKILLS["project-maintenance"]["workflow"] = [
    "确认本任务是由 `skill-asset-registry` 路由到项目维护类；如果尚未经过 `skill-asset-registry`，先回到 `skill-asset-registry` 做任务分类。",
    "读取本 Skill，再按需要读取 `references/maintenance-runbook.md`。",
    "优先运行只读或低风险巡检命令；确认问题后再修改脚本、配置或 Skill 文案。",
    "涉及 Skill 文案、参考文档或注册表时，确认主任务是否应回到 `skill-asset-registry` 的资产治理流程；本 Skill 只负责维护巡检和项目级脚本调用。",
    "维护完成后至少运行编码巡检和后端健康检查；涉及前端时再运行前端构建或启动验证。",
]
SKILLS["project-maintenance"]["rules"].extend([
    "本 Skill 不取代 `skill-asset-registry` 的总入口职责；所有任务仍先由 `skill-asset-registry` 路由。",
    "项目维护和业务分析分开；本 Skill 不生成复盘、选股、盘前策略或交易建议。",
])
SKILLS["project-maintenance"]["scripts"] = [
    "`ops/scripts/check-encoding.ps1`：编码巡检。修改中文文案、Skill、参考文档、启动脚本或发现乱码/问号替代后运行。",
    "`ops/scripts/healthcheck.ps1`：后端健康检查。后端打不开、接口异常、部署恢复或维护收尾时运行。",
    "`ops/scripts/bootstrap.ps1`：环境初始化和依赖恢复。新机器、依赖缺失或启动链路异常时运行。",
    "`ops/scripts/start-xiaoxie.ps1`：启动 3.0 后端和前端。用户打不开前端/后端时用于重启验证。",
    "`ops/scripts/localize_skill_entries.py`：Skill 入口中文化治理。仅在维护 `SKILL.md` 和 `agents/openai.yaml` 时运行。",
    "`ops/scripts/localize_skill_references.py`：Skill 参考文档、任务清单和注册表索引中文化治理。仅在维护 references、task_manifest 和 registry 索引时运行。",
    "`data/skills/current/_shared/scripts/govern_skill_assets.py`：Skill 资产治理和注册表生成。新增、合并、拆分或审计 Skill 后运行。",
]
SKILLS["project-maintenance"]["references"] = [
    "`references/maintenance-runbook.md`",
    "`../skill-asset-registry/SKILL.md`",
    "`../deployment-recovery/SKILL.md`",
    "`../../../../README.md`",
    "`../../../workspace/WORKSPACE.md`",
]


def list_items(items: list[str]) -> str:
    if not items:
        return "- 无固定脚本；按参考资料和用户任务执行。\n"
    return "".join(f"- {item}\n" for item in items)


def discover(skill_id: str, subdir: str) -> list[str]:
    base = ROOT / skill_id / subdir
    if not base.exists():
        return []
    return [f"`{p.relative_to(ROOT / skill_id).as_posix()}`" for p in sorted(base.rglob("*")) if p.is_file()]


def render(skill_id: str, data: dict[str, object]) -> str:
    scripts = data["scripts"] or discover(skill_id, "scripts")
    references = data["references"] or discover(skill_id, "references")
    extra_sections = data.get("extra_sections", "")
    if extra_sections:
        extra_sections = str(extra_sections).rstrip() + "\n\n"
    return f"""---
name: {skill_id}
description: {data['description']}
---

# {data['title']}

## 中文功能摘要

- {data['summary']}

## 工作流

{list_items(data['workflow'])}
## 规则

{list_items(data['rules'])}
{extra_sections}
## 输入

- {data['inputs']}

## 输出

- {data['outputs']}

## 脚本

{list_items(scripts)}
## 参考资料

{list_items(references)}
## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- {data['scenarios']}

## 资产治理字段

- id: {skill_id}
- name: {skill_id}
- title: {data['title']}
- summary: {data['summary']}
- purpose: {data['description']}
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- usageScenarios: 见 `## 适用场景`
- status: active
- maintainerNotes: 后续新增或修改 Skill 时，用户可见说明默认使用中文；`name`、路径、脚本名、API 名、字段名和专有名词按原样保留。
"""


def write_agents(skill_id: str, data: dict[str, object]) -> None:
    path = ROOT / skill_id / "agents" / "openai.yaml"
    if not path.exists():
        return
    old = path.read_text(encoding="utf-8-sig")
    if old.lstrip().startswith("metadata:"):
        text = (
            "metadata:\n"
            f"  display_name: \"{data['title']}\"\n"
            f"  short_description: \"{data['summary']}\"\n"
            f"  default_prompt: \"使用 {data['title']}，按小蟹 3.0 的中文规则完成任务。\"\n"
        )
    elif "display_name:" in old or "short_description:" in old:
        text = (
            f"display_name: \"{data['title']}\"\n"
            f"short_description: \"{data['summary']}\"\n"
            f"default_prompt: \"使用 {data['title']}，按小蟹 3.0 的中文规则完成任务。\"\n"
        )
    else:
        text = f"name: {skill_id}\ndescription: {data['summary']}\nversion: 0.1.0\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    for skill_id, data in SKILLS.items():
        path = ROOT / skill_id / "SKILL.md"
        path.write_text(render(skill_id, data), encoding="utf-8", newline="\n")
        write_agents(skill_id, data)
    print(f"localized {len(SKILLS)} skill entries")


if __name__ == "__main__":
    main()
