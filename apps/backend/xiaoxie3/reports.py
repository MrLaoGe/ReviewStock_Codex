from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from .contracts import (
    StrategyReportDay,
    StrategyReportDetail,
    StrategyReportDocument,
    StrategyReportIndex,
    StrategyReportItem,
)
from .paths import APP_ROOT, WORKSPACE
from .strategy_report_generator import REPORT_ROOT, STAGE_LABELS, report_file_stem


LEGACY_REPORT_SOURCES: tuple[tuple[str, str, str, Path, tuple[str, ...]], ...] = (
    ("盘前决策报告", "premarket", "legacy", WORKSPACE / "outputs" / "premarket", (".md", ".html", ".txt")),
    ("盘中验证报告", "intraday", "1130", WORKSPACE / "outputs" / "midday", (".md", ".html", ".txt")),
    ("盘中验证报告", "intraday", "legacy", WORKSPACE / "outputs" / "decision_system", (".md", ".html", ".txt")),
    ("盘后复盘报告", "postmarket", "draft", WORKSPACE / "outputs" / "daily_reviews", (".md", ".html", ".txt")),
    ("盘后复盘报告", "postmarket", "final", WORKSPACE / "outputs" / "nightly", (".md", ".html", ".txt")),
)
DATE_PATTERN = re.compile(r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})")
SNAPSHOT_ORDER = {"premarket": 0, "0850": 5, "0926": 8, "1000": 10, "1130": 20, "1400": 30, "legacy": 35, "draft": 40, "final": 50}


