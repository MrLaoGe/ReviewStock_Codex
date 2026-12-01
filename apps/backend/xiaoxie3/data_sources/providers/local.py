from __future__ import annotations

from typing import Any

from openpyxl import load_workbook

from ...paths import STOCK_POOL
from ..utils import code_only


class LocalProvider:
    def stock_pool(self) -> tuple[list[dict[str, Any]] | list[str], str, str]:
        if not STOCK_POOL.exists():
            return [], str(STOCK_POOL), "3.0 股票池文件不存在。"
        workbook = load_workbook(STOCK_POOL, read_only=True, data_only=True)
        rows = []
        names: list[dict[str, Any]] = []
        for sheet in workbook.worksheets:
            for row in sheet.iter_rows(min_row=2, values_only=True):
                text = " ".join(str(cell or "") for cell in row)
                code = code_only(text)
                if code:
                    rows.append({"code": code, "name": "", "pool": sheet.title, "position": "", "notes": text[:200], "sheet": sheet.title, "raw": text[:200]})
                for cell in row:
                    value = str(cell or "").strip()
                    if value and not code_only(value):
                        names.append({"code": "", "name": value, "pool": sheet.title, "position": "", "notes": value, "sheet": sheet.title, "raw": value[:200]})
        if rows:
            return rows, str(STOCK_POOL), f"识别到 {len(rows)} 条带代码记录。"
        return names, str(STOCK_POOL), f"识别到 {len(names)} 个名称/主题单元格；后续需补名称到代码映射。"

    def trade_actions(self) -> tuple[list[dict[str, Any]], str, str]:
        return [], "SQLite trade_actions", "交易动作已接入本地数据库读写；收益口径和完整回放仍在后续分支。"
