from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[2]
BACKUP_ROOT = APP_ROOT / "data" / "workspace" / "docs" / "plan_backups"
SOURCE_ROOTS = [
    APP_ROOT / "docs",
    APP_ROOT / "data" / "workspace" / "docs",
]
FILENAME_KEYWORDS = (
    "plan",
    "upgrade",
    "roadmap",
    "flow",
    "audit",
)
CONTENT_KEYWORDS = (
    "计划书",
    "升级计划",
    "子计划",
    "审计计划",
    "开发流",
    "下一阶段",
    "验收标准",
)


def is_backup_path(path: Path) -> bool:
    try:
        path.relative_to(BACKUP_ROOT)
        return True
    except ValueError:
        return False


def is_plan_doc(path: Path) -> bool:
    if path.suffix.lower() != ".md" or is_backup_path(path):
        return False
    name = path.name.lower()
    if any(keyword in name for keyword in FILENAME_KEYWORDS):
        return True
    try:
        text = path.read_text(encoding="utf-8-sig")[:4096]
    except Exception:
        return False
    return any(keyword in text for keyword in CONTENT_KEYWORDS)


def iter_plan_docs() -> list[Path]:
    docs: list[Path] = []
    for root in SOURCE_ROOTS:
        if not root.exists():
            continue
        docs.extend(path for path in root.rglob("*.md") if is_plan_doc(path))
    return sorted(set(docs), key=lambda item: item.as_posix())


def main() -> None:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    snapshot_dir = BACKUP_ROOT / timestamp
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "generated_at": datetime.now().isoformat(),
        "backup_root": BACKUP_ROOT.relative_to(APP_ROOT).as_posix(),
        "snapshot": timestamp,
        "items": [],
    }
    for source in iter_plan_docs():
        relative = source.relative_to(APP_ROOT)
        target = snapshot_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        manifest["items"].append(
            {
                "source": relative.as_posix(),
                "backup": target.relative_to(APP_ROOT).as_posix(),
                "size": source.stat().st_size,
                "modified_at": datetime.fromtimestamp(source.stat().st_mtime).isoformat(),
            }
        )

    manifest_path = snapshot_dir / "plan-backup-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    latest_path = BACKUP_ROOT / "latest-plan-backup-manifest.json"
    latest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"备份计划书 {len(manifest['items'])} 份 -> {snapshot_dir}")


if __name__ == "__main__":
    main()
