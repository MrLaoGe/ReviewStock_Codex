# 部署路径契约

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
