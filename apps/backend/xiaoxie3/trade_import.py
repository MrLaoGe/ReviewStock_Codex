from __future__ import annotations

import csv
import io
import re
from datetime import date

from pydantic import BaseModel, Field

from .contracts import TradeAction


class ImportPreview(BaseModel):
    actions: list[TradeAction] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def parse_trade_text(text: str, default_date: str | None = None) -> ImportPreview:
    trade_date = default_date or date.today().isoformat()
    actions: list[TradeAction] = []
    errors: list[str] = []
    normalized = text.strip()
    if not normalized:
        return ImportPreview(errors=["导入内容为空"])

    reader = csv.reader(io.StringIO(normalized))
    for line_no, row in enumerate(reader, start=1):
        cells = [cell.strip() for cell in row if cell.strip()]
        if len(cells) == 1:
            cells = re.split(r"\s+", cells[0])
        if len(cells) < 5:
            errors.append(f"第 {line_no} 行字段不足：需要 代码 方向 价格 股数 名称")
            continue
        try:
            code = cells[0]
            direction = cells[1]
            price = float(cells[2])
            shares = int(float(cells[3]))
            name = cells[4]
            trade_time = cells[5] if len(cells) >= 6 else None
            if direction not in {"买入", "卖出", "持有", "观察"}:
                errors.append(f"第 {line_no} 行方向不支持：{direction}")
                continue
            actions.append(
                TradeAction(
                    trade_date=trade_date,
                    trade_time=trade_time,
                    code=code,
                    name=name,
                    direction=direction,
                    price=price,
                    shares=shares,
                    source="文本导入",
                    note=f"从第 {line_no} 行导入",
                )
            )
        except Exception as exc:
            errors.append(f"第 {line_no} 行解析失败：{exc}")
    return ImportPreview(actions=actions, errors=errors)

