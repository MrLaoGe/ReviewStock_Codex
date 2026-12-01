from __future__ import annotations

import json
import sys
from pathlib import Path


def find_app_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "apps" / "backend" / "xiaoxie3").exists():
            return parent
    raise RuntimeError("无法定位 3.0 应用根目录")


APP_ROOT = find_app_root()
BACKEND_ROOT = APP_ROOT / "apps" / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.market_events import refresh_market_event_candidates  # noqa: E402


def main() -> None:
    result = refresh_market_event_candidates(force_news_sync=True)
    print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
