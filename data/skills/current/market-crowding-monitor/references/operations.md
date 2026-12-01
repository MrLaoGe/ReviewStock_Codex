# 初始化、刷新与恢复

## 命令

从仓库根目录运行：

```powershell
python data/skills/current/market-crowding-monitor/scripts/refresh_market_crowding.py --mode bootstrap
python data/skills/current/market-crowding-monitor/scripts/refresh_market_crowding.py --mode catch-up
python data/skills/current/market-crowding-monitor/scripts/refresh_market_crowding.py --mode estimate
python data/skills/current/market-crowding-monitor/scripts/refresh_market_crowding.py --mode official
python data/skills/current/market-crowding-monitor/scripts/refresh_market_crowding.py --mode recalculate
```

## 运行规则

- `bootstrap`：回补816个完整交易日，其中756日为基线、60日为预热。按交易日断点续跑，随后刷新31个申万一级行业、知兔概念成分并回算最近60日；这是后台长任务，不从主页触发。
- `catch-up`：启动后检查并补齐漏采股票、交易日和Tushare基础指标，复用同一断点机制。
- `estimate`：交易时段每15分钟抓取盘中快照，计算大盘、申万一级、概念板块拥挤度及主线板块日历暂估；个股继续读取最近正式日K。
- `official`：15:20起按Tushare交易日批量接口抓取完整收盘数据，同时冻结正式拥挤度和主线板块日历；覆盖不足不冻结，每10分钟重试至16:00。
- `recalculate`：只用已入库正式数据重算拥挤度及最近60日主线板块日历，不访问全市场历史接口。

初始化中断后重新执行相同命令即可。重复日K、Tushare基础指标和分数使用主键幂等写入。

## Tushare操作

- 接入或排障前阅读 `references/tushare-data-source.md`，并核对官方平台介绍、数据接口和AI适配说明。
- 选择数据源前先阅读 `references/data-source-capability-map.md`，按 `Tushare > 知兔 > 东方财富` 做字段级补缺。
- 816日历史回补按交易日分别调用 `daily`、`daily_basic`、`adj_factor`，不需要逐股逐日调用。
- 程序按保守速率限流，建议不超过150次/分钟；权限不足、限流或空数据必须写入进度和告警。
- 未配置Tushare时，换手率、估值和市值因子保持缺失并降低覆盖率，不得补中性值。
- Token只保存在本地配置或环境变量，不写入Git，不在日志展示完整明文。
- MCP只用于AI查询和诊断；定时采集与回补必须走统一HTTP Provider。

## 完成检查

- `daily_bars` 至少有816个不同交易日。
- 最新完整交易日全A有效行情覆盖率不低于97%。
- 换手率、复权因子和流通市值覆盖率写入 `data_source_audit`。
- `board_membership_intervals` 中申万一级恰好31类；概念与行业分榜。
- 最近60日存在正式大盘、行业、概念及自选股分数；覆盖不足的范围保持 `score=null`。

## 自选股与后台窗口

- 添加或删除自选股时只刷新自选股正式日K分数，不触发大盘和板块全量重算。
- Windows 自动任务使用 `pythonw.exe` 和无窗口子进程，禁止周期性弹出 PowerShell、CMD 或 BAT 窗口。

## 主页与性能

主页接口只能读取已经生成的JSON/DuckDB快照，不能在请求内启动全量回补。性能排查先检查快照读取耗时，再检查DuckDB锁和后台任务，不要把全市场计算移入HTTP请求。
