---
name: llm-integration
description: 用于小蟹 3.0 共享 LLM 接入治理：维护 OpenAI-compatible 配置、密钥边界、调用契约、JSON 输出校验、业务兜底、状态标记和跨业务复用。Use when configuring LLM, adding LLM to news, premarket, review, single-stock analysis, reports, task center workflows, or troubleshooting LLM failures.
---

# LLM 接入治理

## 核心目标

- 把 LLM 从单一新闻模块中抽离为 3.0 共享基础能力，避免每个业务重复写配置、密钥处理、请求格式和失败兜底。
- 默认支持 OpenAI-compatible 网关，包括官方 OpenAI、Codex 中转站、sub2api 类转发服务和其他兼容 `/chat/completions` 或 `/responses` 的服务。
- 所有业务必须先有本地规则或确定性 baseline，再让 LLM 增强表达、解释、归纳和结构化输出；LLM 失败不得阻断主链路。
- LLM 输出只能作为解读层、摘要层、报告层或辅助判断层，不得覆盖事实字段，不得生成自动交易命令或无条件买卖建议。

## 必读引用

- 配置 LLM、切换模型、接入中转站或排查 Key/URL/模式时，读取 `references/configuration.md`。
- 给新闻、盘前、复盘、个股分析、报告生成等业务接入 LLM 时，读取 `references/consumer-contract.md`。
- 处理超时、限流、JSON 失败、密钥泄漏风险、成本控制和审计状态时，读取 `references/safety-and-operations.md`。
- 新闻情报雷达使用 LLM 时，同时读取 `../news-intelligence/references/llm-reading.md`，那里只保留新闻业务特有字段和提示词边界。

## 标准接入流程

1. 先确认业务是否真的需要 LLM：事实采集、去重、行情计算、数据入库优先用确定性代码完成。
2. 为业务定义输入白名单：只发送标题、摘要、结构化字段、规则 baseline、验证信号和必要上下文。
3. 为业务定义输出 JSON schema：字段固定、枚举固定、分数范围固定、缺字段有兜底。
4. 把用户长期配置统一写入 `config/config.local.json`；代码、Skill、文档和示例文件只保留默认值、字段说明和读取逻辑，不写用户私有配置。
5. 通过共享配置读取 `llm` 节点；`XIAOXIE3_LLM_*` 环境变量只用于临时测试或排障覆盖，不作为长期配置入口，不在业务代码里硬编码 Key、模型或中转站地址。
6. 调用前生成规则 baseline；调用失败、超时、非 JSON、字段非法时写入 baseline，并把状态标记为缺配置、超时、失败或规则兜底。
7. 写入可审计状态：至少记录 provider mode、model、generated_by、llm_status、错误摘要和是否使用兜底。
8. 在前端或报告中显式区分事实来源、规则结果和 LLM 解读。

## 共享契约

- 配置来源：用户长期配置统一放在 `config/config.local.json`；`XIAOXIE3_LLM_*` 环境变量仅用于临时覆盖和排障。
- 支持模式：`chat_completions` 与 `responses`。
- 当前配置字段：`base_url/api_key/model/api_mode/news_limit/news_concurrency/news_min_priority/timeout_seconds`。后续其他业务新增 limit 时应扩展为业务级字段，避免滥用 `news_limit`。
- 推荐输出：业务模型字段 + `generated_by` + `llm_status` + `llm_model` + `fallback_reason`。
- 禁止发送：API Key、token、`config.local.json`、`token.json`、用户账户隐私、大篇幅付费正文、未脱敏持仓明细。

## 中文功能摘要

统一管理小蟹 3.0 的 LLM 接入方式、配置优先级、OpenAI-compatible 网关模式、业务输出契约、安全边界、失败兜底、状态审计和跨业务复用规范。

## 输入

- `config/config.local.json` 中的 `llm` 配置。
- `XIAOXIE3_LLM_BASE_URL`、`XIAOXIE3_LLM_API_KEY`、`XIAOXIE3_LLM_MODEL`、`XIAOXIE3_LLM_API_MODE`、`XIAOXIE3_LLM_TIMEOUT` 等临时环境变量覆盖。
- 业务模块提供的结构化输入、规则 baseline、输出 schema 和安全边界。
- 已有后端配置模型：`apps/backend/xiaoxie3/config.py`。
- 已有新闻 LLM 调用实现：`apps/backend/xiaoxie3/news_llm.py`。

## 输出

- 可复用的 LLM 配置和接入规范。
- 业务侧 JSON schema、提示词约束、兜底策略和状态字段建议。
- LLM 调用排障步骤、成本控制建议和安全注意事项。
- 供新闻、盘前、复盘、个股分析和报告业务引用的共享 Skill 文档。

## 依赖

- 后端配置：`apps/backend/xiaoxie3/config.py`。
- 本地配置样例：`config/config.example.json`。
- 业务消费方：`news-intelligence`、`premarket-trading-plan`、`daily-review-report`、`single-stock-analysis` 等。
- Skill 注册表：`skill-asset-registry`。

## 适用场景

- 配置 Codex 中转站、sub2api、OpenAI 官方或其他 OpenAI-compatible LLM。
- 给新闻情报、盘前策略、复盘报告、个股分析、任务中心新增 LLM 解读。
- 统一 LLM JSON 输出、失败兜底、状态标记和前端显示口径。
- 排查 LLM 缺配置、URL 错误、模式错误、429 限流、超时、非 JSON 和字段校验失败。
- 审核业务是否错误地把 LLM 输出当成事实或交易命令。

## 资产治理字段

- id: llm-integration
- name: llm-integration
- title: LLM 接入治理
- summary: 统一管理小蟹 3.0 的 LLM 接入方式、配置优先级、OpenAI-compatible 网关模式、业务输出契约、安全边界、失败兜底、状态审计和跨业务复用规范。
- purpose: 用于小蟹 3.0 共享 LLM 接入治理：维护 OpenAI-compatible 配置、密钥边界、调用契约、JSON 输出校验、业务兜底、状态标记和跨业务复用。Use when configuring LLM, adding LLM to news, premarket, review, single-stock analysis, reports, task center workflows, or troubleshooting LLM failures.
- category: 基础能力
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: llm-integration/references/configuration.md; llm-integration/references/consumer-contract.md; llm-integration/references/safety-and-operations.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: llm, openai-compatible, config, json, fallback, governance
- maintainerNotes: 不得记录或输出真实 API Key；业务接入必须有规则兜底、JSON 校验和可审计状态。

