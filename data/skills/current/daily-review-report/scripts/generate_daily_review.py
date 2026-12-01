from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import market_data
import review_renderer as renderer


def find_workspace() -> Path:
    return market_data.find_workspace()


WORKSPACE = find_workspace()


def previous_available_date(date: str) -> str:
    candidates = []
    data_root = WORKSPACE / "data" / "daily_data"
    if data_root.exists():
        for path in data_root.iterdir():
            if path.is_dir() and path.name < date and len(path.name) == 10 and path.name[4] == "-":
                candidates.append(path.name)
    if candidates:
        return sorted(candidates)[-1]
    day = datetime.strptime(date, "%Y-%m-%d").date()
    while True:
        day -= timedelta(days=1)
        if day.weekday() < 5:
            return day.isoformat()


def title_date(date: str) -> str:
    return datetime.strptime(date, "%Y-%m-%d").strftime("%m%d")


def configure_renderer(date: str) -> tuple[Path, Path, Path]:
    summary_path = WORKSPACE / "data" / "daily_data" / date / "derived" / "business_summary.json"
    out_review = WORKSPACE / "outputs" / "daily_reviews" / f"{date}_a_share_review.md"
    out_selection = WORKSPACE / "outputs" / "debug_outputs" / f"{date}_robotics_selection.md"
    renderer.DATE = date
    renderer.TITLE_DATE = title_date(date)
    renderer.WORKSPACE = WORKSPACE
    renderer.SUMMARY_PATH = summary_path
    renderer.OUT_REVIEW = out_review
    renderer.OUT_SELECTION = out_selection
    return summary_path, out_review, out_selection


def extract_section(text: str, title: str) -> str:
    pattern = re.compile(rf"^##\s+{re.escape(title)}\s*$", re.M)
    match = pattern.search(text)
    if not match:
        return ""
    start = match.end()
    next_match = re.search(r"^##\s+", text[start:], re.M)
    end = start + next_match.start() if next_match else len(text)
    return text[start:end].strip()


def parse_markdown_table(section: str) -> list[dict[str, str]]:
    lines = [line.strip() for line in section.splitlines() if line.strip().startswith("|")]
    if len(lines) < 3:
        return []
    headers = [cell.strip() for cell in lines[0].strip("|").split("|")]
    rows: list[dict[str, str]] = []
    for line in lines[2:]:
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != len(headers):
            continue
        row = dict(zip(headers, cells))
        if row.get("ID") and row.get("预测命题"):
            rows.append(row)
    return rows


def load_premarket_propositions(date: str) -> list[dict[str, str]]:
    plan = read_input_text("premarket_plans", date)
    return parse_markdown_table(extract_section(plan, "盘前预测命题"))


def parse_weight(value: str | None) -> int:
    match = re.search(r"\d+", value or "")
    if not match:
        return 1
    return max(1, min(3, int(match.group(0))))


def stock_by_name(summary: dict, name: str) -> dict:
    code = summary.get("name_to_code", {}).get(name)
    item = summary.get("stocks", {}).get(code) if code else None
    return item if isinstance(item, dict) else {}


def stock_pct(summary: dict, name: str) -> float | None:
    value = stock_by_name(summary, name).get("pct")
    return float(value) if isinstance(value, int | float) else None


def stock_close(summary: dict, name: str) -> float | None:
    value = stock_by_name(summary, name).get("c")
    return float(value) if isinstance(value, int | float) else None


def avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def board_total(summary: dict, names: list[str], key: str = "board_counts") -> int:
    counts = summary.get("limit_up", {}).get(key, {})
    return sum(int(counts.get(name, 0) or 0) for name in names)


def format_accuracy(value: float | None) -> str:
    return "无可评分命题" if value is None else f"{value:.0%}"


def format_optional_pct(value: float | None) -> str:
    return "缺失" if value is None else f"{value:.2f}%"


def score_label(score: float | None, status: str) -> str:
    if status == "not_triggered":
        return "未触发"
    if score == 1:
        return "命中"
    if score == 0.5:
        return "部分命中"
    if score == 0:
        return "未命中"
    return "待人工复核"


