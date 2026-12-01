from __future__ import annotations

import runpy
from pathlib import Path


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "workspace").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent
    raise RuntimeError("Cannot locate ReviewStock repository root")


if __name__ == "__main__":
    script = find_repo_root() / "data" / "workspace" / "site" / "backend" / "emotion_server.py"
    runpy.run_path(str(script), run_name="__main__")
