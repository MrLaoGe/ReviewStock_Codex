# 宝妈指数部署与维护

## 模块边界

宝妈指数是独立的 `mom_index` 领域模块，数据库位于 `data/runtime/mom_index/mom_index.duckdb`。第一版只启用东方财富股吧，输出只用于散户情绪和题材传播观察，不进入仓位、风险指数、AR/BR 或交易评分。

`.github/mom-index` 原项目完整保留。其固定代理、反检测、模拟数据、小红书采集器和回退逻辑不删除，也不作为正式模块的运行时依赖；未来重新启用必须通过独立适配器、显式配置和单独验收。

## 首次部署

```powershell
cd E:\ReviewStock_Codex
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\bootstrap.ps1
python -m compileall -q apps\backend\xiaoxie3\mom_index
```

启动前端和后端后，打开“宝妈指数”，搜索题材名称、板块代码或股吧URL。确认候选板块及成分预览后再添加，最多启用20个题材。添加题材不会删除历史；删除是软停用，重新添加同一板块会恢复原时间序列。

## 手动执行

```powershell
python data\skills\current\mom-index-observer\scripts\run_mom_index.py membership
python data\skills\current\mom-index-observer\scripts\run_mom_index.py collect
python data\skills\current\mom-index-observer\scripts\run_mom_index.py llm
python data\skills\current\mom-index-observer\scripts\run_mom_index.py weekly
python data\skills\current\mom-index-observer\scripts\run_mom_index.py cleanup
```

任务中心注册了：

- `mom-index-membership-daily`：每天 `00:01` 更新题材与Top 5热门股成员版本。
- `mom-index-hourly-collect`：每天 `00:05` 至 `23:05` 每小时采集帖子、正文和评论。
- `mom-index-hourly-llm`：每天 `00:15` 至 `23:15` 每小时处理LLM队列。
- `mom-index-weekly-rollup`：每周一 `00:30` 固化上一周周榜。

采集和LLM任务包括周末和节假日。无启用题材时任务为成功但无观察目标；部分来源失败为部分成功；全部来源失败才为失败。

## 采集节奏配置

宝妈指数的东方财富采集节奏在 `config/config.local.json` 的 `mom_index` 段配置；没有本地配置时使用 `config/config.example.json` 的默认值。修改后需要重启后台进程，让新的服务实例重新读取配置。

关键参数：

- `quiet_hours_enabled`、`quiet_start_hour`、`quiet_end_hour`：默认 `22:00` 至次日 `07:00` 静默，不请求东方财富。
- `eastmoney_min_interval_seconds`、`request_jitter_*`：单次请求的基础间隔和随机抖动。
- `burst_pause_every_requests`、`major_pause_every_requests` 及对应 `*_pause_*`：连续请求中的小暂停和大暂停。
- `topic_gap_*`：多个观察题材串联采集时，题材之间的动态间隔。
- `source_gap_*`：同一题材下板块股吧与 Top 5 个股股吧之间的动态间隔。
- `eastmoney_source_cooldown_seconds`：单个来源触发验证页后的冷却时间；冷却期内只停止该来源，不影响其他来源继续串联采集。
- `auto_recovery_enabled`、`auto_recovery_cooldown_minutes`、`auto_recovery_max_sources_per_topic`：验证页停源后的自动试探恢复。默认每个题材每轮最多试探2个来源，且来源距离上次尝试至少180分钟；试探成功则恢复，失败则继续停源等待下一轮。

这些配置只用于降低请求频率、拉开节奏和保留最后有效数据；正式模块不启用代理、浏览器指纹伪装、Playwright stealth 或反检测绕过。

## 数据质量与故障

- 验证页或结构变化出现后，适配器停止该来源，不使用代理或反检测绕过。
- 连续失败三次的来源会进入审计告警；页面继续展示最后有效快照并标记过期或部分可用。
- 24小时有效线程少于20条时显示“样本不足”，不是用0代替。
- 东方财富返回无标题或无正文的帖子不进入正式证据和样本；来源结果会记录不完整数量并显示为部分采集，避免把不完整信息计入指数。
- 正式题材必须覆盖题材股吧和至少两只热门股股吧；来源缺失会降低覆盖率。
- LLM未配置或解析失败时规则分继续工作，队列保留并显示降级状态。
- 正文、评论和匿名作者哈希保留90天；聚合快照、成员历史和方法版本长期保存。

## 调度排障

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\get-task-scheduler-status.ps1 -Full
Invoke-RestMethod http://127.0.0.1:8130/api/mom-index/runs
```

若修改任务配置，检查 `/api/tasks` 中的 `enabled`、时间段和星期过滤。单个任务可在任务中心手动运行，手动执行不改变正式调度配置。

## 方法升级与回滚

词典、权重、阈值或公式变化必须发布新的 `method_version`，并新增固定样本测试。旧版本快照不能被重写。上线前至少影子运行7天，满足采集成功率90%、重复计分为0、LLM结构化成功率98%、候选内容两小时覆盖率80%的门槛。

回滚时停用四个 `mom-index-*` 任务并隐藏页面入口，保留DuckDB和历史快照。恢复时先执行编译、单元测试、固定HTML解析测试，再恢复任务；不得影响其他小蟹模块。
