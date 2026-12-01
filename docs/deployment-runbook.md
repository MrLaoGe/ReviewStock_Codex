# 小蟹 3.0 部署与运行手册

## 快速启动

```powershell
cd E:\ReviewStock_Codex
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\bootstrap.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\healthcheck.ps1
.\start-xiaoxie.bat
```

启动后访问：

- 前端工作台：`http://127.0.0.1:5173`
- 后端浏览器健康页：`http://127.0.0.1:8130/health`
- 后端脚本健康 JSON：`http://127.0.0.1:8130/api/health`

`/health` 是给浏览器看的 HTML 页面；自动化脚本、部署检查和接口测试应使用 `/api/health`。

## 前后端确认

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8130/api/health" -TimeoutSec 20
Invoke-WebRequest -Uri "http://127.0.0.1:5173" -UseBasicParsing -TimeoutSec 20
Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8130 -State Listen
Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 5173 -State Listen
```

如果端口已被占用，`start-xiaoxie.ps1` 会提示是否释放当前占用进程。无人值守部署时建议先人工确认端口占用来源，再启动。

## 首页加载与市场监控

首页“市场监控”首屏使用快照优先加载：

- 前端首屏请求：`/api/realtime/market-monitor?mode=fast`
- 后台补齐请求：`/api/realtime/market-monitor?mode=full`
- 不传 `mode` 时保持完整聚合模式，兼容旧调用。

`mode=fast` 只读取本地 `runtime/data_sources/*/latest.json` 和最近一次风险机遇快照，不阻塞等待指数行情、市场宽度或自选板块实时源。完整模式仍会同步刷新慢源，耗时明显更长属于正常现象。

部署后可用下面命令分别确认首屏快照和完整聚合：

```powershell
Measure-Command {
  Invoke-RestMethod -Uri "http://127.0.0.1:8130/api/realtime/market-monitor?mode=fast" -TimeoutSec 10 | Out-Null
}

Measure-Command {
  Invoke-RestMethod -Uri "http://127.0.0.1:8130/api/realtime/market-monitor?mode=full" -TimeoutSec 90 | Out-Null
}
```

如果主页仍长时间停在“正在读取 3.0 后端数据...”，优先检查：

- 浏览器 Network 里首个市场监控请求是否为 `mode=fast`。
- `runtime/data_sources/market_breadth/latest.json`、`capital_flow/latest.json`、`heatmap/latest.json` 是否存在。
- 后端日志是否有快照解析异常。

前端会在当前页稳定后再错峰预热其他业务标签页，避免启动 120ms 内全量并发拉取接口。自选板块指数不参与首屏阻塞加载，完整聚合或打开板块设置后会补齐最新报价。

## 仓位同步配置

风险机遇模型会同时输出“模型建议仓位”和“当前实际持仓”。当前持仓来自 `config/config.local.json` 的 `portfolio`：

```json
"portfolio": {
  "own_capital_position": 100,
  "financing_position": 40
}
```

这表示当前持仓为 `100%` 本金加 `40%` 融资，总仓位 `140%`。也可以用环境变量覆盖：

```powershell
$env:XIAOXIE3_PORTFOLIO_OWN_CAPITAL_POSITION = "100"
$env:XIAOXIE3_PORTFOLIO_FINANCING_POSITION = "40"
```

修改后需要重启后台进程，前端“建议仓位”卡片和 VoceChat 日报才会重新读取当前持仓。

## 自动任务调度器

宝妈指数的独立部署、来源故障、数据留存、方法升级和回滚说明见 [宝妈指数部署与维护](mom-index-deployment.md)。该模块按自己的 `trading_days_only=False` 任务运行，周末和节假日也会采集，不受交易日任务过滤影响。

启动、停止和查看状态：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\start-task-scheduler.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\get-task-scheduler-status.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\get-task-scheduler-status.ps1 -Full
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\stop-task-scheduler.ps1
```

默认状态命令只输出精简摘要，适合部署排障。`-Full` 会输出完整任务、实例和日志尾部，数据量可能很大。

Windows 任务计划确认：

```powershell
Get-ScheduledTask -TaskName "XiaoXie3-Automation" | Select-Object TaskName,State
Get-ScheduledTaskInfo -TaskName "XiaoXie3-Automation" |
  Select-Object LastRunTime,LastTaskResult,NextRunTime,NumberOfMissedRuns
```

`LastTaskResult` 为 `0` 表示最近一次计划触发正常返回。调度中心里的单个业务任务失败不等于 Windows 计划任务失效，应继续查看精简状态里的 `attention`、`latest_instances` 和对应 `log_path`。

## 常见部署现象

- `market-crowding-official` 报 “Tushare 收盘数据覆盖不足”：这是数据源收盘日 K 尚未完整覆盖，任务会按 2、5、15 分钟重试；只要后续退出码变为 0 即可。
- `/health` 返回 HTML：这是正常行为。脚本读取 JSON 请改用 `/api/health`。
- `get-task-scheduler-status.ps1 -Full` 输出很长：完整状态包含当日全部任务实例和日志尾部。部署检查默认使用不带 `-Full` 的精简模式。
- `rg.exe` 无法运行：某些桌面沙箱会阻止捆绑的 `rg`，可改用 PowerShell `Get-ChildItem` / `Select-String` 排查，不影响项目运行。

## 最低验收

```powershell
python -m compileall -q apps\backend\xiaoxie3
python -m unittest discover -s apps\backend\tests -p "test_*.py"
python data\skills\current\_shared\scripts\verify.py --repository
Push-Location .\apps\frontend
npm.cmd run build
Pop-Location
```

部署文档、任务清单或运维脚本变更后，至少执行后端编译、相关单元测试、仓库校验和一次调度器精简状态检查。
