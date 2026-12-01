# 小蟹 3.0 情绪值架构参考

## 1. 定位

情绪值是小蟹 3.0 的市场温度指标，用于观察、复盘和纪律训练，不生成买卖建议。

当前实现分两层：

- 主情绪：上证综指 `000001.SH`，作为主板/全市场基础情绪。
- 板块指数情绪：创业板、科创板、深证、沪深300，沿用同一套 ARBR 逻辑，按完整时间轴依次向下展示。

前端展示顺序：

1. 主图：上证综指/主板情绪时间轴。
2. 创业板：创业板指 `399006.SZ`。
3. 科创板：科创50 `000688.SH`。
4. 深证：深证成指 `399001.SZ`。
5. 沪深300：沪深300 `000300.SH`。

## 2. 算法口径

情绪值范围固定为 `0-100`，中线固定为 `50`。

周期：

- `PERIOD = 26`
- 使用最近 26 个交易日指数日线。

输入字段：

- `o`: 开盘价
- `h`: 最高价
- `l`: 最低价
- `pc`: 昨收价

AR：

```text
AR = Σ(最高价 - 开盘价) / Σ(开盘价 - 最低价) * 100
```

BR：

```text
BR = Σ(最高价 - 昨收价) / Σ(昨收价 - 最低价) * 100
```

热度映射：

```text
AR: cold=60, neutral=100, hot=180
BR: cold=40, neutral=100, hot=400
```

综合分：

```text
score = round(AR热度 * 0.45 + BR热度 * 0.55)
score = clamp(score, 0, 100)
```

等级：

```text
score >= 75: 热
score >= 60: 强
score >= 45: 修复
score >= 30: 分歧
score <  30: 冰点
```

注意：当前模型是“指数情绪”，不是完整个股广度/题材情绪。不要把它解释为涨跌家数、涨停率、炸板率或资金流的复合情绪。

## 3. 指数配置

配置在：

```text
data/skills/current/review-site-builder/scripts/refresh_market_emotion.py
```

当前指数：

```text
shanghai: 000001.SH 上证综指，label=上证
shenzhen: 399001.SZ 深证成指，label=深证
chinext: 399006.SZ 创业板指，label=创业板
star50: 000688.SH 科创50，label=科创板
hs300: 000300.SH 沪深300，label=沪深300
```

前端展示排序在：

```text
apps/frontend/src/App.tsx
EMOTION_BOARD_ORDER = ['chinext', 'star50', 'shenzhen', 'hs300']
```

主图不在 `EMOTION_BOARD_ORDER` 内；主图单独使用 `/api/emotion/timeline` 返回的上证情绪。

## 4. 数据来源

优先来源：

- 知兔 API：`hz/history/fsjy/{indexCode}/d?st=20250101&et=YYYYMMDD`
- 用于历史指数日线。

当日补充来源：

- 东方财富 quote：
  - `https://push2.eastmoney.com/api/qt/stock/get`
  - 字段：`f43,f44,f45,f46,f57,f58,f60`
- 腾讯 quote：
  - `https://qt.gtimg.cn/q=<symbol>`
  - 作为公开兜底。

当日逻辑：

- 如果知兔历史里还没有当天日线，但今天已到刷新档位，则用公开 quote 生成当天 bar。
- 当天 bar 使用实时/准实时的开高低现价和昨收，写入历史行后参与 ARBR 计算。

历史逻辑：

- 如果本地已有 `daily_data/<date>/raw/index_<indexCode>_history.json`，优先复用。
- 缺失时从知兔拉取并写入。

## 5. 快照目录

主情绪快照：

```text
data/workspace/data/runtime/emotion_snapshots/YYYY-MM-DD.json
```

板块指数情绪快照：

```text
data/workspace/data/runtime/emotion_snapshots/boards/<index_id>/YYYY-MM-DD.json
```

示例：

```text
data/workspace/data/runtime/emotion_snapshots/2026-06-29.json
data/workspace/data/runtime/emotion_snapshots/boards/chinext/2026-06-29.json
data/workspace/data/runtime/emotion_snapshots/boards/star50/2026-06-29.json
```

快照核心字段：

