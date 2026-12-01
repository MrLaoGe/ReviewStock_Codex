from __future__ import annotations

import argparse
import json
from pathlib import Path


def find_workspace() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "WORKSPACE.md").exists():
            return parent
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent / "data" / "workspace"
    raise RuntimeError("Cannot locate ReviewStock workspace root")


ROOT = find_workspace()


def pct(value: float | None) -> str:
    if value is None:
        return "缺失"
    return f"{value:+.2f}%"


def yuan(value: float | None) -> str:
    if value is None:
        return "缺失"
    return f"{value:.2f}"


def yi(value: float | None) -> str:
    if value is None:
        return "缺失"
    return f"{value / 100_000_000:.2f}亿"


def pos(value: float) -> str:
    return f"{value:.0f}%" if value == int(value) else f"{value:.1f}%"


def load_stock(date: str, code: str) -> dict:
    path = ROOT / "data" / "daily_data" / date / "derived" / "business_summary.json"
    summary = json.loads(path.read_text(encoding="utf-8"))
    stocks = summary.get("stocks", {})
    if code not in stocks:
        raise KeyError(f"{code} not found in {path}")
    return stocks[code]


def render_zhongchao(date: str, position_pct: float) -> str:
    stock = load_stock(date, "002471")
    close = stock.get("c")
    pct_chg = stock.get("pct")
    amount = stock.get("a")
    prev_close = stock.get("prev_c")
    prev_amount = stock.get("prev_a")
    amount_diff = stock.get("amount_diff_yi")
    ma7 = stock.get("ma7")
    ma21 = stock.get("ma21")
    ma55 = stock.get("ma55")
    ret10 = stock.get("ret10")
    ret20 = stock.get("ret20")
    vol_ratio5 = stock.get("vol_ratio5")
    macd_hist = stock.get("macd_hist")

    return f"""## 当前持有

### 中超控股 002471（40分）
中超控股昨日收 {yuan(close)} 元，已经跌破 7.60 箱体下沿，当前不再按“箱体内深蹲起跳”处理，而要切换到“破箱后锚定博云模型风控”。重点不是左侧加仓，而是看反包质量、7.60 收复，以及后续能否重新贴近/站回 MA21

#### 今日数据
| 观察项 | 数据 | 解读 |
| --- | ---: | --- |
| 收盘价 | {yuan(close)} | 较昨日 {yuan(prev_close)} 下跌 {pct(pct_chg)}，收在当日低位附近 |
| 成交额 | {yi(amount)} | 较昨日 {yi(prev_amount)} 增加 {amount_diff:+.2f}亿，不是理想的缩量洗盘 |
| 均线位置 | MA7 {yuan(ma7)} / MA21 {yuan(ma21)} / MA55 {yuan(ma55)} | 股价在短中期均线下方，MA21 是后续起爆验证线 |
| 量能结构 | 5日量比 {vol_ratio5:.2f} | 量能没有明显放大到出货高潮，但也不是舒服的缩量承接 |
| 趋势强度 | 10日 {pct(ret10)} / 20日 {pct(ret20)} | 短期处于连续回撤段，先按风险段处理 |
| MACD | 柱值 {macd_hist:.3f} | 动能仍偏弱，尚未出现明确反包确认 |

#### 持有建议
当前仓位为 {pos(position_pct)}，风险已经从“等起跳”切到“先控回撤”。若次日强反包并收回 7.60，稳健派优先在反包高点优化仓位；若只是弱反抽，或继续跌破 7.30，则先防守，重点规避向 6.50-6.70 模型区间的惯性下杀。

#### 消息面
业务与项目：中超控股仍按电力设备、军工、商业航天和高温合金预期跟踪，定增募投方向属于中线预期，不能把“预期项目”当作已经兑现收入。

盘口与龙虎榜：昨日缓存龙虎榜未命中中超控股，暂未出现可用于验证主力席位的公开数据；盘口层面只能按日线和箱体破位信号执行纪律。

#### 次日策略
| 条件 | 处理 |
| --- | --- |
| 放量强反包并收回 7.60 | 证明破箱后有资金修复，按稳健派减压而非追高加仓 |
| 弱反抽但站不回 7.60 | 视为破位后的技术反抽，仓位继续降风险 |
| 跌破 7.30 且无承接 | 优先规避惯性下杀，等待模型区间再评估 |
| 后续站回 MA21 | 才能重新进入深蹲起跳的起爆验证分支 |
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default="2026-05-26")
    parser.add_argument("--position", type=float, default=100.0)
    parser.add_argument(
        "--output",
        default="outputs/debug_outputs/2026-05-26_zhongchao_holding_module.md",
    )
    args = parser.parse_args()

    output = ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_zhongchao(args.date, args.position), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
