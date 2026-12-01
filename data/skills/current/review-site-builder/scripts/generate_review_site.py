import calendar
import html
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent
    raise RuntimeError("ReviewStock repository root not found")


CANONICAL_REPO_ROOT = find_repo_root()
CANONICAL_WORKSPACE = CANONICAL_REPO_ROOT / "data" / "workspace"


def find_workspace() -> Path:
    if not (CANONICAL_WORKSPACE / "WORKSPACE.md").exists():
        raise RuntimeError(f"Canonical workspace not found: {CANONICAL_WORKSPACE}")
    return CANONICAL_WORKSPACE


ROOT = find_workspace()
REPO_ROOT = CANONICAL_REPO_ROOT
DAILY_REVIEWS = ROOT / "outputs" / "daily_reviews"
PREMARKET_PLANS = ROOT / "inputs" / "premarket_plans"
DAILY_DATA = ROOT / "data" / "daily_data"
EMOTION_CACHE = ROOT / "data" / "runtime" / "emotion_snapshots"
BACKEND = ROOT / "site" / "backend"
FRONTEND = ROOT / "site" / "frontend"
REVIEW_SITE = ROOT / "site" / "review_site"
PREMARKET_SITE = ROOT / "site" / "premarket_site"
INDEX_HTML = REPO_ROOT / "index.html"
HISTORY_SUMMARY = REPO_ROOT / "history-summary"
CHINA_TZ = timezone(timedelta(hours=8))
ASSET_VERSION = datetime.now(CHINA_TZ).strftime("%Y%m%d%H%M%S")


def escape_inline(text: str) -> str:
    placeholders = []

    def keep_code(match):
        placeholders.append(f"<code>{html.escape(match.group(1))}</code>")
        return f"@@CODE{len(placeholders) - 1}@@"

    text = re.sub(r"`([^`]+)`", keep_code, text)
    text = html.escape(text)
    text = normalize_display_dates(text)
    text = remove_position_tracking_text(text)

    def link(match):
        label = match.group(1)
        url = match.group(2)
        return f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noreferrer">{label}</a>'

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, text)
    for index, value in enumerate(placeholders):
        text = text.replace(f"@@CODE{index}@@", value)
    return text


def normalize_display_dates(text: str) -> str:
    text = re.sub(r"\b\d{4}-(\d{2})-(\d{2})\b", lambda match: f"{match.group(1)}{match.group(2)}", text)
    text = re.sub(r"\b\d{4}\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", lambda match: f"{int(match.group(1)):02d}{int(match.group(2)):02d}", text)
    text = re.sub(r"\b(\d{1,2})\s*月\s*(\d{1,2})\s*日", lambda match: f"{int(match.group(1)):02d}{int(match.group(2)):02d}", text)
    return text


def remove_position_tracking_text(text: str) -> str:
    text = re.sub(r"当前仓位为\s*\d+(?:\.\d+)?%[，,、]?", "", text)
    text = re.sub(r"当前持有\s*\d+(?:\.\d+)?%[，,、]?", "当前持有，", text)
    text = re.sub(r"按(?:当前|最新|调整后)仓位[^，。；;]*[，,]?", "", text)
    text = re.sub(r"仓位为\s*\d+(?:\.\d+)?%[，,、]?", "", text)
    text = re.sub(r"用户仓位[^，。；;]*[，,]?", "", text)
    return text


def render_table(lines):
    rows = []
    for line in lines:
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    has_separator = len(rows) > 1 and all(re.match(r"^:?-{3,}:?$", cell.replace(" ", "")) for cell in rows[1])
    headers = rows[0]
    body = rows[2:] if has_separator else rows[1:]
    parts = ['<div class="table-wrap"><table><thead><tr>']
    parts.extend(f"<th>{escape_inline(cell)}</th>" for cell in headers)
    parts.append("</tr></thead><tbody>")
    for row in body:
        if len(row) > len(headers):
            row = row[: len(headers) - 1] + [" / ".join(row[len(headers) - 1 :])]
        elif len(row) < len(headers):
            row = row + [""] * (len(headers) - len(row))
        parts.append("<tr>")
        parts.extend(f"<td>{escape_inline(cell)}</td>" for cell in row)
        parts.append("</tr>")
    parts.append("</tbody></table></div>")
    return "".join(parts)


def render_target_strategy(lines):
    cards = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if "：" in line:
            label, value = line.split("：", 1)
        elif ":" in line:
            label, value = line.split(":", 1)
        else:
            label, value = "策略记录", line
        cards.append(
            '<div class="target-strategy-card">'
            f'<span>{escape_inline(label.strip())}</span>'
            f'<strong>{escape_inline(value.strip())}</strong>'
            '</div>'
        )
    if not cards:
        cards.append('<div class="target-strategy-card"><span>策略记录</span><strong>未设定策略模式</strong></div>')
    return (
        '<div class="target-strategy-panel">'
        '<div class="target-strategy-head">'
        '<span>目标策略</span><strong>长期策略锚点</strong>'
        '<p>用于提醒操盘手持续对照最初的价格、时间和验证条件，避免复盘周期拉长后遗忘原始策略。</p>'
        '</div>'
        f'<div class="target-strategy-grid">{"".join(cards)}</div>'
        '</div>'
    )


def markdown_to_html(markdown: str) -> str:
    lines = markdown.splitlines()
    out = []
    paragraph = []
    quote = []
    list_tag = None
    index = 0

    def flush_paragraph():
        nonlocal paragraph
        if paragraph:
            out.append(f"<p>{escape_inline(' '.join(paragraph).strip())}</p>")
            paragraph = []

    def flush_quote():
        nonlocal quote
        if quote:
            body = "".join(f"<p>{escape_inline(line)}</p>" for line in quote)
            out.append(f'<div class="quote-block">{body}</div>')
            quote = []

    def close_list():
        nonlocal list_tag
        if list_tag:
            out.append(f"</{list_tag}>")
            list_tag = None

    while index < len(lines):
        line = lines[index].rstrip()
        if not line.strip():
            flush_paragraph()
            flush_quote()
            close_list()
            index += 1
            continue
        if line.startswith(">"):
            flush_paragraph()
            close_list()
            quote.append(line.lstrip(">").strip())
            index += 1
            continue
        flush_quote()
        strategy_heading = re.match(r"^(#{1,4})\s+目标策略$", line)
        if strategy_heading:
            flush_paragraph()
            close_list()
            level = min(len(strategy_heading.group(1)), 3)
            out.append(f"<h{level}>目标策略</h{level}>")
            strategy_lines = []
            index += 1
            while index < len(lines) and not re.match(r"^#{1,4}\s+", lines[index].strip()):
                strategy_lines.append(lines[index])
                index += 1
            out.append(render_target_strategy(strategy_lines))
            continue
        if line.startswith("|") and "|" in line[1:]:
            flush_paragraph()
            close_list()
            table_lines = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                table_lines.append(lines[index])
                index += 1
            out.append(render_table(table_lines))
            continue
        heading = re.match(r"^(#{1,4})\s+(.+)$", line)
        if heading:
            flush_paragraph()
            close_list()
            level = min(len(heading.group(1)), 3)
            out.append(f"<h{level}>{escape_inline(heading.group(2).strip())}</h{level}>")
            index += 1
            continue
        bullet = re.match(r"^[-*]\s+(.+)$", line)
        if bullet:
            flush_paragraph()
            if list_tag != "ul":
                close_list()
                out.append("<ul>")
                list_tag = "ul"
            out.append(f"<li>{escape_inline(bullet.group(1).strip())}</li>")
            index += 1
            continue
        ordered = re.match(r"^\d+\.\s+(.+)$", line)
        if ordered:
            flush_paragraph()
            if list_tag != "ol":
                close_list()
                out.append("<ol>")
                list_tag = "ol"
            out.append(f"<li>{escape_inline(ordered.group(1).strip())}</li>")
            index += 1
            continue
        paragraph.append(line.strip())
        index += 1

    flush_paragraph()
    flush_quote()
    close_list()
    return "\n".join(out)


def moduleize_review_html(article_html: str) -> str:
    """Group review headings into high-signal visual modules."""
    parts = re.split(r"(<h2>.*?</h2>)", article_html, flags=re.S)
    hidden_titles = {"今日复盘沉淀"}
    groups = [
        {
            "title": "市场主线与涨停结构",
            "slug": "market-mainline",
            "members": {"市场趋势", "上证指数走势", "主线板块", "涨停板复盘"},
            "items": [],
        },
        {
            "title": "消息回看与盘中记录",
            "slug": "news-intraday",
            "members": {"龙虎榜复盘", "关注消息", "盘中个股记录与决策回看"},
            "items": [],
        },
        {
            "title": "股票池跟踪与持仓策略",
            "slug": "stock-pool",
            "members": {"当前持有", "重点关注", "持续关注"},
            "items": [],
        },
    ]
    fallback_items = []

    for index in range(1, len(parts), 2):
        heading = parts[index].strip()
        body = parts[index + 1].strip() if index + 1 < len(parts) else ""
        title = re.sub(r"<.*?>", "", heading).strip()
        if title in hidden_titles:
            continue
        item = f'<div class="module-subsection">{heading}<div class="module-body">{body}</div></div>'
        matched = False
        for group in groups:
            if title in group["members"]:
                group["items"].append(item)
                matched = True
                break
        if not matched:
            fallback_items.append((title, item, index))

    modules = []
    for group in groups:
        if not group["items"]:
            continue
        modules.append(
            f'<section class="review-module review-module-group" id="module-{group["slug"]}">'
            f'<h2>{group["title"]}</h2>'
            f'{"".join(group["items"])}</section>'
        )

    for title, item, index in fallback_items:
        slug = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "-", title).strip("-") or f"module-{index}"
        modules.append(f'<section class="review-module" id="module-{slug}">{item}</section>')
    return "\n".join(modules)


def moduleize_premarket_html(article_html: str) -> str:
    """Group premarket strategy headings into visual modules."""
    parts = re.split(r"(<h2>.*?</h2>)", article_html, flags=re.S)
    groups = [
        {
            "title": "盘前结论与消息变量",
            "slug": "premarket-news",
            "members": {"一句话结论", "公募清盘压力与风格漂移监管", "早盘应对补充", "隔夜重要消息", "个股消息面", "美股与外围市场"},
            "items": [],
        },
        {
            "title": "主线映射与预测命题",
            "slug": "premarket-prediction",
            "members": {"对A股的映射", "今日主线推演", "盘前预测命题"},
            "items": [],
        },
        {
            "title": "股票池动作与纪律",
            "slug": "premarket-actions",
            "members": {"股票池动作", "交易模式提醒", "今日观察清单", "数据来源"},
            "items": [],
        },
    ]
    fallback_items = []
    for index in range(1, len(parts), 2):
        heading = parts[index].strip()
        body = parts[index + 1].strip() if index + 1 < len(parts) else ""
        title = re.sub(r"<.*?>", "", heading).strip()
        item = f'<div class="module-subsection">{heading}<div class="module-body">{body}</div></div>'
        matched = False
        for group in groups:
            if title in group["members"]:
                group["items"].append(item)
                matched = True
                break
        if not matched:
            fallback_items.append((title, item, index))
    modules = []
    for group in groups:
        if not group["items"]:
            continue
        modules.append(
            f'<section class="review-module premarket-module review-module-group" id="module-{group["slug"]}">'
            f'<h2>{group["title"]}</h2>'
            f'{"".join(group["items"])}</section>'
        )
    for title, item, index in fallback_items:
        slug = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "-", title).strip("-") or f"module-{index}"
        modules.append(f'<section class="review-module premarket-module" id="module-{slug}">{item}</section>')
    return "\n".join(modules)


def review_title(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def display_date(date_value: str) -> str:
    match = re.match(r"\d{4}-(\d{2})-(\d{2})$", str(date_value))
    if match:
        return "".join(match.groups())
    return str(date_value)


def display_title(title: str, date_value: str, label: str) -> str:
    shown = display_date(date_value)
    title = re.sub(r"\b\d{4}-(\d{2})-(\d{2})\b", lambda match: f"{match.group(1)}{match.group(2)}", title)
    title = re.sub(r"\b(\d{1,2})-(\d{1,2})\b", lambda match: f"{int(match.group(1)):02d}{int(match.group(2)):02d}", title)
    if re.search(r"\d{4}|^\d{4}\b", title):
        return title
    if label not in title:
        return f"{shown} {label}"
    if not title.startswith(shown):
        return f"{shown} {title}"
    return title


def strip_markdown_marker(value: str) -> str:
    value = value.strip()
    value = re.sub(r"^[-*]\s+", "", value)
    value = re.sub(r"^\d+\.\s+", "", value)
    return value.strip()


def compact_text(value: str) -> str:
    value = strip_markdown_marker(value)
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"^一句话结论[:：]\s*", "", value)
    value = re.sub(r"[。；;，,]\s*([。；;])", r"\1", value)
    return value.strip()


def trim_end_punctuation(value: str) -> str:
    return compact_text(value).rstrip("。；;，, ")


def labeled_sentence(label: str, value: str) -> str:
    value = trim_end_punctuation(value)
    return f"{label}：{value}。" if value else ""


def remove_bullet_label(value: str) -> str:
    value = compact_text(value)
    return re.sub(r"^[^：:]{1,12}[：:]\s*", "", value).strip()


def short_clause(value: str, limit: int = 46) -> str:
    value = remove_bullet_label(value)
    value = re.split(r"[，,；;。]", value, maxsplit=1)[0].strip()
    return sentence_clip(value, limit).rstrip("。")


def meaningful_clause(value: str, limit: int = 70) -> str:
    value = remove_bullet_label(value)
    clauses = [item.strip() for item in re.split(r"[。；;]", value) if item.strip()]
    for clause in clauses:
        if any(keyword in clause for keyword in ["今日", "如果", "则", "验证", "观察", "不追涨", "承接", "修复"]):
            return sentence_clip(clause, limit).rstrip("。")
    return sentence_clip(clauses[0], limit).rstrip("。") if clauses else ""


def sector_names_from_text(value: str, limit: int = 4) -> list[str]:
    keywords = [
        "AI硬件",
        "PCB",
        "CPO",
        "光通信",
        "半导体",
        "机器人",
        "人形机器人",
        "消费电子",
        "鸿蒙",
        "电力",
        "电气设备",
        "汽车零部件",
        "无人驾驶",
        "商业航天",
        "低空经济",
        "太空算力",
        "算力",
        "新材料",
        "储能",
        "军工",
    ]
    found = []
    for keyword in keywords:
        if keyword in value and keyword not in found:
            found.append(keyword)
        if len(found) >= limit:
            break
    return found


def sentence_clip(value: str, limit: int = 180) -> str:
    value = compact_text(value)
    if len(value) <= limit:
        return value
    parts = re.split(r"(?<=[。！？；;])", value)
    clipped = ""
    for part in parts:
        if not part:
            continue
        if clipped and len(clipped + part) > limit:
            break
        clipped += part
        if len(clipped) >= limit * 0.65:
            break
    if clipped:
        return clipped.rstrip("，,；;") + ("..." if len(value) > len(clipped) else "")
    return value[:limit].rstrip("，,；;") + "..."


def is_empty_summary(value: str) -> bool:
    normalized = compact_text(value)
    empty_values = {
        "正确的时间；正确的位置；做正确的事情",
        "正确的时间; 正确的位置; 做正确的事情",
    }
    return not normalized or normalized in empty_values


def section_lines(markdown: str, heading: str) -> list[str]:
    lines = markdown.splitlines()
    found = False
    result = []
    for line in lines:
        if re.match(rf"^##\s+{re.escape(heading)}\s*$", line.strip()):
            found = True
            continue
        if found and line.startswith("## "):
            break
        if found:
            result.append(line)
    return result


def section_lines_by_keyword(markdown: str, keyword: str) -> list[str]:
    lines = markdown.splitlines()
    found = False
    result = []
    for line in lines:
        heading = re.match(r"^#{2,4}\s+(.+)$", line.strip())
        if heading and keyword in heading.group(1):
            found = True
            continue
        if found and heading:
            break
        if found:
            result.append(line)
    return result


def paragraph_from_section(markdown: str, heading: str) -> str:
    parts = []
    for line in section_lines(markdown, heading):
        value = line.strip()
        if not value or value.startswith("#") or value.startswith("|") or value.startswith(">"):
            if parts:
                break
            continue
        if re.match(r"^[-*]\s+", value) or re.match(r"^\d+\.\s+", value):
            if parts:
                break
            continue
        parts.append(value)
    return compact_text(" ".join(parts))


def paragraph_from_lines(lines: list[str]) -> str:
    parts = []
    for line in lines:
        value = line.strip()
        if not value or value.startswith("#") or value.startswith("|") or value.startswith(">"):
            if parts:
                break
            continue
        if re.match(r"^[-*]\s+", value) or re.match(r"^\d+\.\s+", value):
            if parts:
                break
            continue
        parts.append(value)
    return compact_text(" ".join(parts))


def bullet_values(markdown: str, heading: str) -> list[str]:
    values = []
    for line in section_lines(markdown, heading):
        value = line.strip()
        if re.match(r"^[-*]\s+", value) or re.match(r"^\d+\.\s+", value):
            values.append(compact_text(value))
    return values


def bullet_by_prefix(bullets: list[str], prefix: str) -> str:
    for bullet in bullets:
        if bullet.startswith(prefix):
            return compact_text(bullet.split("：", 1)[1] if "：" in bullet else bullet)
    return ""


def first_bullet_by_prefixes(bullets: list[str], prefixes: list[str]) -> str:
    for prefix in prefixes:
        value = bullet_by_prefix(bullets, prefix)
        if value:
            return value
    return ""


def review_summary(markdown: str) -> str:
    lines = markdown.splitlines()
    start = 0
    for i, line in enumerate(lines):
        if line.startswith("## "):
            start = i + 1
            break
    parts = []
    for line in lines[start:]:
        value = line.strip()
        if not value or value.startswith("#") or value.startswith("|") or value.startswith(">"):
            if parts:
                break
            continue
        if re.match(r"^[-*]\s+", value) or re.match(r"^\d+\.\s+", value):
            if parts:
                break
            continue
        parts.append(value)
        if len("".join(parts)) > 190:
            break
    summary = " ".join(parts).strip()
    return sentence_clip(summary, 220)


