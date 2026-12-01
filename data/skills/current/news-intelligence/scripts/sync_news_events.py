from __future__ import annotations

import json
import sys
from pathlib import Path


def find_app_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "apps" / "backend" / "xiaoxie3").exists() and (parent / "data" / "skills" / "current").exists():
            return parent
    raise RuntimeError("无法定位 3.0 应用根目录")


APP_ROOT = find_app_root()
BACKEND_ROOT = APP_ROOT / "apps" / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.news_intelligence import sync_news_events  # noqa: E402


def main() -> None:
    result = sync_news_events()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