def evaluate_proposition(item: dict[str, str], summary: dict) -> dict:
    text = " ".join(
        item.get(key, "")
        for key in ["预测命题", "触发条件", "验证指标", "预期动作", "失效条件"]
    )
    weight = parse_weight(item.get("权重"))
    limit = summary.get("limit_up", {})
    today_limit = int(limit.get("today_count") or 0)
    prev_limit = int(limit.get("prev_count") or 0)
    down_count = int(limit.get("down_count") or 0)
    result = {
        "id": item.get("ID", ""),
        "text": item.get("预测命题", ""),
        "weight": weight,
        "status": "reviewed",
        "score": None,
        "reason": "当前脚本未覆盖该命题类型，需要人工复核。",
        "failure_reason": "manual_review_required",
        "self_check": "命题需要拆成更明确的触发条件和验证指标。",
    }

    if any(word in text for word in ["0608", "0609", "下周", "下周初"]):
        result.update(
            status="not_triggered",
            score=None,
            reason="验证窗口未到，今日只记录为后续观察，不纳入当日正确率。",
            failure_reason="future_window_not_due",
            self_check="跨日命题必须在指定窗口再评分。",
        )
        return result

    if "超声电子" in text:
        close = stock_close(summary, "超声电子")
        pct = stock_pct(summary, "超声电子")
        tech_boards = ["元件", "通信设备", "光学光电", "半导体", "消费电子", "IT服务Ⅱ", "其他电子", "电子化学"]
        today_tech = board_total(summary, tech_boards)
        prev_tech = board_total(summary, tech_boards, "prev_board_counts")
        if close is None or pct is None:
            result.update(reason="缺少超声电子收盘价或涨跌幅，无法评分。")
        elif pct >= 0 and today_tech >= prev_tech:
            result.update(
                score=1.0,
                reason=f"超声电子收 {close:.2f}，涨跌幅 {pct:.2f}%，科技相关涨停 {today_tech}/{prev_tech}，趋势跟随命题命中。",
                failure_reason="none",
                self_check="无需自查，个股承接和板块扩散同步成立。",
            )
        elif pct > -3 and today_tech >= max(prev_tech * 0.5, 1):
            result.update(
                score=0.5,
                reason=f"超声电子收 {close:.2f}，涨跌幅 {pct:.2f}%，科技相关涨停 {today_tech}/{prev_tech}，个股低开拉起有局部承接但板块扩散不足。",
                failure_reason="underweighted_emotion_risk",
                self_check="算力+5G趋势票需要同时验证个股承接和板块扩散，不能只看盘中拉起。",
            )
        else:
            result.update(
                score=0.0,
                reason=f"超声电子收 {close:.2f}，涨跌幅 {pct:.2f}%，科技相关涨停 {today_tech}/{prev_tech}，趋势跟随条件未确认。",
                failure_reason="underweighted_emotion_risk",
                self_check="低开后拉起不能单独作为趋势有效证据，收盘位置和板块扩散必须一起验证。",
            )
        return result

    if "中超控股" in text or "7.60" in text or "7.30" in text:
        close = stock_close(summary, "中超控股")
        if close is None:
            result.update(reason="缺少中超控股收盘价，无法评分。")
        elif "速度型" in text or "主力资金" in text or "商业航天" in text:
            related_lhb = summary.get("related_lhb") or []
            zc_lhb = [
                row for row in related_lhb
                if str(row.get("SECURITY_CODE", "")).zfill(6) == "002471"
            ]
            net = sum(float(row.get("BILLBOARD_NET_AMT") or row.get("NET_BUY_AMT") or 0) for row in zc_lhb)
            if close >= 8.0 and net >= 0:
                result.update(
                    score=1.0,
                    reason=f"中超控股收 {close:.2f}，收回关键结构，龙虎榜净买约 {net / 10000:.2f} 万，主力资金维护和速度型结构假设命中。",
                    failure_reason="none",
                    self_check="无需自查，主力维护和结构修复同步成立。",
                )
            elif close >= 7.60:
                result.update(
                    score=0.5,
                    reason=f"中超控股收 {close:.2f}，已收回 7.60，但资金净额和持续性仍需次日确认。",
                    failure_reason="theme_without_capital",
                    self_check="速度型案例需要继续跟踪换手承接和次日是否提速，不能只用收回关键位定满分。",
                )
            else:
                result.update(
                    score=0.0,
                    reason=f"中超控股收 {close:.2f}，未收回 7.60，速度型结构未确认。",
                    failure_reason="capital_without_buy_point",
                    self_check="主力在场叙事必须服从关键结构和资金承接。",
                )
        elif close < 7.60:
            result.update(
                score=1.0,
                reason=f"中超控股收 {close:.2f}，未收回 7.60，继续按破箱风控处理，盘前纪律命中。",
                failure_reason="none",
                self_check="无需自查，纪律型命题有效。",
            )
        else:
            result.update(
                status="not_triggered",
                score=None,
                reason=f"中超控股收 {close:.2f}，已收回 7.60，盘前的弱势风控条件未触发。",
                failure_reason="condition_not_triggered",
                self_check="观察强反包是否能持续，而不是继续套用破箱分支。",
            )
        return result

    if any(word in text for word in ["机器人", "国机精工", "卧龙电驱", "迎丰股份", "巨轮智能"]):
        names = ["国机精工", "卧龙电驱", "迎丰股份", "巨轮智能"]
        pcts = [value for value in (stock_pct(summary, name) for name in names) if value is not None]
        robot_boards = ["通用设备", "自动化设", "自动化设备", "专用设备", "电机Ⅱ"]
        today_robot = board_total(summary, robot_boards)
        prev_robot = board_total(summary, robot_boards, "prev_board_counts")
        mean_pct = avg(pcts)
        if mean_pct is not None and (mean_pct >= 1 or today_robot > prev_robot):
            result.update(
                score=1.0,
                reason=f"机器人观察股平均涨跌幅 {mean_pct:.2f}%，相关涨停 {today_robot} 只，主动性验证较强。",
                failure_reason="none",
                self_check="无需自查，低位主动资金假设得到验证。",
            )
        elif mean_pct is not None and (mean_pct > -2 or today_robot >= prev_robot):
            result.update(
                score=0.5,
                reason=f"机器人观察股平均涨跌幅 {mean_pct:.2f}%，相关涨停 {today_robot} 只，只有局部承接。",
                failure_reason="theme_without_capital",
                self_check="机器人命题应区分板块热度、核心个股主动性和买点确认。",
            )
        else:
            result.update(
                score=0.0,
                reason=f"机器人观察股平均涨跌幅 {format_optional_pct(mean_pct)}；相关涨停 {today_robot} 只，未出现主动拉升。",
                failure_reason="theme_without_capital",
                self_check="只看到产业方向不够，必须等待主动资金和 N 字反包触发。",
            )
        return result

    if any(word in text for word in ["科技", "AI硬件", "AI 硬件", "PCB", "CPO", "光通信", "半导体", "新质生产力"]):
        tech_boards = ["元件", "通信设备", "光学光电", "半导体", "消费电子", "IT服务Ⅱ", "其他电子", "电子化学"]
        today_tech = board_total(summary, tech_boards)
        prev_tech = board_total(summary, tech_boards, "prev_board_counts")
        core_names = ["超声电子", "中天科技", "东材科技", "世运电路", "雅克科技", "大为股份"]
        pcts = [value for value in (stock_pct(summary, name) for name in core_names) if value is not None]
        mean_pct = avg(pcts)
        if mean_pct is not None and today_tech >= prev_tech and mean_pct >= 0:
            result.update(
                score=1.0,
                reason=f"科技相关涨停 {today_tech} 只，核心观察股平均 {mean_pct:.2f}%，放量承接成立。",
                failure_reason="none",
                self_check="无需自查，科技主线承接命题有效。",
            )
        elif mean_pct is not None and (today_tech >= prev_tech * 0.7 or mean_pct > -2):
            result.update(
                score=0.5,
                reason=f"科技相关涨停 {today_tech}/{prev_tech}，核心观察股平均 {mean_pct:.2f}%，承接不完整。",
                failure_reason="underweighted_emotion_risk",
                self_check="科技命题需要加入高位拥挤和涨停扩散收缩过滤。",
            )
        else:
            result.update(
                score=0.0,
                reason=f"科技相关涨停 {today_tech}/{prev_tech}，核心观察股平均 {format_optional_pct(mean_pct)}，承接失败。",
                failure_reason="underweighted_emotion_risk",
                self_check="盘前对科技主线的权重过高时，必须先看情绪退潮和核心票破位。",
            )
        return result

    if "涨停数" in text or "跌停数" in text or "连板" in text or "情绪" in text:
        if today_limit > prev_limit and down_count <= 25:
            result.update(
                score=1.0,
                reason=f"涨停数从 {prev_limit} 扩至 {today_limit}，跌停降至 {down_count}，情绪修复和低位拿货假设成立。",
                failure_reason="none",
                self_check="无需自查，情绪扩散判断有效。",
            )
        elif today_limit >= prev_limit * 0.75 and down_count < 40:
            result.update(
                score=0.5,
                reason=f"涨停数 {today_limit} 较昨日 {prev_limit} 未形成强扩散，跌停 {down_count}，情绪只算局部修复。",
                failure_reason="underweighted_emotion_risk",
                self_check="情绪命题要同时约束涨停扩散、跌停收缩和连板晋级。",
            )
        else:
            result.update(
                score=0.0,
                reason=f"涨停数从 {prev_limit} 降至 {today_limit}，跌停 {down_count}，情绪假设失败。",
                failure_reason="underweighted_emotion_risk",
                self_check="盘前低估了强势股兑现和情绪收缩风险。",
            )
        return result

    if "指数" in text and ("主线" in text or "成交额" in text):
        index_pcts = [
            float(item.get("pct"))
            for item in summary.get("indexes", {}).values()
            if isinstance(item.get("pct"), int | float)
        ]
        mean_index = avg(index_pcts)
        if mean_index is not None and mean_index > 0 and today_limit <= prev_limit:
            result.update(
                score=1.0,
                reason=f"指数平均 {mean_index:.2f}%，但涨停数未扩散，符合指数修复而主线不清的防守命题。",
                failure_reason="none",
                self_check="无需自查，指数与主线分离识别有效。",
            )
        elif mean_index is not None and mean_index <= 0:
            result.update(
                status="not_triggered",
                score=None,
                reason=f"指数平均 {mean_index:.2f}%，未出现指数红盘弱修复场景，不纳入评分。",
                failure_reason="condition_not_triggered",
                self_check="等待指数红盘但主线分散的场景再评分。",
            )
        else:
            result.update(
                score=0.5,
                reason=f"指数平均 {mean_index:.2f}%，主线清晰度需要人工结合盘面复核。",
                failure_reason="manual_review_required",
                self_check="指数类命题需要更明确的主线清晰度量化口径。",
            )
        return result

    return result


