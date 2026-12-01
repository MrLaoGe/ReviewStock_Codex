from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (
            (parent / "README.md").exists()
            and (parent / "apps" / "backend").is_dir()
            and (parent / "data" / "skills" / "current").is_dir()
        ):
            return parent
    raise RuntimeError("Cannot locate ReviewStock_Codex repo root")


REPO_ROOT = find_repo_root()
APP_ROOT = REPO_ROOT
BACKEND_ROOT = APP_ROOT / "apps" / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.heatmap_market_cap import market_cap_yi_from_raw, write_market_cap_snapshot  # noqa: E402
from xiaoxie3.market_data_sources import _code_only, get_market_data_service  # noqa: E402


ZHITU_CAP_FIELDS = ("zsz", "total_mv", "market_cap", "marketValue", "totalMarketValue")


def _extract_zhitu_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    candidates = [payload.get("data"), payload.get("list"), payload.get("items"), payload.get("rows")]
    data = payload.get("data")
    if isinstance(data, dict):
        candidates.extend([data.get("list"), data.get("items"), data.get("rows")])
    for candidate in candidates:
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, dict)]
    return []


def _code_from_zhitu_row(row: dict[str, Any]) -> str:
    for key in ("code", "dm", "symbol", "stock_code", "scode"):
        code = _code_only(row.get(key))
        if code:
            return code
    return ""


def _market_cap_from_zhitu_row(row: dict[str, Any]) -> float | None:
    for field in ZHITU_CAP_FIELDS:
        value = row.get(field)
        cap = market_cap_yi_from_raw(value)
        if cap is not None:
            return cap
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if 0 < number < 1000000:
            return round(number, 2)
    return None


def fetch_zhitu_market_caps() -> dict[str, dict[str, Any]]:
    service = get_market_data_service()
    payload, source = service.zhitu_json("hs/public/realall", timeout=20)
    rows = _extract_zhitu_rows(payload)
    items: dict[str, dict[str, Any]] = {}
    for row in rows:
        code = _code_from_zhitu_row(row)
        market_cap_yi = _market_cap_from_zhitu_row(row)
        if code and market_cap_yi:
            items[code] = {"market_cap_yi": market_cap_yi, "market_cap_source": "zhitu", "source": source}
    return items


def fetch_eastmoney_market_caps() -> dict[str, dict[str, Any]]:
    service = get_market_data_service()
    rows, source = service.eastmoney_all_a_quotes(page_limit=80, ttl_seconds=0)
    items: dict[str, dict[str, Any]] = {}
    for row in rows:
        code = _code_only(row.get("f12"))
        market_cap_yi = market_cap_yi_from_raw(row.get("f20"))
        if code and market_cap_yi:
            items[code] = {"market_cap_yi": market_cap_yi, "market_cap_source": "eastmoney", "source": source}
    return items


def main() -> int:
    warnings: list[str] = []
    items: dict[str, dict[str, Any]] = {}
    source = "zhitu"
    try:
        items = fetch_zhitu_market_caps()
        if not items:
            warnings.append("知兔全市场接口未返回可识别市值字段，已切换东方财富总市值兜底。")
    except Exception as exc:
        warnings.append(f"知兔市值刷新失败：{type(exc).__name__}，已切换东方财富总市值兜底。")

    if not items:
        items = fetch_eastmoney_market_caps()
        source = "eastmoney"

    path = write_market_cap_snapshot(items, source=source, warnings=warnings)
    print(
        json.dumps(
            {
                "status": "ok" if items else "empty",
                "source": source,
                "item_count": len(items),
                "snapshot": str(path),
                "updated_at": datetime.now().isoformat(),
                "warnings": warnings,
            },
            ensure_ascii=False,
        )
    )
    return 0 if items else 1


if __name__ == "__main__":
    raise SystemExit(main())
