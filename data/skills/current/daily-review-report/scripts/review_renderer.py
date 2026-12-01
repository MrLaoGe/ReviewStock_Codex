from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path


DATE = "2026-05-29"
TITLE_DATE = "0529"


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent
    raise RuntimeError("ReviewStock repository root not found")


CANONICAL_REPO_ROOT = find_repo_root()
CANONICAL_WORKSPACE = CANONICAL_REPO_ROOT / "data" / "workspace"


def find_workspace() -> Path:
    if not (CANONICAL_WORKSPACE / "WORKSPACE.md").exists():
        raise RuntimeError(f"Canonical workspace not found: {CANONICAL_WORKSPACE}")
    return CANONICAL_WORKSPACE


WORKSPACE = find_workspace()
SUMMARY_PATH = WORKSPACE / "data" / "daily_data" / DATE / "derived" / "business_summary.json"
OUT_REVIEW = WORKSPACE / "outputs" / "daily_reviews" / f"{DATE}_a_share_review.md"
OUT_SELECTION = WORKSPACE / "outputs" / "debug_outputs" / f"{DATE}_robotics_selection.md"


RISK_NOTE = {
    "中超控股": "定增募投和项目预期需公告验证；破箱后风控优先。",
    "美利云": "历史风险与担保事项较多，需谨慎降级。",
    "航天动力": "历史处罚与业绩压力需跟踪。",
    "大为股份": "半导体/锂电兑现度仍需订单和业绩验证。",
    "雅克科技": "高位趋势分歧后需防短线波动。",
    "国机精工": "机器人与精密制造逻辑需订单验证。",
    "迎丰股份": "机器人概念兑现度待订单验证。",
    "巨轮智能": "弹性高但偏情绪和形态交易。",
    "卧龙电驱": "低位大市值机器人锚，短线波动需验证洗盘性质。",
    "金发科技": "机器人/材料逻辑需看产业订单和趋势修复。",
}

FUNDAMENTAL = {
    "中超控股": "电力设备主业叠加军工、商业航天和高温合金预期，项目兑现仍需公告确认。",
    "东方电气": "央企电力装备平台，业绩安全性和政策方向相对清晰。",
    "中材科技": "材料平台型公司，风电叶片/材料方向具备产业链支撑。",
    "中天科技": "通信、电力、海缆业务有产业链支撑。",
    "科华数据": "数据中心、UPS/电源和储能业务具备算力基础设施映射。",
    "雅克科技": "半导体材料与电子特气方向受益产业趋势。",
    "国机精工": "精密制造和机器人方向有产业映射。",
    "迎丰股份": "机器人概念仍偏市场预期，需订单验证。",
    "巨轮智能": "机器人方向弹性强，盈利预测权重不宜过高。",
    "卧龙电驱": "电驱和机器人链条映射，适合作为低位大市值观察锚。",
    "金发科技": "材料主业和机器人链条映射并存，需看资金是否完成洗盘修复。",
}


def load_summary() -> dict:
    return json.loads(SUMMARY_PATH.read_text(encoding="utf-8-sig"))


def pct(value: float | None) -> str:
    return "缺失" if value is None else f"{value:+.2f}%"


def price(value: float | None) -> str:
    return "缺失" if value is None else f"{value:.2f}"


def yi(value: float | None) -> str:
    return "缺失" if value is None else f"{value / 100000000:.2f}亿"


def signed_yi(value: float | None) -> str:
    return "缺失" if value is None else f"{value:+.2f}亿"


def ratio(value: float | None) -> str:
    return "缺失" if value is None else f"{value:.1f}%"


def close_pos(item: dict) -> str:
    high = item.get("h") or item.get("c")
    low = item.get("l") or item.get("c")
    close = item.get("c")
    if not high or not low or high == low:
        return "中位"
    ratio = (close - low) / (high - low)
    if ratio >= 0.67:
        return "高位"
    if ratio <= 0.33:
        return "低位"
    return "中位"


def stage(item: dict) -> str:
    close = item.get("c") or 0
    ma7 = item.get("ma7") or 0
    ma21 = item.get("ma21") or 0
    ma55 = item.get("ma55") or 0
    if close > ma7 > ma21 > ma55:
        return "主升/趋势强化"
    if close > ma21:
        return "趋势修复"
    if close > ma55:
        return "箱体震荡"
    return "弱修复/破位观察"


