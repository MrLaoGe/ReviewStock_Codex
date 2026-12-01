from __future__ import annotations

import subprocess
from datetime import datetime, timedelta

from .config import get_settings
from .contracts import NotificationItem, Priority
from .repository import WorkbenchRepository


_last_sent: dict[str, datetime] = {}


def should_notify(item: NotificationItem) -> bool:
    settings = get_settings()
    key = f"{item.priority}:{item.category}:{item.code or ''}:{item.title}"
    now = datetime.now()
    if item.priority == Priority.high:
        return True
    last = _last_sent.get(key)
    if last and now - last < timedelta(seconds=settings.notifications.dedupe_seconds):
        return False
    _last_sent[key] = now
    return True


def send_windows_toast(item: NotificationItem) -> bool:
    settings = get_settings()
    if not settings.notifications.desktop_enabled:
        return False
    title = item.title.replace("'", "’")
    body = item.body.replace("'", "’")
    command = (
        "if (Get-Command New-BurntToastNotification -ErrorAction SilentlyContinue) "
        f"{{ New-BurntToastNotification -Text '{title}', '{body}' }} "
        "else { exit 2 }"
    )
    completed = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True)
    return completed.returncode == 0


def create_notification(item: NotificationItem, desktop: bool = False) -> NotificationItem:
    repo = WorkbenchRepository()
    saved = repo.save_notification(item)
    if desktop and should_notify(item):
        send_windows_toast(item)
    return saved

