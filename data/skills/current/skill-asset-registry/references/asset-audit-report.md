# Skill 资产治理审计报告

- 生成时间：2026-09-09T17:25:11
- Skill 总数：34
- 脚本总数：57
- 文档总数：111
- 重复引用：30
- 孤儿 Skill：17
- 治理前缺少模板字段 Skill：1
- 治理后缺少模板字段 Skill：0

## 重复引用分类

| Skill | 资源 | 次数 | 分类 | 处理 |
| --- | --- | --- | --- | --- |
| daily-review-report | _shared/references/base-tags.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| eastmoney-market-data | eastmoney-market-data/references/eastmoney-data-source.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| eastmoney-market-data | market-data-source-router/references/data-source-capability-map.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| intraday-note-archive | _shared/references/base-tags.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-crowding-monitor | market-crowding-monitor/references/crowding-model.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-crowding-monitor | market-data-source-router/references/data-source-capability-map.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-crowding-monitor | market-crowding-monitor/references/data-contract.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-crowding-monitor | market-crowding-monitor/references/watchlist-on-demand.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-crowding-monitor | market-crowding-monitor/references/theme-leadership-calendar.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-crowding-monitor | tushare-market-data/references/tushare-data-source.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-crowding-monitor | market-crowding-monitor/references/operations.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-data-source-router | market-data-source-router/references/data-source-capability-map.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-data-source-router | zhitu-market-data/references/zhitu-api-map.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-data-source-router | tushare-market-data/references/tushare-data-source.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-data-source-router | eastmoney-market-data/references/eastmoney-data-source.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-emotion-indicator | market-emotion-indicator/references/emotion-architecture.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-emotion-indicator | market-emotion-indicator/references/risk-opportunity-position-model.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-event-calendar | market-event-calendar/references/event-policy.md | 3 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-event-calendar | market-event-calendar/references/calendar-contract.md | 3 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-pass-line | market-pass-line/references/methodology.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| market-pass-line | market-pass-line/references/data-contract.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| news-intelligence | premarket-trading-plan/references/news-scope.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| news-intelligence | zhitu-market-data/references/data-source-map.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| premarket-trading-plan | premarket-trading-plan/references/report-structure.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| premarket-trading-plan | premarket-trading-plan/references/forecast-workflow.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| project-maintenance | project-maintenance/references/maintenance-runbook.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| review-poster-generator | _shared/references/base-tags.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| skill-asset-registry | _shared/references/task_manifest.json | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| tushare-market-data | tushare-market-data/references/tushare-data-source.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |
| tushare-market-data | market-data-source-router/references/data-source-capability-map.md | 2 | 重复引用 | 同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。 |

## 孤儿 Skill 分类

| Skill | 分类 | 状态 | 原因 |
| --- | --- | --- | --- |
| daily-analysis-pipeline | standalone-utility | active | 工具/基础设施类 Skill，可独立调用。 |
| deployment-recovery | standalone-utility | active | 工具/基础设施类 Skill，可独立调用。 |
| eastmoney-market-data | standalone-utility | active | 工具/基础设施类 Skill，可独立调用。 |
| intraday-note-archive | needs-review | needs-review | 未发现稳定上游入口，需要人工确认是否接入主流程。 |
| joinquant-strategy-export | standalone | active | 场景型 Skill，可能不在固定任务链路中。 |
| llm-integration | standalone-utility | active | 工具/基础设施类 Skill，可独立调用。 |
| market-data-source-router | standalone-utility | active | 工具/基础设施类 Skill，可独立调用。 |
| open-source-integration | standalone-utility | active | 工具/基础设施类 Skill，可独立调用。 |
| project-maintenance | needs-review | needs-review | 未发现稳定上游入口，需要人工确认是否接入主流程。 |
| repository-git-workflow | standalone-utility | active | 工具/基础设施类 Skill，可独立调用。 |
| review-poster-generator | needs-review | needs-review | 未发现稳定上游入口，需要人工确认是否接入主流程。 |
| stock-pool-management | standalone | active | 场景型 Skill，可能不在固定任务链路中。 |
| strategy-report-workflow | needs-review | needs-review | 未发现稳定上游入口，需要人工确认是否接入主流程。 |
| trading-model-library | needs-review | needs-review | 未发现稳定上游入口，需要人工确认是否接入主流程。 |
| tushare-market-data | standalone-utility | active | 工具/基础设施类 Skill，可独立调用。 |
| vocechat-bot-maintenance | needs-review | needs-review | 未发现稳定上游入口，需要人工确认是否接入主流程。 |
| zhitu-market-data | standalone-utility | active | 工具/基础设施类 Skill，可独立调用。 |

## 高风险改动点

- 未移动文件。
- 未删除 Skill、脚本或文档。
- 仅补齐缺失模板字段，并生成 registry/index 文件。
- 跨 Skill 共享资产登记为 shared，不作为错误删除。
