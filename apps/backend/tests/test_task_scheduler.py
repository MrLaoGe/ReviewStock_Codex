from __future__ import annotations

import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3 import scheduler, task_center  # noqa: E402
from xiaoxie3.config import SchedulerConfig, TaskScheduleOverride  # noqa: E402
from xiaoxie3.contracts import TaskDefinition  # noqa: E402
from xiaoxie3.database import Base, TaskInstanceModel  # noqa: E402


class SchedulerRuleTests(unittest.TestCase):
    def test_windows_scheduler_children_use_no_window_flag(self) -> None:
        if sys.platform == "win32":
            self.assertNotEqual(scheduler._NO_WINDOW, 0)

    def test_windows_task_prefers_pythonw_runner(self) -> None:
        installer = BACKEND_ROOT.parents[1] / "ops" / "scripts" / "install-task-scheduler.ps1"
        text = installer.read_text(encoding="utf-8")
        self.assertIn('"pythonw.exe"', text)
        self.assertIn("-WorkingDirectory $SchedulerBackendDir", text)

    def test_market_crowding_estimate_runs_every_15_minutes(self) -> None:
        task = next(item for item in task_center.list_tasks() if item.id == "market-crowding-estimate")
        self.assertEqual(task.schedule_mode, "interval")
        self.assertEqual(task.interval_minutes, 15)
        self.assertEqual(task.active_window, "09:30-11:30,13:00-15:00")

    def test_market_risk_opportunity_runs_every_5_minutes(self) -> None:
        task = next(item for item in task_center.list_tasks() if item.id == "market-risk-opportunity-refresh")
        manifest = scheduler._manifest_task(task.command_task or "")

        self.assertEqual(task.schedule_mode, "interval")
        self.assertEqual(task.interval_minutes, 5)
        self.assertEqual(task.active_window, "09:30-11:30,13:00-15:05")
        self.assertEqual(task.catch_up_until, "15:05")
        self.assertIsNotNone(manifest)
        assert manifest is not None
        self.assertEqual(manifest["script"], "market-emotion-indicator/scripts/refresh_market_risk_opportunity.py")

    def test_interval_slot_uses_current_slot_without_backlog(self) -> None:
        task = TaskDefinition(
            id="news",
            name="新闻",
            stage="数据",
            schedule_time="09:00",
            description="",
            schedule_mode="interval",
            interval_minutes=15,
            active_window="09:00-15:00",
        )
        slot = scheduler._interval_slot(task, datetime(2026, 7, 14, 10, 37))
        self.assertEqual(slot, datetime(2026, 7, 14, 10, 30))

    def test_interval_slot_skips_lunch_break_for_split_windows(self) -> None:
        task = TaskDefinition(
            id="risk",
            name="风险",
            stage="盘中",
            schedule_time="09:30",
            description="",
            schedule_mode="interval",
            interval_minutes=5,
            active_window="09:30-11:30,13:00-15:05",
        )

        self.assertEqual(scheduler._interval_slot(task, datetime(2026, 7, 14, 11, 30)), datetime(2026, 7, 14, 11, 30))
        self.assertIsNone(scheduler._interval_slot(task, datetime(2026, 7, 14, 11, 35)))
        self.assertIsNone(scheduler._interval_slot(task, datetime(2026, 7, 14, 12, 55)))
        self.assertEqual(scheduler._interval_slot(task, datetime(2026, 7, 14, 13, 4)), datetime(2026, 7, 14, 13, 0))
        self.assertEqual(scheduler._interval_slot(task, datetime(2026, 7, 14, 15, 5)), datetime(2026, 7, 14, 15, 5))
        self.assertIsNone(scheduler._interval_slot(task, datetime(2026, 7, 14, 15, 6)))

    def test_update_task_schedule_accepts_split_active_window(self) -> None:
        payload = scheduler.TaskScheduleUpdate(active_window="09:35-11:25,13:05-14:55")
        settings = SimpleNamespace(scheduler=SchedulerConfig())

        def apply_update(update: dict) -> None:
            settings.scheduler = SchedulerConfig.model_validate({**settings.scheduler.model_dump(mode="json"), **update["scheduler"]})

        with (
            patch.object(scheduler, "get_settings", return_value=settings),
            patch.object(scheduler, "update_local_config", side_effect=apply_update) as update_config,
        ):
            updated = scheduler.update_task_schedule("market-crowding-estimate", payload)

        self.assertEqual(updated.active_window, "09:35-11:25,13:05-14:55")
        update_config.assert_called_once()

    def test_trading_day_local_overrides_have_priority(self) -> None:
        settings = SimpleNamespace(scheduler=SchedulerConfig(open_dates=["2026-10-01"], closed_dates=["2026-07-14"]))
        with patch.object(scheduler, "get_settings", return_value=settings):
            self.assertEqual(scheduler.trading_day_state(date(2026, 10, 1)), (True, "本地开市覆盖"))
            self.assertEqual(scheduler.trading_day_state(date(2026, 7, 14)), (False, "本地休市覆盖"))

    def test_effective_task_applies_user_override(self) -> None:
        override = TaskScheduleOverride(schedule_mode="interval", interval_minutes=8, active_window="09:30-15:00")
        settings = SimpleNamespace(scheduler=SchedulerConfig(task_overrides={"preflight": override}))
        with patch.object(scheduler, "get_settings", return_value=settings):
            task = next(item for item in scheduler.effective_tasks() if item.id == "preflight")
        self.assertEqual(task.schedule_mode, "interval")
        self.assertEqual(task.interval_minutes, 8)

    def test_dry_run_does_not_open_database_session(self) -> None:
        task = TaskDefinition(id="sample", name="样例", stage="测试", schedule_time="09:00", description="", catch_up_until="09:30")
        settings = SimpleNamespace(scheduler=SchedulerConfig())
        with (
            patch.object(scheduler, "get_settings", return_value=settings),
            patch.object(scheduler, "trading_day_state", return_value=(True, "XSHG")),
            patch.object(scheduler, "effective_tasks", return_value=[task]),
            patch.object(scheduler, "get_session", side_effect=AssertionError("dry-run must not access database")),
        ):
            result = scheduler.tick(datetime(2026, 7, 14, 9, 5), dry_run=True)
        self.assertEqual(result["status"], "dry-run")
        self.assertEqual(result["executed"][0]["task_id"], "sample")


class SchedulerPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine, expire_on_commit=False, future=True)
        self.session_patch = patch.object(scheduler, "get_session", self.Session)
        self.session_patch.start()

    def tearDown(self) -> None:
        self.session_patch.stop()

    def test_failed_attempt_enters_configured_retry(self) -> None:
        task = TaskDefinition(
            id="broken",
            name="失败任务",
            stage="测试",
            schedule_time="09:00",
            description="",
            command_task="missing-command",
        )
        instance = scheduler._create_instance(task, datetime(2026, 7, 14, 9, 0), "auto")
        settings = SimpleNamespace(scheduler=SchedulerConfig(retry_delays_minutes=[2, 5, 15]))
        with (
            patch.object(scheduler, "get_settings", return_value=settings),
            patch.object(scheduler, "_manifest_task", return_value=None),
            patch.object(scheduler.WorkbenchRepository, "save_task_run", side_effect=lambda item: item),
        ):
            scheduler._run_instance(instance.id, task)
        with self.Session() as session:
            row = session.get(TaskInstanceModel, instance.id)
            self.assertEqual(row.state, "重试中")
            self.assertEqual(row.attempt_count, 1)
            self.assertIsNotNone(row.next_retry_at)

    def test_same_task_does_not_run_concurrently(self) -> None:
        task = TaskDefinition(
            id="crowding",
            name="拥挤度",
            stage="测试",
            schedule_time="09:30",
            description="",
            command_task="crowding",
        )
        active = scheduler._create_instance(task, datetime(2026, 7, 14, 9, 30), "auto")
        duplicate = scheduler._create_instance(task, datetime(2026, 7, 14, 9, 31), "manual")
        with self.Session() as session:
            row = session.get(TaskInstanceModel, active.id)
            row.state = "运行中"
            row.started_at = datetime.now()
            row.lease_until = datetime.now() + scheduler.timedelta(minutes=30)
            session.commit()
        settings = SimpleNamespace(scheduler=SchedulerConfig())
        with patch.object(scheduler, "get_settings", return_value=settings):
            result = scheduler._run_instance(duplicate.id, task)
        self.assertEqual(result["state"], "部分成功")
        self.assertIn(str(active.id), result["message"])

    def test_compact_status_omits_large_output_tail(self) -> None:
        task = TaskDefinition(id="broken", name="失败任务", stage="测试", schedule_time="09:00", description="")
        row = scheduler._create_instance(task, datetime(2026, 7, 14, 9, 0), "auto", "失败")
        with self.Session() as session:
            persisted = session.get(TaskInstanceModel, row.id)
            persisted.message = "数据源覆盖不足"
            persisted.output_tail = "x" * 10000
            persisted.log_path = "runtime/task_center/2026-07-14/broken/1-attempt-1.log"
            session.commit()

        settings = SimpleNamespace(scheduler=SchedulerConfig())
        with (
            patch.object(scheduler, "get_settings", return_value=settings),
            patch.object(scheduler, "effective_tasks", return_value=[task]),
            patch.object(scheduler, "windows_task_state", return_value="已安装"),
        ):
            result = scheduler.task_center_compact_status("2026-07-14")

        self.assertEqual(result["instance_counts"]["失败"], 1)
        self.assertEqual(result["attention"][0]["task_id"], "broken")
        self.assertNotIn("output_tail", result["latest_instances"][0])

    def test_degraded_dependency_can_continue(self) -> None:
        dependency = TaskDefinition(id="upstream", name="上游", stage="测试", schedule_time="09:00", description="")
        downstream = TaskDefinition(
            id="downstream",
            name="下游",
            stage="测试",
            schedule_time="09:05",
            description="",
            dependencies=["upstream"],
            allow_degraded_dependencies=True,
        )
        row = scheduler._create_instance(dependency, datetime(2026, 7, 14, 9, 0), "auto", "失败")
        self.assertIsNotNone(row.id)
        with patch.object(scheduler, "effective_tasks", return_value=[dependency, downstream]):
            decision, message = scheduler._dependency_decision(downstream, "2026-07-14")
        self.assertEqual(decision, "degraded")
        self.assertIn("upstream", message)


if __name__ == "__main__":
    unittest.main()