```json
{
  "date": "2026-06-29",
  "updatedAt": "...+08:00",
  "indexId": "chinext",
  "emotion": {
    "score": 54,
    "level": "修复",
    "tone": "repair",
    "ar": 107.86,
    "br": 118.9,
    "period": 26,
    "indexCode": "399006.SZ",
    "indexName": "创业板指",
    "indexLabel": "创业板",
    "method": "ARBR"
  },
  "source": "eastmoney",
  "refreshSlot": "11:30"
}
```

运行缓存和快照默认不提交 Git，除非用户明确要求版本化某个样本。

## 6. 刷新机制

刷新档位：

```text
09:30, 10:30, 11:30, 13:30, 14:30, 15:00
```

脚本：

```powershell
python .\data\skills\current\review-site-builder\scripts\refresh_market_emotion.py --date 2026-06-29
```

补最近 N 个交易日：

```powershell
python .\data\skills\current\review-site-builder\scripts\refresh_market_emotion.py --last-trading-days 120
```

强制重拉：

```powershell
python .\data\skills\current\review-site-builder\scripts\refresh_market_emotion.py --last-trading-days 120 --force
```

后端启动后会周期性调用：

```text
refresh_current_emotion_if_due()
```

任务中心命令：

```text
market-emotion-hourly-refresh
```

任务定义位于：

```text
apps/backend/xiaoxie3/task_center.py
```

同一个小时档位内，若快照 `refreshSlot` 已等于当前档位，则返回 `cached_slot`，避免重复刷新。

## 7. 后端模块和 API

核心模块：

```text
apps/backend/xiaoxie3/market_emotion.py
apps/backend/xiaoxie3/contracts.py
apps/backend/xiaoxie3/app.py
```

主要模型：

- `EmotionTimelinePoint`
- `EmotionBoardSnapshot`
- `EmotionTrendStage`

API：

```text
GET /api/emotion/timeline
GET /api/emotion/timeline?start=YYYY-MM-DD&end=YYYY-MM-DD
GET /api/emotion/boards?limit=120
GET /api/emotion/trend-stage?end=YYYY-MM-DD
POST /api/emotion/refresh
```

语义：

- `/api/emotion/timeline` 返回主情绪，上证综指时间轴。
- `/api/emotion/boards` 返回所有指数情绪，包括 shanghai、shenzhen、chinext、star50、hs300。
- `/api/emotion/trend-stage` 返回综合趋势阶段、三大指数方向、各自机遇线/风险线和判定证据；`end` 用于按报告日期截断时间线。
- 前端当前展示时会过滤掉 shanghai，只在主图使用 shanghai。
- `refresh=true` 默认触发 `refresh_current_emotion_if_due()`；排查接口时可用 `refresh=false`。

常见 404：

- 前端已更新但后端未重启，旧服务没有 `/api/emotion/boards`。
- 处理：重启 3.0 服务。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\start-xiaoxie.ps1
```

## 8. 前端展示

核心文件：

```text
apps/frontend/src/App.tsx
apps/frontend/src/api.ts
apps/frontend/src/styles.css
```

入口：

- 左侧栏 `情绪值` tab。

主页面结构：

- 顶部控制：近 20、近 60、近 120、全部。
- 摘要行：
  - 左侧：样本、均值、最新变化、极端区。
  - 右侧：主板/上证实时情绪值卡，宽度 `260px`。
- 主图：上证情绪完整时间轴。
- 下方：创业板、科创板、深证、沪深300 的完整时间轴，依次向下排放。

趋势阶段由后端 `market-emotion-trend-stage-v1` 统一计算，前端不得按最新绝对分值推断升温或降温。三大指数固定为上证、创业板和科创板，按以下优先级判断：

1. `冰点`：三大指数分别低于自身机遇线，且各自处于近5个有效点局部底部或下降趋势。
2. `高潮`：三大指数分别高于自身风险线，且各自处于近5个有效点局部顶部或上升趋势。
3. `升温`：三大指数 ARBR 情绪值相对前一有效交易日同步上涨，且当日三大指数价格没有同步下跌。
4. `降温`：三大指数 ARBR 情绪值相对前一有效交易日同步下降，且当日三大指数价格没有同步上涨。
5. `震荡`：综合情绪与三大指数相对前一有效交易日均不变。
6. `分化`：其余方向不一致的情形，包括综合值因取整不变但分项方向不一致，以及 ARBR 情绪方向与当日三大指数价格方向同步相反。

连续数据不足时显示 `数据不足`。情绪趋势阶段独立于风险机遇模型的“大盘七阶段”，不得互相替代。

图形规则：

- 顶部红线代表 `100`。
- 中间灰线代表 `50`。
- 底部青蓝线代表 `0`。
- `score >= 50` 从中线向上，红/橙色。
- `score < 50` 从中线向下，青蓝色。
- 风险线使用近 365 个样本最高点附近窗口均值，代表过热区。
- 机遇线使用近 365 个样本最低点和 10% 低分位加权，并限制在 `20-38`，代表极端低温参考区，不跟随弱修复区抬高。
- 高度比例为：

```text
abs(score - 50) / 50
```

不要使用 viewport width 缩放字体；避免文字与图表重叠。

## 9. 验证命令

后端编译：

```powershell
python -m compileall .\apps\backend\xiaoxie3
```

刷新脚本语法：

```powershell
python -m py_compile .\data\skills\current\review-site-builder\scripts\refresh_market_emotion.py
```

前端构建：

```powershell
cd .\apps\frontend
npm.cmd run build
```

健康检查：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\healthcheck.ps1
```

