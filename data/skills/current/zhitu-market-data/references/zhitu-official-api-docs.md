# 知兔官方 API 文档固化索引

更新时间：2026-06-28

## 官方来源

| 市场/模块 | 官方页面 | 本次抓取状态 |
| --- | --- | --- |
| 沪深 A 股 | https://www.zhituapi.cn/hsstockapi.html | 已抓取并提取关键路径 |
| 沪深指数 | https://www.zhituapi.cn/hsindexapi.html | 已抓取并提取关键路径 |
| 北交所 | https://www.zhituapi.cn/bjdataapi.html | 已抓取并提取关键路径 |
| 科创板 | https://www.zhituapi.cn/kcdataapi.html | 已抓取并提取关键路径 |
| 港股主板 | https://www.zhituapi.cn/hkdataapi.html | 页面当前只有标题/页脚，未发现接口正文 |
| 基金行情 | https://www.zhituapi.cn/fundmarketapi.html | 已抓取并提取关键路径 |

## 调用通用规则

- 基础域名：`https://api.zhituapi.com`
- 所有接口追加 `token=<token>`，不要在日志、文档、前端或提交内容里输出真实 token。
- 优先级：`zhituapi-plus` -> `zhituapi` -> 公开行情兜底。
- 股票代码：
  - 实时类接口多用六位代码，如 `000001`、`688001`。
  - 历史类接口多用带市场后缀代码，如 `000001.SZ`、`600519.SH`、`920547.BJ`。
- 日期：
  - K 线历史多用 `YYYYMMDD`。
  - 市场池多用 `YYYY-MM-DD`。
- 公开兜底源只能作为降级数据，必须标注来源和置信度。

## 沪深 A 股核心路径

| 用途 | 官方路径模板 | 备注 |
| --- | --- | --- |
| 全部股票列表 | `/hs/list/all` | 股票基础清单 |
| 新股列表 | `/hs/list/new` | 新股/次新股 |
| 风险警示列表 | `/hs/list/fx` | 风险过滤 |
| 板块列表 | `/hs/list/sectors` | 板块索引 |
| 一级行业 | `/hs/list/primary` | 行业分类 |
| 板块成分 | `/hs/sectors/{板块指数名称}` | 例如概念指数 |
| 涨停股池 | `/hs/pool/ztgc/{交易日期}` | 市场宽度 |
| 跌停股池 | `/hs/pool/dtgc/{交易日期}` | 市场宽度 |
| 强势股池 | `/hs/pool/qsgc/{交易日期}` | 主升/情绪 |
| 持续股池 | `/hs/pool/cxgc/{交易日期}` | 趋势延续 |
| 炸板股池 | `/hs/pool/zbgc/{交易日期}` | 炸板率 |
| 单股实时行情 | `/hs/real/ssjy/{股票代码}` | 六位代码 |
| 单股逐笔/盘口 | `/hs/real/zbjy/{股票代码}` | 盘口/成交 |
| 全市场实时行情 | `/hs/public/realall` | 官方说明：至尊版/包年版，每分钟 1 次 |
| 多股实时行情 | `/hs/public/ssjymore?stock_codes={codes}` | 官方说明：不超过 20 只 |
| 分时走势 | `/hs/real/time/{股票代码}` | 日内走势 |
| 5 日/5 分钟类分时 | `/hs/real/five/{股票代码}` | 做 T / 分时兜底优先验证此路径 |
| 自定义全市场实时 | `/hs/custom/realall` | 高级 token 能力 |
| 自定义多股实时 | `/hs/custom/ssjymore?stock_codes={codes}` | 官方页面疑似写成 `tock_codes`，实现时优先试 `stock_codes` |
| 历史成交 | `/hs/history/transaction/{股票代码}` | 支持 `st`、`et`、`lt` |
| 最新 K 线 | `/hs/latest/{股票代码.市场}/{分时级别}/{除权方式}` | 例如 `/hs/latest/000001.SZ/d/n?limit=2` |
| 历史 K 线 | `/hs/history/{股票代码.市场}/{分时级别}/{除权方式}` | 例如 `/hs/history/000001.SZ/d/n?st=20240601&et=20250430` |