def evaluate_premarket_predictions(date: str, summary: dict) -> dict | None:
    propositions = load_premarket_propositions(date)
    if not propositions:
        return None
    evaluations = [evaluate_proposition(item, summary) for item in propositions]
    scored = [item for item in evaluations if item.get("score") is not None]
    raw_accuracy = avg([float(item["score"]) for item in scored])
    total_weight = sum(int(item["weight"]) for item in scored)
    weighted_accuracy = (
        sum(float(item["score"]) * int(item["weight"]) for item in scored) / total_weight
        if total_weight
        else None
    )
    failures = Counter(
        item["failure_reason"]
        for item in scored
        if item.get("failure_reason") not in {"none", "condition_not_triggered"}
    )
    high_impact_miss = any(
        item.get("score") == 0 and int(item.get("weight") or 1) >= 3
        for item in scored
    )
    low_quality = (weighted_accuracy is not None and weighted_accuracy < 0.6) or high_impact_miss
    return {
        "date": date,
        "evaluations": evaluations,
        "raw_accuracy": raw_accuracy,
        "weighted_accuracy": weighted_accuracy,
        "failure_counts": failures,
        "low_quality": low_quality,
        "high_impact_miss": high_impact_miss,
    }


def render_premarket_evaluation_section(evaluation: dict | None) -> str:
    if not evaluation:
        return "## 盘前策略评估\n\n- 今日未找到 `## 盘前预测命题`，本模块不评分。\n"
    rows = []
    for item in evaluation["evaluations"]:
        rows.append(
            "| {id} | {label} | {weight} | {reason} | {failure} |".format(
                id=item["id"],
                label=score_label(item.get("score"), item.get("status", "")),
                weight=item["weight"],
                reason=item["reason"],
                failure=item["failure_reason"],
            )
        )
    failure_counts = evaluation["failure_counts"]
    if failure_counts:
        failure_line = "；".join(f"{key}×{value}" for key, value in failure_counts.items())
    else:
        failure_line = "无显著失败原因。"
    if evaluation["low_quality"]:
        self_check = (
            "- 低质量自查：本次盘前预测质量偏低，需要回看是否过度依赖题材标签、外部映射或主观主线假设。\n"
            "- 修正方向：先用涨停扩散、跌停收缩、核心票收盘位置验证市场阶段，再决定是否提高主线权重；高权重命题必须写清楚失效条件。"
        )
    else:
        self_check = "- 质量自查：本次未触发低质量阈值，继续保留失败原因统计，观察是否反复出现。"
    return f"""## 盘前策略评估

- raw_accuracy：{format_accuracy(evaluation["raw_accuracy"])}。
- weighted_accuracy：{format_accuracy(evaluation["weighted_accuracy"])}。
- 失败原因统计：{failure_line}

| 命题 | 结果 | 权重 | 复盘判断 | 自查标签 |
| --- | --- | ---: | --- | --- |
{chr(10).join(rows)}

{self_check}
"""


