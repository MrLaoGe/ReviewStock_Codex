from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "apps" / "backend" / "xiaoxie3").is_dir():
            return parent
    raise RuntimeError("无法定位仓库根目录")


def main() -> int:
    parser = argparse.ArgumentParser(description="刷新A股拥挤度快照")
    parser.add_argument(
        "--mode",
        choices=("bootstrap", "catch-up", "estimate", "official", "recalculate"),
        default="recalculate",
    )
    args = parser.parse_args()
    root = repo_root()
    sys.path.insert(0, str(root))
    from apps.backend.xiaoxie3.market_crowding import refresh_market_crowding

    result = refresh_market_crowding(args.mode)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
