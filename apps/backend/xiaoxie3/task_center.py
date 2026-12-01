from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime

from .contracts import TaskDefinition, TaskRun
from .market_emotion import refresh_current_emotion_if_due
from .paths import APP_ROOT, BACKEND_DIR, SKILL_ROOT, TASK_MANIFEST
from .repository import WorkbenchRepository


TASKS: list[TaskDefinition] = [
    TaskDefinition(
        id="mom-index-membership-daily",
        name="宝妈指数题材成分更新",
        stage="数据维护",
        schedule_time="07:01",
        description="更新启用题材的东方财富板块与每日Top 5热门股成员版本",
        command_task="mom-index-membership-daily",
        trading_days_only=False,
    ),
    TaskDefinition(
        id="mom-index-hourly-collect",
        name="宝妈指数帖子评论采集",
        stage="数据维护",
        schedule_time="07:05",
        description="每小时采集题材股吧、热门股股吧帖子正文及符合条件帖子的评论",
        command_task="mom-index-hourly-collect",
        schedule_mode="interval",
        interval_minutes=60,
        active_window="07:05-21:05",
        trading_days_only=False,
        timeout_minutes=50,
    ),
    TaskDefinition(
        id="mom-index-hourly-llm",
        name="宝妈指数LLM队列处理",
        stage="数据维护",
        schedule_time="00:15",
        description="处理候选帖子和评论的结构化LLM分析队列并刷新快照",
        command_task="mom-index-hourly-llm",
        schedule_mode="interval",
        interval_minutes=60,
        active_window="00:15-23:15",
        trading_days_only=False,
    ),
    TaskDefinition(
        id="mom-index-weekly-rollup",
        name="宝妈指数周榜固化",
        stage="报告生成",
        schedule_time="00:30",
        description="北京时间每周一固化上一周题材综合热度排行",
        command_task="mom-index-weekly-rollup",
        trading_days_only=False,
        weekdays=[0],
    ),
    TaskDefinition(
        id="market-crowding-catch-up",
        name="拥挤度漏采补齐",
        stage="数据维护",
        schedule_time="07:30",
        description="检查并断点补齐已初始化股票的漏采交易日；不会在主页请求中启动全量初始化",
        command_task="market-crowding-catch-up",
        timeout_minutes=90,
        allow_degraded_dependencies=True,
    ),
    TaskDefinition(id="preflight", name="盘前环境检查", stage="早盘策略", schedule_time="08:30", description="检查交易日、token、网络、数据库、股票池、昨收数据"),
    TaskDefinition(id="heatmap-market-cap-refresh", name="热力图市值缓存刷新", stage="早盘策略", schedule_time="08:30", description="优先用知兔刷新全市场市值快照，失败时使用东方财富总市值兜底", command_task="heatmap-market-cap-refresh"),
    TaskDefinition(id="market-events-refresh", name="近期大事件续核", stage="早盘策略", schedule_time="08:35", description="业务已停用：不再自动维护近期大事件数据", command_task="market-events-refresh", enabled=False, allow_degraded_dependencies=True),
    TaskDefinition(id="overnight-context", name="隔夜信息收集", stage="早盘策略", schedule_time="08:45", description="拉取财联社电报和个股公告，其他新闻渠道暂不抓取", command_task="news-sync"),
    TaskDefinition(id="premarket-plan", name="08:50 盘前决策报告", stage="报告生成", schedule_time="08:50", description="业务已停用：不再自动生成策略报告", command_task="strategy-report-premarket", dependencies=["preflight", "heatmap-market-cap-refresh", "overnight-context"], enabled=False),
    TaskDefinition(id="intraday-start", name="盘中信息刷新", stage="数据维护", schedule_time="09:25", description="刷新盘中数据、资金流状态、热力图、财联社电报和个股公告，不启动自动交易", command_task="news-sync"),
    TaskDefinition(
        id="market-risk-opportunity-refresh",
        name="市场风险机遇与仓位刷新",
        stage="盘中监控",
        schedule_time="09:30",
        description="每5分钟更新60/120/250日大盘周期、题材结构状态、风险机遇指数和建议仓位",
        command_task="market-risk-opportunity-refresh",
        schedule_mode="interval",
        interval_minutes=5,
        active_window="09:30-11:30,13:00-15:05",
        allow_degraded_dependencies=True,
    ),
    TaskDefinition(
        id="stock-monitor-poll",
        name="个股监控轮询",
        stage="盘中监控",
        schedule_time="09:25",
        description="交易时段每分钟检查用户设置的压力位、止损位和对子数",
        schedule_mode="interval",
        interval_minutes=1,
        active_window="09:25-11:30,13:00-15:05",
        trading_days_only=True,
        allow_degraded_dependencies=True,
    ),
    TaskDefinition(
        id="market-crowding-estimate",
        name="拥挤度与主线日历盘中估算",
        stage="盘中监控",
        schedule_time="09:30",
        description="每15分钟生成大盘、申万一级和概念板块拥挤度估算及细分题材主线日历；个股只使用正式日K",
        command_task="market-crowding-estimate",
        schedule_mode="interval",
        interval_minutes=15,
        active_window="09:30-11:30,13:00-15:00",
        allow_degraded_dependencies=True,
    ),
    TaskDefinition(id="intraday-report-1000", name="盘中验证报告 10:00", stage="盘中监控", schedule_time="10:00", description="业务已停用：不再自动生成策略报告", command_task="strategy-report-intraday-1000", dependencies=["intraday-start", "emotion-refresh-0930"], enabled=False),
    TaskDefinition(id="main-uptrend-check", name="主升结构报告", stage="报告生成", schedule_time="10:30", description="更新主升结构、市场阶段和模型参考报告", command_task="main-uptrend-decision", dependencies=["emotion-refresh-1030"], allow_degraded_dependencies=True),
    TaskDefinition(id="premarket-forecast-settle-1130", name="盘前预测 11:30 结算", stage="盘中监控", schedule_time="11:32", description="业务已停用：策略报告停用后不再结算盘前预测", command_task="strategy-report-premarket-settle", dependencies=["emotion-refresh-1130"], enabled=False),
    TaskDefinition(id="noon-summary", name="盘中验证报告 11:30", stage="盘中监控", schedule_time="11:35", description="业务已停用：不再自动生成策略报告", command_task="strategy-report-intraday-1130", dependencies=["emotion-refresh-1130"], enabled=False),
    TaskDefinition(id="afternoon-check", name="盘中验证报告 14:00", stage="盘中监控", schedule_time="14:00", description="业务已停用：不再自动生成策略报告", command_task="strategy-report-intraday-1400", dependencies=["emotion-refresh-1330"], enabled=False),
    TaskDefinition(id="tail-close-grade", name="尾盘市场分级", stage="报告生成", schedule_time="14:30", description="更新尾盘市场分级、隔夜风险和历史模型参考", command_task="tail-close-update-market"),
    TaskDefinition(id="tail-close-action", name="尾盘观察报告", stage="报告生成", schedule_time="14:50", description="输出尾盘观察报告和历史模型参考，不生成自动执行命令", command_task="tail-close-select", dependencies=["tail-close-grade"]),
    TaskDefinition(id="close-capture", name="收盘初步收集", stage="休市复盘", schedule_time="15:05", description="只收集收盘初步行情、交易动作和盘中事件", dependencies=["emotion-refresh-1500"], allow_degraded_dependencies=True),
    TaskDefinition(id="postmarket-draft", name="盘后复盘报告初版", stage="休市复盘", schedule_time="15:15", description="业务已停用：不再自动生成策略报告", command_task="strategy-report-postmarket-draft", dependencies=["close-capture", "emotion-refresh-1500"], enabled=False),
    TaskDefinition(
        id="market-crowding-official",
        name="拥挤度与主线日历正式冻结",
        stage="数据维护",
        schedule_time="15:20",
        description="抓取完整收盘日K并冻结正式拥挤度与主线板块日历，盘中估算不得覆盖",
        command_task="market-crowding-official",
        schedule_mode="interval",
        interval_minutes=10,
        active_window="15:20-16:00",
        dependencies=["close-capture"],
        allow_degraded_dependencies=True,
    ),
    TaskDefinition(
        id="market-profit-loss-official",
        name="赚钱亏钱指数正式冻结",
        stage="数据维护",
        schedule_time="15:25",
        description="正式日K冻结后记录涨跌停、强势、炸板池并结算赚钱/亏钱指数；未通过回测时仅研究观察",
        command_task="market-profit-loss-official",
        schedule_mode="interval",
        interval_minutes=10,
        active_window="15:25-16:00",
        dependencies=["market-crowding-official"],
        allow_degraded_dependencies=True,
    ),
    TaskDefinition(
        id="market-profit-loss-bootstrap",
        name="赚钱亏钱指数历史回补",
        stage="数据维护",
        schedule_time="23:55",
        description="手动启动2020年至今市场池和双收益口径回补；可断点恢复",
        command_task="market-profit-loss-bootstrap",
        schedule_mode="manual",
        enabled=False,
        trading_days_only=False,
        timeout_minutes=720,
    ),
    TaskDefinition(
        id="market-risk-opportunity-audit",
        name="风险机遇模型核心重放审计",
        stage="数据维护",
        schedule_time="23:50",
        description="手动重放2020年至今的日终周期、全A宽度、成交额、ARBR与行业代理，检查时序、尺度及样本外方向；只写审计报告，不改变实时仓位模型",
        command_task="market-risk-opportunity-audit",
        schedule_mode="manual",
        enabled=False,
        trading_days_only=False,
        timeout_minutes=30,
    ),
    TaskDefinition(id="evening-data", name="晚间数据补拉", stage="休市复盘", schedule_time="19:00", description="补拉龙虎榜、个股公告、财联社电报、资金流、涨停池、跌停池", command_task="news-sync"),
    TaskDefinition(id="daily-review", name="正式今日复盘", stage="休市复盘", schedule_time="19:20", description="生成正式今日复盘，为盘后终版提供复盘材料", command_task="daily-review", dependencies=["evening-data"]),
    TaskDefinition(id="postmarket-final", name="盘后复盘报告终版", stage="休市复盘", schedule_time="19:30", description="业务已停用：不再自动生成策略报告", command_task="strategy-report-postmarket-final", dependencies=["evening-data", "daily-review"], enabled=False),
    TaskDefinition(id="vocechat-daily-push-1000", name="VoceChat 市场摘要 10:00", stage="盘中监控", schedule_time="10:00", description="生成五段式市场摘要，并推送到配置的 VoceChat 频道", trading_days_only=True, allow_degraded_dependencies=True),
    TaskDefinition(id="vocechat-daily-push-1100", name="VoceChat 市场摘要 11:00", stage="盘中监控", schedule_time="11:00", description="生成五段式市场摘要，并推送到配置的 VoceChat 频道", trading_days_only=True, allow_degraded_dependencies=True),
    TaskDefinition(id="vocechat-daily-push-1400", name="VoceChat 市场摘要 14:00", stage="盘中监控", schedule_time="14:00", description="生成五段式市场摘要，并推送到配置的 VoceChat 频道", trading_days_only=True, allow_degraded_dependencies=True),
    TaskDefinition(id="vocechat-daily-push-1500", name="VoceChat 市场摘要 15:00", stage="盘中监控", schedule_time="15:00", description="生成五段式市场摘要，并推送到配置的 VoceChat 频道", trading_days_only=True, allow_degraded_dependencies=True),
    TaskDefinition(id="diagnostics", name="数据诊断", stage="休市复盘", schedule_time="20:00", description="生成数据诊断、任务日志、缺口清单和可回放快照", allow_degraded_dependencies=True),
    TaskDefinition(id="missing-data-retry", name="缺失数据补拉", stage="休市复盘", schedule_time="20:30", description="补拉缺失数据，仍缺失则标记原因", dependencies=["diagnostics"], allow_degraded_dependencies=True),
    TaskDefinition(id="site-refresh", name="站点更新", stage="休市复盘", schedule_time="20:35", description="更新站点和日历", command_task="site", dependencies=["missing-data-retry"], allow_degraded_dependencies=True),
    TaskDefinition(
        id="market-crowding-bootstrap",
        name="拥挤度816日初始化",
        stage="数据维护",
        schedule_time="23:58",
        description="手动启动、可中断恢复的全市场816交易日初始化（756日基线+60日预热）；默认不自动执行",
        command_task="market-crowding-bootstrap",
        schedule_mode="manual",
        enabled=False,
        trading_days_only=False,
        timeout_minutes=720,
    ),
]


