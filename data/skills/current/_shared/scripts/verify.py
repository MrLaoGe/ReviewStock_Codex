from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


TZ = timezone(timedelta(hours=8))


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent
    raise RuntimeError("ReviewStock repository root not found")


REPO = find_repo_root()
SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = REPO / "data" / "workspace"
MANIFEST = SKILL_ROOT / "_shared" / "references" / "task_manifest.json"
OUT = WORKSPACE / "outputs" / "debug_outputs" / "standard_validation.json"


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def resolve_workspace_path(rel: str) -> Path:
    return (WORKSPACE / rel).resolve()


def extract_date_from_name(path: Path) -> str | None:
    match = re.search(r"(\d{4}-\d{2}-\d{2})", path.name)
    return match.group(1) if match else None


def latest_dated_file(directory: Path, pattern: str) -> tuple[str | None, Path | None]:
    candidates: list[tuple[str, Path]] = []
    for path in directory.glob(pattern):
        date_text = extract_date_from_name(path)
        if date_text:
            candidates.append((date_text, path))
    if not candidates:
        return None, None
    return max(candidates, key=lambda item: item[0])


def should_skip_static_site_pattern(rel: str, pattern: str) -> bool:
    return rel == "site/backend/review-data.js" and (
        pattern.startswith('"latestDate": ') or pattern.startswith('"latestPremarketDate": ')
    )


def validate_latest_site_state(include_local_artifacts: bool = True) -> list[dict]:
    checks: list[dict] = []
    latest_review_date, latest_review_path = latest_dated_file(
        WORKSPACE / "outputs" / "daily_reviews", "*_a_share_review.md"
    )
    latest_premarket_date, latest_premarket_path = latest_dated_file(
        WORKSPACE / "inputs" / "premarket_plans", "*_premarket_plan.md"
    )

    data_path = WORKSPACE / "site" / "backend" / "review-data.js"
    index_path = REPO / "index.html"
    data_text = read_text(data_path) if data_path.exists() else ""
    index_text = read_text(index_path) if index_path.exists() else ""
    index_is_review_site = "archive-switch-panel" in index_text or "workspace/site/backend/review-data.js" in index_text
    data_payload = {}
    if data_text.startswith("window.REVIEW_BACKEND = "):
        try:
            data_payload = json.loads(data_text.removeprefix("window.REVIEW_BACKEND = ").rstrip(";\n"))
        except json.JSONDecodeError:
            data_payload = {}

    checks.append({
        "check": "latest_review_source",
        "target": str(latest_review_path.relative_to(WORKSPACE)) if latest_review_path else "outputs/daily_reviews",
        "status": "PASS" if latest_review_path and latest_review_path.exists() else "FAIL",
    })
    if latest_review_date:
        checks.extend([
            {
                "check": "contains",
                "target": "site/backend/review-data.js",
                "pattern": f'"latestDate": "{latest_review_date}"',
                "status": "PASS" if f'"latestDate": "{latest_review_date}"' in data_text else "FAIL",
            },
            {
                "check": "files_exist",
                "target": f"site/review_site/{latest_review_date}.html",
                "status": "PASS" if (WORKSPACE / "site" / "review_site" / f"{latest_review_date}.html").exists() else "FAIL",
            },
        ])
        if index_is_review_site:
            checks.append(
                {
                    "check": "contains",
                    "target": "../../index.html",
                    "pattern": f"workspace/site/review_site/{latest_review_date}.html",
                    "status": "PASS" if f"workspace/site/review_site/{latest_review_date}.html" in index_text else "FAIL",
                }
            )

    checks.append({
        "check": "latest_premarket_source",
        "target": str(latest_premarket_path.relative_to(WORKSPACE)) if latest_premarket_path else "inputs/premarket_plans",
        "status": "PASS" if latest_premarket_path and latest_premarket_path.exists() else "FAIL",
    })
    if latest_premarket_date:
        checks.extend([
            {
                "check": "contains",
                "target": "site/backend/review-data.js",
                "pattern": f'"latestPremarketDate": "{latest_premarket_date}"',
                "status": "PASS" if f'"latestPremarketDate": "{latest_premarket_date}"' in data_text else "FAIL",
            },
            {
                "check": "contains",
                "target": "site/backend/review-data.js",
                "pattern": f"{latest_premarket_date}_premarket_plan.md",
                "status": "PASS" if f"{latest_premarket_date}_premarket_plan.md" in data_text else "FAIL",
            },
            {
                "check": "files_exist",
                "target": f"site/premarket_site/{latest_premarket_date}.html",
                "status": "PASS" if (WORKSPACE / "site" / "premarket_site" / f"{latest_premarket_date}.html").exists() else "FAIL",
            },
        ])
        if index_is_review_site:
            checks.append(
                {
                    "check": "contains",
                    "target": "../../index.html",
                    "pattern": f"workspace/site/premarket_site/{latest_premarket_date}.html",
                    "status": "PASS" if f"workspace/site/premarket_site/{latest_premarket_date}.html" in index_text else "FAIL",
                }
            )

    for rel, text in [("../../index.html", index_text), ("site/backend/review-data.js", data_text)]:
        for pattern in ["C:\\Users\\TopOrigin", ".codex\\worktrees", "worktrees/"]:
            checks.append({
                "check": "not_contains",
                "target": rel,
                "pattern": pattern,
                "status": "PASS" if pattern not in text else "FAIL",
            })

    today = date.today().isoformat()
    content_dates: set[str] = set()
    for key in ("reviews", "premarketPlans"):
        for item in data_payload.get(key, []):
            if isinstance(item, dict) and item.get("date") and item["date"] <= today:
                content_dates.add(item["date"])
    emotion_by_date = {}
    for month in data_payload.get("calendar", []):
        if not isinstance(month, dict):
            continue
        for item in month.get("days", []):
            if isinstance(item, dict) and item.get("date"):
                emotion_by_date[item["date"]] = item.get("emotion") or {}
    for date_value in sorted(content_dates):
        emotion = emotion_by_date.get(date_value) or {}
        checks.append({
            "check": "calendar_emotion",
            "target": f"calendar/{date_value}",
            "status": "PASS" if emotion.get("score") is not None else "FAIL",
        })
    latest_content_date = max(content_dates) if content_dates else None
    if latest_content_date and include_local_artifacts:
        snapshot_path = WORKSPACE / "data" / "runtime" / "emotion_snapshots" / f"{latest_content_date}.json"
        snapshot_score = None
        snapshot_level = None
        if snapshot_path.exists():
            try:
                payload = json.loads(read_text(snapshot_path))
                emotion = payload.get("emotion") if isinstance(payload, dict) else None
                if isinstance(emotion, dict):
                    snapshot_score = emotion.get("score")
                    snapshot_level = emotion.get("level")
            except json.JSONDecodeError:
                pass
        site_emotion = emotion_by_date.get(latest_content_date) or {}
        site_score = site_emotion.get("score")
        site_level = site_emotion.get("level")
        checks.extend([
            {
                "check": "latest_emotion_snapshot_exists",
                "target": f"data/runtime/emotion_snapshots/{latest_content_date}.json",
                "status": "PASS" if snapshot_score is not None else "FAIL",
            },
            {
                "check": "latest_emotion_backend_matches_snapshot",
                "target": f"calendar/{latest_content_date}",
                "snapshot": snapshot_score,
                "backend": site_score,
                "status": "PASS" if snapshot_score is not None and site_score == snapshot_score and site_level == snapshot_level else "FAIL",
            },
        ])
        if index_is_review_site:
            index_match = re.search(
                rf'data-date="{re.escape(latest_content_date)}"[\s\S]{{0,1600}}?aria-label="(\d+)"',
                index_text,
            )
            index_score = int(index_match.group(1)) if index_match else None
            checks.append(
                {
                    "check": "latest_emotion_index_matches_snapshot",
                    "target": f"index/{latest_content_date}",
                    "snapshot": snapshot_score,
                    "index": index_score,
                    "status": "PASS" if snapshot_score is not None and index_score == snapshot_score else "FAIL",
                }
            )

    return checks


