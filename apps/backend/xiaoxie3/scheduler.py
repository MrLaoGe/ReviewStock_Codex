from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.exc import IntegrityError

from .capital_flow import collect_capital_flow, finalize_capital_flow_daily
from .config import SchedulerConfig, get_settings, update_local_config
from .contracts import SchedulerConfigUpdate, TaskDefinition, TaskRun, TaskScheduleUpdate
from .database import SchedulerStateModel, TaskInstanceModel, get_session
from .market_emotion import refresh_current_emotion_if_due
from .paths import APP_ROOT, BACKEND_DIR, OPS_DIR, RUNTIME_DIR, SKILL_ROOT, STOCK_POOL, TASK_MANIFEST, TOKEN_FILE
from .realtime import get_market_overview
from .repository import WorkbenchRepository
from .stock_monitor import run_stock_monitor_task
from .task_center import list_tasks
from .vocechat_push import push_daily_digest


_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


TERMINAL_SUCCESS = {"成功", "部分成功"}
TERMINAL_FAILURE = {"失败", "已错过", "手动终止", "已停用"}
DATA_RECOVERY_TASKS = {
    "heatmap-market-cap-refresh",
    "overnight-context",
    "intraday-start",
    "emotion-refresh-0930",
    "emotion-refresh-1030",
    "emotion-refresh-1130",
    "emotion-refresh-1330",
    "emotion-refresh-1430",
    "emotion-refresh-1500",
    "close-capture",
    "evening-data",
}


def _parse_clock(value: str) -> time:
    return datetime.strptime(value, "%H:%M").time()


def _at(day: date, clock: str) -> datetime:
    return datetime.combine(day, _parse_clock(clock))


def _active_windows(day: date, value: str | None) -> list[tuple[datetime, datetime]]:
    windows: list[tuple[datetime, datetime]] = []
    for item in str(value or "00:00-23:59").split(","):
        text = item.strip()
        if not text:
            continue
        start_text, end_text = text.split("-", 1)
        start = _at(day, start_text.strip())
        end = _at(day, end_text.strip())
        if start >= end:
            raise ValueError("有效时间段的结束时间必须晚于开始时间")
        windows.append((start, end))
    if not windows:
        raise ValueError("有效时间段不能为空")
    return windows


def effective_tasks() -> list[TaskDefinition]:
    settings = get_settings()
    overrides = settings.scheduler.task_overrides
    vocechat = getattr(settings, "vocechat", None)
    vocechat_times = getattr(vocechat, "effective_push_times", [])
    vocechat_enabled = bool(getattr(vocechat, "enabled", False))
    vocechat_task_slots = {
        "vocechat-daily-push-1000": 0,
        "vocechat-daily-push-1100": 1,
        "vocechat-daily-push-1400": 2,
        "vocechat-daily-push-1500": 3,
    }
    result: list[TaskDefinition] = []
    for task in list_tasks():
        if task.id in vocechat_task_slots:
            slot = vocechat_task_slots[task.id]
            task = task.model_copy(
                update={
                    "enabled": vocechat_enabled and slot < len(vocechat_times),
                    "schedule_time": vocechat_times[slot] if slot < len(vocechat_times) else task.schedule_time,
                }
            )
        override = overrides.get(task.id)
        updates = {}
        if override:
            updates = {key: value for key, value in override.model_dump().items() if value is not None}
        result.append(task.model_copy(update=updates))
    return sorted(result, key=lambda item: item.schedule_time)


def get_effective_task(task_id: str) -> TaskDefinition:
    task = next((item for item in effective_tasks() if item.id == task_id), None)
    if task is None:
        raise KeyError(f"未知任务：{task_id}")
    return task


def _calendar_session(day: date) -> bool:
    import exchange_calendars as xcals

    return bool(xcals.get_calendar("XSHG").is_session(day.isoformat()))


