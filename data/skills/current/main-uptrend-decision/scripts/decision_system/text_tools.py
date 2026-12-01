from __future__ import annotations

import re


def section(text: str, title: str) -> str:
    pattern = re.compile(rf"^## {re.escape(title)}\s*$([\s\S]*?)(?=^## |\Z)", re.MULTILINE)
    match = pattern.search(text)
    return match.group(1).strip() if match else ""


def split_markdown_table_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]