def write_premarket_prediction_backtest(evaluation: dict | None) -> Path | None:
    if not evaluation:
        return None
    date = evaluation["date"]
    out = WORKSPACE / "outputs" / "debug_outputs" / f"{date}_premarket_prediction_backtest.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    table_rows = []
    for item in evaluation["evaluations"]:
        table_rows.append(
            "| {id} | {text} | {label} | {weight} | {reason} | {failure} | {self_check} |".format(
                id=item["id"],
                text=item["text"],
                label=score_label(item.get("score"), item.get("status", "")),
                weight=item["weight"],
                reason=item["reason"],
                failure=item["failure_reason"],
                self_check=item["self_check"],
            )
        )
    failure_counts = evaluation["failure_counts"]
    failure_lines = "\n".join(f"- {key}: {value}" for key, value in failure_counts.items()) or "- 无显著失败原因。"
    optimize = "是，需自查并修正盘前模型。" if evaluation["low_quality"] else "否，继续观察失败原因是否重复出现。"
    out.write_text(
        f"""# {date} 盘前预测回测

回测对象：`workspace/inputs/premarket_plans/{date}_premarket_plan.md` 的 `## 盘前预测命题`。

## 逐条验证

| ID | 预测命题 | 评分 | 权重 | 复盘判断 | 失败原因 | 自查 |
| --- | --- | --- | ---: | --- | --- | --- |
{chr(10).join(table_rows)}

## 正确率

- raw_accuracy：{format_accuracy(evaluation["raw_accuracy"])}。
- weighted_accuracy：{format_accuracy(evaluation["weighted_accuracy"])}。

## 失败原因统计

{failure_lines}

## 是否触发模型优化

{optimize}

## 模型修正建议

- 若 `underweighted_emotion_risk` 重复出现，盘前必须提高涨停扩散、跌停收缩、核心票破位的权重。
- 若 `theme_without_capital` 重复出现，盘前命题必须把题材方向和主动资金确认拆开。
- 若 `manual_review_required` 重复出现，说明命题不可评分，需要改写触发条件和验证指标。
""",
        encoding="utf-8",
    )
    return out