def trading_day_state(day: date) -> tuple[bool, str]:
    scheduler = get_settings().scheduler
    value = day.isoformat()
    if value in scheduler.open_dates:
        return True, "本地开市覆盖"
    if value in scheduler.closed_dates:
        return False, "本地休市覆盖"
    try:
        return _calendar_session(day), "XSHG"
    except Exception as exc:
        return False, f"交易日历不可用：{exc}"


def _state_row(session) -> SchedulerStateModel:
    row = session.get(SchedulerStateModel, 1)
    if row is None:
        row = SchedulerStateModel(id=1)
        session.add(row)
        session.flush()
    return row


def _instance_dict(row: TaskInstanceModel) -> dict[str, Any]:
    return {
        "id": row.id,
        "task_id": row.task_id,
        "task_name": row.task_name,
        "trading_date": row.trading_date,
        "scheduled_for": row.scheduled_for.isoformat(),
        "trigger": row.trigger,
        "state": row.state,
        "attempt_count": row.attempt_count,
        "next_retry_at": row.next_retry_at.isoformat() if row.next_retry_at else None,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        "message": row.message,
        "output_tail": row.output_tail,
        "log_path": row.log_path,
    }


def windows_task_state() -> str:
    if os.name != "nt":
        return "当前系统不支持"
    completed = subprocess.run(
        ["schtasks", "/Query", "/TN", "XiaoXie3-Automation"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
    )
    return "已安装" if completed.returncode == 0 else "未安装"


def sync_windows_schedule(update_only: bool = True) -> dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "message": "当前系统不支持 Windows 任务计划"}
    script = OPS_DIR / "scripts" / "install-task-scheduler.ps1"
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-IntervalMinutes",
        str(get_settings().scheduler.poll_interval_minutes),
    ]
    if update_only:
        command.append("-UpdateOnly")
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
    )
    return {
        "ok": completed.returncode == 0,
        "message": (completed.stdout or completed.stderr or "").strip(),
    }


def set_windows_task_enabled(enabled: bool) -> dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "message": "当前系统不支持 Windows 任务计划"}
    action = "/ENABLE" if enabled else "/DISABLE"
    completed = subprocess.run(
        ["schtasks", "/Change", "/TN", "XiaoXie3-Automation", action],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
    )
    return {"ok": completed.returncode == 0, "message": (completed.stdout or completed.stderr or "").strip()}


def task_center_status(trading_date: str | None = None) -> dict[str, Any]:
    selected = trading_date or date.today().isoformat()
    with get_session() as session:
        state = _state_row(session)
        instances = (
            session.query(TaskInstanceModel)
            .filter(TaskInstanceModel.trading_date == selected)
            .order_by(TaskInstanceModel.scheduled_for.asc(), TaskInstanceModel.id.asc())
            .all()
        )
        state_payload = {
            "status": state.status,
            "last_heartbeat_at": state.last_heartbeat_at.isoformat() if state.last_heartbeat_at else None,
            "current_task_id": state.current_task_id,
            "current_instance_id": state.current_instance_id,
            "message": state.message,
        }
    return {
        "trading_date": selected,
        "scheduler": get_settings().scheduler.model_dump(mode="json"),
        "runtime": state_payload,
        "windows_task_state": windows_task_state(),
        "tasks": [item.model_dump(mode="json") for item in effective_tasks()],
        "instances": [_instance_dict(item) for item in instances],
    }