接口检查：

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8130/api/emotion/timeline?refresh=false'
Invoke-RestMethod -Uri 'http://127.0.0.1:8130/api/emotion/boards?limit=120&refresh=false'
```

数据计数：

```powershell
Get-ChildItem -Path .\data\workspace\data\runtime\emotion_snapshots\boards -Recurse -Filter *.json |
  Group-Object { $_.Directory.Name } |
  Select-Object Name,Count
```

## 10. 常见故障

### 前端显示 `/api/emotion/boards` 404

原因：

- 后端进程未重启，仍在跑旧代码。

处理：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\start-xiaoxie.ps1
```

### 页面有主图但没有板块图

检查：

- `/api/emotion/boards?limit=120&refresh=false` 是否返回数组。
- `boards/<index_id>/` 是否有快照。
- 前端是否过滤了 shanghai 后仍有数据。

### 中文在 PowerShell 输出乱码

说明：

- 通常是终端编码显示问题，不一定是文件坏了。
- 用 `Get-Content -Encoding UTF8` 读文件。
- 浏览器和 JSON 文件内容以 UTF-8 为准。

### 补 120 日超时

说明：

- 多指数拉取会比较慢。
- 可以先用 `--last-trading-days 80` 成功补基础展示，再重跑 120。
- 若已有缓存，不加 `--force` 会快很多。

### 当天没有刷新

检查：

- 当前时间是否已到刷新档位。
- 今日快照 `refreshSlot` 是否已经等于当前档位。
- 公开 quote 是否可用。
- 知兔 token 是否存在。

## 11. 维护边界

可以做：

- 增加新的指数配置。
- 调整前端排序和布局。
- 调整刷新档位。
- 补齐历史快照。
- 增加接口字段，但保持旧字段兼容。

谨慎做：

- 改 ARBR 权重或阈值，会改变历史分数语义。
- 把指数情绪解释为板块真实赚钱效应。
- 把 2.0 文件作为 3.0 运行时依赖。

不要做：

- 提交 token。
- 提交大型 runtime 快照或构建产物，除非用户明确要求。
- 输出买卖承诺或收益承诺。

## 12. 后续扩展方向

指数情绪增强：

- 加入北证50。
- 加入中证1000、中证2000、微盘股指数等风格维度。

复合板块情绪：

- 上涨家数占比。
- 涨停/跌停数量。
- 炸板率。
- 成交额放大。
- 相对上证强弱。
- 龙头股强度。

题材情绪：

- 风险机遇 v4 已使用热力图行业聚合识别题材结构状态，依据行业内部宽度、相对强度和成交关注度。
- 概念级题材仍需要稳定成分归属表；当前行业代理不得冒充CPO、PCB等概念成分宽度。
- 不得直接用指数情绪替代题材情绪。