def score(name: str, item: dict, category: str) -> int:
    close = item.get("c") or 0
    ma21 = item.get("ma21") or 10**9
    ma55 = item.get("ma55") or 10**9
    vol = item.get("vol_ratio5") or 0
    ret20 = item.get("ret20") or 0
    ret10 = item.get("ret10") or 0
    macd_hist = item.get("macd_hist") or 0
    val = 50
    if close > ma21:
        val += 12
    else:
        val -= 8
    if close > ma55:
        val += 8
    else:
        val -= 6
    if 0.6 <= vol <= 1.5:
        val += 6
    if ret20 > 0:
        val += 6
    elif ret20 < -8:
        val -= 4
    if ret10 < -8:
        val -= 3
    if macd_hist < 0:
        val -= 3
    if name in FUNDAMENTAL:
        val += 5
    if category == "hold":
        val += 3
    if name in {"中超控股", "美利云", "航天动力"}:
        val -= 8
    if name == "中超控股" and close < 7.60:
        val -= 5
    return max(35, min(82, val))


def support(item: dict) -> str:
    return (
        f"20日低点 {price(item.get('low20'))} / 60日低点 {price(item.get('low60'))}，"
        f"MA21 {price(item.get('ma21'))}，MA55 {price(item.get('ma55'))}"
    )


def priority(name: str, item: dict, category: str) -> str:
    close = item.get("c") or 0
    ma21 = item.get("ma21") or 10**9
    vol = item.get("vol_ratio5") or 0
    if category == "hold":
        return "P0"
    if close > ma21 and vol >= 1.1:
        return "P0"
    if close > ma21:
        return "P1"
    if name in {"巨轮智能", "大为股份", "中超控股"}:
        return "P1"
    return "P2"


def stock_row(name: str, category: str, summary: dict) -> str:
    code = summary["name_to_code"].get(name)
    item = summary["stocks"].get(code)
    if not item:
        return f"| P3 | {name} | {code or '-'} | 40 | 数据缺失 | 待补 | 待核查 | 暂不动作 |"
    pri = priority(name, item, category)
    action = "观察确认"
    if pri == "P0":
        action = "优先盯盘，等分时承接/放量确认"
    elif pri == "P1":
        action = "重点观察，不追高，等回踩或反包"
    elif score(name, item, category) < 50:
        action = "低优先级，只回看"
    return (
        f"| {pri} | {name} | {code} | {score(name, item, category)} | {stage(item)} | "
        f"{FUNDAMENTAL.get(name, '无')} | {RISK_NOTE.get(name, '无')} | {action} |"
    )


def board_table(summary: dict) -> str:
    today = summary["limit_up"].get("board_counts", {})
    prev = summary["limit_up"].get("prev_board_counts", {})
    amount = summary["limit_up"].get("board_amount_yi", {})
    rows = []
    for board, count in sorted(today.items(), key=lambda kv: kv[1], reverse=True)[:10]:
        rows.append(f"| {board} | {count} | {prev.get(board, 0)} | {count - prev.get(board, 0):+d} | {amount.get(board, 0):.2f}亿 |")
    return "\n".join(rows)


def board_ladder(summary: dict) -> str:
    ladder = summary["limit_up"].get("ladder", {})
    if not ladder:
        return "| - | 数据缺失 | - |"
    rows = []
    for level in sorted((int(key) for key in ladder.keys()), reverse=True):
        items = ladder.get(str(level)) or ladder.get(level) or []
        names = "、".join(f"{item.get('name')}({item.get('code')})" for item in items[:12])
        if len(items) > 12:
            names += f" 等{len(items)}只"
        rows.append(f"| {level}板 | {len(items)} | {names} |")
    return "\n".join(rows)


def large_cap_limit_line(summary: dict) -> str:
    current = summary["limit_up"].get("large_cap", {})
    prev = summary["limit_up"].get("prev_large_cap", {})
    count = current.get("count", 0)
    total = current.get("total", 0)
    ratio = current.get("ratio", 0)
    prev_ratio = prev.get("ratio", 0)
    return f"涨停大于百亿市值：{count}（占比{ratio:.0f}%昨日{prev_ratio:.0f}%）"


def large_cap_stats(rows: list[dict]) -> dict:
    total = len(rows)
    count = 0
    for item in rows:
        market_value = float(item.get("zsz") or item.get("lt") or 0)
        if market_value >= 10000000000:
            count += 1
    return {
        "count": count,
        "total": total,
        "ratio": (count / total * 100) if total else 0,
    }


