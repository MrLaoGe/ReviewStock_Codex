from __future__ import annotations

import argparse
import re
from pathlib import Path


def find_workspace() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists():
            return parent / "data" / "workspace"
        if (parent / "WORKSPACE.md").exists():
            return parent
    raise RuntimeError("Cannot locate workspace")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def extract_section(text: str, title: str) -> str:
    pattern = re.compile(rf"^##\s+{re.escape(title)}\s*$", re.M)
    match = pattern.search(text)
    if not match:
        return ""
    start = match.end()
    next_match = re.search(r"^##\s+", text[start:], re.M)
    end = start + next_match.start() if next_match else len(text)
    return text[start:end].strip()


def parse_table(section: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    lines = [line.strip() for line in section.splitlines() if line.strip().startswith("|")]
    if len(lines) < 3:
        return rows
    headers = [cell.strip() for cell in lines[0].strip("|").split("|")]
    for line in lines[2:]:
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != len(headers):
            continue
        row = dict(zip(headers, cells))
        if row.get("ID"):
            rows.append(row)
    return rows


def compact_market(review: str) -> str:
    parts = []
    for title in ["市场趋势", "涨停板复盘", "当前持有", "今日复盘沉淀"]:
        section = extract_section(review, title)
        if section:
            lines = [line for line in section.splitlines() if line.strip()]
            parts.append(f"### {title}\n" + "\n".join(lines[:18]))
    return "\n\n".join(parts) if parts else "未读取到每日复盘关键段落。"


def render(date: str, propositions: list[dict[str, str]], review: str) -> str:
    rows = []
    for item in propositions:
        weight = item.get("权重", "1") or "1"
        rows.append(
            "| {id} | {text} | {trigger} | {metric} | 待人工/模型评分 | 待分类 | {weight} | |".format(
                id=item.get("ID", ""),
                text=item.get("预测命题", ""),
                trigger=item.get("触发条件", ""),
                metric=item.get("验证指标", ""),
                weight=weight,
            )
        )
    table = "\n".join(rows) if rows else "| - | 未找到盘前预测命题 | - | - | 未评分 | missing_prediction_table | 0 | |"
    return f"""# {date} 盘前预测回测

回测对象：`workspace/inputs/premarket_plans/{date}_premarket_plan.md` 的 `## 盘前预测命题`。

## 当日真实盘面

{compact_market(review)}

## 逐条验证

| ID | 预测命题 | 触发条件 | 验证指标 | 评分 | 失败原因 | 权重 | 备注 |
| --- | --- | --- | --- | --- | --- | ---: | --- |
{table}

## 正确率

- raw_accuracy：待评分。
- weighted_accuracy：待评分。

## 失败原因统计

- 待评分后统计。

## 是否触发模型优化

未评分，暂不触发。

## 模型修正建议

- 评分后判断是否需要新增触发条件、失效条件、权重调整或市场阶段过滤。

## 结论

本文件为自动生成的回测模板。完成评分后，如果同一失败原因多次出现或显著拉低加权正确率，需要更新小蟹交易模型库。
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Create premarket prediction backtest template.")
    parser.add_argument("--date", required=True)
    args = parser.parse_args()

    workspace = find_workspace()
    plan = workspace / "inputs" / "premarket_plans" / f"{args.date}_premarket_plan.md"
    review = workspace / "outputs" / "daily_reviews" / f"{args.date}_a_share_review.md"
    out = workspace / "outputs" / "debug_outputs" / f"{args.date}_premarket_prediction_backtest.md"

    plan_text = read(plan)
    review_text = read(review)
    propositions = parse_table(extract_section(plan_text, "盘前预测命题"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(args.date, propositions, review_text), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
