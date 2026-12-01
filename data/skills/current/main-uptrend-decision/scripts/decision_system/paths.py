from __future__ import annotations

import re
from pathlib import Path


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent
    raise RuntimeError("Cannot locate ReviewStock repo root")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"
OUT_DIR = WORKSPACE / "outputs" / "decision_system"


def latest_dated_file(directory: Path, pattern: str) -> tuple[str | None, Path | None]:
    candidates: list[tuple[str, Path]] = []
    for path in directory.glob(pattern):
        match = re.search(r"(\d{4}-\d{2}-\d{2})", path.name)
        if match:
            candidates.append((match.group(1), path))
    return max(candidates, default=(None, None), key=lambda item: item[0])