def enrich_limit_up_from_cache(summary: dict) -> None:
    raw_path = WORKSPACE / "data" / "daily_data" / DATE / "raw" / "pool_ztgc.json"
    if not raw_path.exists():
        return
    prev_path = WORKSPACE / "data" / "daily_data" / DATE / "raw" / "pool_ztgc_prev.json"
    rows = json.loads(raw_path.read_text(encoding="utf-8-sig"))
    prev_rows = json.loads(prev_path.read_text(encoding="utf-8-sig")) if prev_path.exists() else []
    board_amount = defaultdict(float)
    ladder = defaultdict(list)
    for item in rows:
        board = str(item.get("hy") or item.get("hybk") or item.get("bk") or item.get("board") or item.get("industry") or "未知")[:8]
        board_amount[board] += float(item.get("cje") or item.get("amount") or item.get("a") or 0) / 100000000
        level = int(item.get("lbc") or 1)
        ladder[str(level)].append(
            {
                "code": str(item.get("dm") or item.get("code") or "").zfill(6),
                "name": item.get("mc") or item.get("name") or "-",
                "amount_yi": round(float(item.get("cje") or 0) / 100000000, 2),
                "first_limit_time": item.get("fbt"),
                "last_limit_time": item.get("lbt"),
                "limit_stat": item.get("tj"),
                "industry": board,
            }
        )
    for items in ladder.values():
        items.sort(key=lambda row: row.get("amount_yi") or 0, reverse=True)
    summary["limit_up"]["board_amount_yi"] = {key: round(value, 2) for key, value in board_amount.items()}
    summary["limit_up"]["ladder"] = dict(ladder)
    summary["limit_up"]["large_cap"] = large_cap_stats(rows)
    summary["limit_up"]["prev_large_cap"] = large_cap_stats(prev_rows)


def lhb_section(summary: dict) -> str:
    rows = summary.get("related_lhb") or []
    if not rows:
        return "今日龙虎榜未有关联股票。"
    out = ["| 股票 | 代码 | 股票池分类 | 上榜原因 | 龙虎榜净买额 | 简单结论 |", "| --- | --- | --- | --- | ---: | --- |"]
    for item in rows:
        out.append(
            f"| {item.get('SECURITY_NAME_ABBR')} | {str(item.get('SECURITY_CODE')).zfill(6)} | 关联池 | "
            f"{item.get('EXPLANATION') or '-'} | {float(item.get('BILLBOARD_NET_AMT') or item.get('NET_BUY_AMT') or 0)/10000:.2f}万 | 只作资金行为参考 |"
        )
    return "\n".join(out)


def news_section(summary: dict) -> str:
    items = summary.get("related_announcements") or []
    if not items:
        return "今日无关注消息。"
    out = ["| 股票 | 代码 | 股票池分类 | 消息类型 | 标题/摘要 | 影响判断 |", "| --- | --- | --- | --- | --- | --- |"]
    seen = set()
    code_to_pool = {}
    for key, rows in summary["pools"].items():
        for row in rows:
            if row.get("code"):
                code_to_pool[row["code"]] = key
    for item in items[:12]:
        title = item.get("title") or item.get("title_ch") or "公告标题待确认"
        for code_info in item.get("codes") or []:
            code = str(code_info.get("stock_code", "")).zfill(6)
            name = code_info.get("short_name") or code
            key = (code, title)
            if code not in code_to_pool or key in seen:
                continue
            seen.add(key)
            out.append(f"| {name} | {code} | {code_to_pool.get(code)} | 官方公告 | {title} | 以公告事项为准，结合风险等级和量价确认 |")
    return "\n".join(out) if len(out) > 2 else "今日无关注消息。"


def holding_section(summary: dict) -> str:
    holdings = []
    for row in summary["pools"].get("hold", []):
        name = row.get("name")
        code = row.get("code") or summary.get("name_to_code", {}).get(name)
        item = summary.get("stocks", {}).get(code)
        if not name or not code or not item:
            continue
        holdings.append(render_holding(name, code, item))
    if not holdings:
        return "当前股票池未配置当前持有，今日不生成持仓深度模块。"
    return "\n\n".join(holdings)


def load_stock_history(code: str) -> list[dict]:
    market = "SH" if code.startswith("6") else "SZ"
    path = WORKSPACE / "data" / "daily_data" / DATE / "raw" / f"stock_{code}.{market}_history.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8-sig"))


def trading_day_progress(code: str, start_date: str) -> tuple[int | None, float | None]:
    history = load_stock_history(code)
    if not history:
        return None, None
    rows = [row for row in history if row.get("t", "")[:10] >= start_date and row.get("t", "")[:10] <= DATE]
    start_row = next((row for row in history if row.get("t", "")[:10] == start_date), None)
    return (len(rows) if rows else None), (start_row.get("c") if start_row else None)


