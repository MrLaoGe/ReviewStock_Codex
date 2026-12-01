# 新闻板块维护手册

## 常用命令

在 `E:\ReviewStock_Codex\3.0` 下执行：

```powershell
python data\skills\current\_shared\scripts\task.py news-sync
python data\skills\current\news-intelligence\scripts\reindex_news_events.py --dry-run
python data\skills\current\_shared\scripts\task.py news-reindex
python data\skills\current\_shared\scripts\verify.py
```

后端编译：

```powershell
cd E:\ReviewStock_Codex\apps\backend
python -m compileall xiaoxie3
```

前端构建：

```powershell
cd E:\ReviewStock_Codex\apps\frontend
cmd /c npm run build
```

启动服务：

```powershell
E:\ReviewStock_Codex\start-xiaoxie.bat
```

默认地址：

- 后端：`http://127.0.0.1:8130`
- 前端：`http://127.0.0.1:5173`
- JSON 健康检查：`http://127.0.0.1:8130/api/health`
- 新闻雷达：`http://127.0.0.1:8130/api/news/radar`

## 完整链路验收

1. 读取配置时不要打印 Key，只输出 `api_key_set=true/false`。
2. 运行 `python -m compileall xiaoxie3`。
3. 跑一条 LLM smoke test，确认 `status=可用`、`generated_by=llm`。
4. 运行 `python data\skills\current\_shared\scripts\task.py news-sync`。
5. 检查 stdout：`status=PASS`、`event_count>0`、`radar_events>0`、`radar_topics>0`。
6. 检查 API：`/api/news/radar` 返回 `summary/topics/events/llm_status/source_status/source_state/source_message`，并验证 `sort=smart|latest`、`q` 和分页。
7. 检查 SQLite：`news_intel_events`、`news_intel_insights`、`news_intel_topics` 有数据。
8. 如果改了前端，运行 `cmd /c npm run build` 并在浏览器确认智能/最新排序、搜索、业务标签、分页、自动同步和分场景空状态。
9. 运行 `python data\skills\current\_shared\scripts\verify.py`。

## 配置变更规则

- 用户要求调整新闻同步或高/中优先级阈值时修改 `news` 节点；LLM 接入、条数、并发、超时、模型或中转站地址修改 `llm` 节点。
- 不把用户配置写入后端代码、前端代码、Skill 文档、任务脚本或 `config.example.json`；这些位置只维护读取逻辑、字段说明和安全默认值。
- 临时排障可以使用 `XIAOXIE3_LLM_*` 环境变量覆盖，但收口时要回写到 `config.local.json`，并说明环境变量覆盖已撤销或仅临时有效。
- 排查日志和回复中不要输出真实 Key，只输出是否已配置、模型名、模式、超时、条数、并发等非敏感状态。

## SQLite 快查

```powershell
cd E:\ReviewStock_Codex\3.0
@'
import sqlite3, json
conn = sqlite3.connect("runtime/xiaoxie3.sqlite3")
conn.row_factory = sqlite3.Row
for row in conn.execute("select generated_by, llm_status, count(*) c from news_intel_insights group by generated_by, llm_status"):
    print(dict(row))
print("events", conn.execute("select count(*) from news_intel_events").fetchone()[0])
print("topics", conn.execute("select count(*) from news_intel_topics").fetchone()[0])
conn.close()
'@ | python -
```

## 运行产物

- `runtime/news/latest.json`：最近一次规范化 `NewsEvent` 列表，作为审计和失败回退。
- `runtime/news/history/YYYY-MM-DD/HH-MM-SS.json`：按时间归档的新闻事件快照。
- `runtime/data_sources/news/latest.json`：原始新闻源路由快照。
- `runtime/data_sources/announcements/latest.json`：原始公告源路由快照。
- `runtime/xiaoxie3.sqlite3`：新闻情报雷达主持久层。
- `data/workspace/outputs/debug_outputs/task_runs.json`：任务运行日志。

这些文件可能包含运行缓存和大量新闻数据，提交前按仓库规则处理，不要把 token 或密钥写入任何产物。

## 常见问题

### LLM 显示缺配置

- 检查 `config/config.local.json` 的 `llm.api_key` 和 `llm.model`。
- 确认 `api_key` 不是占位符，例如 `sk-你的新Key`。
- 环境变量会覆盖配置文件，排查时检查 `XIAOXIE3_LLM_*`；长期修复仍写回 `config.local.json`。

### LLM 超时

- Responses 中转站建议 `timeout_seconds=45`。
- 降低 `news_limit` 可以减少同步耗时。
- 任务仍应成功，只是对应事件写入规则兜底。

### LLM HTTP 400/429/5xx

- 当前会做一次重试，并把脱敏响应体写入 `raw_payload_json`。
- 400 可能是中转站偶发、模型限制或 payload 格式变化；先重放单条事件验证。
- 429 或 5xx 多数是限流/服务波动；降低 `news_limit` 或稍后重试。

### 页面看不到最新 LLM 状态

- 后端代码变更后必须重启 8130 服务。
- 前端默认可能停在市场监控，需要切换到“新闻时报”。
- 用 `/api/news/radar` 先确认后端状态，再排查前端。

### 新闻来源为空

- 先查 `/api/data-sources/news` 和 `/api/data-sources/announcements`。
- 再查 `runtime/data_sources/news/latest.json` 和 `runtime/data_sources/announcements/latest.json`。
- 如果是公开源结构变动，修 provider；如果只是源短时失败，允许回退但必须标记过期。

### 公告链接不准确

- 公告类事件必须打开具体公告 URL，不得使用 `https://data.eastmoney.com/notices/` 这类泛首页。
- 修复时从 provider 原始字段中保留 `art_code/security_code`，拼到 `data.eastmoney.com/notices/detail/...`。

## 最近基线

2026-07-06 完整链路测试通过：

- `news-sync` PASS。
- `/api/news/radar` 返回 `LLM可用`。
- SQLite 中有 `generated_by=llm` 的成功解读。
- 前端新闻时报显示 `新闻情报雷达`、`LLM状态 / LLM可用`、主题卡、分页和自动同步状态。

后续维护以实际运行结果为准；如果基线过期，重新跑完整链路并更新本节。
