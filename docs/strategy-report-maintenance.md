# 三段式策略报告维护手册

## 业务链

同一交易日使用统一命题 ID：

1. `09:05` 盘前决策报告提出 `P1-P7` 命题。
2. `10:00`、`11:30`、`14:00` 盘中报告只更新命题状态和证据。
3. `15:15` 盘后初版结算当前可用数据。
4. `19:30` 盘后终版补齐晚间数据并输出加权准确率和失败标签。

正式文件位于 `data/workspace/outputs/strategy_reports/YYYY-MM-DD/`。JSON 是 API 和页面的正式数据源，Markdown 是阅读副本。

## 手动执行

```powershell
cd E:\ReviewStock_Codex
python data\skills\current\strategy-report-workflow\scripts\generate_strategy_report.py --stage premarket --dry-run
python data\skills\current\strategy-report-workflow\scripts\generate_strategy_report.py --stage premarket
python data\skills\current\strategy-report-workflow\scripts\generate_strategy_report.py --stage intraday --snapshot 1130
python data\skills\current\strategy-report-workflow\scripts\generate_strategy_report.py --stage postmarket --snapshot final
```

`--date YYYY-MM-DD` 可指定交易日。相同日期、阶段和快照重复执行会覆盖同名 JSON/Markdown，不删除其他快照。

## 数据与降级

- 市场事实来自统一市场监控、情绪、热力图、新闻雷达和本地股票池。
- 新闻读取使用当前正式来源，不在报告任务内新增外部抓取。
- 任一数据块失败时继续生成报告，并在 `data_quality` 标记缺失、回退和置信度。
- 确定性规则负责命题状态和盘后评分；LLM不可覆盖事实字段或补造缺失数据。

## API

- `GET /api/reports/strategy`：保留旧索引字段，并返回按日期聚合的 `days`。
- `GET /api/reports/strategy?date=YYYY-MM-DD`：筛选交易日。
- `GET /api/reports/strategy/detail?report_id=...`：读取结构化新报告或历史报告正文。

历史 `premarket`、`midday`、`decision_system`、`daily_reviews`、`nightly` 只读映射到盘前、盘中、盘后三类，不批量改写。

## 验证

```powershell
python -m unittest discover -s apps\backend\tests -v
python -m compileall -q apps\backend\xiaoxie3
python data\skills\current\_shared\scripts\verify.py
cd apps\frontend
npm.cmd run build
```

验收时检查命题 ID 是否贯穿三阶段、盘中快照顺序、盘后评分分母、历史报告映射、详情接口以及移动端表格横向滚动。