def projected_ma21_reclaim_days(code: str, close: float | None) -> int | None:
    if close is None:
        return None
    history = load_stock_history(code)
    closes = [
        float(row.get("c"))
        for row in history
        if row.get("c") is not None and row.get("t", "")[:10] <= DATE
    ]
    if len(closes) < 21:
        return None
    close = float(close)
    for extra_days in range(0, 22):
        kept = closes[-(21 - extra_days) :] if extra_days < 21 else []
        projected = (sum(kept) + close * extra_days) / 21
        if close >= projected:
            return extra_days
    return 21


def target_price_section(name: str, code: str, item: dict) -> str:
    if name == "国机精工" and code == "002046":
        box_low = 46.61
        box_high = 61.06
        start_date = "2026-06-01"
        close = item.get("c")
        ma21 = item.get("ma21")
        day_no, _ = trading_day_progress(code, start_date)

        if close is None:
            box_line = "箱体范围：46.61 - 61.06（当前价格缺失，无法判断箱体位置）"
            ma21_line = "21日均价线：当前股价缺失，21日价格缺失，相差缺失"
        else:
            if close < box_low:
                position = "低于箱体下沿，箱体模型失效并转入风控观察"
            elif close > box_high:
                position = "突破箱体上沿，进入起涨验证"
            else:
                box_pct = (close - box_low) / (box_high - box_low) * 100
                position = f"箱体内 {box_pct:.0f}% 位置，仍属箱体震荡"
            box_line = f"箱体范围：{box_low:.2f} - {box_high:.2f}（当前价格 {close:.2f}，{position}）"

            if ma21:
                ma21_diff = (close - ma21) / ma21 * 100
                ma21_line = f"21日均价线：当前股价 {close:.2f}，21日价格 {ma21:.2f}，相差 {ma21_diff:+.2f}%"
            else:
                ma21_line = f"21日均价线：当前股价 {close:.2f}，21日价格缺失，相差缺失"

        cycle_text = "缺失" if day_no is None else str(day_no)
        return (
            "策略提醒：本模块用于固化国机精工长期策略锚点，避免把箱体震荡误判成短线追涨或破位恐慌。\n"
            f"策略时间：{start_date} 开始\n"
            "当前模型：箱体震荡\n"
            f"{box_line}\n"
            f"跟踪交易日：策略第 {cycle_text} 天\n"
            f"{ma21_line}\n"
            "起涨验证：站上 21 日均线并企稳，或放量突破 61.06 箱体上沿。"
        )

    if name != "中超控股" or code != "002471":
        return (
            "策略提醒：本模块用于固化个股原始策略，避免持仓周期拉长后遗忘当初的操作假设。\n"
            "策略模式：未设定策略模式"
        )

    target_low = 6.50
    target_high = 6.70
    expected_drop_low = 11.0
    expected_drop_high = 14.0
    cycle_low = 20
    cycle_high = 24
    start_date = "2026-05-26"

    close = item.get("c")
    ma21 = item.get("ma21")
    day_no, start_close = trading_day_progress(code, start_date)
    ma21_project_days = projected_ma21_reclaim_days(code, close)

    if close is None:
        current_line = "目标价格：6.50 - 6.70（当前价格缺失，无法计算剩余空间）"
        drop_line = "预期跌幅：11-14%（今日跌幅缺失，总计已跌幅缺失，剩余跌幅缺失）"
        ma21_line = "21日均价线：当前股价缺失，21日价格缺失，相差缺失"
    else:
        space_low = max(0, close - target_high)
        space_high = max(0, close - target_low)
        current_line = f"目标价格：{target_low:.2f} - {target_high:.2f}（当前价格 {close:.2f}，剩余 {space_low:.2f}-{space_high:.2f} 空间）"

        daily_drop = max(0, -(item.get("pct") or 0))
        if start_close:
            total_drop = max(0, (start_close - close) / start_close * 100)
            remain_low = max(0, expected_drop_low - total_drop)
            remain_high = max(0, expected_drop_high - total_drop)
            drop_line = (
                f"预期跌幅：{expected_drop_low:.0f}-{expected_drop_high:.0f}%"
                f"（今日跌幅 {daily_drop:.2f}%，总计已跌幅 {total_drop:.2f}%，剩余跌幅 {remain_low:.2f}-{remain_high:.2f}%）"
            )
        else:
            drop_line = (
                f"预期跌幅：{expected_drop_low:.0f}-{expected_drop_high:.0f}%"
                f"（今日跌幅 {daily_drop:.2f}%，策略开始日价格缺失，总计已跌幅需人工复核）"
            )

        if ma21:
            ma21_diff = (close - ma21) / ma21 * 100
            ma21_line = f"21日均价线：当前股价 {close:.2f}，21日价格 {ma21:.2f}，相差 {ma21_diff:+.2f}%"
        else:
            ma21_line = f"21日均价线：当前股价 {close:.2f}，21日价格缺失，相差缺失"

    cycle_text = "缺失" if day_no is None else str(day_no)
    if ma21_project_days is None or day_no is None:
        ma21_project_text = "缺失"
    else:
        ma21_project_text = str(day_no + ma21_project_days)
    return (
        "策略提醒：本模块用于固化中超控股原始策略，避免持仓周期拉长后遗忘当初的价格区间、时间周期和起涨验证条件。\n"
        f"策略时间：{start_date} 开始\n"
        f"{current_line}\n"
        f"{drop_line}\n"
        f"调整交易日：策略第 {cycle_text} 天（{cycle_text}/{ma21_project_text}/{cycle_low}-{cycle_high}）\n"
        f"{ma21_line}\n"
        "起涨验证：接触或站上 21 日均价线后，才重新评估深蹲起跳/反包进攻分支。"
    )


