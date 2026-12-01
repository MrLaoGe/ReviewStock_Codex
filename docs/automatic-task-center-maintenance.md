# 自动任务中心维护手册

## 运行方式

自动任务中心由独立 CLI `python -m xiaoxie3.scheduler tick` 驱动，不依赖网页或 FastAPI 保持运行。Windows 任务名为 `XiaoXie3-Automation`，只在当前用户已登录时运行。

首次启动可在网页点击“启动”，或执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\start-task-scheduler.ps1
```

关闭自动调度：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\stop-task-scheduler.ps1
```

安装前预览：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\install-task-scheduler.ps1 -IntervalMinutes 5 -WhatIf
```

## 配置口径

- 全局检查间隔范围为 1-60 分钟，修改后同步更新已安装的 Windows 任务。
- 单任务支持 `fixed`、`interval`、`manual` 三种模式。
- 周期范围为 1-1440 分钟，并必须配置有效时间段。
- 用户配置写入 `config/config.local.json`，不提交 Git。
- 固定任务按补跑窗口判断；周期任务只运行当前时间槽，不逐条补齐历史槽位。
- 默认失败后按 2、5、15 分钟重试，默认超时 30 分钟。

## 状态与日志

调度状态通过 `GET /api/task-center` 查看。逻辑任务实例保存在 SQLite 的 `task_instances` 表，兼容运行摘要继续写入 `task_runs`。

部署排障优先使用精简状态，避免完整实例日志刷屏：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\get-task-scheduler-status.ps1
```

需要完整任务、实例和日志尾部时再使用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\get-task-scheduler-status.ps1 -Full
```

完整输出位于：

```text
runtime/task_center/YYYY-MM-DD/<task-id>/
```

只读预演不会写数据库或运行脚本：

```powershell
$env:PYTHONPATH = "E:\ReviewStock_Codex\apps\backend"
python -m xiaoxie3.scheduler tick --dry-run
```

## 故障处理

- “交易日历异常”：检查 `exchange-calendars>=4.12,<5` 是否安装，或使用本地开市/休市覆盖。
- “等待依赖”：先查看上游是否处于重试；停用上游会按严格或降级依赖规则处理。
- “已错过”：任务已超过有效窗口，不生成伪实时报告，可由用户明确手动运行。
- “手动终止”：任务子进程已结束，后续自动周期不受影响。
- Windows 任务未安装：点击页面“启动”，或运行 `ops/scripts/start-task-scheduler.ps1`。

任务中心只运行数据刷新、报告生成和系统维护流程，不执行自动交易或买卖命令。

## 宝妈指数小时任务

`mom-index-hourly-refresh` 使用周期任务模式，从每天00:05开始每60分钟运行一次，最后一个时间槽为23:05；周末和节假日也运行。任务只处理页面中启用的题材，无观察目标时安全结束，不会调用原项目中的模拟、小红书、代理或反检测代码。

部分题材失败时任务状态为“部分成功”，全部题材失败才进入重试。可在任务中心停用该任务完成采集回滚，已有 DuckDB 历史不会删除。
