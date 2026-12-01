# Tushare 数据源规则

## 定位

Tushare 是全系统最高优先级的数据源。凡是 Tushare 能稳定提供且权限满足的字段，都先用 Tushare；知兔和东方财富只在 Tushare 无接口、无权限、覆盖不足或校验失败时补缺。

拥挤度当前最依赖 Tushare 的字段是历史换手率、PE/PB、流通市值、自由流通股本、股票状态、申万分类和日线/复权行情。实时全A盘中快照若暂未接入可用 Tushare 链路，可以按规则降级到知兔或东方财富，但必须记录原因。

## 官方入口

- 平台介绍：`https://tushare.pro/document/1`
- 数据接口：`https://tushare.pro/document/2`
- AI专门适配说明：`https://tushare.pro/document/1?doc_id=473`
- `daily_basic`：`https://tushare.pro/document/2?doc_id=32`
- 积分权限与频率：`https://tushare.pro/document/1?doc_id=290`
- 积分规则：`https://tushare.pro/document/1?doc_id=13`

接入、扩展或排障前必须重新核对官方文档，因为权限、字段、频率和AI适配方式可能变化。

## 权限与额度

- `daily_basic` 官方要求至少 2000 积分。
- 2000 积分档按官方说明具备约 200 次/分钟调用频率，并且每个API每天最多约 100000 次。
- “每个API 100000次”表示 `daily_basic`、`daily`、`stock_basic` 等具体接口各自有日调用上限，不是所有接口共享一个总次数池。
- 积分用于权限与频率等级，不按单次调用逐笔扣减；正常积分或购买权限通常按年度有效期管理。

## 推荐接口

`daily_basic` 是拥挤度首选 Tushare 接口。按 `trade_date` 拉取全市场快照，字段至少包括：

- `ts_code`
- `trade_date`
- `turnover_rate`
- `turnover_rate_f`
- `volume_ratio`
- `pe`
- `pe_ttm`
- `pb`
- `total_share`
- `float_share`
- `free_share`
- `total_mv`
- `circ_mv`

`stock_basic` 用于优先校验股票代码、上市日期、退市状态和交易所口径；知兔股票清单作为第二源补缺。`daily`、复权行情和复权因子优先用于历史OHLCVA回补，知兔历史K线作为第二源补缺。

更完整的数据能力和补缺顺序见 `market-data-source-router/references/data-source-capability-map.md`。

## AI适配原则

- 优先使用官方AI适配说明推荐的调用方式、字段说明和工具接入方式。
- MCP Server用于AI临时查询、接口探索和诊断，不承担定时任务或756日批量回补。
- 后台采集固定通过 `TushareProvider` 的HTTP接口执行，不依赖MCP会话状态，也不增加Tushare Python SDK依赖。
- 前端和Skill脚本只调用统一后端，不允许复制Provider或模型逻辑。
- AI生成的查询参数必须通过白名单校验，尤其是 `api_name`、`trade_date`、`ts_code`、`fields` 和分页/limit参数。
- AI不得推测缺失字段或权限结果；接口返回权限不足、空数据或字段缺失时，写入 `source_status` 和 `warnings`。

## 正式接入状态

- Token读取顺序：`TUSHARE_TOKEN` 环境变量、`config/token.json` 的普通 `tushare` 配置；不要引入 `tushare_pro` 字段，避免和知兔 plus/pro token 口径混淆。
- 已接入：`trade_cal`、`stock_basic`、`daily`、`daily_basic`、`adj_factor`、`index_classify`、`index_member_all`。
- 申万一级固定使用 `SW2021` 的31个一级行业，并保存成分调入、调出有效期。
- 当前token的Tushare概念接口不可用时，概念目录与成分降级知兔并标记“当前成分回溯”。
- 盘中全A估算暂时保留现有实时来源；这不改变历史正式数据的Tushare优先级。

## 采集策略

- 历史初始化从交易日历取得816个完整交易日：756日基线加60日指标预热。
- 每个交易日批量调用 `daily`、`daily_basic`、`adj_factor`，约2448次调用；不得改为5000多只股票逐股回补。
- 采集程序按保守速率限流，建议不超过150次/分钟；遇到限流、网络错误或空数据时记录失败并支持断点续跑。
- 单日任一Tushare批量接口整体失败时，该交易日保留为待重试，不触发全市场逐股兜底。
- 只有批量成功后的少量OHLCVA缺口允许按 `知兔 > 东方财富` 逐股补齐，且最多30只。
- 写入DuckDB时同时记录原始Tushare批次和字段路由后的有效覆盖率。
- 不得在用户打开主页时调用 Tushare；主页只读取已冻结快照。

## 板块资金存量历史

- 一次性历史回填与长期运行严格分离。临时兼容接口只允许由 `xiaoxie3.backfill_capital_flow` 手工执行，凭证仅从 `TUSHARE_BACKFILL_TOKEN` 进程环境读取，不得进入正式 Provider、配置文件、前端或调度器。
- 历史主表使用 DC 行业资金流，并按 `SW2021` 分类表拆分为31个一级和134个二级行业；接口混入三级行业时必须过滤。
- 本地库保存至少三年日级记录。DC板块原始记录优先保留；任一交易日缺少的正式板块允许用个股 `moneyflow` 按当前SW成分聚合后仅补缺口，不得覆盖已有DC记录，并必须记录回溯口径与成分幸存者偏差。
- 页面查询不得调用临时兼容接口；长期运行只读取本地 `capital_flow_daily`/`capital_flow_boards`，并叠加当日实时快照计算 `120/60/20/10/5` 日资金存量。
- 当前资金流页面的存量表默认按 `5日` 正序展示；这里的正序指净流入从大到小，正值排在前，倒序才从小到大。
- 回填完成后，页面仅查询本地历史库并叠加当日资金流快照；收盘任务将当日正式值写入本地库，后续不再调用临时接口。
- 日常盘中与收盘使用现有全A个股资金流按本地SW成分聚合；只接受来源时间属于当日的数据，公开源失败时退回现有板块资金流，不得把过期缓存写入当日历史。

## 缺失处理

- 未配置 Tushare token 时，历史换手率、估值和市值因子标记缺失，并按模型有效权重重新归一化。
- 不得用东方财富盘中换手率回填历史正式日K，除非该数据带有明确历史交易日和可追溯来源。
- 不得用0、行业均值或中性值冒充缺失字段。
- 有效因子权重低于模型门槛时保持 `score=null`，并在 `warnings` 与 `source_status` 中说明 Tushare 不可用或字段缺失。

## 配置安全

- Token 只允许保存在本地运行配置或环境变量中，不得写入Git。
- 日志和错误提示不得输出完整 token。
- 如果用户提供token，只验证可用性和权限，不在Skill文档、测试快照或前端页面展示明文。
