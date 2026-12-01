from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from decision_system.pipeline import build_decision_payload, write_decision_outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate XiaoXie integrated main-uptrend decision report.")
    parser.add_argument("--date", help="Target date, default latest daily review date")
    parser.add_argument("--force", action="store_true", help="Reserved for compatibility; outputs are overwritten.")
    parser.add_argument("--no-fetch", action="store_true", help="Use local market-pool caches only; do not query Zhitu.")
    parser.add_argument("--mainline", help="Only rank stocks from this mainline label, for example: 军工")
    parser.add_argument("--allow-small-cap", action="store_true", help="Do not exclude candidates only because market cap is below 100亿.")
    args = parser.parse_args()

    payload = build_decision_payload(args.date, fetch_missing=not args.no_fetch, target_mainline=args.mainline, allow_small_cap=args.allow_small_cap)
    outputs = write_decision_outputs(payload)
    print(json.dumps({name: str(path) for name, path in outputs.items()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
