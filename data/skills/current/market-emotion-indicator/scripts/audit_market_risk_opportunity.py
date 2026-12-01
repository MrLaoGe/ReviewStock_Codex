"""Run the causal core replay audit without changing the live market model."""

from __future__ import annotations

import json
import sys
from pathlib import Path



def _bootstrap_backend() -> None:
    repository_root = Path(__file__).resolve().parents[5]
    backend_root = repository_root / "apps" / "backend"
    if str(backend_root) not in sys.path:
        sys.path.insert(0, str(backend_root))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    _bootstrap_backend()
    from xiaoxie3.market_model_audit import run_market_model_audit

    print(json.dumps(run_market_model_audit(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