def holding_model_lines(name: str, code: str, item: dict) -> dict[str, str]:
    if name == "中超控股":
        return {
            "intro": (
                f"{name}今日收 {price(item.get('c'))} 元，仍处在跌破 7.60 箱体下沿后的风控观察段。"
                "当前不再按“箱体内深蹲起跳”处理，而要继续按“破箱后锚定博云模型风控”执行；"
                "重点不是左侧加仓，而是看能否强反包收回 7.60，并进一步重新靠近/站回 MA21。"
            ),
            "line_read": "股价仍在短中期均线下方，MA21 是后续起爆验证线",
            "volume_read": "量能未进入理想强反包状态，仍按风险修复观察",
            "trend_read": "短期仍处于回撤段，不能用主升逻辑硬套",
            "holder": (
                "风险已经从“等起跳”切到“先控回撤”。若后续强反包并收回 7.60，"
                "稳健派优先在反包高点优化仓位；若只是弱反抽，或继续跌破 7.30，则先防守，"
                "重点规避向 6.50-6.70 模型区间的惯性下杀。若收盘后中标公告带来次日高开，"
                "先看能否放量站稳 7.60；站不稳则优先按公告前资金做T/利好兑现处理。"
            ),
            "non_holder": "未持有不左侧抄底，至少等收回 7.60 或站回 MA21 后再评估模式是否恢复。",
            "strategy_rows": (
                "| 放量强反包并收回 7.60 | 证明破箱后有资金修复，按稳健派减压而非追高加仓 |\n"
                "| 弱反抽但站不回 7.60 | 视为破位后的技术反抽，仓位继续降风险 |\n"
                "| 公告利好高开但站不稳 7.60 | 防今日提前资金明日做T，先按兑现压力处理 |\n"
                "| 跌破 7.30 且无承接 | 优先规避惯性下杀，等待模型区间再评估 |\n"
                "| 后续站回 MA21 | 才能重新进入深蹲起跳的起爆验证分支 |"
            ),
        }
    if name in {"国机精工", "卧龙电驱", "巨轮智能", "迎丰股份"}:
        if name == "国机精工":
            return {
                "intro": (
                    f"{name}今日收 {price(item.get('c'))} 元，当前按箱体震荡模型跟踪。"
                    "核心箱体为 46.61-61.06，箱体内不追涨杀跌；只有站上 MA21 企稳，"
                    "或放量突破箱体上沿，才进入起涨验证。"
                ),
                "line_read": "MA21 与 61.06 箱体上沿是起涨验证线，46.61 是箱体下沿风控线",
                "volume_read": "箱体内量能只用于判断承接强弱，突破必须有放量配合",
                "trend_read": "当前先按箱体震荡处理，不把单日波动直接解释成主升或出货",
                "holder": "已有仓位按箱体震荡跟踪，箱体内看承接和 MA21；若站上 MA21 企稳或突破 61.06，再提高进攻预期。",
                "non_holder": "未持有不在箱体中部追，优先等回踩箱体下沿承接、站上 MA21 企稳，或突破箱体确认。",
                "strategy_rows": (
                    "| 站上 MA21 并企稳 | 起涨验证初步成立，提高盯盘优先级 |\n"
                    "| 放量突破 61.06 | 箱体突破确认，进入趋势进攻观察 |\n"
                    "| 箱体内缩量震荡 | 继续按箱体模型跟踪，不追涨杀跌 |\n"
                    "| 放量跌破 46.61 | 箱体模型失效，切换风控观察 |"
                ),
            }
        return {
            "intro": (
                f"{name}今日收 {price(item.get('c'))} 元，按机器人方向的低位建仓/N字反包模型观察。"
                "这类票不能因为题材热就直接追，核心看分时主动拉升、回踩承接和 MA21 得失。"
            ),
            "line_read": "MA21 是趋势验证线，站上后看分时主动进攻，跌回则降级观察",
            "volume_read": "量能要配合反包或承接，单日脉冲不等于模式完成",
            "trend_read": "机器人方向仍处于建仓验证期，先看资金是否完成坑洗再上攻",
            "holder": "已有仓位以观察承接为主，放量站稳关键均线可继续验证；若跌破 MA21 且不能快速收回，先降低进攻预期。",
            "non_holder": "未持有不追急拉，优先等回踩不破、N字第三笔启动或分时主力拉升确认。",
            "strategy_rows": (
                "| 放量站稳 MA21 | 进入趋势修复验证，继续观察是否形成 N 字第三笔 |\n"
                "| 急拉后回落但守均价 | 视为试盘承接，等待下一次主动进攻 |\n"
                "| 跌破 MA21 且放量 | 低位建仓模型降级，先不加仓 |\n"
                "| 板块同步走强 | 提高盯盘优先级，但仍等个股确认 |"
            ),
        }
    return {
        "intro": (
            f"{name}今日收 {price(item.get('c'))} 元，按当前持有深度模块处理。"
            "持仓分析优先回答仓位怎么处理，再看题材、趋势和风险是否支持继续观察。"
        ),
        "line_read": "先看 MA21 与 MA55，趋势未修复前不提高仓位级别",
        "volume_read": "量能用于区分洗盘、修复和出货，不能只看涨跌幅",
        "trend_read": "以趋势阶段和支撑有效性为主，题材标签只作辅助",
        "holder": "已有仓位按趋势和支撑执行纪律，强修复可继续观察，弱反抽优先防守。",
        "non_holder": "未持有等待回踩确认或放量突破确认，不追单日脉冲。",
        "strategy_rows": (
            "| 放量站回 MA21 | 趋势修复，继续验证承接 |\n"
            "| 缩量回踩不破支撑 | 可继续观察，不急于处理 |\n"
            "| 放量跌破支撑 | 风控优先，降低预期 |\n"
            "| 题材热但个股不跟 | 不因标签提高仓位 |"
        ),
    }


