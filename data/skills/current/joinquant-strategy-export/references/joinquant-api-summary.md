# JoinQuant API 策略移植摘要

这是实现摘要，不是完整文档镜像。保留官方链接作为来源，避免长篇复制。

## 环境规则

- 策略通常以 `import jqdata` 开头。
- 官方回测环境常见为 Python 2.7，因此生成代码应避免 f-string、类型注解、dataclass 和较新的语法。
- `context`、`Portfolio`、`Position`、`Order`、`SecurityUnitData` 等对象按只读对象处理。
- 未完成订单会在收盘后自动撤销。

## 常用函数

- `initialize(context)`：策略启动时运行一次，用于基准、手续费、滑点、全局变量和定时函数。
- `handle_data(context, data)`：日频每天一次，分钟级每分钟一次。
- `after_trading_end(context)`：收盘后运行。
- `process_initialize(context)`：模拟进程重启时运行，用于不可 pickle 的对象。
- `set_order_cost(OrderCost(...), type='stock')`：设置股票交易成本。
- `set_universe(security_list)`：主要服务历史数据，不把它当成通用股票池引擎。

## 交易限制

- A 股买入按 100 股整数手；清仓卖出可例外。
- 需要处理停牌、涨跌停、现金不足、订单失败和频率限制。
