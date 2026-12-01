from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _bootstrap_backend() -> None:
    repository_root = Path(__file__).resolve().parents[5]
    backend_root = repository_root / "apps" / "backend"
    if str(backend_root) not in sys.path:
        sys.path.insert(0, str(backend_root))


def main() -> int:
    parser = argparse.ArgumentParser(description="冻结或回补A股赚钱/亏钱效应研究数据")
    parser.add_argument("--mode", choices=("official", "bootstrap", "backtest"), default="official")
    parser.add_argument("--start-date", default="2020-01-01")
    parser.add_argument("--end-date")
    parser.add_argument("--max-days", type=int)
    args = parser.parse_args()
    _bootstrap_backend()
    from xiaoxie3.market_profit_loss import get_market_profit_loss_service, refresh_market_profit_loss

    service = get_market_profit_loss_service()
    if args.mode == "bootstrap":
        result = service.bootstrap(start_date=args.start_date, end_date=args.end_date, max_days=args.max_days)
    elif args.mode == "backtest":
        result = service.run_backtest()
    else:
        result = refresh_market_profit_loss(args.end_date)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