def task_center_compact_status(trading_date: str | None = None, latest_limit: int = 8) -> dict[str, Any]:
    payload = task_center_status(trading_date)
    tasks = payload["tasks"]
    instances = payload["instances"]
    state_counts: dict[str, int] = {}
    for item in instances:
        state = item["state"]
        state_counts[state] = state_counts.get(state, 0) + 1
    latest = sorted(instances, key=lambda item: (item["scheduled_for"], item["id"]), reverse=True)[:latest_limit]
    latest_summary = [
        {
            "id": item["id"],
            "task_id": item["task_id"],
            "task_name": item["task_name"],
            "scheduled_for": item["scheduled_for"],
            "state": item["state"],
            "attempt_count": item["attempt_count"],
            "next_retry_at": item["next_retry_at"],
            "message": item["message"],
            "log_path": item["log_path"],
        }
        for item in latest
    ]
    actionable_states = {"失败", "重试中", "等待依赖", "已错过", "手动终止"}
    attention = [item for item in latest_summary if item["state"] in actionable_states][:latest_limit]
    return {
        "trading_date": payload["trading_date"],
        "scheduler": {
            "enabled": payload["scheduler"]["enabled"],
            "poll_interval_minutes": payload["scheduler"]["poll_interval_minutes"],
            "timezone": payload["scheduler"]["timezone"],
        },
        "runtime": payload["runtime"],
        "windows_task_state": payload["windows_task_state"],
        "task_counts": {
            "total": len(tasks),
            "enabled": len([item for item in tasks if item["enabled"]]),
            "disabled": len([item for item in tasks if not item["enabled"]]),
        },
        "instance_counts": state_counts,
        "latest_instances": latest_summary,
        "attention": attention,
    }


def update_scheduler(payload: SchedulerConfigUpdate) -> SchedulerConfig:
    current = get_settings().scheduler.model_dump(mode="json")
    current.update({key: value for key, value in payload.model_dump().items() if value is not None})
    if any(item < 1 or item > 1440 for item in current["retry_delays_minutes"]):
        raise ValueError("重试间隔必须在 1-1440 分钟之间")
    update_local_config({"scheduler": current})
    return get_settings().scheduler


def update_task_schedule(task_id: str, payload: TaskScheduleUpdate) -> TaskDefinition:
    get_effective_task(task_id)
    scheduler = get_settings().scheduler.model_dump(mode="json")
    overrides = dict(scheduler.get("task_overrides", {}))
    current = dict(overrides.get(task_id, {}))
    current.update({key: value for key, value in payload.model_dump().items() if value is not None})
    mode = current.get("schedule_mode")
    if mode == "interval" and not current.get("interval_minutes"):
        raise ValueError("周期任务必须设置执行间隔")
    if current.get("schedule_time"):
        _parse_clock(current["schedule_time"])
    if current.get("active_window"):
        _active_windows(date.today(), current["active_window"])
    overrides[task_id] = current
    scheduler["task_overrides"] = overrides
    update_local_config({"scheduler": scheduler})
    return get_effective_task(task_id)


def set_scheduler_enabled(enabled: bool) -> SchedulerConfig:
    return update_scheduler(SchedulerConfigUpdate(enabled=enabled))


def _create_instance(task: TaskDefinition, scheduled_for: datetime, trigger: str, state: str = "待运行") -> TaskInstanceModel:
    with get_session() as session:
        row = TaskInstanceModel(
            task_id=task.id,
            task_name=task.name,
            trading_date=scheduled_for.date().isoformat(),
            scheduled_for=scheduled_for,
            trigger=trigger,
            state=state,
        )
        session.add(row)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            row = (
                session.query(TaskInstanceModel)
                .filter(TaskInstanceModel.task_id == task.id, TaskInstanceModel.scheduled_for == scheduled_for)
                .one()
            )
        session.refresh(row)
        session.expunge(row)
        return row


def _latest_dependency_state(task_id: str, trading_date: str) -> str | None:
    with get_session() as session:
        row = (
            session.query(TaskInstanceModel)
            .filter(TaskInstanceModel.task_id == task_id, TaskInstanceModel.trading_date == trading_date)
            .order_by(TaskInstanceModel.scheduled_for.desc(), TaskInstanceModel.id.desc())
            .first()
        )
        return row.state if row else None


