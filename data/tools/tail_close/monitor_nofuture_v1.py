from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any


MODEL_RULE = "typed_overlap_cap100_55_safe_v2_core__attack_v2_gap0_hold_nofuture_v1"


def repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (
            (parent / "README.md").exists()
            and (parent / "data" / "workspace" / "WORKSPACE.md").exists()
            and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists()
        ):
            return parent
    raise RuntimeError("Cannot locate ReviewStock_Codex repo root")


ROOT = repo_root()
WORKSPACE = ROOT / "data" / "workspace"


def load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


MONITOR = load_module(ROOT / "data" / "tools" / "tail_close" / "monitor.py", "tail_close_monitor_nofuture_source")


def market_grade_path(date: str) -> Path:
    return WORKSPACE / "outputs" / "debug_outputs" / f"{date}_tail_close_market_grade_nofuture_v1.json"


def load_market_grade_nofuture(date: str, code: str) -> dict[str, Any]:
    path = market_grade_path(date)
    if not path.exists():
        return {"path": str(path), "exists": False, "model_rule": MODEL_RULE}
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    candidates = payload.get("candidates") or []
    matched = None
    for item in candidates:
        if str(item.get("code") or "").zfill(6) == code:
            matched = item
            break
    return {
        "path": str(path),
        "exists": True,
        "model_rule": payload.get("model_rule", MODEL_RULE),
        "no_future_guard": payload.get("no_future_guard"),
        "market_gate": payload.get("market_gate") or {},
        "candidate": matched,
        "generated_at": payload.get("generated_at"),
    }


def update_market_grade_nofuture(date: str) -> dict[str, Any]:
    script = ROOT / ".codex" / "skill" / "current" / "tail-close-overnight-strategy" / "scripts" / "update_tail_close_market_nofuture_v1.py"
    module = load_module(script, "tail_close_update_market_nofuture_for_monitor")
    return module.update_market(date)


def main() -> None:
    MONITOR.PROMOTED_RULE = MODEL_RULE
    MONITOR.OUT_DIR = WORKSPACE / "outputs" / "tools" / "tail_close_monitor_nofuture_v1"
    MONITOR.load_market_grade = load_market_grade_nofuture
    MONITOR.update_market_grade = update_market_grade_nofuture
    MONITOR.main()


if __name__ == "__main__":
    main()
