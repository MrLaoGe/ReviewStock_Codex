from __future__ import annotations

import argparse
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

from xiaoxie3.news_reindex import reindex_news_events  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="重建新闻实体映射、规则评分和倒排索引。")
    parser.add_argument("--dry-run", action="store_true", help="只输出预计变更，不写入 SQLite。")
    args = parser.parse_args()
    print(json.dumps(reindex_news_events(dry_run=args.dry_run), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