HOURLY_EMOTION_TASKS: list[TaskDefinition] = [
    TaskDefinition(id="emotion-refresh-0930", name="情绪值 09:30 刷新", stage="盘中监控", schedule_time="09:30", description="按 ARBR 口径刷新当日情绪值快照", command_task="market-emotion-hourly-refresh"),
    TaskDefinition(id="emotion-refresh-1030", name="情绪值 10:30 刷新", stage="盘中监控", schedule_time="10:30", description="按 ARBR 口径刷新当日情绪值快照", command_task="market-emotion-hourly-refresh"),
    TaskDefinition(id="emotion-refresh-1130", name="情绪值 11:30 刷新", stage="盘中监控", schedule_time="11:30", description="按 ARBR 口径刷新当日情绪值快照", command_task="market-emotion-hourly-refresh"),
    TaskDefinition(id="emotion-refresh-1330", name="情绪值 13:30 刷新", stage="盘中监控", schedule_time="13:30", description="按 ARBR 口径刷新当日情绪值快照", command_task="market-emotion-hourly-refresh"),
    TaskDefinition(id="emotion-refresh-1430", name="情绪值 14:30 刷新", stage="盘中监控", schedule_time="14:30", description="按 ARBR 口径刷新当日情绪值快照", command_task="market-emotion-hourly-refresh"),
    TaskDefinition(id="emotion-refresh-1500", name="情绪值 15:00 刷新", stage="盘中监控", schedule_time="15:00", description="按 ARBR 口径刷新当日情绪值快照", command_task="market-emotion-hourly-refresh"),
]


