from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .bot_digest import build_daily_market_markdown, build_market_fact_digest
from .config import get_settings
from .paths import WORKSPACE
from .vocechat_client import VoceChatClient


@dataclass(frozen=True)
class DailyDigest:
    title: str
    markdown: str
    source_path: Path | None = None


def build_daily_digest(target_date: date | None = None) -> DailyDigest:
    settings = get_settings().vocechat
    day = target_date or date.today()
    if settings.summary_source == "market-daily":
        digest = build_daily_market_markdown(day)
        return DailyDigest(title=digest.title, markdown=digest.markdown, source_path=None)
    if settings.summary_source == "market-facts":
        digest = build_market_fact_digest(day)
        return DailyDigest(title=digest.title, markdown=digest.markdown, source_path=None)
    source_path = _select_source_path(day, settings.summary_source)
    if source_path and source_path.exists():
        content = source_path.read_text(encoding="utf-8-sig", errors="replace")
        title = _first_heading(content) or f"小蟹每日摘要 {day.isoformat()}"
        summary = _extract_summary(content)
        link_line = f"\n\n日报文件：`{source_path.as_posix()}`" if settings.include_report_link else ""
        return DailyDigest(
            title=title,
            markdown=f"### {title}\n\n{summary}{link_line}",
            source_path=source_path,
        )
    return DailyDigest(
        title=f"小蟹每日摘要 {day.isoformat()}",
        markdown=(
            f"### 小蟹每日摘要 {day.isoformat()}\n\n"
            "今日摘要文件尚未生成，VoceChat 推送链路可用，但业务产物为空。"
        ),
        source_path=None,
    )


def check_vocechat_config() -> dict[str, object]:
    settings = get_settings().vocechat
    missing = []
    if not settings.base_url.strip():
        missing.append("base_url")
    if not settings.api_key.strip():
        missing.append("api_key")
    if not settings.group_id.strip():
        missing.append("group_id")
    return {
        "ok": not missing,
        "enabled": settings.enabled,
        "base_url": settings.base_url,
        "api_prefix": settings.api_prefix,
        "group_id_configured": bool(settings.group_id.strip()),
        "api_key_configured": bool(settings.api_key.strip()),
        "push_time": settings.push_time,
        "push_times": settings.effective_push_times,
        "summary_source": settings.summary_source,
        "missing": missing,
    }


def push_daily_digest(target_date: date | None = None, dry_run: bool = False) -> dict[str, object]:
    digest = build_daily_digest(target_date)
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "title": digest.title,
            "source_path": str(digest.source_path) if digest.source_path else "",
            "markdown": digest.markdown,
        }
    client = VoceChatClient(get_settings().vocechat)
    response = client.send_markdown(digest.markdown)
    return {
        "ok": response.ok,
        "dry_run": False,
        "status_code": response.status_code,
        "title": digest.title,
        "source_path": str(digest.source_path) if digest.source_path else "",
        "response_body": response.body,
    }


def push_markdown_file(path: Path, dry_run: bool = False) -> dict[str, object]:
    markdown = path.read_text(encoding="utf-8-sig")
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "source_path": str(path),
            "markdown": markdown,
        }
    response = VoceChatClient(get_settings().vocechat).send_markdown(markdown)
    return {
        "ok": response.ok,
        "dry_run": False,
        "status_code": response.status_code,
        "source_path": str(path),
        "response_body": response.body,
    }


def _select_source_path(day: date, source: str) -> Path | None:
    if source == "daily-review":
        return WORKSPACE / "outputs" / "daily_reviews" / f"{day.isoformat()}_a_share_review.md"
    return WORKSPACE / "outputs" / "strategy_reports" / day.isoformat() / "postmarket-final.md"


def _first_heading(content: str) -> str:
    for line in content.splitlines():
        clean = line.strip()
        if clean.startswith("#"):
            return clean.lstrip("#").strip()
    return ""


def _extract_summary(content: str, limit: int = 1200) -> str:
    lines = []
    for line in content.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#"):
            continue
        lines.append(clean)
        if len("\n".join(lines)) >= limit:
            break
    summary = "\n\n".join(lines).strip()
    if not summary:
        return "摘要文件已生成，但未提取到正文内容。"
    return summary[:limit].rstrip()


def main() -> None:
    parser = argparse.ArgumentParser(description="VoceChat daily digest helper")
    parser.add_argument("--check-config", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--date", default="")
    parser.add_argument("--markdown-file", default="")
    args = parser.parse_args()
    target_date = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else None
    if args.check_config:
        payload = check_vocechat_config()
    elif args.markdown_file:
        payload = push_markdown_file(Path(args.markdown_file), dry_run=args.dry_run)
    else:
        payload = push_daily_digest(target_date=target_date, dry_run=args.dry_run)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