def render_holding(name: str, code: str, item: dict) -> str:
    amount_diff = item.get("amount_diff_yi")
    volume_read = "缩量" if (amount_diff or 0) < 0 else "放量"
    model = holding_model_lines(name, code, item)
    sc = score(name, item, "hold")
    return f"""### {name} {code}（{sc}分）
{model['intro']}

#### 目标策略
{target_price_section(name, code, item)}

#### 今日数据
| 观察项 | 数据 | 解读 |
| --- | ---: | --- |
| 收盘价 | {price(item.get('c'))} | 较昨日 {price(item.get('prev_c'))} 变化 {pct(item.get('pct'))}，收盘靠近{close_pos(item)} |
| 成交额 | {yi(item.get('a'))} | 较昨日 {yi(item.get('prev_a'))} {volume_read} {abs(amount_diff or 0):.2f}亿 |
| 均线位置 | MA7 {price(item.get('ma7'))} / MA21 {price(item.get('ma21'))} / MA55 {price(item.get('ma55'))} | {model['line_read']} |
| 量能结构 | 5日量比 {(item.get('vol_ratio5') or 0):.2f} | {model['volume_read']} |
| 趋势强度 | 10日 {pct(item.get('ret10'))} / 20日 {pct(item.get('ret20'))} | {model['trend_read']} |
| MACD | 柱值 {(item.get('macd_hist') or 0):.3f} | 动能仍偏弱，尚未出现明确反包确认 |

#### 已持有建议
{model['holder']}

#### 未持有建议
{model['non_holder']}

#### 消息面
业务与项目：{FUNDAMENTAL.get(name, '当前业务与项目兑现需要继续以公告、订单和业绩验证，不把题材预期等同于确定收益。')}

风险提示：{RISK_NOTE.get(name, '暂无额外风险标签，仍需按价格、量能和公告变化执行纪律。')}

盘口与龙虎榜：若龙虎榜或公告未命中，则盘口层面只能按日线、分时承接、反包质量和 MA21 收复执行纪律。

#### 次日策略
| 条件 | 处理 |
| --- | --- |
{model['strategy_rows']}
"""