## 沪深指数核心路径

| 用途 | 官方路径模板 |
| --- | --- |
| 指数列表 | `/hz/list/hszs` |
| 指数实时行情 | `/hz/real/ssjy/{指数代码.市场}` |
| 指数最新分时/K线 | `/hz/latest/fsjy/{指数代码.市场}/{分时级别}` |
| 指数历史分时/K线 | `/hz/history/fsjy/{指数代码.市场}/{分时级别}` |
| 指数 MACD | `/hz/history/macd/{指数代码.市场}/{分时级别}` |
| 指数 MA | `/hz/history/ma/{指数代码.市场}/{分时级别}` |
| 指数 BOLL | `/hz/history/boll/{指数代码.市场}/{分时级别}` |
| 指数 KDJ | `/hz/history/kdj/{指数代码.市场}/{分时级别}` |

## 北交所核心路径

| 用途 | 官方路径模板 |
| --- | --- |
| 北交所股票列表 | `/bj/list/all` |
| 北交所指数列表 | `/bj/list/index` |
| 北交所股票实时行情 | `/bj/stock/real/ssjy/{股票代码}` |
| 北交所股票盘口 | `/bj/stock/real/mmwp/{股票代码}` |
| 北交所指数实时行情 | `/bj/index/real/ssjy/{指数代码}` |
| 北交所历史 K 线 | `/bj/history/{股票代码.市场}/{分时级别}/{除权方式}` |
| 北交所资产负债表 | `/bj/fin/balance/{股票代码.市场}` |
| 北交所利润表 | `/bj/fin/income/{股票代码.市场}` |
| 北交所现金流量表 | `/bj/fin/cashflow/{股票代码.市场}` |
| 北交所财务指标 | `/bj/fin/ratios/{股票代码.市场}` |
| 北交所股本结构 | `/bj/fin/capital/{股票代码.市场}` |
| 北交所十大股东 | `/bj/fin/topholder/{股票代码.市场}` |
| 北交所流通股东 | `/bj/fin/flowholder/{股票代码.市场}` |
| 北交所高管持股 | `/bj/fin/hm/{股票代码.市场}` |

## 科创板核心路径

| 用途 | 官方路径模板 |
| --- | --- |
| 科创板股票列表 | `/tech/list/all` |
| 科创板实时行情 | `/tech/real/ssjy/{股票代码}` |
| 科创板买卖五档盘口 | `/tech/real/mmwp/{股票代码}` |

## 基金行情核心路径

| 用途 | 官方路径模板 |
| --- | --- |
| 基金列表 | `/fund/list/all` |
| ETF 列表 | `/fund/list/etf` |
| 基金实时行情 | `/fund/real/ssjy/{基金代码}` |

## 已纠正的 3.0 接入口径

- 5 分钟分时不要默认调用 `/hs/history/{code}/5m/n`；官方历史 K 线路径需要 `{code.market}/{level}/{复权}`，日内分时优先验证 `/hs/real/five/{code}`，失败再用东方财富 `trends2`。
- 历史 5 分钟回放若 `/hs/history/{code.market}/5m/n` 或 `/hs/latest/{code.market}/5m/n` 返回 `HTTP 400`，不要用日线高低点替代；优先降级到新浪 `CN_MarketDataService.getKLineData`（`Ashare` / `akshare` 同源封装），并校验返回数据覆盖目标交易日。
- 市场池路径 `/hs/pool/{ztgc|dtgc|qsgc|cxgc|zbgc}/{交易日期}` 需要确认交易日期格式为 `YYYY-MM-DD`，非交易日或无数据时不能直接判定接口不存在。
- 沪深指数实时路径使用 `/hz/real/ssjy/{指数代码.市场}`，例如 `000001.SH`。
- 单股实时路径返回字段可能为 `p/zf/v/cje/t` 等短字段；3.0 后端必须做字段归一化后再给前端。
