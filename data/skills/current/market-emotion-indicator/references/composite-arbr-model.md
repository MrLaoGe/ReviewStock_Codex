# XQ Composite ARBR v1

## 定位

`XQ Composite ARBR v1` 用于把主板、创业板、科创板三条 ARBR 情绪线合成为一条全市场综合情绪线。

模型只使用 ARBR 体系内的数据，不引入涨停、炸板、成交额、资金流或其他外部情绪指标。

## 输入

三条指数情绪时间轴：

```text
ARBR_main,t    = 主板/上证 ARBR 情绪分，0-100
ARBR_chinext,t = 创业板 ARBR 情绪分，0-100
ARBR_star,t    = 科创板 ARBR 情绪分，0-100
```

其中 `t` 表示当前交易日或当前快照日期。

## 综合情绪公式

```text
Composite_t =
  W_main,t    * ARBR_main,t
+ W_chinext,t * ARBR_chinext,t
+ W_star,t    * ARBR_star,t
```

约束：

```text
W_main,t + W_chinext,t + W_star,t = 1
```

## 当前强弱因子

先计算三条 ARBR 的平均值：

```text
AvgARBR_t = mean(ARBR_main,t, ARBR_chinext,t, ARBR_star,t)
```

当前强弱因子：

```text
Level_i,t = softmax((ARBR_i,t - AvgARBR_t) / 12)
```

其中：

```text
i in {main, chinext, star}
```

含义：当前 ARBR 高于三板块均值越多，该板块获得越高的情绪定价权。

## 5 日动量因子

```text
Momentum_i,t = ARBR_i,t - ARBR_i,t-5
```

```text
MomentumScore_i,t = softmax(Momentum_i,t / 10)
```

含义：情绪正在升温的板块，权重提高；情绪回落的板块，权重降低。

## 10 日领涨持续性因子

每日领涨板块：

```text
Leader_t = argmax(ARBR_main,t, ARBR_chinext,t, ARBR_star,t)
```

近 10 日领涨占比：

```text
Leadership_i,t =
  count(Leader_k = i, k in [t-9, t]) / N
```

其中 `N` 为可用样本数，最多为 10。

为避免某板块权重完全归零：

```text
LeadershipScore_i,t =
  normalize(0.05 + 0.95 * Leadership_i,t)
```

含义：连续承担领涨的板块，会获得更高权重。

## 原始动态权重

```text
RawWeight_i,t =
  0.45 * Level_i,t
+ 0.30 * MomentumScore_i,t
+ 0.25 * LeadershipScore_i,t
```

归一化：

```text
RawWeight_i,t =
  RawWeight_i,t / sum(RawWeight_i,t)
```

## 市场阶段因子

市场阶段因子用于动态调整权重上下限。

```text
PhaseShare_i,t =
  normalize(
    0.40 * Level_i,t
  + 0.35 * MomentumScore_i,t
  + 0.25 * LeadershipScore_i,t
  )
```

定义：

```text
Strongest_t  = argmax(PhaseShare_i,t)
Weakest_t    = argmin(PhaseShare_i,t)
Conviction_t = max(PhaseShare_i,t) - min(PhaseShare_i,t)
```

含义：如果某一板块在强弱、动量和领涨持续性上同时占优，模型认为该板块正在主导当前市场情绪。

## 动态上下限

基础边界：

```text
主板：   25% - 75%
创业板： 10% - 60%
科创板：  5% - 45%
```

根据市场阶段动态调整：

```text
若 i = Strongest_t：
  Max_i,t = BaseMax_i + min(0.50 * Conviction_t, 12%)

若 i = Weakest_t：
  Min_i,t = BaseMin_i - min(0.35 * Conviction_t, 8%)
```

绝对保护边界：

```text
主板：
  Min_i,t >= 20%
  Max_i,t <= 80%

创业板：
  Min_i,t >= 8%
  Max_i,t <= 65%

科创板：
  Min_i,t >= 3%
  Max_i,t <= 50%
```

特殊阶段增强：

```text
若 Strongest_t = 创业板 且 PhaseShare_chinext,t > 40%：
  Max_chinext,t 至少为 55%
  Min_main,t 不高于 25%

若 Strongest_t = 科创板 且 PhaseShare_star,t > 36%：
  Max_star,t 至少为 40%
  Min_main,t 不高于 25%

若 Strongest_t = 主板 且 PhaseShare_main,t > 42%：
  Max_main,t 至少为 72%
```

## 最终权重

将原始动态权重放入动态上下限：

```text
W_i,t = clamp(RawWeight_i,t, Min_i,t, Max_i,t)
```

如果约束后三个权重之和不等于 1，则对未触及上下限的权重重新归一化，使：

```text
W_main,t + W_chinext,t + W_star,t = 1
```

## 最终输出

```text
Composite_t =
  W_main,t    * ARBR_main,t
+ W_chinext,t * ARBR_chinext,t
+ W_star,t    * ARBR_star,t
```

分数范围：

```text
0-100
```

等级划分：

```text
Composite_t >= 75：热
Composite_t >= 60：强
Composite_t >= 45：修复
Composite_t >= 30：分歧
Composite_t <  30：冰点
```

## 输出字段建议

```json
{
  "score": 52,
  "level": "修复",
  "method": "XQ Composite ARBR v1",
  "components": {
    "main": 41,
    "chinext": 55,
    "star": 67
  },
  "weights": {
    "main": 0.36,
    "chinext": 0.32,
    "star": 0.32
  }
}
```

## 一句话解释

谁当前 ARBR 更强、升温更快，并且连续承担领涨，谁在全市场综合情绪里的权重就自动提高；但主板、创业板、科创板都会保留动态边界，避免单一板块完全绑架综合情绪。

## 使用边界

- 本模型只用于观察、复盘、节奏判断和模型验证。
- 本模型不是买卖建议，不输出收益承诺。
- 本模型是 ARBR 复合模型，不代表涨跌家数、涨停率、炸板率或资金流复合情绪。
- 当前参数是规则模型参数，后续可用历史样本继续回测校准。