def intraday_volume_read(name: str, code: str, summary: dict) -> str:
    data = (summary.get("intraday") or {}).get(code) or {}
    if not data.get("available"):
        manual = manual_intraday_volume_read(name)
        if manual:
            return manual
        return "5m分时缺失，今日只能用日线成交额、盘中记录或截图判断。"
    profile = data.get("profile") or "均衡震荡"
    if profile == "早盘试盘+尾盘做价/抢筹":
        purpose = "重点看是否为早盘试抛压、盘中消化、尾盘抬收盘价；次日防做T资金兑现。"
    elif profile == "早盘集中放量试盘":
        purpose = "重点看早盘放量后能否守均价，若后续缩量回落，多数是试盘而非持续进攻。"
    elif profile == "尾盘集中放量修复":
        purpose = "重点看尾盘拉升是否为修复图形/抢次日预期，次日竞价承接是验证点。"
    elif profile == "盘中持续换手":
        purpose = "重点看全天换手是否伴随价格抬升，若只换手不涨，说明抛压仍重。"
    else:
        purpose = "量能分布未出现极端集中，继续结合关键线和收盘位置判断。"
    return (
        f"{profile}；早盘量占 {ratio(data.get('early_volume_share'))}，"
        f"盘中量占 {ratio(data.get('midday_volume_share'))}，"
        f"尾盘量占 {ratio(data.get('tail_volume_share'))}。{purpose}"
    )


def manual_intraday_volume_read(name: str) -> str:
    notes = sorted((WORKSPACE / "inputs" / "intraday_notes").glob(f"{DATE}*"))
    if not notes:
        return ""
    text = "\n".join(path.read_text(encoding="utf-8-sig", errors="ignore") for path in notes)
    if name == "中超控股" and "中超控股：收盘后中标公告与分时量能复核" in text:
        return (
            "人工分时截图复核：早盘快速放量试上方抛压，盘中压着均价附近横盘消化，"
            "尾盘再次放量抬收盘价。公告为收盘后披露，盘中动作不定义为公开公告反应，"
            "按公告前预期资金/疑似提前博弈资金处理；次日重点防做T兑现，核心看能否放量站稳 7.60。"
        )
    return ""


def intraday_volume_section(summary: dict) -> str:
    rows = []
    pools = summary.get("pools") or {}
    seen = set()
    for key, label in (("hold", "持有"), ("focus", "重点")):
        for stock in pools.get(key, []):
            name = stock.get("name")
            code = stock.get("code") or (summary.get("name_to_code") or {}).get(name)
            if not name or not code or code in seen:
                continue
            seen.add(code)
            rows.append(f"| {label} | {name} | {code} | {intraday_volume_read(name, code, summary)} |")
    if not rows:
        return "- 今日股票池未配置当前持有或重点关注，分时量能复核不生成。"
    return "\n".join(
        [
            "| 类型 | 股票 | 代码 | 分时量能判断 |",
            "| --- | --- | --- | --- |",
            *rows,
        ]
    )


def intraday_notes_section() -> str:
    notes = sorted((WORKSPACE / "inputs" / "intraday_notes").glob(f"{DATE}*"))
    if not notes:
        return f"- 今日是否录入intraday_notes：否。\n\n今日未发现 {DATE} 盘中记录文件，盘中产生的分时策略图只作为持仓风控参考，不自动等同于新的交易信号。"
    return "- 今日是否录入intraday_notes：是。\n\n| 股票 | 代码 | 题材标签 | 盘中判断 | 决策词 | Excel 联动 | 晚间结论 |\n| --- | --- | --- | --- | --- | --- | --- |\n| - | - | - | 已读取盘中记录 | 继续跟踪 | 按股票池规则 | 晚间复核 |"


