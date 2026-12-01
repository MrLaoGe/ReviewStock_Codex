from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .paths import RUNTIME_DIR


SNAPSHOT_DIR = RUNTIME_DIR / "market_heatmap"
SNAPSHOT_PATH = SNAPSHOT_DIR / "market_cap_snapshot.json"


def board_from_code(code: str) -> str:
    clean = "".join(ch for ch in str(code or "") if ch.isdigit())[-6:]
    if clean.startswith(("688", "689")):
        return "科创板"
    if clean.startswith(("300", "301", "302")):
        return "创业板"
    if clean.startswith(("4", "8", "920")):
        return "北交所"
    return "主板"


def market_cap_yi_from_raw(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    return round(number / 100000000, 2)


def load_market_cap_snapshot(path: Path = SNAPSHOT_PATH) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, dict):
        return {}
    normalized: dict[str, dict[str, Any]] = {}
    for code, item in items.items():
        if not isinstance(item, dict):
            continue
        clean = "".join(ch for ch in str(code or "") if ch.isdigit())[-6:]
        market_cap_yi = item.get("market_cap_yi")
        try:
            cap = float(market_cap_yi)
        except (TypeError, ValueError):
            continue
        if clean:
            normalized[clean] = {
                "market_cap_yi": round(cap, 2),
                "market_cap_source": str(item.get("market_cap_source") or item.get("source") or "fallback"),
            }
    return normalized


def write_market_cap_snapshot(items: dict[str, dict[str, Any]], source: str, warnings: list[str] | None = None) -> Path:
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": datetime.now().isoformat(),
        "source": source,
        "item_count": len(items),
        "warnings": warnings or [],
        "items": items,
    }
    SNAPSHOT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return SNAPSHOT_PATH