def _dependency_decision(task: TaskDefinition, trading_date: str) -> tuple[str, str]:
    if not task.dependencies:
        return "ready", ""
    task_map = {item.id: item for item in effective_tasks()}
    states = {}
    for item in task.dependencies:
        dependency = task_map.get(item)
        if dependency and (not dependency.enabled or dependency.schedule_mode == "manual"):
            states[item] = "已停用"
        else:
            states[item] = _latest_dependency_state(item, trading_date)
    pending = [item for item, state in states.items() if state not in TERMINAL_SUCCESS | TERMINAL_FAILURE]
    if pending:
        return "wait", f"等待依赖：{', '.join(pending)}"
    failed = [item for item, state in states.items() if state in TERMINAL_FAILURE]
    if failed and not task.allow_degraded_dependencies:
        return "blocked", f"依赖失败：{', '.join(failed)}"
    if failed:
        return "degraded", f"依赖不完整：{', '.join(failed)}"
    return "ready", ""


def _manifest_task(command_task: str) -> dict[str, Any] | None:
    if not TASK_MANIFEST.exists():
        return None
    payload = json.loads(TASK_MANIFEST.read_text(encoding="utf-8"))
    return payload.get("tasks", {}).get(command_task)


def _skill_script_env() -> dict[str, str]:
    env = dict(os.environ)
    pythonpath = [str(BACKEND_DIR), str(APP_ROOT)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(pythonpath))
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _internal_handler(task: TaskDefinition, now: datetime) -> tuple[str, str, str]:
    if task.id == "preflight":
        checks = {
            "trading_calendar": trading_day_state(now.date())[0],
            "database": True,
            "stock_pool": STOCK_POOL.exists(),
            "task_manifest": TASK_MANIFEST.exists(),
            "token": TOKEN_FILE.exists(),
        }
        critical = checks["trading_calendar"] and checks["database"] and checks["stock_pool"] and checks["task_manifest"]
        status = "成功" if critical and checks["token"] else "部分成功" if critical else "失败"
        return status, "盘前环境检查完成", json.dumps(checks, ensure_ascii=False, indent=2)
    if task.id == "close-capture":
        collection = collect_capital_flow(force=True, now=now)
        capital_flow_daily = finalize_capital_flow_daily(now.date().isoformat())
        payload = {
            "captured_at": now.isoformat(),
            "market": get_market_overview().model_dump(mode="json"),
            "capital_flow_collection": collection,
            "capital_flow_daily": capital_flow_daily,
        }
        path = RUNTIME_DIR / "task_center" / now.date().isoformat() / "close-capture.json"
        _write_json(path, payload)
        status = "成功" if capital_flow_daily["status"] == "成功" else "部分成功"
        return status, "收盘快照与板块资金流日级历史已保存", str(path)
    if task.id == "diagnostics":
        payload = task_center_status(now.date().isoformat())
        path = RUNTIME_DIR / "task_center" / now.date().isoformat() / "diagnostics.json"
        _write_json(path, payload)
        failures = [item for item in payload["instances"] if item["state"] in TERMINAL_FAILURE]
        status = "部分成功" if failures else "成功"
        return status, f"诊断完成，失败或错过 {len(failures)} 项", str(path)
    if task.id.startswith("vocechat-daily-push"):
        payload = push_daily_digest(target_date=now.date())
        return "成功", "VoceChat 每日摘要推送完成", json.dumps(payload, ensure_ascii=False, indent=2)
    if task.id == "missing-data-retry":
        queued = []
        with get_session() as session:
            rows = (
                session.query(TaskInstanceModel)
                .filter(TaskInstanceModel.trading_date == now.date().isoformat(), TaskInstanceModel.state == "失败")
                .all()
            )
            failed_ids = {row.task_id for row in rows}
        for task_id in sorted(failed_ids & DATA_RECOVERY_TASKS):
            recovery = get_effective_task(task_id)
            _create_instance(recovery, datetime.now().replace(microsecond=0), "recovery")
            queued.append(task_id)
        return "成功", f"已登记 {len(queued)} 项缺失数据补拉", json.dumps(queued, ensure_ascii=False)
    return "跳过", "任务尚未接入执行处理器", ""


