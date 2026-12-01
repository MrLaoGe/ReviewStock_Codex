# VoceChat Bot 维护手册

## 目标

- 维护小蟹 3.0 的 VoceChat 定时推送链路。
- 默认推送 `market-daily` 五段式市场摘要。
- 让摘要脚本稳定复用，避免从复盘文件中截取正文。

## 核心文件

- `apps/backend/xiaoxie3/bot_digest.py`
- `apps/backend/xiaoxie3/vocechat_client.py`
- `apps/backend/xiaoxie3/vocechat_push.py`
- `apps/backend/xiaoxie3/scheduler.py`
- `apps/backend/xiaoxie3/task_center.py`
- `apps/backend/tests/test_vocechat_client.py`
- `docs/vocechat-integration.md`

## 推送内容

当前 `market-daily` 栏目：

- 宏观数据：固定为数据时间、及格收益率、涨/平/跌、风险机遇与仓位、大盘拥挤度。
- 指数情绪：Markdown 表格；综合、上证、创业、科创分别展示情绪值、变化、机遇值、风险值。机遇值/风险值复用情绪大盘页面 ARBR 时间线算法。报告日期必须同时约束趋势和时间线，不得拿当前阶段覆盖历史报告。
- 市场宽度与今日及格线：归入宏观数据，展示及格收益率和涨/平/跌分布；数据不足或过期时显示状态，不补造及格线。
- 大盘拥挤度：文本列表，不使用表格。
- 拥挤度前 5：Markdown 表格；状态拆成拥挤状态、方向、趋势三列。
- 领跌领涨：Markdown 表格；领涨和领跌左右并列展示，不单独显示统计日；必须按报告日期读取当日数据，当日缺失时显示暂无数据，不静默回退到昨日。

边界：

- 不推送个股买卖指令。
- 不推送复盘正文。
- 不推送策略结论。

## 配置

`config/config.local.json`：

```json
{
  "vocechat": {
    "enabled": true,
    "base_url": "https://qq.mctop1.com",
    "api_prefix": "/api/bot",
    "api_key": "local-only",
    "group_id": "2",
    "push_time": "10:00",
    "push_times": ["10:00", "11:00", "14:00", "15:00"],
    "summary_source": "market-daily",
    "retry_count": 2,
    "retry_delay_seconds": 2.0
  }
}
```

## 开发流程

1. 先改 `bot_digest.py`，确保摘要字段来自结构化数据。
2. 再改 `vocechat_push.py`，保证推送入口只消费摘要对象。
3. 最后改 `scheduler.py` 或 `task_center.py`。
4. 新增字段或任务槽时同步补测试。

## 验证

```powershell
cd E:\ReviewStock_Codex\apps\backend
python -m xiaoxie3.bot_digest --mode daily --date 2026-08-07
python -m xiaoxie3.vocechat_push --check-config
python -m xiaoxie3.vocechat_push --dry-run --date 2026-08-07
cd E:\ReviewStock_Codex
python -m unittest apps.backend.tests.test_vocechat_client
```

## 推送步骤

正式模板推送：

```powershell
cd E:\ReviewStock_Codex\apps\backend
python -m xiaoxie3.vocechat_push --date 2026-08-07
```

自定义 Markdown 试发：

```powershell
cd E:\ReviewStock_Codex\apps\backend
python -m xiaoxie3.vocechat_push --markdown-file E:\ReviewStock_Codex\data\workspace\outputs\vocechat-preview.md
```

防乱码规则：

- 不要用 PowerShell here-string / 管道直接把中文正文传给 Python 再发送，容易在控制台编码阶段变成乱码。
- 自定义正文必须先保存成 UTF-8 文件，再通过 `--markdown-file` 读取发送。
- 正式 `market-daily` 推送必须走 `vocechat_push`，由 `bot_digest.py` 在进程内生成 Markdown。
- `Content-Type` 保持 `text/markdown` 或 `text/plain`；不要追加 `charset=utf-8`，VoceChat 服务端会返回 `415 Unsupported Media Type`。
- 推送前先跑 `--dry-run` 看 Markdown 结构，确认后再正式发送。

## 常见问题

- `415 Unsupported Media Type`: VoceChat 当前只使用 `text/plain` / `text/markdown`，不要追加 `charset=utf-8`。
- 中文变成 `??`: 检查是否通过 PowerShell 管道直接传入中文；改用 UTF-8 文件和 `--markdown-file`。
- `401/403`: 检查 `api_key` 和机器人权限。
- `404`: 检查 `group_id`。
- 超时：检查网络、`timeout_seconds` 和 `retry_count`。

## 回滚

- 将 `vocechat.enabled` 设为 `false`。
- 清空 `push_times`。
- 如需彻底停用，移除 `vocechat-daily-push-*` 调度任务。
