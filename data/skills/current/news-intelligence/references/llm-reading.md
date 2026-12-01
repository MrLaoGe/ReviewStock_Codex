# 新闻 LLM 解读

## 定位

新闻模块是 `llm-integration` 的第一个消费方，不是 LLM 配置的主维护入口。通用配置、OpenAI-compatible 网关、Codex 中转站、sub2api、密钥边界、失败兜底和运维排障统一读取 `../llm-integration/references/configuration.md`、`../llm-integration/references/consumer-contract.md`、`../llm-integration/references/safety-and-operations.md`。

本文件只记录新闻情报雷达的业务特有要求。

## 目标

LLM 只做“投资者可读解读增强”，不做事实源，不做自动交易。它应把新闻事件转成观察框架：

- `impact_path`：影响路径，例如收入、利润率、估值、风险、情绪、资金、主线扩散。
- `affected_targets`：可能受益/受损对象，例如板块、产业链环节、股票代码、风险暴露方。
- `evidence`：来源、发布时间、分类、关联标的等证据。
- `watch_conditions`：后续观察条件。
- `invalid_conditions`：逻辑失效条件。
- `actionability`：由规则评分映射为 `高优先级跟踪`、`需要确认`、`仅观察`，LLM 不得改写。
- `investor_note`：面向投资者的速读提醒。
- `risk_score/catalyst_score/priority_score`：0-100 分，由确定性规则生成并作为排序唯一真值。

## 新闻输入白名单

只发送轻量结构化信息：

- 标题、摘要前 800 字、来源、来源等级、发布时间。
- 新闻类型、范围、情绪方向、置信度、市场状态。
- 关联股票、关联板块、标签。
- 规则 baseline 和 guardrails。

不得发送：

- API Key、token、`config.local.json`、`token.json`。
- 大篇幅付费正文或需要登录授权的全文。
- 用户账户、持仓明细、个人隐私。

## 新闻调用策略

- 先由 `news_radar.py` 生成规则 baseline。
- 只把达到 `llm.news_min_priority` 的新闻送入 LLM；该阈值从本地配置读取，不在代码或文档中固化用户值。
- 单轮最大条数由共享配置里的 `llm.news_limit` 控制，默认 8，最高 30。
- 并发数由共享配置里的 `llm.news_concurrency` 控制，默认 16，最高 20；SQLite 写入仍在主流程统一完成。
- 低置信度、无股票/板块映射、缺少事件词、过旧且低优先级的新闻不送 LLM，保留规则兜底。
- 已有 `generated_by=llm` 的事件不重复消耗。
- LLM 缺配置、超时、HTTP 异常、非 JSON 或字段校验失败时，写入规则兜底，不阻断新闻同步。

## 新闻提示词边界

系统提示词必须要求：

- 只输出 JSON。
- 不输出买卖命令。
- 必须包含 `impact_path/affected_targets/evidence/watch_conditions/invalid_conditions/investor_note`。
- 不输出或改写 `actionability/risk_score/catalyst_score/priority_score`。
- 明确不要生成无条件买卖建议。

## 状态解释

- `LLM可用`：至少有一条事件成功生成 LLM 解读。
- `LLM缺配置，规则兜底`：Key 或 model 缺失。
- `LLM超时，规则兜底`：中转站或模型响应超过超时。
- `LLM失败，规则兜底`：HTTP 错误、非 JSON、字段解析失败或其他异常。
- `规则兜底`：没有进入 LLM 的事件或无需 LLM 的事件。

## 维护注意事项

- 不要让新闻模块私有化通用 LLM 规则；配置、模式、密钥、错误处理的通用说明归 `llm-integration`。
- 不要把 LLM 输出直接当作事实；原始来源、公告链接和发布时间必须可追踪。
- 不要让 LLM 改写 `source/url/publish_time/title`。
- 如果盘前、复盘、个股分析也开始接入 LLM，应优先抽出共享后端客户端，再让 `news_llm.py` 退化为新闻业务 prompt 和 schema。
