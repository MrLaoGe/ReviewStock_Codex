# 3.0每日韭菜及格线P70交付记录

> 2026-10-10：按用户要求已回滚P70代码、界面、接口和维护说明，恢复market-pass-line-v1.0.0中位数算法及原今日/月度展示。本文以下为此前尝试的历史记录，已不代表当前实现；历史数据与测试截图保留，不用于正式指标。

日期：2026-10-09。仅修改3.0，未提交、推送或发布；未修改用户数据源配置。

## 调用关系与修改文件

- `apps/backend/xiaoxie3/market_pass_line.py`：原v1中位数实现改名保留；新v2计算P70和质量状态。
- `apps/backend/xiaoxie3/market_pass_line_evidence.py`：新建独立核验采集、版本化证据、不可覆盖修订快照和轻量最新有效值索引。
- `apps/backend/xiaoxie3/data_sources/router.py`：市场宽度消费独立P70，旧宽度快照保持旧版本/过期状态。
- `apps/backend/xiaoxie3/market_monitor.py`：fast仅读本地，full允许异步采集；其他宽度、指数和情绪逻辑保持原路径。
- `apps/backend/xiaoxie3/market_month_pass_line.py`：兼容原调用名和monthly_pass_line接口，旧pass_return_pct恒null，改为近21交易日观测与均值。
- `apps/backend/xiaoxie3/contracts.py`、`apps/frontend/src/api.ts`：追加新摘要字段，保留旧接口结构。
- `apps/frontend/src/App.tsx`、`apps/frontend/src/styles.css`：每日名称、两位小数、有效/暂估/已过期、真实行情时间与样本数，独立曲线与均值，取消5秒轮播月累计。
- `apps/backend/tests/test_market_pass_line.py`、`test_market_pass_line_evidence.py`、`test_market_month_pass_line.py`：定向算法、采集、版本历史和缺日测试。
- `apps/frontend/tests/p70-visual.cjs`：仅UI固定数据，1440/390宽度四种状态、无月累计、元数据无重叠检查。
- `README.md`、`data/skills/current/market-pass-line/SKILL.md`及三个references文档、共享task_manifest和skill-asset-registry.json：维护说明同步。

## 实际公式与口径

股票涨跌幅 = `(当日未复权价格 / 当日除权参考前收价 - 1) * 100`。
排序x后固定`h=(n-1)*0.70`、`j=floor(h)`、`g=h-j`，`P70=(1-g)*x[j]+g*x[min(j+1,n-1)]`。
不内部舍入；负值保留，单样本自身，空样本null。指定十样本算例为3.60%。

沪深北普通A股等权；保留ST、新股、真实涨跌停。目录独立于报价返回量；停牌、无成交、价格无效、过期、截止点不符及参考口径不明均排除并记录原因。总体及各市场均达到95%才有效；90%至95%暂估；其余无当前结果。未知证券类型、状态或分市场范围不能视为完整。

新历史位于`runtime/data_sources/market_pass_line/market-pass-line-p70-v2.0.0/{close,intraday}/日期/内容哈希.json`，保存原始目录、停牌与日线、行情截止点、实际采集时间和修订证据。旧market_breadth历史保持v1，不重标。没有可核验当日目录的过去日期不自动重算。

盘后采集使用Tushare stock_basic、suspend_d、daily；[daily官方说明](https://tushare.pro/document/2?doc_id=27)将pre_close定义为除权价。正式日线的trade_date对应15:00收盘时点，采集时间另存，不冒充逐笔时间。

## 实际验证及限制

真实采集尝试：本机存在Tushare配置，但stock_basic返回TusharePermissionError，原因“token不对，请确认”。没有因此生成有效正式实数快照，没有修改或暴露token。

当前盘中链路的完整范围及除权参考价未核验，故显示数据不足或上一有效值已过期；这次没有宣称已完成真实盘中数据接入。后续需要合法有效凭证和各接口可用性才能采集正式实数。模拟数据只用于UI及单元测试，不进入生产缓存。

近21交易日使用真实交易日历，缺日留空不补零；均值仅由有效观测计算并注明观测数。每日分位数不是账户收益，也不生成月度可投资组合收益。

验证：73项定向及相关市场回归测试通过；前端tsc/Vite构建、项目verify校验及8种Playwright页面检查通过。部分停牌按收盘截止点判断，无法解释的停牌时段使范围标为未知。截图位于`data/workspace/runtime/p70-ui-check`，属于测试产物，不是行情数据。

页面本地预览：http://127.0.0.1:5177。截图中的数值是确定性UI样例；实际页面按后端质量状态显示。
