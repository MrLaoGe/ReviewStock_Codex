# 恢复检查清单

## 文件恢复

1. 从主仓库恢复 `data/skills/current/`。
2. 不恢复历史归档或旧逻辑快照作为活动规则。
3. 确认每个包含 `SKILL.md` 的目录都已恢复。
4. 确认核心 Skill 存在：`daily-review-report`、`premarket-trading-plan`、`intraday-note-archive`、`single-stock-analysis`、`stock-pool-management`、`review-site-builder`、`zhitu-market-data`、`trading-model-library`、`tail-close-overnight-strategy`、`joinquant-strategy-export`。
5. 确认 `data/workspace/docs/plan_backups/` 存在，并优先查看最新 `latest-plan-backup-manifest.json` 找回当前计划进度和参考资料。

## token 规则

1. 真实 token 只放本地。
2. 不把 token 放入 `workspace/data/`。
3. 不在日志、报告、Git 提交或生成文档中打印真实 token。
4. `token.example.json` 只作为结构参考。

## 验证

在复盘、选股、网站生成或 Git 工作前，运行 3.0 健康检查和必要任务校验。