def market_review_summary(markdown: str) -> str:
    bullets = bullet_values(markdown, "市场趋势")
    indexes = [bullet for bullet in bullets if re.match(r"^(上证指数|深证成指|创业板指)[:：]", bullet)]
    risk = bullet_by_prefix(bullets, "风险点")
    mainlines = [bullet for bullet in bullets if re.match(r"^主线\s*\d+[:：]", bullet)]
    index_part = "，".join(trim_end_punctuation(item) for item in indexes[:3])
    mainline_part = "；".join(short_clause(item) for item in mainlines[:2] if short_clause(item))
    pieces = []
    pieces.append(labeled_sentence("行情", index_part))
    pieces.append(labeled_sentence("主线", mainline_part))
    pieces.append(labeled_sentence("风险", risk))
    summary = "".join(pieces)
    if summary:
        return sentence_clip(summary, 180)

    trend_text = paragraph_from_section(markdown, "市场趋势")
    conclusion_match = re.search(r"结论[:：]\s*(.+?)(?:\n\n|$)", "\n".join(section_lines(markdown, "市场趋势")), flags=re.S)
    conclusion = compact_text(conclusion_match.group(1)) if conclusion_match else ""
    trend_text = re.sub(r"东方财富[^。]*。?", "", trend_text)
    trend_text = re.sub(r"市场宽度[^。]*。?", "", trend_text)
    if trend_text or conclusion:
        return sentence_clip(labeled_sentence("行情", trend_text) + labeled_sentence("总结", conclusion), 180)
    return review_summary(markdown)


def premarket_summary(markdown: str) -> str:
    conclusion = paragraph_from_section(markdown, "一句话结论")
    if conclusion and not is_empty_summary(conclusion):
        sector_names = sector_names_from_text(conclusion)
        if len(conclusion) <= 100 and sector_names:
            return sentence_clip(labeled_sentence("行情", meaningful_clause(conclusion, 70)) + labeled_sentence("板块", "、".join(sector_names)), 150)
        if len(conclusion) <= 100:
            return conclusion
        scenario_bullets = bullet_values(markdown, "今日主线推演")
        market = next(
            (
                bullet
                for bullet in scenario_bullets
                if any(keyword in bullet for keyword in ["指数", "涨停", "跌停", "控盘", "破位", "修复"])
            ),
            "",
        )
        sector_candidates = [
            bullet
            for bullet in scenario_bullets
            if any(keyword in bullet for keyword in ["AI", "PCB", "光通信", "CPO", "机器人", "半导体", "消费电子", "鸿蒙"])
        ]
        sector_names = sector_names_from_text(" ".join([conclusion, *sector_candidates]))
        sector = "、".join(sector_names) if sector_names else "；".join(short_clause(item) for item in sector_candidates[:2])
        if market or sector:
            return sentence_clip(labeled_sentence("行情", meaningful_clause(market or conclusion, 70)) + labeled_sentence("板块", sector), 160)
        return sentence_clip(labeled_sentence("行情", meaningful_clause(conclusion, 80)), 140)

    bullets = bullet_values(markdown, "复盘引用要点")
    market = first_bullet_by_prefixes(bullets, ["市场环境", "指数", "盘面节奏"])
    mainline = first_bullet_by_prefixes(bullets, ["主线方向", "主线", "板块调仓", "轮动"])
    if market or mainline:
        return sentence_clip(labeled_sentence("行情", market) + labeled_sentence("板块", mainline), 160)

    index_text = paragraph_from_lines(section_lines_by_keyword(markdown, "指数调整"))
    strategy_text = paragraph_from_lines(section_lines_by_keyword(markdown, "策略"))
    weekend_text = paragraph_from_lines(section_lines_by_keyword(markdown, "周末消息"))
    sector_text = strategy_text or weekend_text
    if index_text or sector_text:
        return sentence_clip(labeled_sentence("行情", index_text) + labeled_sentence("板块", sector_text), 160)
    return review_summary(markdown)


def parse_market_count(markdown: str, label: str) -> int | None:
    match = re.search(rf"{re.escape(label)}[：:]\s*(\d+)", markdown)
    return int(match.group(1)) if match else None


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def emotion_color(score) -> str:
    try:
        ratio = clamp(float(score), 0, 100) / 100
    except (TypeError, ValueError):
        return ""
    cold = (255, 242, 0)
    hot = (255, 0, 0)
    red = round(cold[0] + (hot[0] - cold[0]) * ratio)
    green = round(cold[1] + (hot[1] - cold[1]) * ratio)
    blue = round(cold[2] + (hot[2] - cold[2]) * ratio)
    return f"#{red:02x}{green:02x}{blue:02x}"


def emotion_style_attr(emotion: dict) -> str:
    color = emotion_color((emotion or {}).get("score"))
    return f' style="--emotion-color: {color};"' if color else ""


def load_emotion_snapshot(date_value: str) -> dict:
    path = EMOTION_CACHE / f"{date_value}.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        return {}
    emotion = payload.get("emotion") if isinstance(payload, dict) else None
    return emotion if isinstance(emotion, dict) and emotion.get("score") is not None else {}


SEVEN_SEGMENTS = {
    "0": {"a", "b", "c", "d", "e", "f"},
    "1": {"b", "c"},
    "2": {"a", "b", "g", "e", "d"},
    "3": {"a", "b", "c", "d", "g"},
    "4": {"f", "g", "b", "c"},
    "5": {"a", "f", "g", "c", "d"},
    "6": {"a", "f", "e", "d", "c", "g"},
    "7": {"a", "b", "c"},
    "8": {"a", "b", "c", "d", "e", "f", "g"},
    "9": {"a", "b", "c", "d", "f", "g"},
    "-": {"g"},
}


def render_seven_segment_number(value) -> str:
    try:
        text = f"{int(round(float(value))):02d}"
    except (TypeError, ValueError):
        text = "--"
    digits = []
    for char in text:
        active = SEVEN_SEGMENTS.get(char, SEVEN_SEGMENTS["-"])
        segments = "".join(
            f'<i class="seven-seg seven-seg-{segment}{" is-on" if segment in active else ""}"></i>'
            for segment in ["a", "b", "c", "d", "e", "f", "g"]
        )
        digits.append(f'<span class="seven-digit" aria-hidden="true">{segments}</span>')
    return f'<span class="seven-number" aria-label="{html.escape(text)}">{"".join(digits)}</span>'


def pool_market_value(row: dict) -> float:
    return float(row.get("zsz") or row.get("lt") or 0)


def pool_amount_yi(rows: list[dict]) -> float:
    return sum(float(row.get("cje") or row.get("amount") or row.get("a") or 0) for row in rows) / 100000000


def load_pool_rows(date_value: str, name: str) -> list[dict]:
    path = DAILY_DATA / date_value / "raw" / f"pool_{name}.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def load_index_history(date_value: str, code: str = "000001.SH", require_exact: bool = True) -> list[dict]:
    exact_path = DAILY_DATA / date_value / "raw" / f"index_{code}_history.json"
    candidates = []
    if exact_path.exists():
        candidates.append(exact_path)
    for path in sorted(DAILY_DATA.glob(f"*/raw/index_{code}_history.json")):
        snapshot_date = path.parent.parent.name
        if snapshot_date >= date_value and path not in candidates:
            candidates.append(path)

    for path in candidates:
        try:
            rows = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            continue
        rows = [row for row in rows if str(row.get("t", ""))[:10] <= date_value]
        if not rows:
            continue
        has_exact_row = any(str(row.get("t", ""))[:10] == date_value for row in rows)
        if not require_exact or has_exact_row:
            return rows
    return []


def arbr_heat(value: float, cold: float, neutral: float, hot: float) -> float:
    if value <= neutral:
        return clamp((value - cold) / (neutral - cold) * 50, 0, 50)
    return 50 + clamp((value - neutral) / (hot - neutral) * 50, 0, 50)


def market_emotion(markdown: str, date_value: str, period: int = 26, require_exact: bool = True) -> dict:
    cached = load_emotion_snapshot(date_value)
    if cached:
        return cached
    rows = load_index_history(date_value, require_exact=require_exact)
    if len(rows) < period:
        return {}
    window = rows[-period:]
    ar_num = sum(float(row.get("h") or 0) - float(row.get("o") or 0) for row in window)
    ar_den = sum(float(row.get("o") or 0) - float(row.get("l") or 0) for row in window)
    br_num = sum(float(row.get("h") or 0) - float(row.get("pc") or 0) for row in window)
    br_den = sum(float(row.get("pc") or 0) - float(row.get("l") or 0) for row in window)
    if ar_den == 0 or br_den == 0:
        return {}
    ar = ar_num / ar_den * 100
    br = br_num / br_den * 100
    score = round(arbr_heat(ar, 60, 100, 180) * 0.45 + arbr_heat(br, 40, 100, 400) * 0.55)
    score = max(0, min(100, score))
    if score >= 75:
        level = "热"
        tone = "hot"
    elif score >= 60:
        level = "强"
        tone = "strong"
    elif score >= 45:
        level = "修复"
        tone = "repair"
    elif score >= 30:
        level = "分歧"
        tone = "split"
    else:
        level = "冰点"
        tone = "cold"
    return {
        "score": score,
        "level": level,
        "tone": tone,
        "ar": round(ar, 2),
        "br": round(br, 2),
        "period": period,
        "indexCode": "000001.SH",
        "indexName": "上证综指",
        "method": "ARBR",
        "summary": f"AR {ar:.2f} / BR {br:.2f} / N={period}",
    }


def load_reviews():
    reviews = []
    for path in sorted(DAILY_REVIEWS.glob("2026-*_a_share_review.md")):
        match = re.match(r"(\d{4}-\d{2}-\d{2})_", path.name)
        if not match:
            continue
        date_value = match.group(1)
        markdown = path.read_text(encoding="utf-8")
        reviews.append(
            {
                "date": date_value,
                "displayDate": display_date(date_value),
                "title": display_title(review_title(markdown, date_value), date_value, "复盘"),
                "summary": market_review_summary(markdown),
                "emotion": market_emotion(markdown, date_value),
                "source": f"daily_reviews/{path.name}",
                "articleHtml": markdown_to_html(markdown),
                "moduleHtml": moduleize_review_html(markdown_to_html(markdown)),
            }
        )
    return reviews


def load_premarket_plans():
    plans = []
    for path in sorted(PREMARKET_PLANS.glob("2026-*_premarket_plan.md")):
        match = re.match(r"(\d{4}-\d{2}-\d{2})_", path.name)
        if not match:
            continue
        date_value = match.group(1)
        markdown = path.read_text(encoding="utf-8")
        article_html = markdown_to_html(markdown)
        plans.append(
            {
                "date": date_value,
                "displayDate": display_date(date_value),
                "title": display_title(review_title(markdown, f"{date_value} 盘前策略"), date_value, "盘前策略"),
                "summary": premarket_summary(markdown),
                "source": f"premarket_plans/{path.name}",
                "articleHtml": article_html,
                "moduleHtml": moduleize_premarket_html(article_html),
            }
        )
    return plans


def history_summary(markdown: str) -> str:
    for line in markdown.splitlines():
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        if re.match(r"^[-*]\s+", value) or re.match(r"^\d+\.\s+", value):
            continue
        return sentence_clip(value, 96)
    return ""


def load_history_summaries():
    items = []
    specs = [
        ("principles", "交易原则", "trading-principles.md", "纪律"),
        ("success", "成功经验", "success-experience.md", "复利"),
        ("failure", "失败教训", "failure-lessons.md", "修正"),
    ]
    for slug, title, filename, badge in specs:
        path = HISTORY_SUMMARY / filename
        if not path.exists():
            continue
        markdown = path.read_text(encoding="utf-8")
        items.append(
            {
                "slug": slug,
                "title": review_title(markdown, title),
                "badge": badge,
                "summary": history_summary(markdown),
                "source": f"history-summary/{filename}",
                "articleHtml": markdown_to_html(markdown),
            }
        )
    return items


def load_market(latest_date=None):
    if not latest_date:
        candidates = sorted(path.parent.parent.name for path in DAILY_DATA.glob("*/derived/business_summary.json"))
        latest_date = candidates[-1] if candidates else None
    if not latest_date:
        return {"tickers": []}
    summary_path = DAILY_DATA / latest_date / "derived" / "business_summary.json"
    if not summary_path.exists():
        return load_market_from_review(latest_date)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    tickers = []
    for code in ["000001.SH", "399006.SZ", "000688.SH"]:
        item = summary.get("indexes", {}).get(code)
        if not item:
            continue
        history_path = DAILY_DATA / latest_date / "raw" / f"index_{code}_history.json"
        history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else []
        previous_amount = history[-2]["a"] if len(history) >= 2 else item.get("a", 0)
        diff = (item.get("a", 0) - previous_amount) / 1e8
        tickers.append(
            {
                "name": item["name"],
                "value": round(item["c"], 2),
                "pct": round(item["pct"], 2),
                "amountYi": round(item.get("a", 0) / 1e8),
                "amountChangeYi": round(abs(diff)),
                "amountDirection": "放量" if diff >= 0 else "缩量",
            }
        )
    return {"tickers": tickers}


def load_market_from_review(latest_date: str) -> dict:
    review_path = DAILY_REVIEWS / f"{latest_date}_a_share_review.md"
    if not review_path.exists():
        return {"tickers": []}
    markdown = review_path.read_text(encoding="utf-8")
    tickers = []
    for name in ["上证指数", "创业板指", "科创50"]:
        match = re.search(rf"{name}[:：]\s*([0-9.]+)[，,]\s*([+-]?[0-9.]+)%", markdown)
        if not match:
            continue
        tickers.append(
            {
                "name": name,
                "value": round(float(match.group(1)), 2),
                "pct": round(float(match.group(2)), 2),
                "amountYi": "-",
                "amountChangeYi": "-",
                "amountDirection": "缺少成交额缓存",
            }
        )
    return {"tickers": tickers}


def month_keys_between(start: str, end: str) -> list[str]:
    year, month = [int(part) for part in start.split("-")]
    end_year, end_month = [int(part) for part in end.split("-")]
    keys = []
    while (year, month) <= (end_year, end_month):
        keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            year += 1
            month = 1
    return keys


def calendar_month_label(month_key: str) -> str:
    year, month = month_key.split("-")
    return f"{year} 年 {month} 月"


def build_calendar(reviews, premarket_plans=None):
    review_dates = {item["date"] for item in reviews}
    review_by_date = {item["date"]: item for item in reviews}
    premarket_dates = {item["date"] for item in (premarket_plans or [])}
    all_dates = sorted(review_dates | premarket_dates | {date.today().isoformat()})
    if not all_dates:
        all_dates = [date.today().isoformat()]
    month_keys = month_keys_between(all_dates[0][:7], all_dates[-1][:7])
    months = []
    for month_key in month_keys:
        year, month = [int(part) for part in month_key.split("-")]
        days = []
        for day in calendar.Calendar(firstweekday=0).itermonthdates(year, month):
            if day.weekday() >= 5:
                continue
            if day.month != month:
                days.append({"blank": True})
                continue
            date_value = day.isoformat()
            emotion = review_by_date.get(date_value, {}).get("emotion", {})
            if not emotion:
                emotion = load_emotion_snapshot(date_value)
            if not emotion and date_value < date.today().isoformat():
                emotion = market_emotion("", date_value, require_exact=False)
            days.append(
                {
                    "date": date_value,
                    "displayDate": display_date(date_value),
                    "day": day.day,
                    "hasReview": date_value in review_dates,
                    "hasPremarket": date_value in premarket_dates,
                    "emotion": emotion,
                }
            )
        while days and days[-1].get("blank"):
            days.pop()
        months.append(
            {
                "month": month_key,
                "title": calendar_month_label(month_key),
                "days": days,
            }
        )
    return months


def latest_content_month(latest, latest_premarket=None):
    dates = []
    for item in (latest, latest_premarket):
        if item and item.get("date"):
            dates.append(item["date"])
    if not dates:
        return date.today().strftime("%Y-%m")
    return max(dates)[:7]