def list_tasks() -> list[TaskDefinition]:
    catch_up_windows = {
        "preflight": "09:30", "heatmap-market-cap-refresh": "09:30", "market-events-refresh": "09:30", "overnight-context": "09:30", "premarket-plan": "09:15",
        "intraday-start": "10:30", "emotion-refresh-0930": "10:30", "intraday-report-1000": "10:30",
        "market-risk-opportunity-refresh": "15:05", "market-crowding-estimate": "15:00",
        "stock-monitor-poll": "15:05",
        "main-uptrend-check": "11:30", "emotion-refresh-1030": "11:30",
        "emotion-refresh-1130": "13:00", "premarket-forecast-settle-1130": "15:00", "noon-summary": "13:00",
        "emotion-refresh-1330": "14:30", "afternoon-check": "14:30",
        "emotion-refresh-1430": "15:00", "tail-close-grade": "15:00", "tail-close-action": "15:00",
        "emotion-refresh-1500": "18:30", "close-capture": "18:30", "postmarket-draft": "18:30",
        "market-crowding-catch-up": "08:50", "market-crowding-official": "18:30", "market-profit-loss-official": "18:30",
        "vocechat-daily-push-1000": "10:10",
        "vocechat-daily-push-1100": "11:10",
        "vocechat-daily-push-1400": "14:10",
        "vocechat-daily-push-1500": "15:10",
    }
    tasks = [item.model_copy(update={"catch_up_until": catch_up_windows.get(item.id, "23:59")}) for item in [*TASKS, *HOURLY_EMOTION_TASKS]]
    return sorted(tasks, key=lambda item: item.schedule_time)


