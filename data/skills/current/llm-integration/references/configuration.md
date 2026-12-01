# LLM 配置规范

## 配置优先级

1. 默认读取 `config/config.local.json`。
2. 如果设置了 `XIAOXIE3_CONFIG`，优先读取该路径。
3. 环境变量 `XIAOXIE3_LLM_*` 会覆盖文件中的 `llm` 节点，适合临时测试，不适合长期维护。
4. 如果本地配置不存在，系统会回退到 `config/config.example.json`，此时通常是未配置 LLM。

## 用户配置纪律

- 用户长期配置统一写入 `config/config.local.json`，包括中转站地址、模型名、Key、超时、新闻 LLM 条数、并发和优先级阈值。
- `config.example.json` 只维护默认字段和安全占位值，不写用户真实配置。
- 业务代码只读取配置模型，不把用户配置写死到 `config.py`、`news_llm.py`、脚本、前端或 Skill 文档。
- `XIAOXIE3_CONFIG` 和 `XIAOXIE3_LLM_*` 只用于临时测试、CI 或排障覆盖；如果用户要求“改配置”，默认修改 `config.local.json`。
- 不提交、不输出、不截图传播 `config.local.json` 中的真实 Key；排障说明只输出 `api_key_set=true/false` 这类布尔状态。

## 配置字段

```json
"llm": {
  "base_url": "https://api.openai.com/v1",
  "api_key": "",
  "model": "",
  "api_mode": "chat_completions",
  "news_limit": 8,
  "news_concurrency": 16,
  "news_min_priority": 55,
  "timeout_seconds": 45
}
```

- `base_url`：OpenAI-compatible 服务根地址。若服务实际接口是 `/v1/chat/completions` 或 `/v1/responses`，这里写到 `/v1`。
- `api_key`：本机私有 Key，只能放在 `config.local.json` 或环境变量中，不得写进 Skill、日志、截图说明或提交内容。
- `model`：模型名称。Codex 中转站或 sub2api 提供什么模型名，就按它的模型名填写。
- `api_mode`：`chat_completions` 或 `responses`。Codex 中转站若要求 Responses API，则填 `responses`。
- `news_limit`：当前新闻业务每轮最多送入 LLM 的事件数，默认 8，最高 30。后续其他业务不要直接复用这个名字，应新增业务自己的 limit 字段。
- `news_concurrency`：当前新闻业务 LLM 并发数，默认 16，最高 20；不要因为中转站可承受更高并发就把业务同步打满。
- `news_min_priority`：新闻进入 LLM 的最低优先级分，默认 55；低价值新闻保留规则兜底解读。
- `timeout_seconds`：单次请求超时，建议 30-60 秒；中转站慢时可放宽到 90 秒，但不要无限等待。

## 环境变量

- `XIAOXIE3_LLM_BASE_URL`
- `XIAOXIE3_LLM_API_KEY`
- `XIAOXIE3_LLM_MODEL`
- `XIAOXIE3_LLM_API_MODE`
- `XIAOXIE3_LLM_NEWS_LIMIT`
- `XIAOXIE3_LLM_NEWS_CONCURRENCY`
- `XIAOXIE3_LLM_NEWS_MIN_PRIORITY`
- `XIAOXIE3_LLM_TIMEOUT`

环境变量只用于临时覆盖配置，不改变持久化文件。排障时要说明使用了环境变量覆盖，但不要输出变量里的真实 Key；用户确认要长期生效时，改回 `config.local.json`。

## Codex 中转站和 sub2api

- Codex 中转站通常使用 OpenAI-compatible 地址和 Bearer Key，按服务方给出的 `base_url`、`model`、`api_mode` 填入即可。
- sub2api 类服务的价值是把订阅或上游模型转换成 OpenAI-compatible API。3.0 侧不依赖 sub2api 项目代码，只把它当成外部兼容服务。
- 如果网关要求 `/responses`，配置 `api_mode: "responses"`；如果只支持 `/chat/completions`，配置 `api_mode: "chat_completions"`。
- 不要在业务代码里拼接完整 Key，不要把中转站面板截图里的 Key 写入文档。

## 最小冒烟测试

1. 确认 `config.local.json` 有 `llm.base_url`、`llm.api_key`、`llm.model`、`llm.api_mode`。
2. 用当前业务的同步任务触发真实链路，例如新闻使用 `python data\skills\current\_shared\scripts\task.py news-sync`。
3. 查看业务响应中的 `llm_status`、SQLite 记录或快照状态。
4. 如果失败，先检查模式和 URL 是否匹配，再检查模型名、额度和超时。