def _relative_path(path: Path) -> str:
    try:
        return path.relative_to(APP_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _report_date(path: Path, text: str) -> str:
    match = DATE_PATTERN.search(path.name) or DATE_PATTERN.search(text[:1000])
    if not match:
        return ""
    return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"


def _title(path: Path, text: str, report_type: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            return stripped.lstrip("#").strip() or path.stem
    date_text = _report_date(path, text)
    return f"{date_text} {report_type}".strip() or path.stem


def _summary(text: str) -> str:
    items: list[str] = []
    for line in text.splitlines():
        stripped = line.strip().strip("|")
        if not stripped or stripped.startswith("#") or stripped.startswith("---"):
            continue
        if set(stripped) <= {"-", ":", " "}:
            continue
        items.append(stripped)
        if len(" ".join(items)) >= 180 or len(items) >= 3:
            break
    return " ".join(items)[:220]


def _new_item(document: StrategyReportDocument, json_path: Path) -> StrategyReportItem:
    markdown = json_path.with_name(f"{report_file_stem(document.stage, document.snapshot)}.md")
    display_path = markdown if markdown.exists() else json_path
    return StrategyReportItem(
        id=document.report_id,
        detail_id=document.report_id,
        report_type=STAGE_LABELS[document.stage],
        date=document.trading_date,
        title=document.title,
        path=_relative_path(display_path),
        updated_at=datetime.fromtimestamp(json_path.stat().st_mtime),
        summary=document.summary,
        format=display_path.suffix.lower().lstrip("."),
        stage=document.stage,
        snapshot=document.snapshot,
        status=document.status,
    )


def _scan_new_reports() -> list[StrategyReportItem]:
    if not REPORT_ROOT.exists():
        return []
    reports: list[StrategyReportItem] = []
    for path in REPORT_ROOT.glob("*/*.json"):
        try:
            document = StrategyReportDocument.model_validate_json(path.read_text(encoding="utf-8-sig"))
            reports.append(_new_item(document, path))
        except (OSError, ValueError):
            continue
    return reports


def _scan_legacy_source(
    report_type: str,
    stage: str,
    snapshot: str,
    root: Path,
    suffixes: tuple[str, ...],
) -> list[StrategyReportItem]:
    if not root.exists():
        return []
    reports: list[StrategyReportItem] = []
    for path in sorted(root.rglob("*"), key=lambda item: item.stat().st_mtime, reverse=True):
        if not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            text = ""
        path_id = _relative_path(path)
        reports.append(
            StrategyReportItem(
                id=path_id,
                detail_id=path_id,
                report_type=report_type,
                date=_report_date(path, text),
                title=_title(path, text, report_type),
                path=path_id,
                updated_at=datetime.fromtimestamp(path.stat().st_mtime),
                summary=_summary(text),
                format=path.suffix.lower().lstrip("."),
                stage=stage,
                snapshot=snapshot,
                status="已生成",
                legacy=True,
            )
        )
    return reports


def _all_reports() -> list[StrategyReportItem]:
    return _scan_new_reports()


def _day_status(day: StrategyReportDay) -> str:
    if day.premarket and day.intraday and day.postmarket:
        return "完整"
    all_items = [*day.premarket, *day.intraday, *day.postmarket]
    if all_items and all(item.legacy for item in all_items):
        return "仅历史"
    return "部分生成" if all_items else "空"


def _group_days(reports: list[StrategyReportItem]) -> list[StrategyReportDay]:
    grouped: dict[str, StrategyReportDay] = {}
    for item in reports:
        if not item.date or not item.stage:
            continue
        day = grouped.setdefault(item.date, StrategyReportDay(date=item.date))
        getattr(day, item.stage).append(item)
    for day in grouped.values():
        day.premarket.sort(key=lambda item: (SNAPSHOT_ORDER.get(item.snapshot, 99), item.updated_at))
        day.intraday.sort(key=lambda item: (SNAPSHOT_ORDER.get(item.snapshot, 99), item.updated_at))
        day.postmarket.sort(key=lambda item: (SNAPSHOT_ORDER.get(item.snapshot, 99), item.updated_at))
        day.status = _day_status(day)
    return sorted(grouped.values(), key=lambda item: item.date, reverse=True)


def list_strategy_reports(limit: int = 80, date_filter: str | None = None) -> StrategyReportIndex:
    reports = _all_reports()
    if date_filter:
        reports = [item for item in reports if item.date == date_filter]
    reports = sorted(reports, key=lambda item: (item.date, item.updated_at), reverse=True)
    categories = {
        STAGE_LABELS[stage]: len([item for item in reports if item.stage == stage])
        for stage in ("premarket", "intraday", "postmarket")
    }
    safe_limit = max(1, min(limit, 300))
    limited = reports[:safe_limit]
    return StrategyReportIndex(
        updated_at=datetime.now(),
        report_count=len(limited),
        categories=categories,
        reports=limited,
        days=_group_days(limited),
    )


def _resolve_legacy_path(report_id: str) -> Path | None:
    candidate = (APP_ROOT / report_id).resolve()
    try:
        candidate.relative_to(APP_ROOT.resolve())
    except ValueError:
        return None
    if not candidate.is_file() or candidate.suffix.lower() not in {".md", ".html", ".txt"}:
        return None
    return candidate


def _find_new_document(report_id: str) -> tuple[Path, StrategyReportDocument] | None:
    if not REPORT_ROOT.exists():
        return None
    for path in REPORT_ROOT.glob("*/*.json"):
        try:
            document = StrategyReportDocument.model_validate_json(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if document.report_id == report_id:
            return path, document
    return None


def get_strategy_report_detail(report_id: str) -> StrategyReportDetail:
    reports = _all_reports()
    item = next((report for report in reports if report.detail_id == report_id or report.id == report_id), None)
    if not item:
        raise KeyError(f"未找到策略报告：{report_id}")
    supporting = [report for report in reports if report.date == item.date and report.stage == item.stage and report.id != item.id]
    if not item.legacy:
        resolved = _find_new_document(report_id)
        if resolved:
            json_path, document = resolved
            markdown_path = json_path.with_suffix(".md")
            content = markdown_path.read_text(encoding="utf-8-sig", errors="replace") if markdown_path.exists() else ""
            return StrategyReportDetail(item=item, document=document, content=content, supporting_reports=supporting)
    path = _resolve_legacy_path(item.path)
    content = path.read_text(encoding="utf-8-sig", errors="replace") if path else ""
    return StrategyReportDetail(item=item, content=content, supporting_reports=supporting)
