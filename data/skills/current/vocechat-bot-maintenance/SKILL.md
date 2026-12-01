---
name: vocechat-bot-maintenance
description: 用于配置、开发、接入、排障和回滚小蟹 3.0 的 VoceChat bot 五段式市场摘要推送链路；当需要修改频道推送、机器人客户端、定时消息、market-daily 摘要、Markdown/文本发送、失败重试、本地配置、测试或维护文档时使用。必须避免推送个股买卖指令、策略结论和复盘正文。
---

# VoceChat Bot 维护

## 功能摘要

- 维护 VoceChat bot 的五段式市场摘要、推送任务、消息格式和重试逻辑。
- 默认使用 `apps/backend/xiaoxie3/bot_digest.py` 生成 `market-daily` 摘要。
- 当前栏目为宏观数据、指数情绪、拥挤度前 5、领跌领涨；宏观数据内包含及格收益率、风险机遇与建议仓位、大盘拥挤度。指数情绪内的机遇值/风险值按情绪大盘页面 ARBR 时间线的风险线/机遇线口径计算。
- 指数情绪判断必须复用后端 `market-emotion-trend-stage-v1`：综合行展示统一阶段，三大指数行按统一结果中的方向展示升温、降温或震荡；禁止在 `bot_digest.py` 按绝对分值另算趋势。
- `market-daily` 正式模板固定为四段 Markdown：宏观数据、指数情绪、拥挤度前 5、领跌领涨；指数情绪与拥挤度、领跌领涨使用表格，宏观数据使用文本。
- 市场宽度栏目展示涨/平/跌数量、今日及格收益率、数据覆盖和有效状态。及格线沿用市场监控模块的实时口径；状态为数据不足或过期时必须原样显示，不得补造数值。
- 定时任务由 `task_center.py` 登记，`scheduler.py` 按 `vocechat.push_times` 生效。

## 输入

- VoceChat base URL、API Key、频道 `group_id`、推送时间段。
- `market_monitor`、`market_crowding`、`theme_leadership` 返回的结构化市场数据。
- 现有 scheduler / task center / notification 结构。

## 输出

- 可运行的 VoceChat 市场摘要推送任务。
- 可复用的 dry-run、配置检查、错误日志和单元测试。
- 接入说明、回滚说明、维护说明。

## 依赖

- `project-maintenance/references/maintenance-runbook.md`
- `vocechat-bot-maintenance/references/vocechat-bot-maintenance.md`

## 适用场景

- 新增或修改 VoceChat 市场摘要推送。
- 修改推送时间、频道、摘要字段或重试策略。
- 排查 401/403、404、415、429、超时和消息重复。
- 回滚 bot 接入或关闭定时推送。

## 工作方式

1. 先检查本地配置，再做 dry-run。
2. 修改摘要字段时优先改 `bot_digest.py`，不要从复盘文件截取正文。
3. 调整消息发送时只改 `vocechat_push.py` 或 `vocechat_client.py`。
4. 调度仍由 `scheduler.py` / `task_center.py` 负责。
5. 正式模板试发使用 `python -m xiaoxie3.vocechat_push --date YYYY-MM-DD`，不要用 PowerShell 管道直接传中文正文。
6. 自定义 Markdown 试发先保存为 UTF-8 文件，再用 `python -m xiaoxie3.vocechat_push --markdown-file <path>`。
7. VoceChat 只接受 `text/markdown` / `text/plain`，不要给 Content-Type 追加 `charset=utf-8`，否则会返回 415。
8. 改动后补测试，至少覆盖配置检查、dry-run、发送请求和四个推送时间槽。

## 边界

- 不要把密钥写进仓库示例配置。
- 不要新增与 VoceChat 无关的调度重构。
- 不要输出个股买卖指令、复盘正文或策略结论。

## 资产治理字段

- id: vocechat-bot-maintenance
- name: vocechat-bot-maintenance
- title: VoceChat Bot 维护
- summary: 用于配置、开发、接入、排障和回滚小蟹 3.0 的 VoceChat bot 五段式市场摘要推送链路；当需要修改频道推送、机器人客户端、定时消息、market-daily 摘要、Markdown/文本发送、失败重试、本地配置、测试或维护文档时使用。必须避免推送个股买卖指令、策略结论和复盘正文。
- purpose: 用于配置、开发、接入、排障和回滚小蟹 3.0 的 VoceChat bot 五段式市场摘要推送链路；当需要修改频道推送、机器人客户端、定时消息、market-daily 摘要、Markdown/文本发送、失败重试、本地配置、测试或维护文档时使用。必须避免推送个股买卖指令、策略结论和复盘正文。
- category: 项目维护
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: vocechat-bot-maintenance/references/vocechat-bot-maintenance.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 项目维护, needs-review
- maintainerNotes: needs-review