def write_backend_data(reviews, premarket_plans):
    latest = reviews[-1] if reviews else None
    latest_premarket = premarket_plans[-1] if premarket_plans else None
    data = {
        "site": {
            "title": "小蟹量化决策模型",
            "subtitle": "按日期沉淀盘前策略、市场趋势、涨停情绪、主线板块与股票池跟踪",
            "latestDate": latest["date"] if latest else None,
            "latestPremarketDate": latest_premarket["date"] if latest_premarket else None,
            "month": latest_content_month(latest, latest_premarket),
        },
        "calendar": build_calendar(reviews, premarket_plans),
        "market": load_market(latest["date"] if latest else None),
        "reviews": reviews,
        "premarketPlans": premarket_plans,
        "historySummaries": load_history_summaries(),
    }
    BACKEND.mkdir(exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    (BACKEND / "review-data.js").write_text("window.REVIEW_BACKEND = " + payload + ";\n", encoding="utf-8")


STYLE = r""":root{--bg:#0a0c12;--panel:rgba(12,15,22,.92);--panel2:rgba(17,22,33,.84);--gold:#e4b363;--gold2:#f5d99e;--text:#eef3fc;--muted:#aebbd0;--warm:#f0e6d8;--red:#ff5f73;--green:#35d07f;--shadow:0 24px 60px -36px #000}*{box-sizing:border-box}body{margin:0;min-height:100vh;color:var(--text);background:radial-gradient(circle at 12% 6%,rgba(228,179,99,.20),transparent 30%),radial-gradient(circle at 88% 10%,rgba(36,214,214,.12),transparent 24%),linear-gradient(145deg,#111827 0%,#0a0c12 56%,#05070b 100%);font-family:Inter,"Noto Sans SC","Microsoft YaHei",sans-serif;font-weight:300;line-height:1.75}a{color:inherit;text-decoration:none}.navbar{position:sticky;top:0;z-index:20;display:flex;justify-content:space-between;gap:1rem;padding:1rem 2.5rem;background:rgba(10,12,18,.94);border-bottom:1px solid rgba(228,179,99,.24);backdrop-filter:blur(16px)}.nav-logo{font-family:Montserrat,Inter,sans-serif;font-size:1.45rem;background:linear-gradient(135deg,#fff,var(--gold));-webkit-background-clip:text;background-clip:text;color:transparent}.nav-links{display:flex;flex-wrap:wrap;gap:.65rem}.nav-pill{display:inline-flex;border:1px solid rgba(228,179,99,.38);border-radius:999px;padding:.48rem .95rem;background:rgba(10,12,18,.64);color:var(--warm)}.shell{width:min(1320px,calc(100% - 32px));margin:0 auto}.hero{text-align:center;padding:clamp(3rem,7vw,5.4rem) 1.4rem 3rem;border:1px solid rgba(228,179,99,.12);border-top:0;border-radius:0 0 28px 28px;background:radial-gradient(ellipse at 50% 28%,rgba(228,179,99,.17),transparent 70%),linear-gradient(145deg,rgba(18,24,36,.78),rgba(8,10,15,.92));box-shadow:var(--shadow)}.kicker{margin:0 auto 1rem;width:fit-content;color:var(--gold2);border:1px solid rgba(228,179,99,.32);border-radius:999px;padding:.45rem 1rem;background:rgba(228,179,99,.10)}.hero h1{margin:0;font-size:clamp(2.45rem,6.4vw,5rem);line-height:1.06;font-weight:400;background:linear-gradient(135deg,#fff 0%,#f5e6d3 62%,var(--gold));-webkit-background-clip:text;background-clip:text;color:transparent}.subtitle{color:var(--muted);font-size:1.05rem;max-width:860px;margin:1rem auto 0}.badge-row{display:flex;flex-wrap:wrap;gap:.8rem;justify-content:center;margin:1.6rem 0 0}.badge{display:inline-flex;border:1px solid rgba(228,179,99,.35);border-radius:999px;padding:.58rem 1rem;color:var(--warm);background:rgba(10,12,18,.72)}.badge.primary{color:var(--gold2);border-color:rgba(228,179,99,.75);background:rgba(228,179,99,.14)}.panel{margin:1.35rem 0;padding:clamp(1.15rem,2.8vw,2.2rem);border-radius:24px;border:1px solid rgba(228,179,99,.15);background:var(--panel);box-shadow:var(--shadow)}.latest-card{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(280px,.75fr);gap:1rem;align-items:stretch}.card{border:1px solid rgba(228,179,99,.14);border-radius:20px;background:rgba(17,22,33,.70);padding:1.25rem}.card h2{margin:.4rem 0 .6rem;color:var(--gold2);font-size:clamp(1.7rem,3vw,2.55rem)}.market-rotator{position:relative;min-height:100%;overflow:hidden;border:1px solid rgba(228,179,99,.22);border-radius:22px;background:radial-gradient(circle at 70% 20%,rgba(228,179,99,.18),transparent 42%),rgba(10,12,18,.72);padding:1.45rem 1.55rem 1.25rem}.market-rotator strong{display:block;color:var(--gold2);font-size:1.08rem;margin-bottom:.35rem}.ticker-window{position:relative;min-height:250px}.ticker-card{position:absolute;inset:0;display:grid;align-content:center;justify-items:start;gap:.7rem;opacity:0;transform:translateY(14px) scale(.98);animation:tickerCycle 12s infinite}.ticker-card:nth-child(2){animation-delay:4s}.ticker-card:nth-child(3){animation-delay:8s}.ticker-name{color:var(--muted);font-size:1.45rem}.ticker-value{font-family:Montserrat,Inter,sans-serif;font-size:clamp(3.4rem,6vw,5.1rem);line-height:.95;color:#fff;letter-spacing:-.05em}.ticker-change{width:fit-content;color:#fff;border-radius:999px;padding:.35rem 1rem;font-size:1.35rem;font-weight:600}.ticker-change.up{background:linear-gradient(135deg,var(--red),#ff9b9b)}.ticker-change.down{background:linear-gradient(135deg,#2cbf78,#72e6a3)}.ticker-change.neutral{background:linear-gradient(135deg,#9ba7bd,#c9d2e3)}.ticker-amount{color:var(--muted);font-size:1.05rem}.ticker-controls{position:absolute;left:50%;bottom:1.2rem;display:flex;gap:.65rem;transform:translateX(-50%);z-index:5}.ticker-control{width:1.05rem;height:1.05rem;border:2px solid rgba(255,255,255,.86);border-radius:.32rem;background:rgba(255,255,255,.50);cursor:pointer;transition:background .2s ease,transform .2s ease,box-shadow .2s ease,border-color .2s ease;animation:buttonCycle 12s infinite}.ticker-control:nth-child(2){animation-delay:4s}.ticker-control:nth-child(3){animation-delay:8s}.ticker-control:hover,.ticker-control:focus{background:#fff;border-color:#fff;box-shadow:0 0 14px rgba(255,255,255,.32);transform:translateY(-1px);outline:none}.market-rotator.manual .ticker-card{animation:none;opacity:0;transform:translateY(14px) scale(.98)}.market-rotator.manual .ticker-card.is-active{opacity:1;transform:translateY(0) scale(1)}.market-rotator.manual .ticker-control{animation:none;background:rgba(255,255,255,.50);box-shadow:none}.market-rotator.manual .ticker-control.is-active{background:#fff;border-color:#fff;box-shadow:0 0 14px rgba(255,255,255,.32)}.calendar{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:.75rem}.weekday,.day,.blank-day{min-height:92px;border-radius:18px;padding:.85rem}.weekday{min-height:auto;text-align:center;color:var(--gold)}.blank-day{border:1px dashed rgba(228,179,99,.06)}.day{display:block;border:1px solid rgba(228,179,99,.12);background:var(--panel2)}.day.has-review{border-color:rgba(228,179,99,.60)}.day.account-up{border-color:rgba(255,95,115,.84);box-shadow:0 0 0 1px rgba(255,95,115,.20) inset}.day.account-down{border-color:rgba(53,208,127,.84);box-shadow:0 0 0 1px rgba(53,208,127,.18) inset}.date-num{color:#fff;font-size:1.35rem;font-weight:500}.day-title{color:var(--muted);font-size:.78rem;line-height:1.45;margin-top:.45rem}.review-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:.9rem;margin-top:1rem}.review-link{border:1px solid rgba(228,179,99,.14);border-radius:18px;padding:1rem;background:rgba(10,12,18,.60)}.stat-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:.8rem}.stat{border-radius:18px;background:rgba(10,12,18,.72);padding:.95rem;border:1px solid rgba(228,179,99,.12)}.stat span{display:block;color:var(--muted);font-size:.78rem}.stat b{display:block;color:var(--gold2);font-weight:500}.month-return{font-weight:500}.month-return.up{color:var(--red)}.month-return.down{color:var(--green)}.quote-block{border:1px solid rgba(228,179,99,.20);border-radius:18px;padding:1rem 1.15rem;background:rgba(228,179,99,.08);margin:1rem 0;color:var(--warm)}.quote-block p{margin:.25rem 0;color:var(--warm)}.article h2{margin:2.4rem 0 1rem;padding:1rem 0 .75rem;color:var(--gold2);border-top:1px solid rgba(228,179,99,.17);border-bottom:1px solid rgba(228,179,99,.10)}.article h3{color:var(--warm)}.article p,.article li{color:#dbe5f3}.article a{color:var(--gold2);border-bottom:1px solid rgba(228,179,99,.35)}.article code{color:var(--gold2);background:rgba(228,179,99,.12);padding:.12rem .38rem;border-radius:8px}.article ol,.article ul{padding-left:1.35rem}.article li{margin:.38rem 0}.table-wrap{overflow-x:auto;border-radius:18px;border:1px solid rgba(228,179,99,.17);margin:1.1rem 0}table{width:100%;border-collapse:collapse;min-width:760px;background:rgba(6,8,12,.48)}th,td{padding:.78rem .9rem;border-bottom:1px solid rgba(228,179,99,.10);text-align:left;vertical-align:top}th{color:var(--gold2);background:rgba(20,25,35,.92);font-weight:500}.footer{display:flex;justify-content:space-between;gap:1rem;color:var(--muted);font-size:.92rem;padding:2.2rem 0 4rem}.footer span{color:var(--gold2)}.loading{color:var(--muted);text-align:center;padding:4rem 0}@keyframes tickerCycle{0%,27%{opacity:1;transform:translateY(0) scale(1)}33%,100%{opacity:0;transform:translateY(-14px) scale(.98)}}@keyframes buttonCycle{0%,27%{background:#fff;box-shadow:0 0 14px rgba(255,255,255,.32)}33%,100%{background:rgba(255,255,255,.50);box-shadow:none}}@media(max-width:760px){.navbar{padding:.85rem 1.05rem;flex-direction:column}.latest-card{grid-template-columns:1fr}.stat-grid{grid-template-columns:1fr}.calendar{gap:.38rem}.weekday,.day,.blank-day{border-radius:12px;padding:.5rem;min-height:68px}.day-title{display:none}.footer{flex-direction:column}}"""


STYLE += r""".review-mosaic-panel{border-radius:0;background:linear-gradient(135deg,rgba(17,22,33,.96),rgba(7,9,14,.96));border-color:rgba(228,179,99,.32)}.archive-tabs{display:grid;grid-template-columns:1fr 1fr;gap:.25rem;align-self:stretch;margin-bottom:.8rem}.archive-tab{min-height:150px;text-align:left;border:2px solid rgba(228,179,99,.22);border-radius:6px;background:linear-gradient(145deg,rgba(13,17,26,.90),rgba(7,9,14,.92));color:var(--text);font:inherit;padding:1.45rem 1.7rem;cursor:pointer;transition:border-color .18s ease,box-shadow .18s ease,background .18s ease,transform .18s ease}.archive-tab span{display:inline-flex;width:fit-content;border:1px solid rgba(228,179,99,.26);border-radius:999px;padding:.2rem .62rem;color:var(--gold2);font-size:.78rem}.archive-tab h2{margin:.8rem 0 .5rem;color:#fff;font-size:clamp(1.35rem,2.2vw,1.8rem);line-height:1.15}.archive-tab p{margin:0;color:#c8d8f4;font-size:.92rem;line-height:1.65}.archive-tab:hover{transform:translateY(-2px);background:linear-gradient(145deg,rgba(18,24,36,.95),rgba(8,10,15,.96))}.archive-tab.is-active{border-color:rgba(228,179,99,.72);box-shadow:0 0 0 1px rgba(228,179,99,.35) inset,0 18px 44px -34px rgba(228,179,99,.80);color:#fff}.archive-tab[data-target="premarket"].is-active{border-color:rgba(228,179,99,.72);box-shadow:0 0 0 1px rgba(228,179,99,.35) inset,0 18px 44px -34px rgba(228,179,99,.80)}.archive-tab[data-target="premarket"] span{border-color:rgba(228,179,99,.26);color:var(--gold2);background:rgba(228,179,99,.08)}.archive-pane{display:none}.archive-pane.is-active{display:block}.review-grid-3x3{grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem}.review-grid-3x3 .review-link{aspect-ratio:1/1;border-radius:0;display:flex;flex-direction:column;justify-content:space-between;overflow:hidden;background:linear-gradient(145deg,rgba(18,25,38,.86),rgba(8,10,15,.92));transition:transform .18s ease,border-color .18s ease,background .18s ease}.review-grid-3x3 .review-link:hover{transform:translateY(-3px);border-color:rgba(228,179,99,.62);background:linear-gradient(145deg,rgba(31,39,55,.94),rgba(12,14,20,.96))}.review-grid-3x3 .review-link strong{font-size:1.08rem;color:var(--gold2);line-height:1.45}.review-grid-3x3 .review-link p{display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden;margin:.65rem 0;color:var(--muted);font-size:.9rem;line-height:1.55}.review-grid-3x3 .premarket-link{border-color:rgba(228,179,99,.14);background:linear-gradient(145deg,rgba(18,25,38,.86),rgba(8,10,15,.92))}.review-grid-3x3 .premarket-link:hover{border-color:rgba(228,179,99,.62);background:linear-gradient(145deg,rgba(31,39,55,.94),rgba(12,14,20,.96))}@media(max-width:900px){.archive-tabs{grid-template-columns:1fr}.review-grid-3x3{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:760px){.archive-tab{min-height:auto}.review-grid-3x3{grid-template-columns:1fr}}"""
STYLE += r"""html{scroll-behavior:smooth;scroll-padding-top:82px}.navbar{align-items:center;justify-content:flex-start;min-height:64px;padding:.72rem 1.45rem;gap:1.25rem}.nav-logo{flex:0 0 auto}.nav-links{align-items:center;gap:.18rem;flex:1;min-width:0;overflow-x:auto;scrollbar-width:none}.nav-links::-webkit-scrollbar{display:none}.nav-pill{font-size:.78rem;line-height:1;padding:.36rem .64rem;border-color:transparent;background:transparent;color:rgba(240,230,216,.84);white-space:nowrap}.nav-pill:hover{color:var(--gold2);background:rgba(228,179,99,.10);border-color:rgba(228,179,99,.22)}.nav-pill.utility{margin-left:auto;border-color:rgba(228,179,99,.34);background:rgba(10,12,18,.58)}@media(max-width:760px){.navbar{gap:.65rem;align-items:flex-start}.nav-links{width:100%}.nav-pill.utility{margin-left:0}}"""
STYLE += r""".calendar-tabs{display:flex;flex-wrap:wrap;gap:.55rem;margin:.45rem 0 1rem}.calendar-tab{border:1px solid rgba(228,179,99,.28);border-radius:999px;background:rgba(10,12,18,.58);color:var(--warm);font:inherit;padding:.42rem .95rem;cursor:pointer;transition:border-color .18s ease,background .18s ease,color .18s ease,transform .18s ease}.calendar-tab:hover{transform:translateY(-1px);border-color:rgba(228,179,99,.62);color:var(--gold2)}.calendar-tab.is-active{border-color:rgba(245,217,158,.82);background:linear-gradient(135deg,rgba(228,179,99,.24),rgba(10,12,18,.76));color:#fff}.calendar-months{display:block}.calendar-month{display:none;border:1px solid rgba(228,179,99,.12);border-radius:20px;padding:1rem;background:rgba(10,12,18,.34)}.calendar-month.is-active{display:block}.calendar-month h3{margin:0 0 .9rem;color:var(--gold2);font-size:1.08rem;font-weight:500}.calendar-month .calendar{margin-top:.25rem}@media(max-width:760px){.calendar-month{padding:.75rem;border-radius:16px}.calendar-tabs{gap:.38rem}.calendar-tab{padding:.36rem .72rem}}"""
STYLE += r""".review-modules{display:grid;gap:2rem;margin:1.65rem 0}.review-module{position:relative;overflow:hidden;padding:clamp(1.35rem,2.8vw,2.4rem);border-radius:26px;border:1px solid rgba(228,179,99,.20);background:linear-gradient(145deg,rgba(13,17,26,.96),rgba(7,9,14,.94));box-shadow:inset 4px 0 0 rgba(245,217,158,.92),0 30px 72px -46px #000}.review-module+.review-module{margin-top:.35rem}.review-module h2{margin:0 0 1rem;padding:0 0 .85rem;color:var(--gold2);border-top:0;border-bottom:1px solid rgba(228,179,99,.16);font-size:clamp(1.45rem,2.4vw,2rem)}.review-module h3{margin:1.55rem 0 .75rem;color:var(--warm);font-size:1.12rem}.review-module h4{margin:1.25rem 0 .55rem;color:var(--gold2);font-size:1rem}.review-module-preface{border-style:dashed;background:rgba(10,12,18,.64)}.module-body>*:first-child{margin-top:0}.module-body>*:last-child{margin-bottom:0}.article.review-modules{padding:0;border:0;background:transparent;box-shadow:none}.article.review-modules h2{border-top:0}.article.review-modules .table-wrap{margin:1rem 0 0}@media(max-width:760px){.review-modules{gap:1.15rem}.review-module{border-radius:18px;padding:1.1rem;box-shadow:inset 3px 0 0 rgba(245,217,158,.92),0 30px 72px -46px #000}}"""
STYLE += r""".review-module-group{display:grid;gap:1.25rem}.module-subsection{padding:1rem 0 0;border-top:1px solid rgba(228,179,99,.11)}.module-subsection:first-of-type{padding-top:0;border-top:0}.module-subsection h2{margin:.15rem 0 .85rem;padding:0;color:var(--warm);border:0;font-size:clamp(1.12rem,1.8vw,1.36rem)}.module-subsection .module-body{padding-left:.08rem}@media(max-width:760px){.review-module-group{gap:.9rem}.module-subsection{padding-top:.85rem}}"""
STYLE += r""".target-strategy-panel{position:relative;overflow:hidden;margin:1rem 0 1.25rem;padding:1.15rem;border:1px solid rgba(245,217,158,.52);border-radius:24px;background:radial-gradient(circle at 18% 0%,rgba(245,217,158,.24),transparent 34%),linear-gradient(145deg,rgba(38,28,14,.92),rgba(10,12,18,.96));box-shadow:0 24px 58px -38px rgba(228,179,99,.95)}.target-strategy-panel::before{content:"";position:absolute;inset:0 0 auto;height:3px;background:linear-gradient(90deg,var(--gold2),rgba(255,95,115,.78),rgba(53,208,127,.72))}.target-strategy-head{display:grid;gap:.35rem;margin-bottom:1rem}.target-strategy-head span{width:fit-content;border:1px solid rgba(245,217,158,.45);border-radius:999px;padding:.26rem .7rem;color:var(--gold2);background:rgba(228,179,99,.12);font-size:.78rem}.target-strategy-head strong{font-size:clamp(1.28rem,2.2vw,1.75rem);color:#fff;font-weight:500}.target-strategy-head p{margin:0;color:var(--warm);max-width:920px}.target-strategy-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.75rem}.target-strategy-card{min-height:104px;border:1px solid rgba(245,217,158,.18);border-radius:18px;padding:.88rem .95rem;background:linear-gradient(145deg,rgba(10,12,18,.78),rgba(22,18,13,.78));display:grid;align-content:start;gap:.38rem}.target-strategy-card span{color:var(--muted);font-size:.82rem}.target-strategy-card strong{color:#fff;font-size:1.02rem;font-weight:500;line-height:1.55}.target-strategy-card:first-child{grid-column:1/-1;border-color:rgba(255,95,115,.38);background:linear-gradient(135deg,rgba(255,95,115,.16),rgba(228,179,99,.10),rgba(10,12,18,.80))}@media(max-width:760px){.target-strategy-panel{border-radius:18px;padding:.95rem}.target-strategy-grid{grid-template-columns:1fr}.target-strategy-card{min-height:auto}}"""
STYLE += r""".premarket-panel{position:relative;overflow:hidden;background:radial-gradient(circle at 88% 4%,rgba(53,208,127,.14),transparent 28%),linear-gradient(145deg,rgba(17,22,33,.95),rgba(8,10,15,.95));border-color:rgba(53,208,127,.24)}.premarket-head{display:flex;align-items:flex-start;justify-content:space-between;gap:1rem;margin-bottom:1rem}.premarket-head strong{display:inline-flex;width:fit-content;color:#b8ffd9;border:1px solid rgba(53,208,127,.38);border-radius:999px;padding:.26rem .72rem;background:rgba(53,208,127,.10);font-size:.82rem}.premarket-head h2{margin:.5rem 0 0;color:var(--gold2);font-size:clamp(1.65rem,3vw,2.4rem)}.premarket-list{grid-template-columns:repeat(auto-fill,minmax(280px,1fr))}.premarket-link{border-color:rgba(228,179,99,.14);background:linear-gradient(145deg,rgba(18,25,38,.86),rgba(8,10,15,.92))}.premarket-link:hover{border-color:rgba(228,179,99,.62);background:linear-gradient(145deg,rgba(31,39,55,.94),rgba(12,14,20,.96))}.premarket-hero{background:radial-gradient(ellipse at 50% 20%,rgba(53,208,127,.16),transparent 62%),linear-gradient(145deg,rgba(18,24,36,.78),rgba(8,10,15,.92))}.premarket-module{box-shadow:inset 4px 0 0 rgba(53,208,127,.72),0 30px 72px -46px #000}.premarket-article .module-subsection h2{color:#d8ffe9}@media(max-width:760px){.premarket-head{display:grid}.premarket-module{box-shadow:inset 3px 0 0 rgba(53,208,127,.72),0 30px 72px -46px #000}}"""
STYLE += r""".archive-tab{min-height:122px}.archive-tab p{display:none}.archive-tab.is-active,.archive-tab[data-target="premarket"].is-active{border-color:rgba(228,179,99,.72);box-shadow:0 0 0 1px rgba(228,179,99,.35) inset,0 18px 44px -34px rgba(228,179,99,.80);background:linear-gradient(145deg,rgba(17,22,33,.96),rgba(8,10,15,.96))}.archive-tab[data-target="premarket"] span{border-color:rgba(228,179,99,.26);color:var(--gold2);background:rgba(228,179,99,.08)}.review-grid-3x3 .premarket-link{border-color:rgba(228,179,99,.14);background:linear-gradient(145deg,rgba(18,25,38,.86),rgba(8,10,15,.92))}.review-grid-3x3 .premarket-link:hover{border-color:rgba(228,179,99,.62);background:linear-gradient(145deg,rgba(31,39,55,.94),rgba(12,14,20,.96))}.calendar{grid-template-columns:repeat(5,minmax(0,1fr))}.ticker-controls{left:auto;right:1.45rem;top:1.45rem;bottom:auto;transform:none;gap:.34rem}.ticker-control{width:24px;height:3px;border:0;border-radius:999px;background:rgba(228,179,99,.24);box-shadow:none;animation:tickerLineCycle 12s infinite;padding:0}.ticker-control:hover,.ticker-control:focus{background:rgba(245,217,158,.82);box-shadow:0 0 12px rgba(228,179,99,.22);transform:none}.market-rotator.manual .ticker-control{animation:none;background:rgba(228,179,99,.24);box-shadow:none}.market-rotator.manual .ticker-control.is-active{background:rgba(245,217,158,.92);box-shadow:0 0 12px rgba(228,179,99,.24)}@keyframes tickerLineCycle{0%,27%{background:rgba(245,217,158,.92)}33%,100%{background:rgba(228,179,99,.24)}}@media(max-width:760px){.calendar{grid-template-columns:repeat(5,minmax(0,1fr))}.ticker-controls{right:1rem;top:1rem}.ticker-control{width:20px}}"""
STYLE += r""".decision-tools-panel{display:grid;grid-template-columns:1fr;gap:1rem;align-items:stretch;background:radial-gradient(circle at 16% 0%,rgba(255,95,115,.16),transparent 34%),linear-gradient(145deg,rgba(17,22,33,.95),rgba(7,9,14,.95));border-color:rgba(245,217,158,.28)}.tool-card-primary{position:relative;overflow:hidden;border:1px solid rgba(245,217,158,.34);border-radius:22px;padding:1.35rem;background:linear-gradient(145deg,rgba(42,29,16,.90),rgba(10,12,18,.92));box-shadow:0 22px 58px -42px rgba(245,217,158,.9)}.tool-card-primary::before{content:"";position:absolute;inset:0 0 auto;height:3px;background:linear-gradient(90deg,var(--gold2),rgba(255,95,115,.82),rgba(53,208,127,.70))}.tool-card-primary span,.tool-note span{display:inline-flex;width:fit-content;border:1px solid rgba(245,217,158,.34);border-radius:999px;padding:.24rem .68rem;color:var(--gold2);background:rgba(228,179,99,.10);font-size:.78rem}.tool-card-primary h2{margin:.75rem 0 .5rem;color:#fff;font-size:clamp(1.55rem,2.8vw,2.25rem)}.tool-card-primary p,.tool-note p{color:var(--muted);margin:.45rem 0 1rem}.tool-note{border:1px solid rgba(228,179,99,.13);border-radius:22px;padding:1.2rem;background:rgba(10,12,18,.56)}.tool-note ul{margin:.7rem 0 0;padding-left:1.15rem;color:#dbe5f3}.tool-note li{margin:.32rem 0}@media(max-width:860px){.decision-tools-panel{grid-template-columns:1fr}}"""
STYLE += r""".tool-card-primary.main-uptrend-card{background:linear-gradient(145deg,rgba(31,123,255,.92),rgba(10,12,18,.92));color:#fff}.tool-card-primary.main-uptrend-card p{color:#fff}"""


APP = r"""const DATA = window.REVIEW_BACKEND;
const EMOTION_API_URLS = [
  "http://127.0.0.1:8770/api/emotion",
  "http://127.0.0.1:8769/api/emotion",
  "http://127.0.0.1:8768/api/emotion",
  "http://127.0.0.1:8767/api/emotion",
  "http://127.0.0.1:8766/api/emotion",
  "http://127.0.0.1:8765/api/emotion",
  "http://127.0.0.1:8771/api/emotion",
  "http://127.0.0.1:8772/api/emotion",
];
const EMOTION_REFRESH_MS = 5000;
const EMOTION_TONES = ["hot", "strong", "repair", "split", "cold", "neutral"];
const SEVEN_SEGMENTS = {
  "0": ["a", "b", "c", "d", "e", "f"],
  "1": ["b", "c"],
  "2": ["a", "b", "g", "e", "d"],
  "3": ["a", "b", "c", "d", "g"],
  "4": ["f", "g", "b", "c"],
  "5": ["a", "f", "g", "c", "d"],
  "6": ["a", "f", "e", "d", "c", "g"],
  "7": ["a", "b", "c"],
  "8": ["a", "b", "c", "d", "e", "f", "g"],
  "9": ["a", "b", "c", "d", "f", "g"],
  "-": ["g"],
};
let emotionPollingTimer = null;
let emotionPollingMode = "";
let customScrollBound = false;
let customScrollRaf = 0;

function byDate(date) {
  return DATA.reviews.find((item) => item.date === date);
}

function premarketByDate(date) {
  return (DATA.premarketPlans || []).find((item) => item.date === date);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function signed(value) {
  return `${value >= 0 ? "+" : ""}${Number(value).toFixed(2)}%`;
}

function directionClass(value) {
  if (value > 0) return "up";
  if (value < 0) return "down";
  return "neutral";
}

function detailHref(date) {
  return document.body.dataset.repoRoot === "true"
    ? `workspace/site/review_site/${date}.html`
    : `review_site/${date}.html`;
}

function premarketHref(date) {
  return document.body.dataset.repoRoot === "true"
    ? `workspace/site/premarket_site/${date}.html`
    : `premarket_site/${date}.html`;
}

function dateLabel(itemOrDate) {
  if (typeof itemOrDate === "string") {
    const match = itemOrDate.match(/^\d{4}-(\d{2})-(\d{2})$/);
    return match ? `${match[1]}${match[2]}` : itemOrDate;
  }
  return itemOrDate.displayDate || dateLabel(itemOrDate.date);
}

function emotionColor(score) {
  const value = Number(score);
  if (!Number.isFinite(value)) return "";
  const ratio = Math.min(100, Math.max(0, value)) / 100;
  const cold = [255, 242, 0];
  const hot = [255, 0, 0];
  const rgb = cold.map((channel, index) => Math.round(channel + (hot[index] - channel) * ratio));
  return `rgb(${rgb.join(", ")})`;
}

function emotionStyleAttr(emotion) {
  const color = emotionColor(emotion && emotion.score);
  return color ? ` style="--emotion-color: ${color};"` : "";
}

function emotionLevel(score) {
  const value = Number(score);
  if (!Number.isFinite(value)) return "";
  if (value >= 75) return "热";
  if (value >= 60) return "强";
  if (value >= 45) return "修复";
  if (value >= 30) return "分歧";
  return "冰点";
}

function emotionTone(score) {
  const value = Number(score);
  if (!Number.isFinite(value)) return "neutral";
  if (value >= 75) return "hot";
  if (value >= 60) return "strong";
  if (value >= 45) return "repair";
  if (value >= 30) return "split";
  return "cold";
}

function normalizeEmotion(emotion) {
  if (!emotion || emotion.score === undefined) return null;
  const score = Math.round(Number(emotion.score));
  if (!Number.isFinite(score)) return null;
  return {
    ...emotion,
    score,
    level: emotion.level || emotionLevel(score),
    tone: emotion.tone || emotionTone(score),
  };
}

function renderSevenSegmentNumber(value) {
  const text = Number.isFinite(Number(value)) ? String(Math.round(Number(value))).padStart(2, "0") : "--";
  const digits = Array.from(text).map((char) => {
    const active = new Set(SEVEN_SEGMENTS[char] || SEVEN_SEGMENTS["-"]);
    const segments = ["a", "b", "c", "d", "e", "f", "g"]
      .map((segment) => `<i class="seven-seg seven-seg-${segment}${active.has(segment) ? " is-on" : ""}"></i>`)
      .join("");
    return `<span class="seven-digit" aria-hidden="true">${segments}</span>`;
  }).join("");
  return `<span class="seven-number" aria-label="${text}">${digits}</span>`;
}

function renderEmotionLine(emotion) {
  const normalized = normalizeEmotion(emotion);
  if (!normalized) return "";
  return `<div class="day-emotion emotion-${normalized.tone || "neutral"}">情绪: <span class="emotion-level-text">${normalized.level}</span></div><div class="day-emotion-score">${renderSevenSegmentNumber(normalized.score)}</div>`;
}

function renderEmotionPanel(emotion, title = "当日情绪值") {
  const normalized = normalizeEmotion(emotion);
  if (!normalized) return "";
  return `
    <section class="emotion-panel emotion-${normalized.tone || "neutral"}"${emotionStyleAttr(normalized)}>
      <div class="emotion-score">
        <span>${title}</span>
        <strong class="emotion-score-value">${renderSevenSegmentNumber(normalized.score)}</strong>
        <b class="emotion-level-text">${normalized.level}</b>
      </div>
      <div class="emotion-metrics">
        <div><span>AR</span><strong data-emotion-metric="ar">${normalized.ar ?? "-"}</strong></div>
        <div><span>BR</span><strong data-emotion-metric="br">${normalized.br ?? "-"}</strong></div>
        <div><span>周期</span><strong data-emotion-metric="period">${normalized.period ?? "-"}</strong></div>
      </div>
    </section>`;
}

function pageLinkAttrs(href) {
  return `href="${href}" target="_blank" rel="noreferrer"`;
}

function setText(selector, value) {
  const node = document.querySelector(selector);
  if (node) node.textContent = value;
}

function renderNavbar(rootPrefix = "") {
  const home = `${rootPrefix}index.html`;
  return `
    <nav class="navbar">
      <div class="nav-links">
        <a class="nav-pill" href="${home}#home">概览</a>
        <a class="nav-pill" href="${home}#calendar">复盘日历</a>
        <a class="nav-pill" href="${home}#reviews">每日复盘</a>
        <a class="nav-pill" href="${rootPrefix}workspace/site/tools/main-uptrend-decision.html">主升决策</a>
        <a class="nav-pill" href="${rootPrefix}workspace/site/tools/tail-close-overnight.html">尾盘隔夜法</a>
      </div>
    </nav>`;
}

function renderFooter() {
  return `
    <footer class="footer shell">
      <div>Generated by <span>爱小蟹</span> · 数据仅用于复盘与策略训练，不构成投资建议</div>
      <div>ReviewStock Codex</div>
    </footer>`;
}

function renderCustomScroll() {
  return `
    <div class="custom-scroll" aria-hidden="true">
      <div class="custom-scroll-track"></div>
      <div class="custom-scroll-thumb"><span></span></div>
    </div>`;
}

function updateCustomScroll() {
  const indicator = document.querySelector(".custom-scroll");
  if (!indicator) return;
  const thumb = indicator.querySelector(".custom-scroll-thumb");
  if (!thumb) return;
  const doc = document.documentElement;
  const maxScroll = Math.max(0, doc.scrollHeight - window.innerHeight);
  const ratio = maxScroll > 0 ? Math.min(1, Math.max(0, window.scrollY / maxScroll)) : 0;
  const travel = Math.max(0, indicator.clientHeight - thumb.offsetHeight);
  thumb.style.transform = `translate(-50%, ${Math.round(travel * ratio)}px)`;
  indicator.classList.toggle("is-static", maxScroll <= 4);
}

function requestCustomScrollUpdate() {
  if (customScrollRaf) return;
  const scheduleFrame = window.requestAnimationFrame || ((callback) => window.setTimeout(callback, 16));
  customScrollRaf = scheduleFrame(() => {
    customScrollRaf = 0;
    updateCustomScroll();
  });
}

function setupCustomScroll() {
  if (!document.querySelector(".custom-scroll")) {
    document.body.insertAdjacentHTML("beforeend", renderCustomScroll());
  }
  if (!customScrollBound) {
    window.addEventListener("scroll", requestCustomScrollUpdate, { passive: true });
    window.addEventListener("resize", requestCustomScrollUpdate);
    customScrollBound = true;
  }
  requestCustomScrollUpdate();
}

function normalizeTableColumnCounts(root = document) {
  root.querySelectorAll("table").forEach((table) => {
    const headerCount = table.querySelectorAll("thead th").length;
    if (!headerCount) return;
    table.querySelectorAll("tbody tr").forEach((row) => {
      const cells = Array.from(row.children).filter((cell) => cell.tagName === "TD" || cell.tagName === "TH");
      if (cells.length <= headerCount) return;
      if (
        headerCount === 8 &&
        cells.length === 9 &&
        cells[4]?.textContent.trim() === "数据缺失" &&
        cells[5]?.textContent.trim() === "待补" &&
        cells[6]?.textContent.trim() === "无"
      ) {
        cells[6].textContent = cells[7].textContent.trim();
        cells[7].textContent = cells[8].textContent.trim();
        cells[8].remove();
        return;
      }
      const lastCell = cells[headerCount - 1];
      lastCell.textContent = cells
        .slice(headerCount - 1)
        .map((cell) => cell.textContent.trim())
        .filter(Boolean)
        .join(" / ");
      cells.slice(headerCount).forEach((cell) => cell.remove());
    });
  });
}

function renderHistoryDock() {
  const items = DATA.historySummaries || [];
  if (!items.length) return "";
  const buttons = items.map((item, index) => `
    <button class="history-note history-note-${index + 1}" type="button" data-history="${escapeHtml(item.slug)}">
      <span>${escapeHtml(item.badge || "总结")}</span>
      <strong>${escapeHtml(item.title)}</strong>
    </button>`).join("");
  return `
    <aside class="history-dock" aria-label="历史总结">${buttons}</aside>
    <div class="history-modal" aria-hidden="true">
      <div class="history-modal-backdrop" data-history-close></div>
      <section class="history-page" role="dialog" aria-modal="true" aria-labelledby="history-modal-title">
        <button class="history-close" type="button" data-history-close aria-label="关闭历史总结">×</button>
        <div class="history-page-head">
          <span class="history-kicker">经验档案</span>
          <h2 id="history-modal-title">历史总结</h2>
        </div>
        <article class="article history-article"></article>
      </section>
    </div>`;
}

function bindHistoryDock() {
  const dock = document.querySelector(".history-dock");
  const modal = document.querySelector(".history-modal");
  if (!dock || !modal) return;
  const title = modal.querySelector("#history-modal-title");
  const article = modal.querySelector(".history-article");

  function openHistory(slug) {
    const item = (DATA.historySummaries || []).find((entry) => entry.slug === slug);
    if (!item) return;
    title.textContent = item.title;
    article.innerHTML = item.articleHtml || `<p>${escapeHtml(item.summary || "")}</p>`;
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    document.body.classList.add("history-open");
  }

  function closeHistory() {
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("history-open");
  }

  dock.querySelectorAll("[data-history]").forEach((button) => {
    button.addEventListener("click", () => openHistory(button.dataset.history));
  });
  modal.querySelectorAll("[data-history-close]").forEach((node) => node.addEventListener("click", closeHistory));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && modal.classList.contains("is-open")) closeHistory();
  });
}

function renderTicker() {
  const cards = DATA.market.tickers.map((item) => `
    <div class="ticker-card">
      <div class="ticker-name">${item.name}</div>
      <div class="ticker-value">${Number(item.value).toFixed(2)}</div>
      <div class="ticker-change ${directionClass(item.pct)}">${signed(item.pct)}</div>
      <div class="ticker-amount">成交额 ${item.amountYi}亿（相较昨日${item.amountDirection}${item.amountChangeYi}亿）</div>
    </div>`).join("");
  const controls = DATA.market.tickers.map((_, index) => `<button class="ticker-control" type="button" aria-label="切换指数${index + 1}"></button>`).join("");
  return `
    <aside class="market-rotator">
      <strong>今日指数轮动</strong>
      <div class="ticker-window">${cards}</div>
      <div class="ticker-controls">${controls}</div>
    </aside>`;
}

function bindTickerControls() {
  const rotator = document.querySelector(".market-rotator");
  if (!rotator) return;

  const cards = Array.from(rotator.querySelectorAll(".ticker-card"));
  const controls = Array.from(rotator.querySelectorAll(".ticker-control"));
  const setActive = (activeIndex) => {
    rotator.classList.add("manual");
    cards.forEach((card, index) => card.classList.toggle("is-active", index === activeIndex));
    controls.forEach((control, index) => control.classList.toggle("is-active", index === activeIndex));
  };

  controls.forEach((control, index) => {
    control.addEventListener("click", () => setActive(index));
    control.addEventListener("focus", () => setActive(index));
  });
}

function bindCalendarTabs() {
  const panel = document.querySelector(".calendar-switch-panel");
  if (!panel) return;
  const tabs = Array.from(panel.querySelectorAll(".calendar-tab"));
  const panes = Array.from(panel.querySelectorAll(".calendar-month"));
  tabs.forEach((tabButton) => {
    tabButton.addEventListener("click", () => {
      const target = tabButton.dataset.month;
      tabs.forEach((item) => item.classList.toggle("is-active", item === tabButton));
      tabs.forEach((item) => item.setAttribute("aria-selected", item === tabButton ? "true" : "false"));
      panes.forEach((pane) => pane.classList.toggle("is-active", pane.dataset.month === target));
    });
  });
}

function chinaToday() {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date()).reduce((acc, part) => {
    acc[part.type] = part.value;
    return acc;
  }, {});
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function chinaTradingMinutes() {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Shanghai",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    hourCycle: "h23",
  }).formatToParts(new Date()).reduce((acc, part) => {
    acc[part.type] = part.value;
    return acc;
  }, {});
  const weekday = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(parts.weekday);
  return { weekday, minutes: Number(parts.hour) * 60 + Number(parts.minute) };
}

function isAshareTradingTime() {
  const { weekday, minutes } = chinaTradingMinutes();
  if (weekday <= 0 || weekday >= 6) return false;
  return (minutes >= 9 * 60 + 30 && minutes <= 11 * 60 + 30) || (minutes >= 13 * 60 && minutes <= 15 * 60);
}

function isAshareTradingDay() {
  const { weekday } = chinaTradingMinutes();
  return weekday > 0 && weekday < 6;
}

function msUntilNextAshareSession() {
  const { weekday, minutes } = chinaTradingMinutes();
  if (weekday <= 0 || weekday >= 6) return null;
  const morningStart = 9 * 60 + 30;
  const morningEnd = 11 * 60 + 30;
  const afternoonStart = 13 * 60;
  if (minutes < morningStart) return Math.max(1000, (morningStart - minutes) * 60 * 1000);
  if (minutes > morningEnd && minutes < afternoonStart) return Math.max(1000, (afternoonStart - minutes) * 60 * 1000);
  return null;
}

function stopEmotionPolling() {
  if (!emotionPollingTimer) return;
  if (emotionPollingMode === "interval") window.clearInterval(emotionPollingTimer);
  else window.clearTimeout(emotionPollingTimer);
  emotionPollingTimer = null;
  emotionPollingMode = "";
}

function queueNextEmotionSession() {
  const delay = msUntilNextAshareSession();
  if (delay === null) return;
  emotionPollingMode = "timeout";
  emotionPollingTimer = window.setTimeout(() => {
    emotionPollingTimer = null;
    emotionPollingMode = "";
    maybeStartEmotionPolling();
  }, delay);
}

function applyEmotionClasses(node, emotion) {
  EMOTION_TONES.forEach((tone) => node.classList.remove(`emotion-${tone}`));
  node.classList.add(`emotion-${emotion.tone || "neutral"}`);
  node.classList.add("has-emotion");
  const color = emotionColor(emotion.score);
  if (color) node.style.setProperty("--emotion-color", color);
}

function updateCalendarEmotion(date, emotion) {
  const normalized = normalizeEmotion(emotion);
  if (!normalized) return;
  document.querySelectorAll(`[data-date="${date}"]`).forEach((node) => {
    applyEmotionClasses(node, normalized);
    let label = node.querySelector(".day-emotion");
    if (!label) {
      label = document.createElement("div");
      label.className = "day-emotion";
      const dateNode = node.querySelector(".date-num");
      if (dateNode) dateNode.insertAdjacentElement("afterend", label);
      else node.prepend(label);
    }
    label.className = `day-emotion emotion-${normalized.tone || "neutral"}`;
    label.innerHTML = `情绪: <span class="emotion-level-text">${normalized.level}</span>`;
    let score = node.querySelector(".day-emotion-score");
    if (!score) {
      score = document.createElement("div");
      score.className = "day-emotion-score";
      node.append(score);
    }
    score.innerHTML = renderSevenSegmentNumber(normalized.score);
  });
}

function updateEmotionPanel(emotion) {
  const normalized = normalizeEmotion(emotion);
  if (!normalized) return;
  let panel = document.querySelector(".emotion-panel");
  if (!panel) {
    const article = document.querySelector(".article.review-modules");
    if (article) {
      article.insertAdjacentHTML("beforebegin", renderEmotionPanel(normalized));
      panel = document.querySelector(".emotion-panel");
    }
  }
  if (!panel) return;
  applyEmotionClasses(panel, normalized);
  const value = panel.querySelector(".emotion-score-value");
  if (value) value.innerHTML = renderSevenSegmentNumber(normalized.score);
  const level = panel.querySelector(".emotion-level-text");
  if (level) level.textContent = normalized.level;
  const ar = panel.querySelector('[data-emotion-metric="ar"]');
  const br = panel.querySelector('[data-emotion-metric="br"]');
  const period = panel.querySelector('[data-emotion-metric="period"]');
  if (ar) ar.textContent = normalized.ar ?? "-";
  if (br) br.textContent = normalized.br ?? "-";
  if (period) period.textContent = normalized.period ?? "-";
}

function applyLiveEmotion(date, emotion) {
  updateCalendarEmotion(date, emotion);
  if (document.body.dataset.page === "detail" && document.body.dataset.date === date) {
    updateEmotionPanel(emotion);
  }
}

async function fetchLiveEmotion(date, options = {}) {
  let lastError = null;
  let fallbackPayload = null;
  const params = new URLSearchParams({ date });
  if (options.snapshot) params.set("snapshot", "1");
  for (const baseUrl of EMOTION_API_URLS) {
    try {
      const response = await fetch(`${baseUrl}?${params.toString()}`, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      if (!payload || typeof payload !== "object" || !("active" in payload)) {
        throw new Error("unexpected payload");
      }
      if (normalizeEmotion(payload.emotion)) return payload;
      fallbackPayload = fallbackPayload || payload;
    } catch (error) {
      lastError = error;
    }
  }
  if (fallbackPayload) return fallbackPayload;
  throw lastError || new Error("emotion api unavailable");
}

function maybeStartEmotionPolling() {
  stopEmotionPolling();
  const today = chinaToday();
  const page = document.body.dataset.page || "home";
  const targetDate = page === "detail" ? document.body.dataset.date : today;
  if (page === "premarket-detail" || targetDate !== today) return;
  if (!document.querySelector(`[data-date="${today}"]`) && page !== "detail") return;
  if (!isAshareTradingDay()) return;

  const refreshOnce = async (snapshot = false) => {
    const payload = await fetchLiveEmotion(today, { snapshot });
    if (payload.emotion) applyLiveEmotion(today, payload.emotion);
    return payload;
  };

  if (!isAshareTradingTime()) {
    refreshOnce(true).catch(() => {});
    queueNextEmotionSession();
    return;
  }

  let failures = 0;
  const poll = async () => {
    if (!isAshareTradingTime()) {
      refreshOnce(true).catch(() => {});
      stopEmotionPolling();
      queueNextEmotionSession();
      return;
    }
    try {
      const payload = await refreshOnce(false);
      if (!payload.active) {
        stopEmotionPolling();
        return;
      }
      failures = payload.emotion ? 0 : failures + 1;
      if (failures >= 6) failures = 0;
    } catch (error) {
      failures += 1;
      if (failures >= 6) failures = 0;
    }
  };
  poll();
  emotionPollingMode = "interval";
  emotionPollingTimer = window.setInterval(poll, EMOTION_REFRESH_MS);
}

function renderCalendar() {
  const weekdays = ["周一", "周二", "周三", "周四", "周五"].map((day) => `<div class="weekday">${day}</div>`).join("");
  const calendarMonths = DATA.calendar || [];
  const activeMonth = calendarMonths.length ? calendarMonths[calendarMonths.length - 1].month : "";
  const tabs = calendarMonths.map((month) => {
    const active = month.month === activeMonth ? " is-active" : "";
    const selected = month.month === activeMonth ? "true" : "false";
    const label = `${Number(month.month.slice(5, 7))}月`;
    return `<button class="calendar-tab${active}" type="button" data-month="${month.month}" aria-selected="${selected}">${label}</button>`;
  }).join("");
  const months = calendarMonths.map((month) => {
    const active = month.month === activeMonth ? " is-active" : "";
    const days = month.days.map((item) => {
      if (item.blank) return `<div class="blank-day"></div>`;
      const classes = ["day"];
      if (item.hasReview) classes.push("has-review");
      if (item.hasPremarket) classes.push("has-premarket");
      if (item.emotion && item.emotion.score !== undefined) classes.push("has-emotion");
      if (item.emotion && item.emotion.tone) classes.push(`emotion-${item.emotion.tone}`);
      const content = `<div class="date-num">${item.day}</div>`;
      const dayContent = `${content}${renderEmotionLine(item.emotion)}`;
      const emotionStyle = emotionStyleAttr(item.emotion);
      if (item.hasReview) return `<a class="${classes.join(" ")}"${emotionStyle} data-date="${item.date}" ${pageLinkAttrs(detailHref(item.date))}>${dayContent}</a>`;
      if (item.hasPremarket) return `<a class="${classes.join(" ")}"${emotionStyle} data-date="${item.date}" ${pageLinkAttrs(premarketHref(item.date))}>${dayContent}</a>`;
      return `<div class="${classes.join(" ")}"${emotionStyle} data-date="${item.date}">${dayContent}</div>`;
    }).join("");
    return `
      <div class="calendar-month${active}" data-month="${month.month}">
        <h3>${month.title}</h3>
        <div class="calendar">${weekdays}${days}</div>
      </div>`;
  }).join("");
  return `
    <section id="calendar" class="panel calendar-switch-panel">
      <h2>复盘日历</h2>
      <div class="calendar-tabs" role="tablist" aria-label="月份切换">${tabs}</div>
      <div class="calendar-months">${months}</div>
    </section>`;
}

function renderReviewList() {
  return DATA.reviews.slice().reverse().slice(0, 9).map((item) => {
    return `
      <a class="review-link" ${pageLinkAttrs(detailHref(item.date))}>
        <strong>${item.title}</strong>
        <p>${item.summary}</p>
        <span class="badge">${dateLabel(item)}</span>
      </a>`;
  }).join("");
}

function renderPremarketList() {
  const plans = DATA.premarketPlans || [];
  if (!plans.length) return `<p class="subtitle">暂无盘前策略文件。</p>`;
  return plans.slice().reverse().slice(0, 9).map((item) => `
      <a class="review-link premarket-link" ${pageLinkAttrs(premarketHref(item.date))}>
        <strong>${item.title}</strong>
        <p>${item.summary}</p>
        <span class="badge">盘前 · ${dateLabel(item)}</span>
      </a>`).join("");
}

function renderArchivePanel() {
  return `
      <section id="reviews" class="panel review-mosaic-panel archive-switch-panel">
        <div class="archive-tabs" role="tablist" aria-label="内容类型">
          <button class="archive-tab archive-tab-premarket is-active" type="button" data-target="premarket" aria-selected="true">
            <span>盘前策略</span>
            <h2>盘前策略</h2>
          </button>
          <button class="archive-tab archive-tab-review" type="button" data-target="reviews" aria-selected="false">
            <span>每日复盘</span>
            <h2>每日复盘</h2>
          </button>
        </div>
        <div class="archive-pane is-active" data-pane="premarket">
          <div class="review-list review-grid-3x3">${renderPremarketList()}</div>
        </div>
        <div class="archive-pane" data-pane="reviews">
          <div class="review-list review-grid-3x3">${renderReviewList()}</div>
        </div>
      </section>`;
}

function renderDecisionToolsPanel() {
  return `
      <section id="tools" class="panel decision-tools-panel">
        <a class="tool-card-primary main-uptrend-card" href="workspace/site/tools/main-uptrend-decision.html">
          <span>主升决策模型</span>
          <h2>主升行情决策驾驶舱</h2>
          <p>先判市场阶段，再识别主线强度，最后筛选候选股票；把主升行情拆成市场、主线、个股和风险四层。</p>
          <strong class="nav-pill">进入主升决策</strong>
        </a>
      </section>`;
}

function bindArchiveTabs() {
  const panel = document.querySelector(".archive-switch-panel");
  if (!panel) return;
  const tabs = Array.from(panel.querySelectorAll(".archive-tab"));
  const panes = Array.from(panel.querySelectorAll(".archive-pane"));
  const activate = (target) => {
    tabs.forEach((item) => {
      const isActive = item.dataset.target === target;
      item.classList.toggle("is-active", isActive);
      item.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    panes.forEach((pane) => pane.classList.toggle("is-active", pane.dataset.pane === target));
  };
  const activateFromHash = () => {
    if (window.location.hash === "#reviews") activate("reviews");
    if (window.location.hash === "#premarket") activate("premarket");
  };
  tabs.forEach((tabButton) => {
    tabButton.addEventListener("click", () => {
      activate(tabButton.dataset.target);
    });
  });
  activateFromHash();
  window.addEventListener("hashchange", activateFromHash);
}

function renderHome() {
  const latest = byDate(DATA.site.latestDate) || DATA.reviews[DATA.reviews.length - 1];
  document.title = "小蟹量化决策模型 · A股复盘";
  document.body.innerHTML = `
    ${renderNavbar("")}
    ${renderHistoryDock()}
    <main class="shell">
      <section id="home" class="hero">
        <p class="kicker">A 股每日复盘中枢</p>
        <h1>${DATA.site.title}</h1>
        <p class="subtitle">${DATA.site.subtitle}</p>
        <div class="badge-row"><span class="badge primary">共 ${DATA.reviews.length} 篇复盘</span><span class="badge">共 ${(DATA.premarketPlans || []).length} 篇盘前</span><span class="badge">最新 ${dateLabel(latest)}</span></div>
      </section>
      <section id="latest" class="panel latest-card">
        <div class="card">
          <strong>最近一次复盘</strong>
          <h2>${latest.title}</h2>
          <p class="subtitle">${latest.summary}</p>
          <a class="nav-pill" ${pageLinkAttrs(detailHref(latest.date))}>进入今日复盘</a>
        </div>
        ${renderTicker()}
      </section>
      ${renderDecisionToolsPanel()}
      ${renderCalendar()}
      ${renderArchivePanel()}
    </main>
    ${renderFooter()}`;
  bindTickerControls();
  bindCalendarTabs();
  bindArchiveTabs();
  bindHistoryDock();
  setupCustomScroll();
  maybeStartEmotionPolling();
}

function renderPremarketDetail() {
  const date = document.body.dataset.date;
  const plan = premarketByDate(date);
  if (!plan) {
    document.body.innerHTML = `${renderNavbar("../../../")}<main class="shell"><p class="loading">未找到该日盘前策略数据。</p></main>${renderFooter()}`;
    return;
  }
  document.title = `${plan.title} · 盘前策略`;
  document.body.innerHTML = `
    ${renderNavbar("../../../")}
    ${renderHistoryDock()}
    <main class="shell">
      <section class="hero premarket-hero">
        <p class="kicker">盘前策略</p>
        <h1>${plan.title}</h1>
        <p class="subtitle">开盘前建立主线假设、触发条件、失效条件和股票池动作，盘后用于回测预测正确率。</p>
        <div class="badge-row"><span class="badge primary">主线推演</span><span class="badge">预测命题</span><span class="badge">股票池动作</span><span class="badge">交易纪律</span></div>
      </section>
      <article class="article review-modules premarket-article">${plan.moduleHtml || plan.articleHtml}</article>
    </main>
    ${renderFooter()}`;
  normalizeTableColumnCounts();
  bindHistoryDock();
  setupCustomScroll();
}

function renderDetail() {
  const date = document.body.dataset.date;
  const review = byDate(date);
  const index = DATA.reviews.findIndex((item) => item.date === date);
  if (!review) {
    document.body.innerHTML = `${renderNavbar("../../../")}<main class="shell"><p class="loading">未找到该日复盘数据。</p></main>${renderFooter()}`;
    return;
  }
  document.title = `${review.title} · A股复盘`;
  document.body.innerHTML = `
    ${renderNavbar("../../../")}
    ${renderHistoryDock()}
    <main class="shell">
      <section class="hero">
        <h1>${review.title}</h1>
        <p class="subtitle">趋势优先，主线跟踪，股票池复盘。</p>
        <div class="badge-row"><span class="badge primary">涨停板复盘</span><span class="badge">持有跟踪</span><span class="badge">盘中回看</span><span class="badge">主线轮动</span></div>
      </section>
      ${renderEmotionPanel(review.emotion)}
      <article class="article review-modules">${review.moduleHtml || review.articleHtml}</article>
    </main>
    ${renderFooter()}`;
  normalizeTableColumnCounts();
  bindHistoryDock();
  setupCustomScroll();
  maybeStartEmotionPolling();
}

if (!DATA) {
  document.body.innerHTML = '<main class="shell"><p class="loading">数据层未加载，请检查 backend/review-data.js。</p></main>';
} else if (document.body.dataset.page === "detail") {
  renderDetail();
} else if (document.body.dataset.page === "premarket-detail") {
  renderPremarketDetail();
} else {
  renderHome();
}
"""


CARTOON_STYLE = r""":root {
  --paper: #fbfbfb;
  --ink: #171717;
  --muted: #596071;
  --line: #171717;
  --white: #ffffff;
  --yellow: #ffd43b;
  --orange: #ff8a2a;
  --red: #ff4d4d;
  --blue: #2f7bff;
  --green: #22c55e;
  --mint: #72f0d1;
  --pink: #ff71b8;
  --shadow: 7px 7px 0 var(--ink);
  --mini-shadow: 4px 4px 0 var(--ink);
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; scroll-padding-top: 84px; }
html, body {
  scrollbar-width: none;
  -ms-overflow-style: none;
}
html::-webkit-scrollbar,
body::-webkit-scrollbar {
  width: 0;
  height: 0;
  display: none;
}
body {
  position: relative;
  isolation: isolate;
  margin: 0;
  min-height: 100vh;
  color: var(--ink);
  background:
    linear-gradient(45deg, #eeeeee 0%, #f8f8f8 15%, #ffffff 36%, #ffffff 64%, #f8f8f8 85%, #eeeeee 100%);
  background-attachment: fixed;
  font-family: Inter, "Noto Sans SC", "Microsoft YaHei", sans-serif;
  font-weight: 500;
  line-height: 1.68;
}
body::before {
  content: "";
  position: fixed;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  opacity: .30;
  background:
    radial-gradient(circle, #000 0 7px, transparent 7.8px) -8px -4px / 34px 34px,
    radial-gradient(circle, rgba(0,0,0,.14) 0 5px, transparent 5.8px) 10px 11px / 34px 34px;
  -webkit-mask-image: linear-gradient(135deg, #000 0%, rgba(0,0,0,.74) 6%, rgba(0,0,0,.22) 12%, transparent 18%);
  mask-image: linear-gradient(135deg, #000 0%, rgba(0,0,0,.74) 6%, rgba(0,0,0,.22) 12%, transparent 18%);
}
body::after {
  content: "";
  position: fixed;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  opacity: .26;
  background:
    radial-gradient(circle, #000 0 6px, transparent 6.8px) 0 0 / 30px 30px,
    radial-gradient(circle, rgba(0,0,0,.12) 0 4px, transparent 4.7px) 14px 14px / 30px 30px;
  -webkit-mask-image: linear-gradient(135deg, transparent 0%, transparent 82%, rgba(0,0,0,.22) 88%, rgba(0,0,0,.74) 94%, #000 100%);
  mask-image: linear-gradient(135deg, transparent 0%, transparent 82%, rgba(0,0,0,.22) 88%, rgba(0,0,0,.74) 94%, #000 100%);
}
a { color: inherit; text-decoration: none; }
button { font: inherit; }
.navbar, main, .footer { position: relative; z-index: 1; }
.shell { width: min(1240px, calc(100% - 32px)); margin: 0 auto; }
.navbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  gap: 1rem;
  min-height: 68px;
  padding: .8rem 1.35rem;
  background: var(--yellow);
  border-bottom: 4px solid var(--line);
}
.nav-links {
  display: flex;
  align-items: center;
  gap: .42rem;
  flex: 1;
  min-width: 0;
  padding: 0 4px 4px 0;
  margin: 0 -4px -4px 0;
  overflow-x: auto;
  scrollbar-width: none;
}
.nav-links::-webkit-scrollbar { display: none; }
.custom-scroll {
  position: fixed;
  top: clamp(88px, 15vh, 150px);
  right: 12px;
  bottom: 28px;
  z-index: 24;
  width: 34px;
  pointer-events: none;
}
.custom-scroll-track {
  position: absolute;
  left: 50%;
  top: 0;
  bottom: 0;
  width: 4px;
  transform: translateX(-50%);
  border-radius: 999px;
  background: var(--line);
  box-shadow: 2px 0 0 var(--white), -2px 0 0 var(--white);
}
.custom-scroll-thumb {
  position: absolute;
  left: 50%;
  top: 0;
  width: 34px;
  height: 34px;
  transform: translate(-50%, 0);
  border: 4px solid var(--line);
  border-radius: 50%;
  background: var(--white);
  box-shadow: 0 0 0 4px rgba(255, 255, 255, .72), var(--mini-shadow);
  transition: transform .08s linear;
}
.custom-scroll-thumb span {
  position: absolute;
  left: 50%;
  top: 50%;
  width: 10px;
  height: 10px;
  transform: translate(-50%, -50%);
  border: 3px solid var(--line);
  border-radius: 50%;
  background: var(--red);
}
.custom-scroll.is-static { display: none; }
.nav-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 34px;
  padding: .42rem .78rem;
  border: 2px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  color: var(--ink);
  font-size: .82rem;
  font-weight: 900;
  line-height: 1;
  white-space: nowrap;
  box-shadow: 3px 3px 0 var(--ink);
  transition: transform .16s ease, box-shadow .16s ease, background .16s ease;
}
.nav-pill:hover, .nav-pill:focus {
  transform: translate(2px, 2px);
  box-shadow: 1px 1px 0 var(--ink);
  background: var(--mint);
  outline: none;
}
.nav-pill.utility { margin-left: auto; background: var(--blue); color: var(--white); }
.hero {
  position: relative;
  margin: 1.05rem 0 1.2rem;
  padding: clamp(2rem, 5vw, 4rem);
  border: 4px solid var(--line);
  border-radius: 8px;
  background: var(--blue);
  color: var(--white);
  box-shadow: var(--shadow);
  overflow: hidden;
}
.hero::after {
  content: "";
  position: absolute;
  right: -34px;
  bottom: -44px;
  width: clamp(120px, 20vw, 240px);
  height: clamp(120px, 20vw, 240px);
  border: 4px solid var(--line);
  background: var(--yellow);
  transform: rotate(12deg);
}
.kicker, .badge {
  display: inline-flex;
  align-items: center;
  width: fit-content;
  border: 2px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  color: var(--ink);
  box-shadow: 3px 3px 0 var(--ink);
  font-weight: 900;
}
.kicker { position: relative; z-index: 1; margin: 0 0 1rem; padding: .35rem .72rem; }
.hero h1 {
  position: relative;
  z-index: 1;
  margin: 0;
  max-width: 920px;
  color: var(--white);
  font-size: clamp(2.3rem, 7vw, 5.7rem);
  font-weight: 900;
  line-height: .98;
  letter-spacing: 0;
  text-shadow: 5px 5px 0 var(--ink);
}
.subtitle {
  position: relative;
  z-index: 1;
  max-width: 860px;
  margin: 1rem 0 0;
  color: inherit;
  font-size: 1.02rem;
}
.hero .subtitle { max-width: 760px; font-weight: 700; }
.badge-row { position: relative; z-index: 1; display: flex; flex-wrap: wrap; gap: .62rem; margin: 1.35rem 0 0; }
.badge { padding: .36rem .62rem; font-size: .82rem; }
.badge.primary { background: var(--red); color: var(--white); }
.panel, .card, .market-rotator, .review-module, .tool-card-primary, .tool-note, .target-strategy-panel, .calendar-month {
  border: 4px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  box-shadow: var(--shadow);
}
.panel { margin: 1.45rem 0; padding: clamp(1rem, 2.6vw, 1.65rem); }
.latest-card {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(300px, .95fr);
  gap: 1rem;
  align-items: stretch;
  background: var(--pink);
}
.card { padding: 1.2rem; box-shadow: none; }
.card strong, .tool-card-primary span, .tool-note span, .target-strategy-head span, .premarket-head strong {
  display: inline-flex;
  width: fit-content;
  margin-bottom: .62rem;
  padding: .26rem .58rem;
  border: 2px solid var(--line);
  border-radius: 8px;
  background: var(--yellow);
  color: var(--ink);
  font-size: .78rem;
  font-weight: 900;
}
.card h2, .tool-card-primary h2, .premarket-head h2 {
  margin: .25rem 0 .65rem;
  color: var(--ink);
  font-size: clamp(1.55rem, 3vw, 2.45rem);
  font-weight: 900;
  line-height: 1.08;
  letter-spacing: 0;
}
.market-rotator { position: relative; min-height: 310px; overflow: hidden; padding: 1.2rem; background: var(--yellow); }
.market-rotator > strong {
  display: inline-flex;
  padding: .28rem .62rem;
  border: 2px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  font-weight: 900;
}
.ticker-window { position: relative; min-height: 230px; }
.ticker-card { position: absolute; inset: 0; display: grid; align-content: center; gap: .55rem; opacity: 0; transform: translateY(16px); animation: tickerCycle 12s infinite; }
.ticker-card:nth-child(2) { animation-delay: 4s; }
.ticker-card:nth-child(3) { animation-delay: 8s; }
.ticker-name, .ticker-amount { color: var(--ink); font-weight: 800; }
.ticker-name { font-size: 1.2rem; }
.ticker-value { color: var(--ink); font-family: Montserrat, Inter, sans-serif; font-size: clamp(3rem, 6vw, 4.7rem); font-weight: 900; line-height: .95; letter-spacing: 0; }
.ticker-change {
  width: fit-content;
  padding: .18rem .72rem;
  border: 3px solid var(--line);
  border-radius: 8px;
  color: var(--white);
  font-size: 1.16rem;
  font-weight: 900;
  box-shadow: var(--mini-shadow);
}
.ticker-change.up { background: var(--red); }
.ticker-change.down { background: var(--green); }
.ticker-change.neutral { background: var(--muted); }
.ticker-controls { position: absolute; right: 1rem; top: 1rem; display: flex; gap: .35rem; z-index: 4; }
.ticker-control {
  width: 18px;
  height: 18px;
  padding: 0;
  border: 3px solid var(--line);
  border-radius: 50%;
  background: var(--white);
  cursor: pointer;
  animation: buttonCycle 12s infinite;
}
.ticker-control:nth-child(2) { animation-delay: 4s; }
.ticker-control:nth-child(3) { animation-delay: 8s; }
.ticker-control:hover, .ticker-control:focus { background: var(--blue); outline: none; }
.market-rotator.manual .ticker-card { animation: none; opacity: 0; transform: translateY(16px); }
.market-rotator.manual .ticker-card.is-active { opacity: 1; transform: translateY(0); }
.market-rotator.manual .ticker-control { animation: none; background: var(--white); }
.market-rotator.manual .ticker-control.is-active { background: var(--blue); }
.decision-tools-panel { display: grid; grid-template-columns: 1fr; gap: 1rem; background: var(--mint); }
.tool-card-primary, .tool-note { padding: 1.15rem; box-shadow: none; }
.tool-card-primary { display: block; background: var(--orange); }
.tool-card-primary.main-uptrend-card { background: var(--blue); color: var(--white); }
.tool-card-primary.main-uptrend-card h2,
.tool-card-primary.main-uptrend-card p { color: var(--white); }
.tool-note { background: var(--white); }
.tool-note p, .tool-note li, .card p { color: var(--ink); }
.tool-note ul { margin: .65rem 0 0; padding-left: 1.15rem; }
.calendar-tabs { display: flex; flex-wrap: wrap; gap: .55rem; margin: .45rem 0 1rem; }
.calendar-tab {
  min-height: 38px;
  padding: .35rem .82rem;
  border: 3px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  color: var(--ink);
  font-weight: 900;
  cursor: pointer;
  box-shadow: var(--mini-shadow);
}
.calendar-tab:hover, .calendar-tab.is-active { background: var(--blue); color: var(--white); }
.calendar-month { display: none; padding: 1rem; background: var(--paper); box-shadow: none; }
.calendar-month.is-active { display: block; }
.calendar-month h3, .panel > h2 { margin: 0 0 .85rem; color: var(--ink); font-size: 1.24rem; font-weight: 900; }
.calendar { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: .65rem; }
.weekday, .day, .blank-day { min-height: 86px; border: 3px solid var(--line); border-radius: 8px; padding: .6rem; }
.weekday { min-height: auto; background: var(--ink); color: var(--white); text-align: center; font-weight: 900; }
.blank-day { background: rgba(255, 255, 255, .45); }
.day { position: relative; display: block; background: var(--white); transition: transform .16s ease, box-shadow .16s ease, background .16s ease; }
.day.has-review, .day.has-premarket, .day.has-emotion { background: var(--yellow); box-shadow: var(--mini-shadow); }
.day.has-premarket:not(.has-review):not(.has-emotion) { background: var(--green); }
.day.has-review.emotion-hot, .day.has-premarket.emotion-hot, .day.has-emotion.emotion-hot { background: var(--red); }
.day.has-review.emotion-strong, .day.has-premarket.emotion-strong, .day.has-emotion.emotion-strong { background: var(--orange); }
.day.has-review.emotion-repair, .day.has-premarket.emotion-repair, .day.has-emotion.emotion-repair { background: var(--yellow); }
.day.has-review.emotion-split, .day.has-premarket.emotion-split, .day.has-emotion.emotion-split { background: #ffe9a8; }
.day.has-review.emotion-cold, .day.has-premarket.emotion-cold, .day.has-emotion.emotion-cold { background: var(--green); }
.day.has-review[style*="--emotion-color"], .day.has-premarket[style*="--emotion-color"], .day.has-emotion[style*="--emotion-color"] { background: var(--emotion-color); }
.day.has-review:hover, .day.has-review:focus, .day.has-premarket:hover, .day.has-premarket:focus { transform: translate(2px, 2px); box-shadow: 1px 1px 0 var(--ink); outline: none; }
.date-num { color: var(--ink); font-size: 1.42rem; font-weight: 900; line-height: 1; }
.day-title { margin-top: .45rem; color: var(--ink); font-size: .78rem; font-weight: 900; }
.day-emotion {
  display: inline-flex;
  width: fit-content;
  margin-top: .35rem;
  padding: .12rem .34rem;
  border: 2px solid var(--line);
  border-radius: 6px;
  background: var(--white);
  color: var(--ink);
  font-size: .7rem;
  font-weight: 900;
  line-height: 1.15;
}
.day-emotion-score {
  position: absolute;
  right: .65rem;
  top: 50%;
  transform: translateY(-50%);
  color: var(--white);
  opacity: .92;
  pointer-events: none;
}
.seven-number {
  display: inline-flex;
  gap: .1em;
  align-items: center;
  --digit-width: .68em;
  --digit-height: 1em;
  --segment-thickness: .18em;
  --segment-color: currentColor;
  --segment-off: rgba(255, 255, 255, .18);
}
.seven-digit {
  position: relative;
  width: var(--digit-width);
  height: var(--digit-height);
  display: inline-block;
}
.seven-seg {
  position: absolute;
  display: block;
  background: var(--segment-off);
  opacity: .62;
}
.seven-seg.is-on {
  background: var(--segment-color);
  opacity: 1;
}
.seven-seg-a, .seven-seg-d, .seven-seg-g {
  left: calc(var(--segment-thickness) * .72);
  width: calc(100% - var(--segment-thickness) * 1.44);
  height: var(--segment-thickness);
  clip-path: polygon(8% 0, 92% 0, 100% 50%, 92% 100%, 8% 100%, 0 50%);
}
.seven-seg-a { top: 0; }
.seven-seg-g { top: calc(50% - var(--segment-thickness) / 2); }
.seven-seg-d { bottom: 0; }
.seven-seg-b, .seven-seg-c, .seven-seg-e, .seven-seg-f {
  width: var(--segment-thickness);
  height: calc(50% - var(--segment-thickness) * 1.02);
  clip-path: polygon(50% 0, 100% 8%, 100% 92%, 50% 100%, 0 92%, 0 8%);
}
.seven-seg-b, .seven-seg-c { right: 0; }
.seven-seg-f, .seven-seg-e { left: 0; }
.seven-seg-b, .seven-seg-f { top: calc(var(--segment-thickness) * .72); }
.seven-seg-c, .seven-seg-e { bottom: calc(var(--segment-thickness) * .72); }
.day-emotion-score .seven-number {
  --digit-width: clamp(1.08rem, 2.55vw, 1.82rem);
  --digit-height: clamp(1.7rem, 4vw, 2.85rem);
  --segment-thickness: clamp(.23rem, .54vw, .38rem);
  color: var(--white);
  filter: drop-shadow(2px 2px 0 rgba(0, 0, 0, .16));
}
.emotion-panel {
  display: grid;
  grid-template-columns: minmax(170px, .72fr) minmax(0, 1.28fr);
  gap: .85rem;
  margin: 1.45rem 0;
  padding: 1rem;
  border: 4px solid var(--line);
  border-radius: 8px;
  background: var(--emotion-color, var(--yellow));
  box-shadow: var(--shadow);
}
.emotion-panel.emotion-hot { background: var(--emotion-color, var(--red)); }
.emotion-panel.emotion-strong { background: var(--orange); }
.emotion-panel.emotion-repair { background: var(--yellow); }
.emotion-panel.emotion-split { background: #ffe9a8; }
.emotion-panel.emotion-cold { background: var(--green); }
.emotion-panel[style*="--emotion-color"] { background: var(--emotion-color); }
.emotion-score, .emotion-metrics > div {
  border: 3px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  color: var(--ink);
  box-shadow: var(--mini-shadow);
}
.emotion-score { display: grid; align-content: center; justify-items: start; gap: .2rem; padding: .9rem; }
.emotion-score > span, .emotion-metrics span { color: var(--muted); font-size: .78rem; font-weight: 900; }
.emotion-score-value {
  display: block;
  color: var(--ink);
  font-size: clamp(3rem, 7vw, 5rem);
  line-height: 1;
}
.emotion-score-value .seven-number {
  --digit-width: clamp(1.95rem, 4.55vw, 3.3rem);
  --digit-height: clamp(2.9rem, 6.8vw, 4.85rem);
  --segment-thickness: clamp(.42rem, .98vw, .66rem);
  color: var(--ink);
  --segment-off: rgba(23, 23, 23, .13);
}
.emotion-score b { color: var(--ink); font-size: 1.05rem; font-weight: 900; }
.emotion-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: .65rem; }
.emotion-metrics > div { display: grid; align-content: center; gap: .2rem; min-height: 92px; padding: .8rem; }
.emotion-metrics strong { color: var(--ink); font-size: clamp(1.35rem, 3vw, 2rem); font-weight: 900; line-height: 1; }
.review-mosaic-panel { background: var(--orange); }
.archive-tabs { display: grid; grid-template-columns: 1fr 1fr; gap: .75rem; margin-bottom: .95rem; }
.archive-tab {
  min-height: 112px;
  padding: 1rem;
  text-align: left;
  border: 4px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  color: var(--ink);
  cursor: pointer;
  box-shadow: var(--mini-shadow);
  transition: transform .16s ease, box-shadow .16s ease, background .16s ease;
}
.archive-tab span { display: inline-flex; padding: .22rem .55rem; border: 2px solid var(--line); border-radius: 8px; background: var(--yellow); font-size: .78rem; font-weight: 900; }
.archive-tab h2 { margin: .62rem 0 0; color: var(--ink); font-size: clamp(1.28rem, 2.5vw, 2rem); font-weight: 900; }
.archive-tab p { display: none; }
.archive-tab:hover, .archive-tab.is-active { transform: translate(2px, 2px); box-shadow: 1px 1px 0 var(--ink); }
.archive-tab-premarket.is-active, .archive-tab[data-target="premarket"].is-active { background: var(--blue); color: var(--white); }
.archive-tab-review.is-active, .archive-tab[data-target="reviews"].is-active { background: var(--green); }
.archive-pane { display: none; }
.archive-pane.is-active { display: block; }
.review-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: .9rem; margin-top: 1rem; }
.review-grid-3x3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.review-link {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 210px;
  padding: 1rem;
  border: 4px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  color: var(--ink);
  box-shadow: var(--mini-shadow);
  overflow: hidden;
  transition: transform .16s ease, box-shadow .16s ease, background .16s ease;
}
.review-grid-3x3 .review-link { aspect-ratio: 1 / 1; min-height: 0; }
.review-link:hover, .review-link:focus { transform: translate(2px, 2px); box-shadow: 1px 1px 0 var(--ink); background: var(--yellow); outline: none; }
.premarket-link:hover, .premarket-link:focus { background: var(--mint); }
.review-link strong { color: var(--ink); font-size: 1.04rem; font-weight: 900; line-height: 1.35; }
.review-link p {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
  margin: .65rem 0;
  color: var(--muted);
  overflow: hidden;
  font-size: .9rem;
  line-height: 1.5;
}
.footer { display: flex; justify-content: space-between; gap: 1rem; padding: 2rem 0 3rem; color: var(--ink); font-size: .9rem; font-weight: 800; }
.footer span { color: var(--blue); }
.loading { padding: 4rem 0; text-align: center; font-weight: 900; }
.article.review-modules { display: grid; gap: 1.1rem; margin: 1.55rem 0; padding: 0; border: 0; background: transparent; box-shadow: none; }
.review-module { position: relative; overflow: hidden; padding: clamp(1rem, 2.4vw, 1.6rem); background: var(--white); }
.review-module:nth-child(4n + 2) { background: #e8f1ff; }
.review-module:nth-child(4n + 3) { background: #fff4c7; }
.review-module:nth-child(4n + 4) { background: #e8fff5; }
.review-module h2 {
  margin: 0 0 1rem;
  padding: .55rem .75rem;
  width: fit-content;
  max-width: 100%;
  border: 3px solid var(--line);
  border-radius: 8px;
  background: var(--blue);
  color: var(--white);
  font-size: clamp(1.25rem, 2.5vw, 1.8rem);
  font-weight: 900;
  line-height: 1.18;
}
.review-module h3 { margin: 1.45rem 0 .72rem; color: var(--ink); font-size: 1.08rem; font-weight: 900; }
.review-module h4 { margin: 1.2rem 0 .5rem; color: var(--ink); font-size: 1rem; font-weight: 900; }
.review-module p, .review-module li, .article p, .article li { color: var(--ink); }
.article a { border-bottom: 3px solid var(--yellow); font-weight: 900; }
.article code { padding: .1rem .35rem; border: 2px solid var(--line); border-radius: 6px; background: var(--yellow); color: var(--ink); font-weight: 900; }
.article ol, .article ul { padding-left: 1.35rem; }
.article li { margin: .32rem 0; }
.review-module-group { display: grid; gap: .9rem; }
.module-subsection { padding: 1rem; border: 3px solid var(--line); border-radius: 8px; background: rgba(255, 255, 255, .72); }
.module-subsection h2 { margin: 0 0 .8rem; padding: 0; border: 0; background: transparent; color: var(--ink); font-size: clamp(1.08rem, 1.9vw, 1.36rem); line-height: 1.25; }
.module-body > *:first-child { margin-top: 0; }
.module-body > *:last-child { margin-bottom: 0; }
.table-wrap { overflow-x: auto; margin: 1rem 0; border: 3px solid var(--line); border-radius: 8px; background: var(--white); }
table { width: 100%; min-width: 760px; border-collapse: collapse; background: var(--white); }
th, td { padding: .72rem .82rem; border-bottom: 2px solid var(--line); border-right: 2px solid var(--line); text-align: left; vertical-align: top; }
th:last-child, td:last-child { border-right: 0; }
tr:last-child td { border-bottom: 0; }
th { background: var(--yellow); color: var(--ink); font-weight: 900; }
tbody tr:nth-child(even) td { background: #f0f6ff; }
.quote-block { margin: 1rem 0; padding: 1rem; border: 3px solid var(--line); border-radius: 8px; background: var(--mint); }
.quote-block p { margin: .25rem 0; }
.target-strategy-panel { margin: 1rem 0 1.2rem; padding: 1rem; background: var(--yellow); box-shadow: var(--mini-shadow); }
.target-strategy-head { display: grid; gap: .35rem; margin-bottom: .9rem; }
.target-strategy-head strong { color: var(--ink); font-size: clamp(1.25rem, 2.2vw, 1.68rem); font-weight: 900; line-height: 1.16; }
.target-strategy-head p { margin: 0; color: var(--ink); }
.target-strategy-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .7rem; }
.target-strategy-card {
  min-height: 96px;
  display: grid;
  align-content: start;
  gap: .35rem;
  padding: .82rem;
  border: 3px solid var(--line);
  border-radius: 8px;
  background: var(--white);
}
.target-strategy-card span { color: var(--blue); font-size: .8rem; font-weight: 900; }
.target-strategy-card strong { color: var(--ink); font-size: 1rem; font-weight: 900; line-height: 1.48; }
.target-strategy-card:first-child { grid-column: 1 / -1; background: var(--red); color: var(--white); }
.target-strategy-card:first-child span, .target-strategy-card:first-child strong { color: var(--white); }
.premarket-panel, .premarket-hero, .premarket-module { background: var(--mint); }
.premarket-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 1rem; margin-bottom: 1rem; }
.premarket-head h2 { margin-top: .45rem; }
.premarket-list { grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); }
.premarket-article .module-subsection h2 { color: var(--ink); }
.stat-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: .75rem; }
.stat { padding: .82rem; border: 3px solid var(--line); border-radius: 8px; background: var(--white); }
.stat span { display: block; color: var(--muted); font-size: .78rem; font-weight: 900; }
.stat b { display: block; color: var(--ink); font-weight: 900; }
.month-return.up { color: var(--red); }
.month-return.down { color: var(--green); }
.history-dock {
  position: fixed;
  left: -4px;
  right: auto;
  top: 126px;
  z-index: 30;
  display: grid;
  gap: .45rem;
  pointer-events: none;
}
.history-note {
  position: relative;
  isolation: isolate;
  width: 112px;
  min-height: 76px;
  display: grid;
  align-content: center;
  gap: .18rem;
  padding: .58rem .48rem .58rem .62rem;
  border: 4px solid var(--line);
  border-left: 4px solid var(--line);
  border-radius: 0 8px 8px 0;
  background: var(--yellow);
  color: var(--ink);
  box-shadow: 4px 4px 0 var(--ink);
  cursor: pointer;
  pointer-events: auto;
  text-align: left;
  transition: transform .16s ease, background .16s ease, box-shadow .16s ease;
}
.history-note::before {
  content: "";
  position: absolute;
  left: -28px;
  top: 0;
  bottom: 0;
  width: 30px;
  z-index: -1;
  background: inherit;
  pointer-events: none;
}
.history-note::after {
  content: "";
  position: absolute;
  left: -28px;
  bottom: -4px;
  width: 30px;
  height: 4px;
  z-index: -1;
  background: var(--ink);
  pointer-events: none;
}
.history-note:nth-child(2) { background: var(--mint); }
.history-note:nth-child(3) { background: var(--pink); }
.history-note:hover, .history-note:focus {
  transform: translateX(8px);
  box-shadow: 2px 2px 0 var(--ink);
  outline: none;
}
.history-note:hover::after, .history-note:focus::after {
  bottom: -2px;
  height: 2px;
}
.history-note span {
  width: fit-content;
  padding: .1rem .32rem;
  border: 2px solid var(--line);
  border-radius: 6px;
  background: var(--white);
  font-size: .68rem;
  font-weight: 900;
  line-height: 1.05;
}
.history-note strong {
  font-size: .96rem;
  font-weight: 900;
  line-height: 1.15;
}
.history-modal {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: none;
  padding: clamp(1rem, 3vw, 2rem);
}
.history-modal.is-open { display: grid; place-items: center; }
.history-modal-backdrop {
  position: absolute;
  inset: 0;
  background: rgba(23, 23, 23, .58);
}
.history-page {
  position: relative;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  width: min(980px, calc(100vw - 2rem));
  max-height: min(820px, calc(100vh - 2rem));
  overflow: hidden;
  padding: 0;
  border: 4px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  box-shadow: var(--shadow);
}
.history-page-head {
  padding: 1rem calc(clamp(1.1rem, 2.5vw, 1.8rem) + 3.6rem) 1rem clamp(1.1rem, 2.5vw, 1.8rem);
  border-bottom: 4px solid var(--line);
  background: var(--yellow);
}
.history-kicker {
  display: inline-flex;
  width: fit-content;
  margin-bottom: .5rem;
  padding: .2rem .55rem;
  border: 2px solid var(--line);
  border-radius: 8px;
  background: var(--white);
  font-size: .78rem;
  font-weight: 900;
}
.history-page h2 {
  margin: 0;
  color: var(--ink);
  font-size: clamp(1.9rem, 4vw, 3.1rem);
  font-weight: 900;
  line-height: 1;
  letter-spacing: 0;
  text-shadow: 3px 3px 0 var(--white);
}
.history-source {
  margin: .45rem 0 0;
  color: var(--ink);
  font-weight: 900;
}
.history-close {
  position: absolute;
  right: .9rem;
  top: .8rem;
  z-index: 2;
  width: 38px;
  height: 38px;
  border: 3px solid var(--line);
  border-radius: 50%;
  background: var(--red);
  color: var(--white);
  box-shadow: var(--mini-shadow);
  cursor: pointer;
  font-size: 1.25rem;
  font-weight: 900;
  line-height: 1;
}
.history-close:hover, .history-close:focus {
  transform: translate(2px, 2px);
  box-shadow: 1px 1px 0 var(--ink);
  outline: none;
}
.history-article h1 { display: none; }
.history-article {
  min-height: 0;
  overflow: auto;
  padding: clamp(1.1rem, 2.5vw, 1.8rem);
}
.history-article h2 {
  margin: 0 0 .7rem;
  padding: .55rem .75rem;
  border: 3px solid var(--line);
  border-radius: 8px;
  background: var(--mint);
  color: var(--ink);
  font-size: clamp(1.15rem, 2vw, 1.45rem);
  font-weight: 900;
  text-shadow: none;
}
.history-article p, .history-article li { color: var(--ink); font-weight: 700; }
.history-article ul { padding-left: 1.3rem; }
body.history-open { overflow: hidden; }
@keyframes tickerCycle {
  0%, 27% { opacity: 1; transform: translateY(0); }
  33%, 100% { opacity: 0; transform: translateY(-16px); }
}
@keyframes buttonCycle {
  0%, 27% { background: var(--blue); }
  33%, 100% { background: var(--white); }
}
@media (max-width: 920px) {
  .latest-card, .decision-tools-panel { grid-template-columns: 1fr; }
  .review-grid-3x3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .history-dock {
    top: auto;
    left: .75rem;
    right: auto;
    bottom: .75rem;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .history-note {
    width: 92px;
    min-height: 58px;
    border-left: 3px solid var(--line);
    border-radius: 8px;
    box-shadow: var(--mini-shadow);
  }
  .history-note:hover, .history-note:focus { transform: translate(2px, 2px); }
  .history-note span { display: none; }
  .history-note strong { font-size: .82rem; }
}
@media (max-width: 760px) {
  .shell { width: min(100% - 20px, 1240px); }
  .navbar { align-items: flex-start; flex-direction: column; gap: .65rem; padding: .72rem .9rem; }
  .nav-links { width: 100%; }
  .nav-pill.utility { margin-left: 0; }
  .custom-scroll { right: 6px; width: 26px; top: 92px; bottom: 18px; }
  .custom-scroll-track { width: 3px; box-shadow: 1px 0 0 var(--white), -1px 0 0 var(--white); }
  .custom-scroll-thumb { width: 26px; height: 26px; border-width: 3px; }
  .custom-scroll-thumb span { width: 8px; height: 8px; border-width: 2px; }
  .hero { margin-top: .75rem; padding: 1.4rem 1rem 2.2rem; }
  .hero h1 { font-size: clamp(2.1rem, 14vw, 3.3rem); text-shadow: 3px 3px 0 var(--ink); }
  .panel, .card, .market-rotator, .review-module, .target-strategy-panel { box-shadow: 4px 4px 0 var(--ink); }
  .archive-tabs, .target-strategy-grid, .stat-grid { grid-template-columns: 1fr; }
  .review-grid-3x3, .review-list { grid-template-columns: 1fr; }
  .review-grid-3x3 .review-link { aspect-ratio: auto; min-height: 190px; }
  .calendar { gap: .38rem; }
  .weekday, .day, .blank-day { min-height: 64px; padding: .42rem; }
  .day-title { display: none; }
  .market-rotator { min-height: 280px; }
  .ticker-window { min-height: 220px; }
  .ticker-controls { right: .75rem; top: .75rem; }
  .module-subsection { padding: .82rem; }
  .footer, .premarket-head { display: grid; }
}
"""

VISUAL_REFRESH_STYLE = r"""
:root {
  --selected: #ff5a1f;
  --font-ui: "Microsoft YaHei UI", "PingFang SC", "Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei", sans-serif;
  --font-display: "YouYuan", "Microsoft YaHei UI", "PingFang SC", "Noto Sans SC", sans-serif;
  --font-number: "Arial Rounded MT Bold", "DIN Alternate", "Impact", "Microsoft YaHei UI", sans-serif;
}
body {
  background: #fffefa;
  font-family: var(--font-ui);
  font-weight: 700;
}
body::before {
  opacity: .24;
  background:
    radial-gradient(circle, #171717 0 7px, transparent 7.8px) -8px -4px / 34px 34px,
    radial-gradient(circle, rgba(23,23,23,.18) 0 5px, transparent 5.8px) 10px 11px / 34px 34px;
  -webkit-mask-image: radial-gradient(circle at 0 0, #000 0, rgba(0,0,0,.72) 15%, rgba(0,0,0,.22) 30%, transparent 52%);
  mask-image: radial-gradient(circle at 0 0, #000 0, rgba(0,0,0,.72) 15%, rgba(0,0,0,.22) 30%, transparent 52%);
}
body::after {
  opacity: .22;
  background:
    radial-gradient(circle, #171717 0 6px, transparent 6.8px) 0 0 / 30px 30px,
    radial-gradient(circle, rgba(23,23,23,.16) 0 4px, transparent 4.7px) 14px 14px / 30px 30px;
  -webkit-mask-image: radial-gradient(circle at 100% 100%, #000 0, rgba(0,0,0,.72) 16%, rgba(0,0,0,.22) 34%, transparent 56%);
  mask-image: radial-gradient(circle at 100% 100%, #000 0, rgba(0,0,0,.72) 16%, rgba(0,0,0,.22) 34%, transparent 56%);
}
.nav-pill,
.kicker,
.badge,
.card strong,
.tool-card-primary span,
.tool-note span,
.target-strategy-head span,
.premarket-head strong,
.calendar-tab,
.weekday,
.date-num,
.archive-tab,
.review-link strong,
.history-note,
.history-kicker,
h1,
h2,
h3 {
  font-family: var(--font-display);
}
.custom-scroll-track {
  box-shadow: 3px 0 0 var(--orange), -3px 0 0 var(--orange);
}
.custom-scroll-thumb {
  background: var(--orange);
  box-shadow: 0 0 0 4px rgba(255, 138, 42, .38), var(--mini-shadow);
}
.custom-scroll-thumb span {
  background: var(--white);
}
.nav-pill.is-current {
  background: var(--selected);
  color: var(--white);
}
.hero h1 {
  font-family: var(--font-display);
}
.ticker-value {
  font-family: var(--font-number);
}
.ticker-control:hover,
.ticker-control:focus,
.market-rotator.manual .ticker-control.is-active {
  background: var(--selected);
}
.calendar-tab:hover {
  background: var(--yellow);
  color: var(--ink);
}
.calendar-tab.is-active {
  background: var(--selected);
  color: var(--white);
}
.archive-tab-premarket.is-active,
.archive-tab-review.is-active,
.archive-tab[data-target="premarket"].is-active,
.archive-tab[data-target="reviews"].is-active {
  background: var(--selected);
  color: var(--white);
}
.archive-tab.is-active h2,
.archive-tab.is-active span {
  color: var(--white);
}
@keyframes buttonCycle {
  0%, 27% { background: var(--selected); }
  33%, 100% { background: var(--white); }
}
@media (max-width: 760px) {
  .custom-scroll-track { box-shadow: 2px 0 0 var(--orange), -2px 0 0 var(--orange); }
}
"""

STYLE = CARTOON_STYLE + "\n" + VISUAL_REFRESH_STYLE


def write_frontend():
    FRONTEND.mkdir(exist_ok=True)
    (FRONTEND / "styles.css").write_text(STYLE, encoding="utf-8")
    (FRONTEND / "review-app.js").write_text(APP, encoding="utf-8")


def signed(value):
    return f"{float(value):+.2f}%"


def direction_class(value):
    value = float(value or 0)
    if value > 0:
        return "up"
    if value < 0:
        return "down"
    return "neutral"


def static_emotion_line(emotion):
    if not emotion or emotion.get("score") is None:
        return ""
    tone = html.escape(str(emotion.get("tone") or "neutral"))
    return f'<div class="day-emotion emotion-{tone}">情绪: <span class="emotion-level-text">{html.escape(str(emotion.get("level", "")))}</span></div><div class="day-emotion-score">{render_seven_segment_number(emotion.get("score"))}</div>'


def static_emotion_panel(emotion, title="当日情绪值"):
    if not emotion or emotion.get("score") is None:
        return ""
    tone = html.escape(str(emotion.get("tone") or "neutral"))
    return f"""
    <section class="emotion-panel emotion-{tone}"{emotion_style_attr(emotion)}>
      <div class="emotion-score">
        <span>{html.escape(title)}</span>
        <strong class="emotion-score-value">{render_seven_segment_number(emotion.get("score"))}</strong>
        <b class="emotion-level-text">{html.escape(str(emotion.get("level", "")))}</b>
      </div>
      <div class="emotion-metrics">
        <div><span>AR</span><strong data-emotion-metric="ar">{emotion.get("ar", "-")}</strong></div>
        <div><span>BR</span><strong data-emotion-metric="br">{emotion.get("br", "-")}</strong></div>
        <div><span>周期</span><strong data-emotion-metric="period">{emotion.get("period", "-")}</strong></div>
      </div>
    </section>"""


def static_navbar(root_prefix=""):
    home = f"{root_prefix}index.html"
    return f"""
    <nav class="navbar">
      <div class="nav-links">
        <a class="nav-pill" href="{home}#home">概览</a>
        <a class="nav-pill" href="{home}#calendar">复盘日历</a>
        <a class="nav-pill" href="{home}#reviews">每日复盘</a>
        <a class="nav-pill" href="{root_prefix}workspace/site/tools/main-uptrend-decision.html">主升决策</a>
        <a class="nav-pill" href="{root_prefix}workspace/site/tools/tail-close-overnight.html">尾盘隔夜法</a>
      </div>
    </nav>"""


def static_footer():
    return """
    <footer class="footer shell">
      <div>Generated by <span>爱小蟹</span> · 数据仅用于复盘与策略训练，不构成投资建议</div>
      <div>ReviewStock Codex</div>
    </footer>"""


def static_history_dock(items):
    if not items:
        return ""
    buttons = []
    for index, item in enumerate(items, 1):
        buttons.append(
            f"""
      <button class="history-note history-note-{index}" type="button" data-history="{html.escape(str(item.get("slug", "")), quote=True)}">
        <span>{html.escape(str(item.get("badge") or "总结"))}</span>
        <strong>{html.escape(str(item.get("title") or ""))}</strong>
      </button>"""
        )
    return f"""
    <aside class="history-dock" aria-label="历史总结">{"".join(buttons)}</aside>
    <div class="history-modal" aria-hidden="true">
      <div class="history-modal-backdrop" data-history-close></div>
      <section class="history-page" role="dialog" aria-modal="true" aria-labelledby="history-modal-title">
        <button class="history-close" type="button" data-history-close aria-label="关闭历史总结">×</button>
        <div class="history-page-head">
          <span class="history-kicker">历史总结</span>
          <h2 id="history-modal-title">历史总结</h2>
          <p class="history-source"></p>
        </div>
        <article class="article history-article"></article>
      </section>
    </div>"""


def static_ticker(market):
    tickers = market.get("tickers") or []
    if not tickers:
        return """
        <aside class="market-rotator">
          <strong>今日指数轮动</strong>
          <div class="ticker-window"><div class="ticker-card" style="opacity:1;position:static;">暂无指数数据</div></div>
        </aside>"""
    cards = []
    controls = []
    for index, item in enumerate(tickers):
        cards.append(
            f"""
            <div class="ticker-card">
              <div class="ticker-name">{html.escape(str(item.get("name", "-")))}</div>
              <div class="ticker-value">{float(item.get("value") or 0):.2f}</div>
              <div class="ticker-change {direction_class(item.get("pct"))}">{signed(item.get("pct") or 0)}</div>
              <div class="ticker-amount">成交额 {item.get("amountYi", "-")}亿（相较昨日{html.escape(str(item.get("amountDirection", "")))}{item.get("amountChangeYi", "-")}亿）</div>
            </div>"""
        )
        controls.append(f'<button class="ticker-control" type="button" aria-label="切换指数{index + 1}"></button>')
    return f"""
    <aside class="market-rotator">
      <strong>今日指数轮动</strong>
      <div class="ticker-window">{"".join(cards)}</div>
      <div class="ticker-controls">{"".join(controls)}</div>
    </aside>"""


def static_calendar(calendar_items, month_return=None):
    weekdays = "".join(f'<div class="weekday">{day}</div>' for day in ["周一", "周二", "周三", "周四", "周五"])
    active_month = calendar_items[-1].get("month") if calendar_items else ""
    tabs = []
    months = []
    for month in calendar_items:
        month_key = str(month.get("month", ""))
        is_active = month_key == active_month
        tab_class = "calendar-tab is-active" if is_active else "calendar-tab"
        selected = "true" if is_active else "false"
        label = f"{int(month_key[-2:])}月" if re.match(r"^\d{4}-\d{2}$", month_key) else html.escape(month_key)
        tabs.append(
            f'<button class="{tab_class}" type="button" data-month="{html.escape(month_key)}" aria-selected="{selected}">{label}</button>'
        )
        days = []
        for item in month.get("days", []):
            if item.get("blank"):
                days.append('<div class="blank-day"></div>')
                continue
            classes = ["day"]
            if item.get("hasReview"):
                classes.append("has-review")
            if item.get("hasPremarket"):
                classes.append("has-premarket")
            if item.get("emotion", {}).get("score") is not None:
                classes.append("has-emotion")
            if item.get("emotion", {}).get("tone"):
                classes.append(f'emotion-{item["emotion"]["tone"]}')
            content = f'<div class="date-num">{item.get("day")}</div>'
            content += static_emotion_line(item.get("emotion"))
            emotion_style = emotion_style_attr(item.get("emotion"))
            if item.get("hasReview"):
                days.append(f'<a class="{" ".join(classes)}"{emotion_style} data-date="{html.escape(str(item.get("date")))}" href="workspace/site/review_site/{item.get("date")}.html" target="_blank" rel="noreferrer">{content}</a>')
            elif item.get("hasPremarket"):
                days.append(f'<a class="{" ".join(classes)}"{emotion_style} data-date="{html.escape(str(item.get("date")))}" href="workspace/site/premarket_site/{item.get("date")}.html" target="_blank" rel="noreferrer">{content}</a>')
            else:
                days.append(f'<div class="{" ".join(classes)}"{emotion_style} data-date="{html.escape(str(item.get("date")))}">{content}</div>')
        month_class = "calendar-month is-active" if is_active else "calendar-month"
        months.append(
            f"""
      <div class="{month_class}" data-month="{html.escape(month_key)}">
        <h3>{html.escape(str(month.get("title", "")))}</h3>
        <div class="calendar">{weekdays}{"".join(days)}</div>
      </div>"""
        )
    return f"""
    <section id="calendar" class="panel calendar-switch-panel">
      <h2>复盘日历</h2>
      <div class="calendar-tabs" role="tablist" aria-label="月份切换">{"".join(tabs)}</div>
      <div class="calendar-months">{"".join(months)}</div>
    </section>"""


def static_review_list(reviews):
    links = []
    for item in list(reversed(reviews))[:9]:
        links.append(
            f"""
            <a class="review-link" href="workspace/site/review_site/{item["date"]}.html" target="_blank" rel="noreferrer">
              <strong>{html.escape(item["title"])}</strong>
              <p>{html.escape(item["summary"])}</p>
              <span class="badge">{html.escape(item.get("displayDate") or display_date(item["date"]))}</span>
            </a>"""
        )
    return "".join(links)


def static_premarket_list(plans):
    links = []
    for item in list(reversed(plans))[:9]:
        links.append(
            f"""
            <a class="review-link premarket-link" href="workspace/site/premarket_site/{item["date"]}.html" target="_blank" rel="noreferrer">
              <strong>{html.escape(item["title"])}</strong>
              <p>{html.escape(item["summary"])}</p>
              <span class="badge">盘前 · {html.escape(item.get("displayDate") or display_date(item["date"]))}</span>
            </a>"""
        )
    if not links:
        return '<p class="subtitle">暂无盘前策略文件。</p>'
    return "".join(links)


def static_archive_panel(reviews, premarket_plans):
    return f"""
    <section id="reviews" class="panel review-mosaic-panel archive-switch-panel">
      <div class="archive-tabs" role="tablist" aria-label="内容类型">
        <button class="archive-tab archive-tab-premarket is-active" type="button" data-target="premarket" aria-selected="true">
          <span>盘前策略</span>
          <h2>盘前策略</h2>
        </button>
        <button class="archive-tab archive-tab-review" type="button" data-target="reviews" aria-selected="false">
          <span>每日复盘</span>
          <h2>每日复盘</h2>
        </button>
      </div>
      <div class="archive-pane is-active" data-pane="premarket">
        <div class="review-list review-grid-3x3">{static_premarket_list(premarket_plans)}</div>
      </div>
      <div class="archive-pane" data-pane="reviews">
        <div class="review-list review-grid-3x3">{static_review_list(reviews)}</div>
      </div>
    </section>"""


def static_decision_tools_panel():
    return """
    <section id="tools" class="panel decision-tools-panel">
      <a class="tool-card-primary main-uptrend-card" href="workspace/site/tools/main-uptrend-decision.html">
        <span>主升决策模型</span>
        <h2>主升行情决策驾驶舱</h2>
        <p>先判市场阶段，再识别主线强度，最后筛选候选股票；把主升行情拆成市场、主线、个股和风险四层。</p>
        <strong class="nav-pill">进入主升决策</strong>
      </a>
    </section>"""


def static_workbench_entry_panel():
    return """
    <section id="workbench-entry" class="panel workbench-entry-panel">
      <div class="card">
        <strong>小蟹 3.0 工作台入口</strong>
        <h2>自动化 Web 行动工作台</h2>
        <p class="subtitle">本地服务启动后进入 3.0 驾驶舱；静态复盘归档继续保留在当前页面。</p>
        <div class="badge-row">
          <a class="nav-pill" href="xiaoxie3://launch">打开 3.0 工作台</a>
          <a class="nav-pill" href="http://127.0.0.1:8130/health" target="_blank" rel="noreferrer">后端健康页</a>
        </div>
      </div>
    </section>"""


def build_site_data(reviews, premarket_plans=None):
    premarket_plans = premarket_plans or []
    latest = reviews[-1] if reviews else None
    latest_premarket = premarket_plans[-1] if premarket_plans else None
    return {
        "site": {
            "title": "小蟹量化决策模型",
            "subtitle": "按日期沉淀盘前策略、市场趋势、涨停情绪、主线板块与股票池跟踪",
            "latestDate": latest["date"] if latest else None,
            "latestPremarketDate": latest_premarket["date"] if latest_premarket else None,
            "month": latest_content_month(latest, latest_premarket),
        },
        "calendar": build_calendar(reviews, premarket_plans),
        "market": load_market(latest["date"] if latest else None),
        "reviews": reviews,
        "premarketPlans": premarket_plans,
        "historySummaries": load_history_summaries(),
    }


def static_home_body(reviews, premarket_plans):
    data = build_site_data(reviews, premarket_plans)
    latest = reviews[-1]
    return f"""
  {static_navbar("")}
  {static_history_dock(data.get("historySummaries") or [])}
  <main class="shell">
    {static_workbench_entry_panel()}
    <section id="home" class="hero">
      <p class="kicker">A 股每日复盘中枢</p>
      <h1>{html.escape(data["site"]["title"])}</h1>
      <p class="subtitle">{html.escape(data["site"]["subtitle"])}</p>
      <div class="badge-row"><span class="badge primary">共 {len(reviews)} 篇复盘</span><span class="badge">共 {len(premarket_plans)} 篇盘前</span><span class="badge">最新 {html.escape(latest.get("displayDate") or display_date(latest["date"]))}</span></div>
    </section>
    <section id="latest" class="panel latest-card">
      <div class="card">
        <strong>最近一次复盘</strong>
        <h2>{html.escape(latest["title"])}</h2>
        <p class="subtitle">{html.escape(latest["summary"])}</p>
        <a class="nav-pill" href="workspace/site/review_site/{latest["date"]}.html" target="_blank" rel="noreferrer">进入今日复盘</a>
      </div>
      {static_ticker(data["market"])}
    </section>
    {static_decision_tools_panel()}
    {static_calendar(data["calendar"])}
    {static_archive_panel(reviews, premarket_plans)}
  </main>
  {static_footer()}"""


def static_detail_body(review, reviews):
    return f"""
  {static_navbar("../../../")}
  {static_history_dock(load_history_summaries())}
  <main class="shell">
    <section class="hero">
      <h1>{html.escape(review["title"])}</h1>
      <p class="subtitle">趋势优先，主线跟踪，股票池复盘。</p>
      <div class="badge-row"><span class="badge primary">涨停板复盘</span><span class="badge">持有跟踪</span><span class="badge">盘中回看</span><span class="badge">主线轮动</span></div>
    </section>
    {static_emotion_panel(review.get("emotion"))}
    <article class="article review-modules">{review.get("moduleHtml") or review["articleHtml"]}</article>
  </main>
  {static_footer()}"""


def static_premarket_body(plan, reviews):
    return f"""
  {static_navbar("../../../")}
  {static_history_dock(load_history_summaries())}
  <main class="shell">
    <section class="hero premarket-hero">
      <p class="kicker">盘前策略</p>
      <h1>{html.escape(plan["title"])}</h1>
      <p class="subtitle">开盘前建立主线假设、触发条件、失效条件和股票池动作，盘后用于回测预测正确率。</p>
      <div class="badge-row"><span class="badge primary">主线推演</span><span class="badge">预测命题</span><span class="badge">股票池动作</span><span class="badge">交易纪律</span></div>
    </section>
    <article class="article review-modules premarket-article">{plan.get("moduleHtml") or plan["articleHtml"]}</article>
  </main>
  {static_footer()}"""


def page_template(title, root_prefix, page, date_value=None, body_html=None, repo_root_page=False):
    data_attrs = f'data-page="{page}"'
    if date_value:
        data_attrs += f' data-date="{date_value}"'
    if repo_root_page:
        data_attrs += ' data-repo-root="true"'
    asset_prefix = "workspace/site/" if repo_root_page else root_prefix
    body = body_html or '  <main class="shell"><p class="loading">正在加载复盘数据...</p></main>'
    rendered = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(title)}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600&family=Montserrat:wght@300;400;500;600&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{asset_prefix}frontend/styles.css?v={ASSET_VERSION}">