def _log_path(task: TaskDefinition, instance_id: int, attempt: int, day: str) -> Path:
    return RUNTIME_DIR / "task_center" / day / task.id / f"{instance_id}-attempt-{attempt}.log"


def _run_instance(instance_id: int, task: TaskDefinition, degraded_message: str = "") -> dict[str, Any]:
    settings = get_settings().scheduler
    now = datetime.now()
    with get_session() as session:
        row = session.get(TaskInstanceModel, instance_id)
        if row is None:
            raise KeyError(instance_id)
        active_duplicate = (
            session.query(TaskInstanceModel)
            .filter(
                TaskInstanceModel.task_id == task.id,
                TaskInstanceModel.state == "运行中",
                TaskInstanceModel.id != instance_id,
                TaskInstanceModel.lease_until > now,
            )
            .order_by(TaskInstanceModel.started_at.desc())
            .first()
        )
        if active_duplicate is not None:
            row.state = "部分成功"
            row.started_at = now
            row.finished_at = now
            row.message = f"同任务实例 {active_duplicate.id} 正在运行，本次重复触发已合并"
            session.commit()
            payload = _instance_dict(row)
            payload["exit_code"] = None
            return payload
        row.state = "运行中"
        row.attempt_count += 1
        row.started_at = now
        row.lease_until = now + timedelta(minutes=(task.timeout_minutes or settings.default_timeout_minutes) + 5)
        attempt = row.attempt_count
        state = _state_row(session)
        state.status = "运行中"
        state.last_heartbeat_at = now
        state.current_task_id = task.id
        state.current_instance_id = row.id
        state.worker_id = f"{socket.gethostname()}:{os.getpid()}"
        session.commit()

    log_path = _log_path(task, instance_id, attempt, now.date().isoformat())
    log_path.parent.mkdir(parents=True, exist_ok=True)
    status = "失败"
    message = ""
    output = ""
    exit_code: int | None = None
    try:
        if task.command_task == "market-emotion-hourly-refresh":
            result = refresh_current_emotion_if_due(force=True)
            status = "成功" if result.get("ok") else "失败"
            message = "执行情绪值刷新"
            output = json.dumps(result, ensure_ascii=False, indent=2)
        elif task.id == "stock-monitor-poll":
            result = run_stock_monitor_task()
            status = "成功"
            message = "个股监控轮询完成"
            output = json.dumps(result, ensure_ascii=False, indent=2)
        elif not task.command_task:
            status, message, output = _internal_handler(task, now)
        else:
            manifest = _manifest_task(task.command_task)
            if not manifest:
                raise RuntimeError(f"任务清单中未找到：{task.command_task}")
            command = [sys.executable, str(SKILL_ROOT / manifest["script"]), *manifest.get("args", [])]
            process = subprocess.Popen(
                command,
                cwd=APP_ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=_skill_script_env(),
                creationflags=_NO_WINDOW,
            )
            with get_session() as session:
                row = session.get(TaskInstanceModel, instance_id)
                if row:
                    row.current_pid = process.pid
                    session.commit()
            try:
                output, _ = process.communicate(timeout=(task.timeout_minutes or settings.default_timeout_minutes) * 60)
            except subprocess.TimeoutExpired:
                process.kill()
                output, _ = process.communicate()
                raise RuntimeError(f"任务执行超过 {task.timeout_minutes or settings.default_timeout_minutes} 分钟")
            exit_code = process.returncode
            status = "成功" if process.returncode == 0 else "失败"
            message = f"执行任务：{task.command_task}，退出码：{process.returncode}"
        if degraded_message and status == "成功":
            status = "部分成功"
            message = f"{message}；{degraded_message}"
    except Exception as exc:
        status = "失败"
        message = str(exc)
        output = f"{output}\n{exc}".strip()

    log_path.write_text(output or message, encoding="utf-8")
    finished = datetime.now()
    with get_session() as session:
        row = session.get(TaskInstanceModel, instance_id)
        if row is None:
            raise KeyError(instance_id)
        if row.state == "手动终止":
            status = "手动终止"
            message = row.message or "任务已被手动终止"
        row.finished_at = finished
        row.current_pid = None
        row.lease_until = None
        row.message = message
        row.output_tail = (output or "")[-6000:]
        row.log_path = str(log_path)
        if status == "失败" and row.attempt_count <= len(settings.retry_delays_minutes):
            delay = settings.retry_delays_minutes[row.attempt_count - 1]
            row.state = "重试中"
            row.next_retry_at = finished + timedelta(minutes=delay)
            row.message = f"{message}；{delay} 分钟后重试"
        else:
            row.state = status
            row.next_retry_at = None
        state = _state_row(session)
        state.status = "运行中" if settings.enabled else "已关闭"
        state.last_heartbeat_at = finished
        state.current_task_id = ""
        state.current_instance_id = None
        state.message = row.message
        session.commit()
        payload = _instance_dict(row)

    WorkbenchRepository().save_task_run(TaskRun(
        task_id=task.id,
        task_name=task.name,
        status=status,
        started_at=now,
        finished_at=finished,
        message=message,
        output=(output or "")[-6000:],
    ))
    payload["exit_code"] = exit_code
    return payload


