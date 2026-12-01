from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def find_backend_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "apps" / "backend"
        if (candidate / "xiaoxie3").is_dir():
            return candidate
    raise RuntimeError("无法定位 3.0 后端目录")


BACKEND_ROOT = find_backend_root()
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.strategy_report_generator import generate_strategy_report, settle_premarket_forecast  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="生成或结算小蟹 08:50 盘前预测。")
    parser.add_argument("--date")
    parser.add_argument("--settle", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.settle:
        result = settle_premarket_forecast(args.date, dry_run=args.dry_run)
    else:
        result = generate_strategy_report(
            "premarket",
            trading_date=args.date,
            snapshot="0850",
            dry_run=args.dry_run,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