def _load_manifest_tasks() -> dict:
    if not TASK_MANIFEST.exists():
        return {}
    return json.loads(TASK_MANIFEST.read_text(encoding="utf-8")).get("tasks", {})


def _skill_script_env() -> dict[str, str]:
    env = dict(os.environ)
    pythonpath = [str(BACKEND_DIR), str(APP_ROOT)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(pythonpath))
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_task(task_id: str) -> TaskRun:
    repo = WorkbenchRepository()
    task = next((item for item in list_tasks() if item.id == task_id), None)
    if not task:
        raise KeyError(f"未知任务：{task_id}")
    started_at = datetime.now()
    if not task.command_task:
        return repo.save_task_run(
            TaskRun(
                task_id=task.id,
                task_name=task.name,
                status="跳过",
                started_at=started_at,
                finished_at=datetime.now(),
                message="该任务已登记到 3.0 自动化中心，但具体业务脚本尚未接入。",
            )
        )

    if task.command_task == "market-emotion-hourly-refresh":
        result = refresh_current_emotion_if_due()
        return repo.save_task_run(
            TaskRun(
                task_id=task.id,
                task_name=task.name,
                status="成功" if result.get("ok") else "失败",
                started_at=started_at,
                finished_at=datetime.now(),
                message="执行情绪值小时刷新",
                output=json.dumps(result, ensure_ascii=False, indent=2)[-6000:],
            )
        )
    if task.id.startswith("vocechat-daily-push"):
        from .vocechat_push import push_daily_digest

        payload = push_daily_digest(target_date=started_at.date())
        return repo.save_task_run(
            TaskRun(
                task_id=task.id,
                task_name=task.name,
                status="成功" if payload.get("ok") else "失败",
                started_at=started_at,
                finished_at=datetime.now(),
                message="执行 VoceChat 每日摘要推送",
                output=json.dumps(payload, ensure_ascii=False, indent=2)[-6000:],
            )
        )

    manifest_tasks = _load_manifest_tasks()
    manifest_task = manifest_tasks.get(task.command_task)
    if not manifest_task:
        return repo.save_task_run(
            TaskRun(
                task_id=task.id,
                task_name=task.name,
                status="失败",
                started_at=started_at,
                finished_at=datetime.now(),
                message=f"任务清单中未找到旧任务：{task.command_task}",
            )
        )

    script_path = SKILL_ROOT / manifest_task["script"]
    command = [sys.executable, str(script_path), *manifest_task.get("args", [])]
    completed = subprocess.run(
        command,
        cwd=APP_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_skill_script_env(),
    )
    stdout = completed.stdout or ""
    stderr = completed.stderr or ""
    return repo.save_task_run(
        TaskRun(
            task_id=task.id,
            task_name=task.name,
            status="成功" if completed.returncode == 0 else "失败",
            started_at=started_at,
            finished_at=datetime.now(),
            message=f"执行旧任务：{task.command_task}，退出码：{completed.returncode}",
            output=(stdout + "\n" + stderr)[-6000:],
        )
    )