def render_review(summary: dict) -> str:
    enrich_limit_up_from_cache(summary)
    indexes = summary["indexes"]
    breadth = summary["breadth"]
    limit = summary["limit_up"]
    focus_names = [item["name"] for item in summary["pools"].get("focus", [])]
    watch_names = [item["name"] for item in summary["pools"].get("watch", [])]
    breadth_text = "公开宽度接口本轮返回空样本，涨跌家数不作精确口径；以指数、涨跌停和板块结构辅助判断。"
    if breadth.get("available") and breadth.get("count", 0) > 1000:
        breadth_text = f"上涨 {breadth.get('rise')} 家，下跌 {breadth.get('fall')} 家，平盘 {breadth.get('flat')} 家。"

    return f"""# {TITLE_DATE} 复盘与当日策略

复盘日期：{DATE}
数据来源：zhituapi / 东方财富公开龙虎榜与公告 / 本地缓存
数据可信度：中高（市场宽度接口返回空样本，涨跌家数口径降级）

## 市场趋势

- 上证指数：{price(indexes['000001.SH'].get('c'))}，{pct(indexes['000001.SH'].get('pct'))}。
- 深证成指：{price(indexes['399001.SZ'].get('c'))}，{pct(indexes['399001.SZ'].get('pct'))}。
- 创业板指：{price(indexes['399006.SZ'].get('c'))}，{pct(indexes['399006.SZ'].get('pct'))}。
- 风险点：个股分化仍在，弱票反抽不等于趋势修复；持仓破箱票必须先看风控。
- 主线 1：元件/PCB/AI硬件链继续保持涨停扩散，是资金活跃方向。
- 主线 2：通用设备、机器人链条有活跃，但要等低位建仓、挖坑、反包三段验证。
- 主线 3：电力、电网设备涨停数量仍高，但个股分化大，持仓不能只靠板块标签乐观。

## 涨停板复盘

- 今日涨停数：{limit.get('today_count')}（昨日{limit.get('prev_count')}）。
- 今日跌停数：{limit.get('down_count')}。
- {large_cap_limit_line(summary)}
- 今日涨停成交额：{limit.get('amount_yi', 0):.2f} 亿。

| 板块 | 今日涨停数 | 昨日涨停数 | 变化 | 今日涨停成交额 |
| --- | ---: | ---: | ---: | ---: |
{board_table(summary)}

### 连板梯队

| 连板数 | 数量 | 个股 |
| --- | ---: | --- |
{board_ladder(summary)}

## 龙虎榜复盘

- 数据来源：东方财富公开龙虎榜。
- 今日是否有关联股票：否。

{lhb_section(summary)}

## 关注消息

- 数据来源：东方财富公告池。
- 今日是否有关注消息：是。

{news_section(summary)}

## 盘中个股记录与决策回看

{intraday_notes_section()}

## 分时量能复核

{intraday_volume_section(summary)}

## 股票池口径

- 当前持有、重点关注、持续关注和分时量能复核仅读取根目录 `review_stock_pool.xlsx`；盘中交易记录、日内监控和主升候选只作为对应模块的验证材料，不改写股票池。

## 当前持有

{holding_section(summary)}

## 重点关注

| 隔日优先级 | 股票 | 代码 | 短期评分 | 趋势阶段 | 基本面/盈利预测 | 历史/近期风险 | 明日动作 |
| --- | --- | --- | ---: | --- | --- | --- | --- |
{chr(10).join(stock_row(name, 'focus', summary) for name in focus_names)}

## 持续关注

| 隔日优先级 | 股票 | 代码 | 短期评分 | 趋势阶段 | 基本面/盈利预测 | 历史/近期风险 | 明日动作 |
| --- | --- | --- | ---: | --- | --- | --- | --- |
{chr(10).join(stock_row(name, 'watch', summary) for name in watch_names)}

## 今日复盘沉淀

- 有效信号：指数修复和涨停扩散可以证明情绪恢复，但必须落到个股反包、MA21 修复和成交量确认。
- 失效信号：持仓股未完成强反包时，不能因为板块活跃就把“等待确认”改成“左侧加仓”。
- 下一次要重点验证：机器人方向需要独立全板块扫描脚本，不应混入 daily_reviews；中超控股继续看 7.60 修复线和 MA21 收复。
"""


def render_robotics_selection(summary: dict) -> str:
    candidates = ["迎丰股份", "国机精工", "卧龙电驱", "金发科技", "巨轮智能"]
    rows = []
    for name in candidates:
        code = summary["name_to_code"].get(name)
        item = summary["stocks"].get(code)
        if not item:
            continue
        rows.append((score(name, item, "selection"), name, code, item))
    rows.sort(reverse=True)
    out = [
        f"# {DATE} 机器人板块选股（独立任务）",
        "",
        "说明：这是独立选股结果，不进入今日复盘正文。当前小蟹决策版本基于股票池与已知机器人候选排序，完整版本需补全全板块成分扫描。",
        "",
        "| 优先级 | 股票名称 | 股票代码 | 选中原因 | 策略信号 | 历史风险 |",
        "| ---: | --- | --- | --- | --- | --- |",
    ]
    for idx, (sc, name, code, item) in enumerate(rows, 1):
        signal = "MA21上方趋势修复" if (item.get("c") or 0) > (item.get("ma21") or 10**9) else "等待N字反包/MA21修复"
        out.append(
            f"| {idx} | {name} | {code} | 机器人方向候选，{FUNDAMENTAL.get(name, '需继续验证产业真实性')} | "
            f"{signal}，评分 {sc} | {RISK_NOTE.get(name, '无')} |"
        )
    return "\n".join(out) + "\n"


def main() -> None:
    summary = load_summary()
    OUT_REVIEW.write_text(render_review(summary), encoding="utf-8")
    OUT_SELECTION.write_text(render_robotics_selection(summary), encoding="utf-8")
    print(json.dumps({"review": str(OUT_REVIEW.relative_to(WORKSPACE)), "selection": str(OUT_SELECTION.relative_to(WORKSPACE))}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
