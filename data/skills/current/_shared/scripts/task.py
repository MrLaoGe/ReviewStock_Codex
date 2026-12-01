from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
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
RUN_LOG = WORKSPACE / "outputs" / "debug_outputs" / "task_runs.json"


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def resolve_script(script_path: str) -> Path:
    path = SKILL_ROOT / script_path
    if not path.exists():
        raise FileNotFoundError(path)
    return path


def save_run(record: dict) -> None:
    RUN_LOG.parent.mkdir(parents=True, exist_ok=True)
    if RUN_LOG.exists():
        try:
            runs = json.loads(RUN_LOG.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # A concurrent scheduler may leave a partially written log. Keep
            # the task result usable and rebuild the bounded debug history.
            runs = []
    else:
        runs = []
    runs.append(record)
    payload = json.dumps(runs[-100:], ensure_ascii=False, indent=2)
    # Replace the log atomically so concurrent scheduled tasks never expose a
    # partially written JSON file to the next task.
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="\n",
        dir=RUN_LOG.parent,
        prefix=f"{RUN_LOG.stem}-",
        suffix=".tmp",
        delete=False,
    ) as handle:
        handle.write(payload)
        temp_path = Path(handle.name)
    os.replace(temp_path, RUN_LOG)


def run_task(task_name: str, dry_run: bool = False) -> dict:
    manifest = load_manifest()
    task = manifest["tasks"].get(task_name)
    if not task:
        raise KeyError(f"Unknown task: {task_name}")
    script = resolve_script(task["script"])
    command = [sys.executable, str(script), *task.get("args", [])]
    record = {
        "task": task_name,
        "skill": task.get("skill"),
        "script": str(script.relative_to(SKILL_ROOT)),
        "args": task.get("args", []),
        "started_at": datetime.now(TZ).isoformat(),
        "dry_run": dry_run,
        "outputs": task.get("outputs", []),
    }
    if dry_run:
        record.update({"status": "DRY_RUN", "returncode": None, "wall_seconds": 0})
        return record

    started = time.perf_counter()
    # Windows may use GBK as the locale while task scripts emit UTF-8 data.
    # Decode the child process explicitly so a successful refresh is not
    # reported as failed while the wrapper is collecting its diagnostics.
    completed = subprocess.run(
        command,
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed = time.perf_counter() - started
    record.update(
        {
            "status": "PASS" if completed.returncode == 0 else "FAIL",
            "returncode": completed.returncode,
            "wall_seconds": round(elapsed, 3),
            "stdout_tail": (completed.stdout or "")[-4000:],
            "stderr_tail": (completed.stderr or "")[-4000:],
        }
    )
    save_run(record)
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description="Run XiaoXie Decision tasks from the central manifest.")
    parser.add_argument("task", nargs="?", help="Task name from task_manifest.json")
    parser.add_argument("--list", action="store_true", help="List available tasks")
    parser.add_argument("--dry-run", action="store_true", help="Resolve task without executing")
    args = parser.parse_args()

    manifest = load_manifest()
    if args.list:
        print(json.dumps(manifest["tasks"], ensure_ascii=False, indent=2))
        return
    if not args.task:
        raise SystemExit("Provide a task name or --list")
    print(json.dumps(run_task(args.task, args.dry_run), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
