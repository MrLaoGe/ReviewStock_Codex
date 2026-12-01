# 小蟹决策 Workspace 文档

这里沉淀非核心说明、迁移记录和业务辅助文档。正式运行规则以 `README.md`、`data/workspace/WORKSPACE.md` 和 `data/skills/current/` 为准。

## 使用边界

- Skill 规则在 `data/skills/current/`。
- 业务工作区在 `data/workspace/`。
- API token 在 `config/token.json`，不得输出真实 token。
- 股票池在 `data/stock/review_stock_pool.xlsx`。
- 行情缓存在 `data/workspace/data/daily_data/`。
- 盘前与盘中输入在 `data/workspace/inputs/`。
- 复盘、选股、策略图输出在 `data/workspace/outputs/`。
- 一级网页入口在 `index.html`，网站资源在 `data/workspace/site/`。

## 开发规则

- 新脚本通过 `data/workspace/WORKSPACE.md` 或 3.0 仓库特征定位路径。
- 可复用脚本只放入 `data/skills/current/<skill-name>/scripts/`。
- 不新增旧路径快捷入口。
- 不把选股结果默认写进 `daily_reviews`。