def validate_group(group_name: str, group: dict, include_local_artifacts: bool = True) -> dict:
    checks = []
    local_only = set(group.get("local_only", []))
    for rel in group.get("files_exist", []):
        path = resolve_workspace_path(rel)
        status = "SKIP" if not include_local_artifacts and rel in local_only else "PASS" if path.exists() else "FAIL"
        checks.append({"check": "files_exist", "target": rel, "status": status})
    for candidates in group.get("any_files_exist", []):
        paths = [resolve_workspace_path(rel) for rel in candidates]
        skip = not include_local_artifacts and all(rel in local_only for rel in candidates)
        checks.append({
            "check": "any_files_exist",
            "target": candidates,
            "status": "SKIP" if skip else "PASS" if any(path.exists() for path in paths) else "FAIL",
        })
    for rel in group.get("not_exists", []):
        path = resolve_workspace_path(rel)
        checks.append({"check": "not_exists", "target": rel, "status": "PASS" if not path.exists() else "FAIL"})
    for rel, patterns in group.get("contains", {}).items():
        path = resolve_workspace_path(rel)
        text = read_text(path) if path.exists() else ""
        for pattern in patterns:
            if group_name == "site" and should_skip_static_site_pattern(rel, pattern):
                continue
            checks.append({"check": "contains", "target": rel, "pattern": pattern, "status": "PASS" if pattern in text else "FAIL"})
    for rel, patterns in group.get("not_contains", {}).items():
        path = resolve_workspace_path(rel)
        text = read_text(path) if path.exists() else ""
        for pattern in patterns:
            checks.append({"check": "not_contains", "target": rel, "pattern": pattern, "status": "PASS" if pattern not in text else "FAIL"})
    if group_name == "site":
        checks.extend(validate_latest_site_state(include_local_artifacts))
    status = "PASS" if all(item["status"] != "FAIL" for item in checks) else "FAIL"
    return {"group": group_name, "status": status, "checks": checks}


def run_validation(groups: list[str] | None = None, include_local_artifacts: bool = True) -> dict:
    manifest = load_manifest()
    validations = manifest["validations"]
    selected = groups or list(validations)
    results = []
    for name in selected:
        if name not in validations:
            results.append({"group": name, "status": "FAIL", "checks": [{"check": "group_exists", "target": name, "status": "FAIL"}]})
            continue
        results.append(validate_group(name, validations[name], include_local_artifacts))
    payload = {
        "generated_at": datetime.now(TZ).isoformat(),
        "status": "PASS" if all(item["status"] == "PASS" for item in results) else "FAIL",
        "groups": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Run XiaoXie Decision standard validation checks.")
    parser.add_argument(
        "--repository",
        action="store_true",
        help="Validate version-controlled repository assets without requiring local credentials or runtime snapshots.",
    )
    parser.add_argument("groups", nargs="*", help="Optional validation group names")
    args = parser.parse_args()
    print(json.dumps(run_validation(args.groups or None, include_local_artifacts=not args.repository), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
