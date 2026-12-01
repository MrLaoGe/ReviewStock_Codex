# VoceChat Bot 接入说明

## 默认来源

`vocechat-daily-push-*` 默认使用 `market-daily`，每次执行都会实时生成五段式市场摘要，并通过 VoceChat Bot API 推送到配置频道。

当前固化栏目：

- 上证指数、创业板指、科创综指、当前市场情绪
- 风险系数、机遇指数、建议仓位
- 大盘拥挤度
- 拥挤度前 12 名
- 主线日历领涨前 5 / 领跌前 5

## 定时任务

本地配置启用后，调度中心会按 `vocechat.push_times` 依次启用四个任务：

- `vocechat-daily-push-1000`
- `vocechat-daily-push-1100`
- `vocechat-daily-push-1400`
- `vocechat-daily-push-1500`

当前推送时间：

- `10:00`
- `11:00`
- `14:00`
- `15:00`

## 配置

写入 `config/config.local.json`：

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
    "timeout_seconds": 15,
    "retry_count": 2,
    "retry_delay_seconds": 2.0,
    "include_report_link": true
  }
}
```

## 运行

本地生成 Markdown：

```powershell
cd E:\ReviewStock_Codex\apps\backend
python -m xiaoxie3.bot_digest --mode daily --date 2026-08-07 --output E:\ReviewStock_Codex\runtime\vocechat-daily\2026-08-07.md
```

检查配置：

```powershell
cd E:\ReviewStock_Codex\apps\backend
python -m xiaoxie3.vocechat_push --check-config
```

模拟推送内容：

```powershell
cd E:\ReviewStock_Codex\apps\backend
python -m xiaoxie3.vocechat_push --dry-run --date 2026-08-07
```

启动 Windows 调度入口：

```powershell
cd E:\ReviewStock_Codex
.\ops\scripts\start-task-scheduler.ps1
```

## 维护

- `apps/backend/xiaoxie3/bot_digest.py` 负责生成可复用的五段式市场摘要。
- `apps/backend/xiaoxie3/vocechat_push.py` 负责选择摘要来源并触发推送。
- `apps/backend/xiaoxie3/vocechat_client.py` 负责 HTTP 发送、重试和错误日志。
- `apps/backend/xiaoxie3/task_center.py` 负责登记四个 VoceChat 任务。
- `apps/backend/xiaoxie3/scheduler.py` 负责按配置时间启用任务。

## 回滚

- 将 `vocechat.enabled` 设为 `false`。
- 清空 `vocechat.push_times`。
- 如需完全停用，再移除 `vocechat-daily-push-*` 任务定义。
