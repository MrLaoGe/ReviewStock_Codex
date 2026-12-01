from __future__ import annotations

import re
import os
import subprocess
import sys
from datetime import datetime
from html import escape
from pathlib import Path

from .contracts import TradingModelDocument
from .paths import REPO_ROOT


TRADING_MODEL_MD = REPO_ROOT / "TRADING_MODELS.md"


def _inline_markdown(text: str) -> str:
    value = escape(text, quote=True)
    value = re.sub(r"`([^`]+)`", r"<code>\1</code>", value)
    value = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", value)
    return value


def render_trading_model_markdown(markdown: str) -> str:
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    html: list[str] = []
    paragraph: list[str] = []
    list_open = False
    in_code = False
    code_lines: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            html.append(f"<p>{_inline_markdown(' '.join(paragraph).strip())}</p>")
            paragraph = []

    def close_list() -> None:
        nonlocal list_open
        if list_open:
            html.append("</ul>")
            list_open = False

    for raw_line in lines:
        line = raw_line.rstrip()
        stripped = line.strip()
        if stripped.startswith("```"):
            if in_code:
                html.append(f"<pre><code>{escape(chr(10).join(code_lines), quote=True)}</code></pre>")
                code_lines = []
                in_code = False
            else:
                flush_paragraph()
                close_list()
                in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue
        if not stripped:
            flush_paragraph()
            close_list()
            continue
        heading = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            html.append(f"<h{level}>{_inline_markdown(heading.group(2).strip())}</h{level}>")
            continue
        if stripped.startswith("- "):
            flush_paragraph()
            if not list_open:
                html.append("<ul>")
                list_open = True
            html.append(f"<li>{_inline_markdown(stripped[2:].strip())}</li>")
            continue
        if stripped.startswith("> "):
            flush_paragraph()
            close_list()
            html.append(f"<blockquote>{_inline_markdown(stripped[2:].strip())}</blockquote>")
            continue
        paragraph.append(stripped)

    if in_code:
        html.append(f"<pre><code>{escape(chr(10).join(code_lines), quote=True)}</code></pre>")
    flush_paragraph()
    close_list()
    return "\n".join(html)


def load_trading_model_document() -> TradingModelDocument:
    exists = TRADING_MODEL_MD.exists()
    markdown = TRADING_MODEL_MD.read_text(encoding="utf-8-sig", errors="replace") if exists else ""
    title = "交易模型"
    for line in markdown.splitlines():
        if line.startswith("# "):
            title = line[2:].strip() or title
            break
    updated_at = datetime.fromtimestamp(TRADING_MODEL_MD.stat().st_mtime) if exists else None
    return TradingModelDocument(
        title=title,
        path=str(TRADING_MODEL_MD),
        markdown=markdown,
        html=render_trading_model_markdown(markdown) if markdown.strip() else "<p>暂无交易模型记录。</p>",
        updated_at=updated_at,
        exists=exists,
    )


def open_trading_model_document() -> dict[str, object]:
    if not TRADING_MODEL_MD.exists():
        TRADING_MODEL_MD.write_text("# 交易模型\n\n## 持仓规范\n\n- 等待补充\n\n## 原则\n\n- 等待补充\n\n## 教训\n\n- 等待补充\n", encoding="utf-8")
    if os.name == "nt":
        os.startfile(TRADING_MODEL_MD)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(TRADING_MODEL_MD)])
    else:
        subprocess.Popen(["xdg-open", str(TRADING_MODEL_MD)])
    return {"ok": True, "path": str(TRADING_MODEL_MD)}