def _interval_slot(task: TaskDefinition, now: datetime) -> datetime | None:
    interval = task.interval_minutes or 1
    for start, end in _active_windows(now.date(), task.active_window):
        if start <= now <= end:
            elapsed = int((now - start).total_seconds() // 60)
            return start + timedelta(minutes=(elapsed // interval) * interval)
    return None


def _weekday_allowed(task: TaskDefinition, current: datetime) -> bool:
    return task.weekdays is None or current.weekday() in task.weekdays


def tick(now: datetime | None = None, dry_run: bool = False, force: bool = False) -> dict[str, Any]:
    current = now or datetime.now()
    scheduler = get_settings().scheduler
    if not scheduler.enabled and not force:
        return {"status": "已关闭", "executed": []}
    is_session, calendar_message = trading_day_state(current.date())

    if dry_run:
        proposed = []
        for task in effective_tasks():
            if not task.enabled or task.schedule_mode == "manual":
                continue
            if not _weekday_allowed(task, current) or (task.trading_days_only and not is_session and not force):
                continue
            scheduled_for = _at(current.date(), task.schedule_time) if task.schedule_mode == "fixed" else _interval_slot(task, current)
            if scheduled_for is None or current < scheduled_for:
                continue
            state = "已错过" if task.schedule_mode == "fixed" and current > _at(current.date(), task.catch_up_until) else "待运行"
            proposed.append({"task_id": task.id, "scheduled_for": scheduled_for.isoformat(), "state": state})
        return {"status": "dry-run", "calendar": calendar_message, "executed": proposed}

    with get_session() as session:
        state = _state_row(session)
        previous_heartbeat = state.last_heartbeat_at
        if previous_heartbeat and not force and current < previous_heartbeat + timedelta(minutes=scheduler.poll_interval_minutes):
            return {"status": "等待下次检查", "next_check_at": (previous_heartbeat + timedelta(minutes=scheduler.poll_interval_minutes)).isoformat(), "executed": []}
        state.last_heartbeat_at = current
        state.status = "运行中" if scheduler.enabled else "已关闭"
        state.worker_id = f"{socket.gethostname()}:{os.getpid()}"
        session.commit()

    candidates: list[tuple[TaskInstanceModel, TaskDefinition]] = []
    for task in effective_tasks():
        if not task.enabled or task.schedule_mode == "manual":
            continue
        if not _weekday_allowed(task, current):
            continue
        if task.trading_days_only and not is_session and not force:
            continue
        scheduled_for = _at(current.date(), task.schedule_time) if task.schedule_mode == "fixed" else _interval_slot(task, current)
        if scheduled_for is None or current < scheduled_for:
            continue
        catch_up_deadline = _at(current.date(), task.catch_up_until) if scheduler.catch_up_enabled else scheduled_for + timedelta(minutes=scheduler.poll_interval_minutes)
        if task.schedule_mode == "fixed" and current > catch_up_deadline:
            _create_instance(task, scheduled_for, "catchup", "已错过")
            continue
        instance = _create_instance(task, scheduled_for, "auto")
        candidates.append((instance, task))

    with get_session() as session:
        retry_rows = (
            session.query(TaskInstanceModel)
            .filter(
                TaskInstanceModel.trading_date == current.date().isoformat(),
                TaskInstanceModel.state == "重试中",
                TaskInstanceModel.next_retry_at <= current,
            )
            .all()
        )
        known = {item.id for item, _ in candidates}
        task_map = {item.id: item for item in effective_tasks()}
        for row in retry_rows:
            if row.id not in known and row.task_id in task_map:
                session.expunge(row)
                candidates.append((row, task_map[row.task_id]))

    executed = []
    for instance, task in sorted(candidates, key=lambda item: item[0].scheduled_for):
        with get_session() as session:
            fresh = session.get(TaskInstanceModel, instance.id)
            if fresh is None or fresh.state not in {"待运行", "等待依赖", "重试中"}:
                continue
        decision, dependency_message = _dependency_decision(task, current.date().isoformat())
        if decision == "wait":
            with get_session() as session:
                fresh = session.get(TaskInstanceModel, instance.id)
                fresh.state = "等待依赖"
                fresh.message = dependency_message
                session.commit()
            continue
        if decision == "blocked":
            with get_session() as session:
                fresh = session.get(TaskInstanceModel, instance.id)
                fresh.state = "失败"
                fresh.finished_at = current
                fresh.message = dependency_message
                session.commit()
            continue
        executed.append(_run_instance(instance.id, task, dependency_message if decision == "degraded" else ""))
    return {"status": "完成", "calendar": calendar_message, "executed": executed}


def run_manual_task(task_id: str, include_dependencies: bool = True, force: bool = False) -> dict[str, Any]:
    task = get_effective_task(task_id)
    if not task.allow_manual_run:
        raise ValueError("该任务不允许手动运行")
    day = date.today().isoformat()
    if include_dependencies:
        for dependency_id in task.dependencies:
            if _latest_dependency_state(dependency_id, day) not in TERMINAL_SUCCESS:
                run_manual_task(dependency_id, include_dependencies=True, force=force)
    scheduled_for = datetime.now().replace(microsecond=0)
    instance = _create_instance(task, scheduled_for, "manual")
    return _run_instance(instance.id, task)


def stop_current_task(task_id: str | None = None) -> bool:
    with get_session() as session:
        query = session.query(TaskInstanceModel).filter(TaskInstanceModel.state == "运行中")
        if task_id:
            query = query.filter(TaskInstanceModel.task_id == task_id)
        row = query.order_by(TaskInstanceModel.started_at.desc()).first()
        if row is None:
            return False
        pid = row.current_pid
        row.state = "手动终止"
        row.finished_at = datetime.now()
        row.message = "任务已被用户手动终止"
        session.commit()
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    return True


def main() -> None:
    args = sys.argv[1:]
    command = next((item for item in args if not item.startswith("--")), "tick")
    flags = set(item for item in args if item.startswith("--"))
    if command == "enable":
        result = {"scheduler": set_scheduler_enabled(True).model_dump(mode="json"), "windows": set_windows_task_enabled(True)}
    elif command == "disable":
        result = {"scheduler": set_scheduler_enabled(False).model_dump(mode="json"), "windows": set_windows_task_enabled(False)}
    elif command == "status":
        if "--compact" in flags:
            result = task_center_compact_status()
        else:
            result = task_center_status()
    else:
        result = tick(dry_run="--dry-run" in flags, force="--force" in flags)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