def read_input_text(folder: str, date: str) -> str:
    input_dir = WORKSPACE / "inputs" / folder
    if not input_dir.exists():
        return ""
    parts = []
    for path in sorted(input_dir.glob(f"{date}*")):
        parts.append(path.read_text(encoding="utf-8-sig"))
    return "\n\n".join(parts)


def market_lines(date: str, summary: dict) -> list[str]:
    plan = read_input_text("premarket_plans", date)
    main_pool = [item.get("name") for item in summary.get("pools", {}).get("main", []) if item.get("name")]
    if any(word in plan for word in ["光通信", "PCB", "CPO", "AI硬件", "AI 硬件"]):
        return [
            "风险点：个股分化仍在，弱票反抽不等于趋势修复；持仓破箱票必须先看风控，强票也要防短线一致性过热后的回踩。",
            "主线 1：光通信/PCB/CPO/新材料继续归入 AI硬件主线，属于人工智能基础设施建设方向，是今日仍需优先跟踪的资金活跃方向。",
            "主线 2：通用设备、机器人链条仍处于低位建仓和 N 字反包验证阶段，要等低位建仓、挖坑、反包三段完成后再提高确定性。",
            "主线 3：储能、军工等方向有表现，但部分强势股存在多概念叠加，暂按次级轮动或干扰项处理，不能直接替代 AI硬件主线。",
        ]
    main_text = "、".join(main_pool[:6]) if main_pool else "AI硬件、机器人、电力设备等股票池主线"
    return [
        "风险点：个股分化仍在，弱票反抽不等于趋势修复；持仓票必须先看风控和个股确认。",
        f"主线 1：优先跟踪股票池主线：{main_text}。",
        "主线 2：趋势股继续看量价承接、关键均线和分时主动进攻，不能只靠板块标签乐观。",
        "主线 3：低位方向按建仓、挖坑、反包三段验证处理，未确认前不提前重仓定性。",
    ]