</head>
<body {data_attrs}>
{body}
  <script src="{asset_prefix}backend/review-data.js?v={ASSET_VERSION}"></script>
  <script src="{asset_prefix}frontend/review-app.js?v={ASSET_VERSION}"></script>
</body>
</html>
"""
    return "\n".join(line.rstrip() for line in rendered.splitlines()) + "\n"


def write_templates(reviews, premarket_plans):
    INDEX_HTML.write_text(
        page_template("小蟹量化决策模型 · A股复盘", "", "home", body_html=static_home_body(reviews, premarket_plans), repo_root_page=True),
        encoding="utf-8",
    )
    REVIEW_SITE.mkdir(exist_ok=True)
    PREMARKET_SITE.mkdir(exist_ok=True)
    for review in reviews:
        (REVIEW_SITE / f"{review['date']}.html").write_text(
            page_template(
                f"{review['title']} · A股复盘",
                "../",
                "detail",
                review["date"],
                body_html=static_detail_body(review, reviews),
            ),
            encoding="utf-8",
        )
    for plan in premarket_plans:
        (PREMARKET_SITE / f"{plan['date']}.html").write_text(
            page_template(
                f"{plan['title']} · 盘前策略",
                "../",
                "premarket-detail",
                plan["date"],
                body_html=static_premarket_body(plan, reviews),
            ),
            encoding="utf-8",
        )


def main():
    reviews = load_reviews()
    premarket_plans = load_premarket_plans()
    if not reviews:
        raise SystemExit("未找到 daily_reviews 复盘文件，无法生成网站数据。")
    write_backend_data(reviews, premarket_plans)
    write_frontend()
    write_templates(reviews, premarket_plans)
    print(json.dumps({"reviews": len(reviews), "premarket_plans": len(premarket_plans), "latest": reviews[-1]["date"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
