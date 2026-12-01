from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[5]
BACKEND_ROOT = REPO_ROOT / "apps" / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.mom_index.service import get_mom_index_service  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="运行小蟹宝妈指数正式任务")
    parser.add_argument("mode", choices=("membership", "collect", "llm", "weekly", "cleanup"))
    args = parser.parse_args()
    service = get_mom_index_service()
    if args.mode == "membership":
        result = service.refresh_memberships()
    elif args.mode == "collect":
        result = service.collect()
    elif args.mode == "llm":
        result = service.process_llm_queue()
    elif args.mode == "weekly":
        previous_monday = (datetime.now() - timedelta(days=datetime.now().weekday() + 7)).date().isoformat()
        result = service.rollup_weekly(previous_monday, finalized=True)
    else:
        result = service.cleanup()
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    status = str(result.get("status") or result.get("data_status") or "success")
    return 1 if status in {"failed", "error"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