def split_markdown_row(line: str) -> list[str]:
    text = line.strip()
    if not (text.startswith("|") and text.endswith("|")):
        return []
    return [cell.strip() for cell in text.strip("|").split("|")]


def compact_intraday_text(value: str, limit: int = 96) -> str:
    text = re.sub(r"\s+", " ", value.replace("|", "/")).strip()
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def extract_heading_bullets(block: str, heading: str, limit: int = 2) -> str:
    match = re.search(rf"(?m)^### {re.escape(heading)}\s*$", block)
    if not match:
        return ""
    tail = block[match.end() :]
    next_heading = re.search(r"(?m)^#{2,3} ", tail)
    section = tail[: next_heading.start()] if next_heading else tail
    bullets = []
    for line in section.splitlines():
        stripped = line.strip()
        if stripped.startswith("- "):
            bullets.append(stripped[2:].strip())
    return "；".join(bullets[:limit])


def parse_vertical_markdown_table(block: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in block.splitlines():
        cells = split_markdown_row(line)
        if len(cells) != 2:
            continue
        key, value = cells
        if not key or key == "---" or set(key) <= {"-", ":", " "}:
            continue
        if value and set(value) <= {"-", ":", " "}:
            continue
        values[key.strip()] = value.strip()
    return values


def parse_intraday_section_rows(text: str) -> list[tuple[str, str, str, str, str]]:
    rows: list[tuple[str, str, str, str, str]] = []
    chunks = re.split(r"(?m)^## ", text)
    for chunk in chunks[1:]:
        title, _, body = chunk.partition("\n")
        title = title.strip()
        if not title or title == "案例表":
            continue

        fields = parse_vertical_markdown_table(body)
        name = fields.get("股票", "").strip()
        code = fields.get("代码", "").strip()
        model = fields.get("模式类型", fields.get("model_candidate", "盘中模型")).strip() or "盘中模型"

        if not name:
            prefix = re.split(r"[：:]", title, maxsplit=1)[0].strip()
            if "SpaceX" in title:
                name = "SpaceX太空算力线索"
                model = "商业航天叙事线索"
            elif "资金博弈" in title or "引导资金" in title:
                name = "上午资金博弈"
                model = fields.get("model_candidate", "引导资金低成本回补模型").strip()
            else:
                name = prefix
        if not code:
            code = "-"

        read = extract_heading_bullets(body, "盘中判断")
        verify = extract_heading_bullets(body, "晚间验证点")
        if not read:
            read = "已读取盘中记录，待晚间结合量价复核。"
        if not verify:
            verify = "复盘时结合量价和股票池优先级再判断。"

        rows.append(
            (
                compact_intraday_text(name, 24),
                compact_intraday_text(code, 12),
                compact_intraday_text(model, 36),
                compact_intraday_text(read),
                compact_intraday_text(verify),
            )
        )
    return rows


def parse_intraday_case_rows(text: str) -> list[tuple[str, str, str, str, str]]:
    rows: list[tuple[str, str, str, str, str]] = []
    in_case_table = False
    headers: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            in_case_table = stripped == "## 案例表"
            headers = []
            continue
        if not in_case_table or not stripped.startswith("|"):
            continue
        cells = split_markdown_row(stripped)
        if not cells:
            continue
        if set("".join(cells)) <= {"-", ":", " "}:
            continue
        if "股票" in cells and "代码" in cells:
            headers = cells
            continue
        if not headers or len(cells) < len(headers):
            continue
        item = dict(zip(headers, cells))
        name = item.get("股票", "").strip()
        code = item.get("代码", "").strip()
        if not name or name == "-":
            continue
        rows.append(
            (
                name,
                code,
                item.get("模式类型", "盘中记录").strip() or "盘中记录",
                item.get("盘中判断", "已读取盘中记录，待晚间结合量价复核。").strip(),
                item.get("晚间验证", "复盘时结合量价和股票池优先级再判断。").strip(),
            )
        )
    return rows


def fallback_intraday_rows(text: str) -> list[tuple[str, str, str, str, str]]:
    rows = []
    known = [
        ("超声电子", "000823", "热点方向趋势案例", "趋势仍在，属于 AI硬件/PCB/光通信链的热点方向案例", "看关键均线与量价承接是否继续有效"),
        ("迎丰股份", "605055", "机器人趋势跟随案例", "量价和趋势仍没有问题，按趋势继续跟随", "看箱体/均线支撑是否有效，成交量是否异常放大"),
        ("国机精工", "002046", "机器人/N字反包创新高案例", "短期波动不改资金仍在场内的判断，等待创新高确认", "看是否具备缩量调整、资金未走、突破新高条件"),
        ("东方电气", "600875", "大市值电气设备波段案例", "前底支撑和小箱体突破是后续确认点，不按短线情绪票处理", "看前底支撑、小箱体突破和大市值资金承接"),
        ("生益电子", "688183", "CPO/元器件中线 N 字反包案例", "回踩更像主动打压洗盘的待验证形态，按中线趋势观察", "看回踩是否缩量、反包结构是否守住、CPO/元器件是否承接"),
    ]
    for name, code, model, read, verify in known:
        if name in text:
            rows.append((name, code, model, read, verify))
    return rows


def intraday_notes_section(date: str) -> str:
    text = read_input_text("intraday_notes", date)
    if not text:
        return "- 今日是否录入intraday_notes：否。\n\n今日未发现盘中记录文件，盘中模型不新增信号。"
    parsed_rows = parse_intraday_case_rows(text) or parse_intraday_section_rows(text) or fallback_intraday_rows(text)
    rows = [
        f"| {name} | {code} | {model} | {read} | {verify} |"
        for name, code, model, read, verify in parsed_rows
    ]
    if not rows:
        rows.append("| - | - | 盘中记录 | 已读取盘中记录，按输入内容沉淀为晚间复核材料 | 复盘时结合量价和股票池优先级再判断 |")
    return (
        "- 今日是否录入intraday_notes：是。\n\n"
        "| 股票 | 代码 | 模式类型 | 盘中判断 | 晚间验证 |\n"
        "| --- | --- | --- | --- | --- |\n"
        + "\n".join(rows)
    )


def render_review(date: str, summary: dict, premarket_evaluation: dict | None = None) -> str:
    renderer.enrich_limit_up_from_cache(summary)
    indexes = summary["indexes"]
    limit = summary["limit_up"]
    focus_names = [item["name"] for item in summary["pools"].get("focus", [])]
    watch_names = [item["name"] for item in summary["pools"].get("watch", [])]
    trend_lines = "\n".join(f"- {line}" for line in market_lines(date, summary))

    return f"""# {title_date(date)} 复盘与当日策略

复盘日期：{title_date(date)}
数据来源：zhituapi / 东方财富公开龙虎榜与公告 / 本地缓存
数据可信度：中高（以收盘行情、涨跌停池、龙虎榜与公告为核心口径）

## 市场趋势

- 上证指数：{renderer.price(indexes['000001.SH'].get('c'))}，{renderer.pct(indexes['000001.SH'].get('pct'))}。
- 深证成指：{renderer.price(indexes['399001.SZ'].get('c'))}，{renderer.pct(indexes['399001.SZ'].get('pct'))}。
- 创业板指：{renderer.price(indexes['399006.SZ'].get('c'))}，{renderer.pct(indexes['399006.SZ'].get('pct'))}。
{trend_lines}

## 涨停板复盘

- 今日涨停数：{limit.get('today_count')}（昨日{limit.get('prev_count')}）。
- 今日跌停数：{limit.get('down_count')}。
- {renderer.large_cap_limit_line(summary)}
- 今日涨停成交额：{limit.get('amount_yi', 0):.2f} 亿。

| 板块 | 今日涨停数 | 昨日涨停数 | 变化 | 今日涨停成交额 |
| --- | ---: | ---: | ---: | ---: |
{renderer.board_table(summary)}

### 连板梯队

| 连板数 | 数量 | 个股 |
| --- | ---: | --- |
{renderer.board_ladder(summary)}

## 龙虎榜复盘

- 数据来源：东方财富公开龙虎榜。
- 今日是否有关联股票：{'是' if summary.get('related_lhb') else '否'}。

{renderer.lhb_section(summary)}

## 关注消息

- 数据来源：东方财富公告池。
- 今日是否有关联消息：是。

{renderer.news_section(summary)}

## 盘中个股记录与决策回看

{intraday_notes_section(date)}

{render_premarket_evaluation_section(premarket_evaluation)}

## 分时量能复核

{renderer.intraday_volume_section(summary)}

## 股票池口径

- 当前持有、重点关注、持续关注和分时量能复核仅读取根目录 `review_stock_pool.xlsx`；盘中交易记录、日内监控和主升候选只作为对应模块的验证材料，不改写股票池。

## 当前持有

{renderer.holding_section(summary)}

## 重点关注

| 隔日优先级 | 股票 | 代码 | 短期评分 | 趋势阶段 | 基本面/盈利预测 | 历史/近期风险 | 明日动作 |
| --- | --- | --- | ---: | --- | --- | --- | --- |
{chr(10).join(renderer.stock_row(name, 'focus', summary) for name in focus_names)}

## 持续关注

| 隔日优先级 | 股票 | 代码 | 短期评分 | 趋势阶段 | 基本面/盈利预测 | 历史/近期风险 | 明日动作 |
| --- | --- | --- | ---: | --- | --- | --- | --- |
{chr(10).join(renderer.stock_row(name, 'watch', summary) for name in watch_names)}

## 今日复盘沉淀

- 有效信号：主线判断必须落到个股反包、MA21 修复、成交量确认和板块共振。
- 失效信号：持仓股未完成强反包时，不能因为板块活跃就把“等待确认”改成“左侧加仓”。
- 下一次要重点验证：当前持有继续按目标策略和次日条件跟踪；机器人方向继续观察低位建仓、缩量挖坑、N 字反包创新高三段式。
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate XiaoXie daily stock review.")
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    parser.add_argument("--prev-date")
    parser.add_argument("--force", action="store_true", help="Rebuild data summary even when cache exists")
    args = parser.parse_args()

    prev_date = args.prev_date or previous_available_date(args.date)
    _, out_review, out_selection = configure_renderer(args.date)
    summary = market_data.build_business_summary(WORKSPACE, args.date, prev_date, force=args.force)
    premarket_evaluation = evaluate_premarket_predictions(args.date, summary)
    out_review.parent.mkdir(parents=True, exist_ok=True)
    out_selection.parent.mkdir(parents=True, exist_ok=True)
    out_review.write_text(render_review(args.date, summary, premarket_evaluation), encoding="utf-8")
    out_selection.write_text(renderer.render_robotics_selection(summary), encoding="utf-8")
    backtest = write_premarket_prediction_backtest(premarket_evaluation)
    print(
        json.dumps(
            {
                "date": args.date,
                "prev_date": prev_date,
                "review": str(out_review.relative_to(WORKSPACE)),
                "selection": str(out_selection.relative_to(WORKSPACE)),
                "premarket_prediction_backtest": str(backtest.relative_to(WORKSPACE)) if backtest else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
